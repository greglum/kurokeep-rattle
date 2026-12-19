"""GET /v1/models and GET /v1/models/{id}."""

from ..base import Case
from ..registry import case

GATEWAY = "crates/resources/src/openai_gateway/mod.rs"
ROUTES = "crates/resources/src/routing/runtime.rs"


class Models(Case):
    def listed(self, key):
        v = self.status(self.gateway("GET", "/v1/models", key), 200).json
        self.assertEqual(v["object"], "list")
        return {m["id"]: m for m in v["data"]}

    @case("GW-MODELS-001", "the list holds exactly the granted resource, in the OpenAI model shape", GATEWAY)
    def test_001_list(self):
        rig = self.world.rig("models-list")
        got = self.listed(rig)
        self.assertEqual(list(got), [rig.resource])
        m = got[rig.resource]
        self.assertEqual((m["object"], m["owned_by"]), ("model", "kurokeep"))
        self.assertIsInstance(m["created"], int)
        self.assertIn("model.generate", m["capabilities"])

    @case("GW-MODELS-002", "one granted model can be read by id", GATEWAY)
    def test_002_retrieve(self):
        rig = self.world.shared("chat")
        m = self.status(self.gateway("GET", f"/v1/models/{rig.resource}", rig), 200).json
        self.assertEqual((m["id"], m["object"]), (rig.resource, "model"))

    @case("GW-MODELS-003", "unknown and ungranted ids give the same 404", GATEWAY)
    def test_003_not_found(self):
        rig = self.world.shared("chat")
        hidden, _ = self.world.resource("models-hidden")
        one = self.openai_error(self.gateway("GET", f"/v1/models/{hidden}", rig), 404)
        two = self.openai_error(self.gateway("GET", f"/v1/models/{self.world.id('absent')}", rig), 404)
        self.assertEqual(one, two)

    @case("GW-MODELS-004", "a key without a model scope sees an empty list", GATEWAY)
    def test_004_no_scope(self):
        rig = self.world.rig("models-noscope", key={"scopes": ["mcp.call"]})
        self.assertEqual(self.listed(rig), {})
        self.assertIn(rig.resource, self.listed(self.world.key(rig.app)["token"]))

    @case("GW-MODELS-005", "a granted route is listed with its strategy and owner kurokeep-route", ROUTES)
    def test_005_route_listed(self):
        rig = self.world.rig("models-route")
        route = self.world.id("models-alias")
        body = {"id": route, "display_name": "Alias", "strategy": "failover", "targets": [{"resource_id": rig.resource}]}
        self.world.admin("POST", "/routes", body)
        got = self.listed(rig)
        self.assertEqual((got[route]["owned_by"], got[route]["route_strategy"]), ("kurokeep-route", "failover"))

    @case("GW-MODELS-006", "a disabled resource leaves the list", GATEWAY)
    def test_006_disabled(self):
        rig = self.world.rig("models-off")
        self.assertIn(rig.resource, self.listed(rig))
        self.world.admin("PATCH", f"/resources/{rig.resource}", {"enabled": False})
        self.assertEqual(self.listed(rig), {})
        self.openai_error(self.gateway("GET", f"/v1/models/{rig.resource}", rig), 404)

    @case("GW-MODELS-007", "the list needs a key", "crates/access/src/api_key_auth.rs")
    def test_007_needs_key(self):
        self.openai_error(self.gateway("GET", "/v1/models"), 401, kind="authentication_error", code="invalid_api_key")
