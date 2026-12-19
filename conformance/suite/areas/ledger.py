"""Ledger: hold before dispatch, settle once, never charge twice, never drop an uncertain charge."""

import time
from concurrent.futures import ThreadPoolExecutor

from ..base import Case, idempotency_key
from ..registry import case
from ..world import AMPLE, cost_of

LEDGER = "crates/resources/src/ledger.rs"
PAID = "crates/resources/src/paid.rs"
ADMIN = "crates/resources/src/admin_ledger.rs"
KEYS = "crates/resources/src/accounting/mod.rs"
FAILURES = "crates/resources/tests/it/paid_failures.rs"
LIMITS = "crates/resources/tests/it/paid_limits.rs"
PRICING = "crates/resources/src/accounting/pricing.rs"
HOUR = 3600


def rates(**micros_per_token):
    """Pricing fields from prices in micros per token."""
    return {f"{name}_micros_per_mtok": round(price * 1_000_000) for name, price in micros_per_token.items()}


def rounded_up(*classes):
    """Price (tokens, micros per token) pairs together, rounded up once at the end."""
    return (sum(tokens * round(price * 1_000_000) for tokens, price in classes) + 999_999) // 1_000_000


class Ledger(Case):
    def only_request(self, rig):
        """The one gateway request this rig's private app has seen."""
        items = self.world.admin("GET", f"/requests?app={rig.app}&limit=10").json["items"]
        self.assertEqual(len(items), 1, items)
        return items[0]["id"]

    def unresolved(self, rig, response_status, **fields):
        """Make one call that fails after dispatch, and return its ledger row."""
        r = self.chat(rig, **fields)
        self.status(r, response_status)
        self.dispatched(rig, 1)
        return self.ledger(self.only_request(rig), "unresolved")

    @case("LEDGER-001", "a served call settles once with the vendor's tokens and the exact price", LEDGER)
    def test_001_settles(self):
        rig = self.world.rig("led-settle")
        r = self.status(self.chat(rig, "one two three four"), 200)
        row = self.ledger(self.request_id(r), "settled")
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (4, 5))
        self.assertEqual(row["cost_micros"], cost_of(4, 5))
        self.assertGreaterEqual(row["est_tokens"], 9)
        self.assertGreaterEqual(row["est_cost_micros"], row["cost_micros"])

    @case("LEDGER-002", "a streamed call settles the same way", LEDGER)
    def test_002_stream_settles(self):
        rig = self.world.rig("led-stream")
        r = self.chat(rig, "one two three four", stream=True)
        self.chunks(r)
        row = self.ledger(self.request_id(r), "settled")
        self.assertEqual((row["input_tokens"], row["output_tokens"], row["cost_micros"]), (4, 5, cost_of(4, 5)))

    @case("LEDGER-003", "after settlement the app's usage shows the actual spend and no open hold", ADMIN)
    def test_003_usage(self):
        rig = self.world.rig("led-usage")
        for _ in range(3):
            self.ledger(self.request_id(self.status(self.chat(rig), 200)), "settled")
        u = self.world.usage(rig.app)
        self.assertEqual((u["settled_tokens"], u["settled_cost_micros"]), (15, 3 * cost_of(2, 3)))
        self.assertEqual((u["open_tokens"], u["unresolved_tokens"], u["held_cost_micros"]), (0, 0, 0))

    @case("LEDGER-004", "the same idempotency key and body returns the original request id and charges once", PAID)
    def test_004_replay(self):
        rig = self.world.rig("led-replay")
        key = {"idempotency-key": idempotency_key()}
        first = self.request_id(self.status(self.chat(rig, headers=key), 200))
        self.ledger(first, "settled")
        before = self.world.usage(rig.app)
        again = self.status(self.chat(rig, headers=key), 200).json
        self.assertEqual((again["duplicate"], again["request_id"], again["billing_state"]), (True, first, "settled"))
        self.dispatched(rig, 1)
        self.assertEqual(self.world.usage(rig.app), before)

    @case("LEDGER-005", "the same idempotency key with another body is 409 and does not dispatch", KEYS)
    def test_005_conflict(self):
        rig = self.world.rig("led-conflict")
        key = {"idempotency-key": idempotency_key()}
        self.status(self.chat(rig, headers=key), 200)
        self.openai_error(self.chat(rig, "something else", headers=key), 409, code="idempotency_conflict")
        self.dispatched(rig, 1)

    @case("LEDGER-006", "idempotency keys older than a day or from the future are refused as key_expired", KEYS)
    def test_006_key_window(self):
        rig = self.world.rig("led-window")
        for at in (time.time() - 25 * HOUR, time.time() + HOUR):
            self.openai_error(self.chat(rig, headers={"idempotency-key": idempotency_key(at)}), 400, code="key_expired")
        self.dispatched(rig, 0)

    @case("LEDGER-007", "a malformed idempotency key is 400, not ignored", KEYS)
    def test_007_malformed_key(self):
        rig = self.world.rig("led-badkey")
        for bad in ("abc", "v1.now.0123456789abcdef", f"v1.{int(time.time())}.short", f"v2.{int(time.time())}.0123456789abcdef"):
            self.openai_error(self.chat(rig, headers={"idempotency-key": bad}), 400, kind="invalid_request_error")
        self.dispatched(rig, 0)

    @case("LEDGER-008", "two simultaneous calls with one idempotency key reach the vendor once", PAID)
    def test_008_concurrent_replay(self):
        rig = self.world.rig("led-race", model="fault-slow")
        key = {"idempotency-key": idempotency_key()}
        with ThreadPoolExecutor(2) as pool:
            got = [f.result() for f in [pool.submit(self.chat, rig, headers=key) for _ in range(2)]]
        self.assertEqual([r.status for r in got], [200, 200], [str(r) for r in got])
        self.assertEqual(sorted(bool(r.json.get("duplicate")) for r in got), [False, True])
        self.dispatched(rig, 1)

    @case("LEDGER-009", "idempotency keys are scoped to the person: another person's equal key is a new call", KEYS)
    def test_009_key_scope(self):
        w = self.world
        rig = w.rig("led-scope")
        other = w.other_user.principal_id
        w.grant(type="user_app", principal_id=other, app_id=rig.app)
        w.allow(rig.app, rig.resource, principal=other)
        token = w.key(rig.app, principal=other)["token"]
        key = {"idempotency-key": idempotency_key()}
        self.status(self.chat(rig, headers=key), 200)
        self.assertEqual(self.content(self.chat(rig, headers=key, key=token)), "Echo: hello there")
        self.dispatched(rig, 2)

    @case("LEDGER-010", "a vendor that cannot be reached costs nothing: released_no_charge", FAILURES)
    def test_010_connect_failure(self):
        rig = self.world.rig("led-dead", connection="dead")
        self.openai_error(self.chat(rig), 502, kind="upstream_error")
        self.ledger(self.only_request(rig), "released_no_charge")
        u = self.world.usage(rig.app)
        if u is not None:
            self.assertEqual((u["settled_tokens"], u["open_tokens"], u["unresolved_tokens"]), (0, 0, 0))

    @case("LEDGER-011", "a vendor 500 leaves the hold unresolved and counted against the allowance", FAILURES)
    def test_011_vendor_error(self):
        rig = self.world.rig("led-500", model="fault-500")
        self.unresolved(rig, 502)
        u = self.world.usage(rig.app)
        self.assertEqual((u["unresolved_count"], u["settled_tokens"]), (1, 0))
        self.assertGreater(u["unresolved_tokens"], 0)
        self.assertGreater(u["held_cost_micros"], 0)

    @case("LEDGER-012", "a vendor slower than the resource timeout gives 502 and an unresolved hold", FAILURES)
    def test_012_timeout(self):
        rig = self.world.rig("led-slow", model="fault-slow", timeout_secs=1)
        self.unresolved(rig, 502)

    @case("LEDGER-013", "a stream cut by the vendor leaves the hold unresolved", FAILURES)
    def test_013_cut_stream(self):
        rig = self.world.rig("led-cut", model="fault-disconnect")
        self.unresolved(rig, 200, text="one two three four five", stream=True)

    @case("LEDGER-014", "an answer without usage is delivered and held as unresolved with reason no_usage", "crates/server/tests/it/usage_unreported.rs")
    def test_014_no_usage(self):
        rig = self.world.rig("led-nousage", model="fault-nousage")
        row = self.unresolved(rig, 200)
        self.assertEqual(row["unresolved_reason"], "no_usage")

    @case("LEDGER-015", "retrying a failed call under its idempotency key does not dispatch again", PAID)
    def test_015_retry_after_failure(self):
        rig = self.world.rig("led-retry", model="fault-500")
        key = {"idempotency-key": idempotency_key()}
        self.openai_error(self.chat(rig, headers=key), 502)
        self.ledger(self.only_request(rig), "unresolved")
        again = self.status(self.chat(rig, headers=key), 200).json
        self.assertEqual((again["duplicate"], again["billing_state"]), (True, "unresolved"))
        self.dispatched(rig, 1)

    @case("LEDGER-016", "reconciling as settled prices the stated tokens and clears the hold", ADMIN)
    def test_016_reconcile_settled(self):
        rig = self.world.rig("led-rec-settle", model="fault-500")
        self.unresolved(rig, 502)
        rid = self.only_request(rig)
        body = {"to": "settled", "reason": "vendor bill", "input_tokens": 2, "output_tokens": 3}
        v = self.status(self.admin("POST", f"/operations/{rid}/reconcile", body), 200).json
        self.assertEqual((v["request_id"], v["state"]), (rid, "settled"))
        u = self.world.usage(rig.app)
        self.assertEqual((u["settled_tokens"], u["settled_cost_micros"]), (5, cost_of(2, 3)))
        self.assertEqual((u["unresolved_count"], u["held_cost_micros"]), (0, 0))

    @case("LEDGER-017", "reconciling as released_no_charge clears the hold and charges nothing", ADMIN)
    def test_017_reconcile_released(self):
        rig = self.world.rig("led-rec-free", model="fault-500")
        self.unresolved(rig, 502)
        rid = self.only_request(rig)
        self.status(self.admin("POST", f"/operations/{rid}/reconcile", {"to": "released_no_charge", "reason": "not billed"}), 200)
        u = self.world.usage(rig.app)
        self.assertEqual((u["unresolved_count"], u["settled_tokens"], u["held_cost_micros"]), (0, 0, 0))

    @case("LEDGER-018", "only an unresolved operation can be reconciled; a second try is 409", ADMIN)
    def test_018_reconcile_once(self):
        rig = self.world.rig("led-rec-twice")
        rid = self.request_id(self.status(self.chat(rig), 200))
        self.ledger(rid, "settled")
        body = {"to": "released_no_charge", "reason": "try"}
        self.admin_error(self.admin("POST", f"/operations/{rid}/reconcile", body), 409, "conflict")
        self.ledger(rid, "settled")
        failed = self.world.rig("led-rec-again", model="fault-500")
        self.unresolved(failed, 502)
        path = f"/operations/{self.only_request(failed)}/reconcile"
        self.status(self.admin("POST", path, body), 200)
        billed = {"to": "settled", "reason": "again", "input_tokens": 2, "output_tokens": 3}
        for second in (body, billed):
            self.admin_error(self.admin("POST", path, second), 409, "conflict")
        self.ledger(self.only_request(failed), "released_no_charge")
        self.assertEqual(self.world.usage(failed.app)["settled_tokens"], 0)

    @case("LEDGER-019", "reconcile needs a reason, both token counts to settle, and none to release", ADMIN)
    def test_019_reconcile_rules(self):
        rig = self.world.rig("led-rec-bad", model="fault-500")
        self.unresolved(rig, 502)
        path = f"/operations/{self.only_request(rig)}/reconcile"
        for body in (
            {"to": "settled", "reason": " ", "input_tokens": 1, "output_tokens": 1},
            {"to": "settled", "reason": "x", "input_tokens": 1},
            {"to": "released_no_charge", "reason": "x", "input_tokens": 1},
            {"to": "reserved", "reason": "x"},
        ):
            self.admin_error(self.admin("POST", path, body), 422, "validation_failed")
        self.assertEqual(self.world.usage(rig.app)["unresolved_count"], 1)

    @case("LEDGER-020", "unresolved operations are listed for the operator", ADMIN)
    def test_020_operations_list(self):
        rig = self.world.rig("led-list", model="fault-500")
        self.unresolved(rig, 502)
        rid = self.only_request(rig)
        items = self.status(self.admin("GET", "/operations?state=unresolved&limit=200"), 200).json["items"]
        self.assertIn(rid, [i["request_id"] for i in items])

    @case("LEDGER-021", "parallel calls cannot pass the ceiling together: only what fits is dispatched", LIMITS)
    def test_021_concurrent_holds(self):
        rig = self.world.rig("led-parallel", budget={**AMPLE, "token_limit": 60}, model="fault-slow")
        with ThreadPoolExecutor(4) as pool:
            got = [f.result() for f in [pool.submit(self.chat, rig, "go", max_tokens=30) for _ in range(4)]]
        self.assertEqual(sorted(r.status for r in got), [200, 429, 429, 429], [str(r) for r in got])
        self.dispatched(rig, 1)

    @case("LEDGER-022", "the app's max_concurrent refuses a second open call with 429 overloaded", LIMITS)
    def test_022_max_concurrent(self):
        rig = self.world.rig("led-open", budget={**AMPLE, "max_concurrent": 1}, model="fault-slow")
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.chat, rig)
            until = time.monotonic() + 10
            while not self.world.dispatches(rig) and not first.done() and time.monotonic() < until:
                time.sleep(0.05)
            second = self.chat(rig)
            self.status(first.result(), 200)
        self.openai_error(second, 429, kind="rate_limit_error", code="overloaded")
        self.dispatched(rig, 1)

    def spent(self, label, call="chat", **resource):
        """The settled ledger row of one call with four input words and five output words."""
        rig = self.world.rig(label, **resource)
        r = self.status(getattr(self, call)(rig, "one two three four"), 200)
        return self.ledger(self.request_id(r), "settled")

    @case("LEDGER-023", "a hold is priced at the highest input rate and the highest output rate", PRICING)
    def test_023_hold_rates(self):
        for label, price, top_in, top_out in (
            ("led-hold-write", rates(input=1, output=2, cache_read=0.5, cache_write=5, reasoning=7), 5, 7),
            ("led-hold-read", rates(input=1, output=9, cache_read=3, cache_write=2, reasoning=4), 3, 9),
            ("led-hold-plain", rates(input=6, output=8, cache_read=3, cache_write=2, reasoning=4), 6, 8),
        ):
            row = self.spent(label, pricing=price)
            self.assertEqual(row["est_cost_micros"], rounded_up((row["est_tokens"] - 50, top_in), (50, top_out)), label)
            self.assertEqual(row["cost_micros"], rounded_up((4, price["input_micros_per_mtok"] / 1e6), (5, price["output_micros_per_mtok"] / 1e6)), label)

    @case("LEDGER-024", "an unresolved hold keeps the highest rates, and the app's held cost is that price", PRICING)
    def test_024_unresolved_rates(self):
        price = rates(input=1, output=2, cache_read=0.5, cache_write=5, reasoning=7)
        rig = self.world.rig("led-hold-500", model="fault-500", pricing=price)
        row = self.unresolved(rig, 502)
        want = rounded_up((row["est_tokens"] - 50, 5), (50, 7))
        self.assertEqual(row["est_cost_micros"], want)
        self.assertEqual(self.world.usage(rig.app)["held_cost_micros"], want)

    @case("LEDGER-025", "cache reads, cache writes and reasoning settle at their own rates", PRICING)
    def test_025_subset_rates(self):
        price = rates(input=1, output=2, cache_read=0.1, cache_write=1.5, reasoning=3)
        row = self.spent("led-sub-openai", model="usage-read-3-usage-reason-2", pricing=price)
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (4, 5))
        self.assertEqual(row["cost_micros"], rounded_up((1, 1), (3, 0.1), (3, 2), (2, 3)))
        # This protocol reports cached tokens beside the input tokens, not inside them.
        row = self.spent("led-sub-anth", "messages", connection="anthropic", model="usage-read-3-usage-write-2", pricing=price)
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (9, 5))
        self.assertEqual(row["cost_micros"], rounded_up((4, 1), (3, 0.1), (2, 1.5), (5, 2)))

    @case("LEDGER-026", "a vendor that reports more cached or reasoning tokens than it billed is clamped to the totals", PRICING)
    def test_026_clamped(self):
        price = rates(input=1, output=2, cache_read=0.1, cache_write=1.5, reasoning=3)
        row = self.spent("led-clamp", model="usage-read-900-usage-reason-900", pricing=price)
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (4, 5))
        self.assertEqual(row["cost_micros"], rounded_up((4, 0.1), (5, 3)))

    @case("LEDGER-027", "a price is rounded up once for the whole call, not once per kind of token", PRICING)
    def test_027_round_once(self):
        price = rates(input=0.3, output=0.2, cache_read=0.1, reasoning=0.4)
        row = self.spent("led-round", model="usage-read-1-usage-reason-1", pricing=price)
        self.assertEqual(row["cost_micros"], 3)  # 0.9 + 0.1 + 0.8 + 0.4 = 2.2; rounding each gives 4

    @case("LEDGER-028", "a kind of token without its own rate settles at the plain input or output rate", PRICING)
    def test_028_fallback_rates(self):
        row = self.spent("led-fallback", model="usage-read-3-usage-reason-2")
        self.assertEqual(row["cost_micros"], cost_of(4, 5))
