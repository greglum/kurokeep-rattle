"""Monthly ceilings on an app, on a person within an app, and on a key."""

from ..base import Case
from ..registry import case
from ..world import AMPLE, cost_of

BUDGETS = "crates/resources/src/admin_ledger.rs"
PEOPLE = "crates/resources/src/admin_principal_budgets.rs"
ADMISSION = "crates/resources/src/paid/admission.rs"
QUOTAS = "crates/server/tests/it/usage_quotas.rs"
LIMITS = "crates/resources/tests/it/paid_limits.rs"

PER_CALL = (2, 3)  # tokens the double reports for "hello there" and its echo
MOST_CALLS = 40


class Spend(Case):
    def spent(self, response):
        """429 without a retry: waiting does not bring a monthly allowance back."""
        return self.openai_error(response, 429, kind="insufficient_quota", code="allowance_exhausted")

    def until_refused(self, rig):
        """Call until the ceiling refuses. Returns how many calls were served."""
        for served in range(MOST_CALLS):
            r = self.chat(rig, max_tokens=20)
            if r.status != 200:
                self.spent(r)
                return served
            self.ledger(self.request_id(r), "settled")
        self.fail(f"the ceiling of {rig.app} refused nothing in {MOST_CALLS} calls")

    @case("SPEND-001", "an app without a budget cannot spend: 429 before any dispatch", ADMISSION)
    def test_001_no_budget(self):
        rig = self.world.rig("spend-none", budget=None)
        self.spent(self.chat(rig))
        self.dispatched(rig, 0)

    @case("SPEND-002", "a call whose estimate is over the app's token limit is refused; a smaller one passes", LIMITS)
    def test_002_estimate(self):
        rig = self.world.rig("spend-estimate", budget={**AMPLE, "token_limit": 60})
        self.spent(self.chat(rig, max_tokens=200))
        self.dispatched(rig, 0)
        self.status(self.chat(rig, max_tokens=10), 200)

    @case("SPEND-003", "settled tokens never pass the app's monthly token limit", LIMITS)
    def test_003_token_ceiling(self):
        rig = self.world.rig("spend-tokens", budget={**AMPLE, "token_limit": 60})
        served = self.until_refused(rig)
        self.assertGreaterEqual(served, 1)
        self.dispatched(rig, served)
        usage = self.world.usage(rig.app)
        self.assertEqual(usage["settled_tokens"], served * sum(PER_CALL))
        self.assertLessEqual(usage["settled_tokens"], 60)

    @case("SPEND-004", "settled cost never passes the app's monthly cost limit", LIMITS)
    def test_004_cost_ceiling(self):
        rig = self.world.rig("spend-cost", budget={**AMPLE, "cost_limit_micros": 100})
        served = self.until_refused(rig)
        self.assertGreaterEqual(served, 1)
        usage = self.world.usage(rig.app)
        self.assertEqual(usage["settled_cost_micros"], served * cost_of(*PER_CALL))
        self.assertLessEqual(usage["settled_cost_micros"], 100)

    @case("SPEND-005", "a key's own monthly budget stops that key and not its neighbour", "crates/resources/src/paid/admission.rs")
    def test_005_key_budget(self):
        rig = self.world.rig("spend-key", key={"monthly_budget_micros": 100})
        other = self.world.key(rig.app)["token"]
        served = self.until_refused(rig)
        self.assertGreaterEqual(served, 1)
        self.assertLessEqual(served * cost_of(*PER_CALL), 100)
        self.status(self.chat(rig, key=other), 200)

    @case("SPEND-006", "a key with a budget of zero cannot make a priced call", "crates/access/src/api_keys.rs")
    def test_006_zero_key_budget(self):
        rig = self.world.rig("spend-key-zero", key={"monthly_budget_micros": 0})
        self.spent(self.chat(rig))
        self.dispatched(rig, 0)

    @case("SPEND-007", "one person's ceiling inside an app stops that person only", QUOTAS)
    def test_007_person_budget(self):
        w = self.world
        rig = w.rig("spend-person")
        other = w.other_user.principal_id
        w.grant(type="user_app", principal_id=other, app_id=rig.app)
        w.allow(rig.app, rig.resource, principal=other)
        other_key = w.key(rig.app, principal=other)["token"]
        path = f"/budgets/{rig.app}/principals/{w.user.principal_id}"
        w.admin("PUT", path, {"token_limit": 10, "cost_limit_micros": 1_000_000})
        self.spent(self.chat(rig))
        self.status(self.chat(rig, key=other_key), 200)
        w.admin("DELETE", path)
        self.status(self.chat(rig), 200)

    @case("SPEND-008", "raising the app's budget lets the next call through", BUDGETS)
    def test_008_raise(self):
        rig = self.world.rig("spend-raise", budget={**AMPLE, "token_limit": 10})
        self.spent(self.chat(rig))
        self.world.admin("PUT", f"/budgets/{rig.app}", AMPLE)
        self.status(self.chat(rig), 200)

    @case("SPEND-009", "a budget reads back as written with a monthly UTC period; none is 404", BUDGETS)
    def test_009_round_trip(self):
        app = self.world.app("spend-trip", budget=None, user=False)
        self.admin_error(self.admin("GET", f"/budgets/{app}"), 404, "not_found")
        self.status(self.admin("PUT", f"/budgets/{app}", AMPLE), 200)
        v = self.status(self.admin("GET", f"/budgets/{app}"), 200).json
        self.assertEqual({k: v[k] for k in AMPLE}, AMPLE)
        self.assertEqual((v["app_id"], v["period"]), (app, "monthly_utc"))

    @case("SPEND-010", "negative limits and zero concurrency are 422; an unknown app is 404", BUDGETS)
    def test_010_bad_budget(self):
        app = self.world.app("spend-bad", user=False)
        for change in ({"token_limit": -1}, {"cost_limit_micros": -1}, {"max_concurrent": 0}):
            self.admin_error(self.admin("PUT", f"/budgets/{app}", {**AMPLE, **change}), 422, "validation_failed")
        self.admin_error(self.admin("PUT", f"/budgets/{self.world.id('absent')}", AMPLE), 404, "not_found")
