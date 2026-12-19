"""Prompts: versions, rendering, and use from the gateway and the app API."""

from ..base import Case, user
from ..registry import case

ADMIN = "crates/resources/src/prompts/admin.rs"
TEMPLATE = "crates/resources/src/prompts/template.rs"
RUNTIME = "crates/resources/src/prompts/runtime.rs"
PARSE = "crates/resources/src/openai_gateway/parse.rs"
E2E = "crates/server/tests/it/guardrails_and_prompts/mod.rs"

VARIABLES = [{"name": "role", "required": False, "default": "helper"}, {"name": "topic", "required": True}]


class Prompts(Case):
    def prompt(self, label, app=None, **fields):
        body = {
            "id": self.world.id(f"pr-{label}"),
            "display_name": label,
            "app_id": app,
            "system_template": "Role {{ role }}",
            "user_template": "Ask about {{ topic }}",
            "variables": VARIABLES,
            **fields,
        }
        self.world.admin("POST", "/prompts", body, expect=(201,))
        return body["id"]

    def revise(self, pid):
        body = {"system_template": "Role v2 {{ role }}", "user_template": "Ask v2 {{ topic }}", "variables": VARIABLES}
        return self.status(self.admin("PUT", f"/prompts/{pid}", body), 200).json

    def bound(self, rig, pid, headers=None, **fields):
        """A chat call whose messages come from the prompt."""
        body = {"model": rig.resource, "max_tokens": 50}
        if pid:
            body["kurokeep"] = {"prompt_id": pid, **fields}
        return self.gateway("POST", "/v1/chat/completions", rig, body, headers)

    @case("PROMPT-001", "a new prompt is version 1; a duplicate id is 409", ADMIN)
    def test_001_create(self):
        pid = self.prompt("new")
        v = self.status(self.admin("GET", f"/prompts/{pid}"), 200).json
        self.assertEqual((v["id"], v["current_version"]), (pid, 1))
        again = {"id": pid, "display_name": "Again", "user_template": "x"}
        self.admin_error(self.admin("POST", "/prompts", again), 409, "conflict")

    @case("PROMPT-002", "a revision adds a version and keeps the old one renderable", ADMIN)
    def test_002_revise(self):
        pid = self.prompt("revise")
        self.assertEqual(self.revise(pid)["current_version"], 2)
        render = f"/prompts/{pid}/render"
        v = self.status(self.admin("POST", render, {"variables": {"topic": "invoices"}}), 200).json
        self.assertEqual((v["version"], v["system"], v["user"]), (2, "Role v2 helper", "Ask v2 invoices"))
        v = self.status(self.admin("POST", render, {"version": 1, "variables": {"topic": "invoices"}}), 200).json
        self.assertEqual((v["version"], v["system"], v["user"]), (1, "Role helper", "Ask about invoices"))

    @case("PROMPT-003", "a missing required variable is 422 and names it", TEMPLATE)
    def test_003_missing_variable(self):
        r = self.admin("POST", f"/prompts/{self.prompt('missing')}/render", {"variables": {"role": "x"}})
        self.admin_error(r, 422, "validation_failed", "/variables/topic")

    @case("PROMPT-004", "an object is not a variable value", TEMPLATE)
    def test_004_object_variable(self):
        r = self.admin("POST", f"/prompts/{self.prompt('object')}/render", {"variables": {"topic": {"a": 1}}})
        self.admin_error(r, 422, "validation_failed", "/variables/topic")

    @case("PROMPT-005", "variable text is inserted as data: template syntax inside it is not expanded", TEMPLATE)
    def test_005_no_reexpansion(self):
        pid = self.prompt("literal")
        v = self.status(self.admin("POST", f"/prompts/{pid}/render", {"variables": {"topic": "{{ role }}"}}), 200).json
        self.assertEqual(v["user"], "Ask about {{ role }}")

    @case("PROMPT-006", "an unclosed placeholder and a prompt without any template are 422", TEMPLATE)
    def test_006_bad_template(self):
        base = {"id": self.world.id("pr-bad"), "display_name": "Bad"}
        r = self.admin("POST", "/prompts", {**base, "user_template": "Ask {{ topic"})
        self.admin_error(r, 422, "validation_failed", "/user_template")
        self.admin_error(self.admin("POST", "/prompts", base), 422, "validation_failed", "/user_template")

    @case("PROMPT-007", "a gateway call can use a prompt version by id; the vendor gets the rendered text", E2E)
    def test_007_gateway(self):
        rig = self.world.rig("prompt-gw")
        pid = self.prompt("gateway", rig.app)
        self.revise(pid)
        self.status(self.bound(rig, pid, prompt_version=1, variables={"topic": "refunds"}), 200)
        sent = self.dispatched(rig, 1)[0]["body"]["messages"]
        self.assertEqual([(m["role"], m["content"]) for m in sent], [("system", "Role helper"), ("user", "Ask about refunds")])

    @case("PROMPT-008", "the x-kurokeep-prompt header binds id@version", PARSE)
    def test_008_header(self):
        rig = self.world.rig("prompt-head")
        pid = self.prompt("header", rig.app, system_template="", user_template="Fixed text", variables=None)
        self.status(self.bound(rig, None, {"x-kurokeep-prompt": f"{pid}@1"}), 200)
        self.assertEqual(self.dispatched(rig, 1)[0]["body"]["messages"][-1]["content"], "Fixed text")

    @case("PROMPT-009", "the prompt's default model and token cap apply when the call names none", E2E)
    def test_009_defaults(self):
        rig = self.world.rig("prompt-default")
        pid = self.prompt("defaults", rig.app, default_model=rig.resource, default_max_tokens=24)
        body = {"kurokeep": {"prompt_id": pid, "variables": {"topic": "refunds"}}}
        self.status(self.gateway("POST", "/v1/chat/completions", rig, body), 200)
        self.assertEqual(self.dispatched(rig, 1)[0]["body"]["max_tokens"], 24)

    @case("PROMPT-010", "another app's prompt, an unknown prompt and an unknown version are 404 before dispatch", RUNTIME)
    def test_010_not_found(self):
        rig = self.world.rig("prompt-foreign")
        other = self.prompt("foreign", self.world.shared("chat").app)
        mine = self.prompt("mine", rig.app)
        self.openai_error(self.bound(rig, other, variables={"topic": "x"}), 404)
        self.openai_error(self.bound(rig, self.world.id("absent"), variables={"topic": "x"}), 404)
        self.openai_error(self.bound(rig, mine, prompt_version=9, variables={"topic": "x"}), 404)
        self.dispatched(rig, 0)

    @case("PROMPT-011", "the app API lists the app's prompts and renders them", RUNTIME)
    def test_011_app_api(self):
        s = self.world.app_session("user")
        mine = self.prompt("app", self.config.app_id)
        foreign = self.prompt("appforeign", self.world.shared("chat").app)
        listed = [p["id"] for p in self.status(s.call("GET", "/_mw/api/v1/prompts"), 200).json["items"]]
        self.assertIn(mine, listed)
        self.assertNotIn(foreign, listed)
        v = self.status(s.call("POST", f"/_mw/api/v1/prompts/{mine}/render", {"variables": {"topic": "x"}}), 200).json
        self.assertEqual(v["user"], "Ask about x")
        self.admin_error(s.call("POST", f"/_mw/api/v1/prompts/{foreign}/render", {"variables": {"topic": "x"}}), 404, "not_found")

    @case("PROMPT-012", "a disabled prompt cannot be used; a deleted one is 404", ADMIN)
    def test_012_disable_delete(self):
        rig = self.world.rig("prompt-off")
        pid = self.prompt("off", rig.app)
        self.status(self.admin("PATCH", f"/prompts/{pid}", {"enabled": False}), 200)
        self.openai_error(self.bound(rig, pid, variables={"topic": "x"}), 404)
        self.assertIs(self.status(self.admin("DELETE", f"/prompts/{pid}"), 200).json["deleted"], True)
        self.admin_error(self.admin("GET", f"/prompts/{pid}"), 404, "not_found")
        self.dispatched(rig, 0)

    @case("PROMPT-013", "messages in the call follow the prompt's own", PARSE)
    def test_013_with_messages(self):
        rig = self.world.rig("prompt-mix")
        pid = self.prompt("mix", rig.app)
        body = {
            "model": rig.resource, "max_tokens": 50, "messages": user("and one more"),
            "kurokeep": {"prompt_id": pid, "variables": {"topic": "x"}},
        }  # fmt: skip
        self.status(self.gateway("POST", "/v1/chat/completions", rig, body), 200)
        sent = [m["content"] for m in self.dispatched(rig, 1)[0]["body"]["messages"]]
        self.assertEqual((sent[0], sent[-1]), ("Role helper", "and one more"))
        self.assertIn("Ask about x", sent)

    @case("PROMPT-014", "the system and user templates share one size limit when rendered", TEMPLATE)
    def test_014_shared_cap(self):
        big = [{"name": "big", "required": True}]
        both = self.prompt("cap-both", system_template="{{ big }}", user_template="{{ big }}", variables=big)
        alone = self.prompt("cap-alone", system_template="", user_template="{{ big }}", variables=big)
        half = self.config.input_chars // 2

        def render(pid, size):
            return self.admin("POST", f"/prompts/{pid}/render", {"variables": {"big": "x" * size}})

        self.assertEqual(len(self.status(render(alone, half + 1), 200).json["user"]), half + 1)
        v = self.status(render(both, half), 200).json
        self.assertEqual((len(v["system"]), len(v["user"])), (half, half))
        self.admin_error(render(both, half + 1), 422, "validation_failed")
