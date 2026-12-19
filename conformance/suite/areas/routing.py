"""Routes: strategies, failover that cannot double charge, the breaker, access and validation.

Every case has its own resources, because three faults open a target for 30 seconds.
"""

from ..base import Case, idempotency_key
from ..registry import case
from ..world import cost_of

DISPATCH = "crates/resources/src/gateway_dispatch.rs"
RUNTIME = "crates/resources/src/routing/runtime.rs"
HEALTH = "crates/resources/src/routing/health.rs"
ROUTES = "crates/resources/src/routing/mod.rs"
ADMIN = "crates/resources/src/routing/admin.rs"
E2E = "crates/server/tests/it/mcp_and_routing/mod.rs"
BREAKER = "crates/server/tests/it/circuit_breaker_probes.rs"


class Route:
    """An app and key, a primary and a backup resource, and a route over both."""

    def __init__(self, world, label, primary, backup=None, strategy="failover", weights=None):
        self.world = world
        self.rig = world.rig(f"{label}-p", **primary)
        self.backup, self.backup_model = world.resource(f"{label}-b", **(backup or {}))
        self.backup_double = "anthropic" if (backup or {}).get("connection") == "anthropic" else "openai"
        world.allow(self.rig.app, self.backup)
        self.resource = world.id(f"{label}-route")  # what callers name as the model
        self.key = self.rig.key
        self.app = self.rig.app
        targets = [{"resource_id": r} for r in (self.rig.resource, self.backup)]
        for target, weight in zip(targets, weights or (), strict=False):
            target["weight"] = weight
        body = {"id": self.resource, "display_name": label, "strategy": strategy, "targets": targets}
        world.admin("POST", "/routes", body)

    def calls(self):
        """(dispatches to the primary, dispatches to the backup)."""
        primary = len(self.world.dispatches(self.rig))
        return primary, len(self.world.dispatches(self.backup_model, self.backup_double))

    def health(self):
        mine = next(i for i in self.world.items("/routes") if i["id"] == self.resource)
        return {t["resource_id"]: t["target_health"] for t in mine["targets"]}


class Routing(Case):
    def route(self, label, primary=None, backup=None, **options):
        return Route(self.world, label, primary or {}, backup, **options)

    def served_by(self, response, route, resource):
        self.status(response, 200)
        self.assertEqual(response.header("x-kurokeep-route"), route.resource, str(response))
        self.assertEqual(response.header("x-kurokeep-model"), resource, str(response))

    @case("ROUTE-001", "a healthy primary serves; the body names the route and the headers name the target", E2E)
    def test_001_primary(self):
        t = self.route("rt-ok")
        r = self.chat(t)
        self.served_by(r, t, t.rig.resource)
        self.assertEqual(r.json["model"], t.resource)
        self.assertEqual(t.calls(), (1, 0))

    @case("ROUTE-002", "when the primary cannot be reached the same request is served by the backup", DISPATCH)
    def test_002_failover(self):
        t = self.route("rt-dead", {"connection": "dead"})
        r = self.chat(t)
        self.served_by(r, t, t.backup)
        self.assertEqual(self.content(r), "Echo: hello there")
        self.assertEqual(t.calls(), (0, 1))

    @case("ROUTE-003", "failover works for a streamed request before any output", DISPATCH)
    def test_003_failover_stream(self):
        t = self.route("rt-dead-sse", {"connection": "dead"})
        r = self.chat(t, stream=True)
        self.served_by(r, t, t.backup)
        self.assertEqual(self.stream_text(self.chunks(r)), "Echo: hello there")

    @case("ROUTE-004", "after failover the failed attempt is released and only the backup is charged", DISPATCH)
    def test_004_failover_ledger(self):
        t = self.route("rt-ledger", {"connection": "dead"})
        rid = self.request_id(self.status(self.chat(t), 200))
        self.ledger(rid, "settled")
        attempts = self.world.attempts(rid)
        self.assertEqual([a["resource_id"] for a in attempts], [t.rig.resource, t.backup])
        self.assertEqual([a["ledger"]["state"] for a in attempts], ["released_no_charge", "settled"])
        u = self.world.usage(t.app)
        self.assertEqual((u["settled_tokens"], u["settled_cost_micros"], u["open_tokens"]), (5, cost_of(2, 3), 0))

    @case("ROUTE-005", "replaying an idempotency key after failover does not call the backup again", DISPATCH)
    def test_005_failover_replay(self):
        t = self.route("rt-replay", {"connection": "dead"})
        key = {"idempotency-key": idempotency_key()}
        self.status(self.chat(t, headers=key), 200)
        again = self.status(self.chat(t, headers=key), 200).json
        self.assertIs(again.get("duplicate"), True)
        self.assertEqual(t.calls(), (0, 1))
        self.openai_error(self.chat(t, "other text", headers=key), 409, code="idempotency_conflict")

    @case("ROUTE-006", "a vendor 500 may have cost money, so the same request is not retried on the backup", DISPATCH)
    def test_006_no_retry_after_500(self):
        t = self.route("rt-500", {"model": "fault-500"})
        self.openai_error(self.chat(t), 502, kind="upstream_error", code="upstream_failed")
        self.assertEqual(t.calls(), (1, 0))
        self.assertEqual(self.world.usage(t.app)["unresolved_count"], 1)

    @case("ROUTE-007", "three vendor 500s in a row open the breaker and the next request goes to the backup", BREAKER)
    def test_007_breaker(self):
        t = self.route("rt-trip", {"model": "fault-500"})
        for _ in range(3):
            self.status(self.chat(t), 502)
        self.assertEqual(t.calls(), (3, 0))
        self.served_by(self.chat(t), t, t.backup)
        self.assertEqual(t.calls(), (3, 1))

    @case("ROUTE-008", "vendor 429s count as faults and open the breaker too", "crates/resources/src/model/http.rs")
    def test_008_breaker_429(self):
        t = self.route("rt-429", {"model": "fault-429"})
        for _ in range(3):
            self.status(self.chat(t), 502)
        self.served_by(self.chat(t), t, t.backup)
        self.assertEqual(t.calls(), (3, 1))

    @case("ROUTE-009", "a vendor 400 is the request's fault and never opens the breaker", "crates/resources/src/model/http.rs")
    def test_009_400_is_no_fault(self):
        t = self.route("rt-400", {"model": "fault-400"})
        for _ in range(4):
            self.openai_error(self.chat(t), 502)
        self.assertEqual(t.calls(), (4, 0))
        self.assertEqual(t.health()[t.rig.resource]["state"], "closed")

    @case("ROUTE-010", "the routes list shows each target's breaker state and failure count", HEALTH)
    def test_010_health_view(self):
        t = self.route("rt-health", {"model": "fault-500"})
        self.assertEqual({h["state"] for h in t.health().values()}, {"closed"})
        for _ in range(3):
            self.status(self.chat(t), 502)
        h = t.health()
        self.assertEqual((h[t.rig.resource]["state"], h[t.rig.resource]["consecutive_failures"]), ("open", 3))
        self.assertGreater(h[t.rig.resource]["cooldown_remaining_secs"], 0)
        self.assertEqual(h[t.backup]["state"], "closed")

    @case("ROUTE-011", "malformed vendor output before the first token is a 502, not a broken stream", DISPATCH)
    def test_011_malformed(self):
        t = self.route("rt-garbage", {"model": "fault-malformed"})
        for stream in (False, True):
            self.openai_error(self.chat(t, stream=stream), 502, kind="upstream_error")
        self.assertEqual(t.calls(), (2, 0))

    @case("ROUTE-012", "a stream that breaks after output is not restarted on the backup", DISPATCH)
    def test_012_no_restart(self):
        t = self.route("rt-cut", {"model": "fault-disconnect"})
        r = self.status(self.chat(t, "one two three four five", stream=True), 200)
        self.assertIn("upstream_error", r.text)
        self.assertEqual(t.calls(), (1, 0))

    @case("ROUTE-013", "a primary on a disabled connection is passed over", DISPATCH)
    def test_013_disabled_connection(self):
        conn = self.world.id("rt-off-conn")
        base = f"{self.config.openai_seen_by_target}/v1"
        self.world.new_connection(conn, protocol="openai_compatible", preset="vllm", base_url=base)
        t = self.route("rt-off", {"connection": conn})
        self.world.admin("PATCH", f"/connections/{conn}", {"enabled": False})
        self.served_by(self.chat(t), t, t.backup)
        self.assertEqual(t.calls(), (0, 1))

    @case("ROUTE-014", "a primary that cannot do structured output is passed over for one that can", DISPATCH)
    def test_014_capability(self):
        t = self.route("rt-cap", {"connection": "plain"})
        schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}
        form = {"type": "json_schema", "json_schema": {"name": "a", "strict": True, "schema": schema}}
        self.served_by(self.chat(t, response_format=form), t, t.backup)
        self.assertEqual(t.calls(), (0, 1))

    @case("ROUTE-015", "failover crosses protocols: an Anthropic backup answers an OpenAI request", DISPATCH)
    def test_015_cross_protocol(self):
        t = self.route("rt-cross", {"connection": "dead"}, {"connection": "anthropic"})
        r = self.chat(t)
        self.served_by(r, t, t.backup)
        self.assertEqual(self.content(r), "Echo: hello there")
        self.assertEqual(t.calls()[1], 1)

    @case("ROUTE-016", "when no target can be reached the caller gets one 502 and is not charged", DISPATCH)
    def test_016_exhausted(self):
        t = self.route("rt-none", {"connection": "dead"}, {"connection": "dead"})
        self.openai_error(self.chat(t), 502, kind="upstream_error")
        u = self.world.usage(t.app)
        if u is not None:
            self.assertEqual((u["settled_tokens"], u["open_tokens"], u["unresolved_tokens"]), (0, 0, 0))

    @case("ROUTE-017", "weighted routing uses every healthy target", RUNTIME)
    def test_017_weighted(self):
        t = self.route("rt-weight", strategy="weighted", weights=(50, 50))
        calls = 30  # all on one side has a chance of 2 in 2^30
        for _ in range(calls):
            self.status(self.chat(t), 200)
        primary, backup = t.calls()
        self.assertEqual(primary + backup, calls)
        self.assertTrue(primary and backup, (primary, backup))

    @case("ROUTE-018", "lowest_latency tries each target once and then stays with the fast one", RUNTIME)
    def test_018_latency(self):
        t = self.route("rt-fast", {"model": "fault-slow"}, strategy="lowest_latency")
        for _ in range(4):
            self.status(self.chat(t), 200)
        self.assertEqual(t.calls(), (1, 3))

    @case("ROUTE-019", "a target the caller has no grant for is never used, and alone it is 403", RUNTIME)
    def test_019_ungranted_target(self):
        t = self.route("rt-grant")
        who = self.world.user.principal_id
        op = "model.generate"
        first = {"type": "user_resource", "principal_id": who, "resource_id": t.rig.resource, "operation": op}
        self.world.admin("DELETE", "/grants", first)
        self.served_by(self.chat(t), t, t.backup)
        self.world.admin("DELETE", "/grants", {**first, "resource_id": t.backup})
        self.openai_error(self.chat(t), 403, kind="permission_error")
        self.assertEqual(t.calls(), (0, 1))

    @case("ROUTE-020", "a route bound to another app and a disabled route are both 403", RUNTIME)
    def test_020_scope_and_disable(self):
        rig = self.world.rig("rt-scope")
        other = self.world.app("rt-scope-other", user=False)
        targets = [{"resource_id": rig.resource}]
        foreign, off = self.world.id("rt-foreign"), self.world.id("rt-disabled")
        base = {"display_name": "Scope", "strategy": "failover", "targets": targets}
        self.world.admin("POST", "/routes", {"id": foreign, "app_id": other, **base})
        self.world.admin("POST", "/routes", {"id": off, "enabled": False, **base})
        for alias in (foreign, off):
            self.openai_error(self.chat(rig, model=alias), 403, kind="permission_error")
        self.dispatched(rig, 0)

    @case("ROUTE-021", "unknown, repeated and missing targets are 422 on the failing target", ROUTES)
    def test_021_bad_targets(self):
        good = self.world.shared("chat").resource
        base = {"id": self.world.id("rt-bad"), "display_name": "Bad", "strategy": "failover"}
        absent = [{"resource_id": good}, {"resource_id": self.world.id("absent")}]
        twice = [{"resource_id": good}, {"resource_id": good}]
        for targets in (absent, twice):
            r = self.admin("POST", "/routes", {**base, "targets": targets})
            self.admin_error(r, 422, "validation_failed", "/targets/1/resource_id")
        self.admin_error(self.admin("POST", "/routes", {**base, "targets": []}), 422, "validation_failed", "/targets")

    @case("ROUTE-022", "a route cannot take the id of a resource, nor a resource the id of a route", ADMIN)
    def test_022_shared_namespace(self):
        t = self.route("rt-name")
        body = {"display_name": "Clash", "strategy": "failover", "targets": [{"resource_id": t.rig.resource}]}
        self.admin_error(self.admin("POST", "/routes", {"id": t.backup, **body}), 409, "conflict", "/id")
        config = {"connection": self.world.connection("openai"), "generate": {"model": "echo"}}
        clash = {"id": t.resource, "kind": "model", "display_name": "Clash", "config": config}
        self.admin_error(self.admin("POST", "/resources", clash), 409, "conflict", "/id")

    @case("ROUTE-023", "a deleted route stops resolving and a second delete is 404", ADMIN)
    def test_023_delete(self):
        t = self.route("rt-del")
        self.status(self.chat(t), 200)
        self.assertIs(self.status(self.admin("DELETE", f"/routes/{t.resource}"), 200).json["deleted"], True)
        self.openai_error(self.chat(t), 403, kind="permission_error")
        self.admin_error(self.admin("DELETE", f"/routes/{t.resource}"), 404, "not_found")
