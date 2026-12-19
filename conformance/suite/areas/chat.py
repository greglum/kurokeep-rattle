"""OpenAI chat completions: JSON, SSE, usage, tools, structured output, validation."""

import json

from ..base import Case, user
from ..registry import case

GATEWAY = "crates/resources/src/openai_gateway/mod.rs"
PARSE = "crates/resources/src/openai_gateway/parse.rs"
STREAM = "crates/resources/src/openai_gateway/stream.rs"
TOOLS = "crates/resources/src/model/tools.rs"
FORMAT = "crates/resources/src/openai_gateway/parse.rs"
META = "crates/resources/src/gateway_meta.rs"
E2E_TOOLS = "crates/server/tests/it/tool_calling/mod.rs"
E2E_FORMAT = "crates/server/tests/it/structured_outputs/mod.rs"

SCHEMA = {
    "type": "object",
    "properties": {"city": {"type": "string"}, "days": {"type": "integer"}},
    "required": ["city", "days"],
    "additionalProperties": False,
}
WEATHER = {"type": "function", "function": {"name": "weather", "description": "Forecast.", "parameters": SCHEMA}}
CLOCK = {"type": "function", "function": {"name": "clock", "parameters": {"type": "object", "properties": {}}}}
ARGUMENTS = {"city": "sample", "days": 7}


def form(schema, strict=True, name="forecast"):
    return {"type": "json_schema", "json_schema": {"name": name, "strict": strict, "schema": schema}}


class Chat(Case):
    @property
    def rig(self):
        return self.world.shared("chat")

    def refused(self, param=None, rig=None, **fields):
        r = self.chat(rig or self.rig, **fields)
        return self.openai_error(r, 400, kind="invalid_request_error", param=param)

    @case("GW-CHAT-001", "JSON completion has the OpenAI object shape, the vendor's text and finish_reason stop", GATEWAY)
    def test_001_json_shape(self):
        r = self.status(self.chat(self.rig), 200)
        v = r.json
        self.assertEqual(v["object"], "chat.completion")
        self.assertTrue(v["id"].startswith("chatcmpl-"), v["id"])
        self.assertIsInstance(v["created"], int)
        self.assertEqual(v["model"], self.rig.resource)
        self.assertEqual(len(v["choices"]), 1)
        choice = v["choices"][0]
        self.assertEqual((choice["index"], choice["finish_reason"]), (0, "stop"))
        self.assertEqual((choice["message"]["role"], choice["message"]["content"]), ("assistant", "Echo: hello there"))

    @case("GW-CHAT-002", "JSON completion reports the vendor's token usage", GATEWAY)
    def test_002_json_usage(self):
        u = self.status(self.chat(self.rig, "one two three four"), 200).json["usage"]
        self.assertEqual((u["prompt_tokens"], u["completion_tokens"], u["total_tokens"]), (4, 5, 9))

    @case("GW-CHAT-003", "SSE opens with the assistant role, carries the text in deltas, ends with a finish chunk and [DONE]", STREAM)
    def test_003_sse_shape(self):
        got = self.chunks(self.chat(self.rig, "a stream of words", stream=True))
        self.assertTrue(all(c["object"] == "chat.completion.chunk" for c in got))
        self.assertEqual(len({c["id"] for c in got}), 1)
        self.assertTrue(all(c["model"] == self.rig.resource for c in got))
        self.assertEqual(got[0]["choices"][0]["delta"].get("role"), "assistant")
        self.assertEqual(self.stream_text(got), "Echo: a stream of words")
        reasons = [c["choices"][0]["finish_reason"] for c in got if c["choices"] and c["choices"][0].get("finish_reason")]
        self.assertEqual(reasons, ["stop"])

    @case("GW-CHAT-004", "stream_options.include_usage adds one last chunk with empty choices and the usage", STREAM)
    def test_004_include_usage(self):
        got = self.chunks(self.chat(self.rig, stream=True, stream_options={"include_usage": True}))
        self.assertEqual(got[-1]["choices"], [])
        u = got[-1]["usage"]
        self.assertEqual((u["prompt_tokens"], u["completion_tokens"], u["total_tokens"]), (2, 3, 5))
        self.assertFalse(any(c.get("usage") for c in got[:-1]))

    @case("GW-CHAT-005", "a stream without include_usage carries no usage", STREAM)
    def test_005_no_usage_by_default(self):
        got = self.chunks(self.chat(self.rig, stream=True))
        self.assertFalse(any(c.get("usage") for c in got))
        self.assertTrue(all(c["choices"] for c in got))

    @case("GW-CHAT-006", "SSE responses are text/event-stream and must not be cached", "crates/resources/src/sse.rs")
    def test_006_sse_headers(self):
        r = self.status(self.chat(self.rig, stream=True), 200)
        self.assertTrue(r.header("content-type").startswith("text/event-stream"), str(r))
        self.assertEqual(r.header("cache-control"), "no-store")

    @case("GW-CHAT-007", "a tool call comes back as tool_calls with JSON arguments and finish_reason tool_calls", E2E_TOOLS)
    def test_007_tool_call(self):
        choice = self.status(self.chat(self.rig, tools=[WEATHER]), 200).json["choices"][0]
        self.assertEqual(choice["finish_reason"], "tool_calls")
        made = choice["message"]["tool_calls"]
        self.assertEqual(len(made), 1)
        self.assertEqual((made[0]["type"], made[0]["function"]["name"]), ("function", "weather"))
        self.assertTrue(made[0]["id"])
        self.assertEqual(json.loads(made[0]["function"]["arguments"]), ARGUMENTS)

    @case("GW-CHAT-008", "streamed tool call deltas join into the same name and JSON arguments", E2E_TOOLS)
    def test_008_tool_call_stream(self):
        got = self.chunks(self.chat(self.rig, tools=[WEATHER], stream=True))
        parts = [t for c in got if c["choices"] for t in c["choices"][0]["delta"].get("tool_calls") or []]
        self.assertTrue(parts)
        self.assertEqual({p["index"] for p in parts}, {0})
        self.assertEqual([p["function"]["name"] for p in parts if p.get("function", {}).get("name")], ["weather"])
        self.assertEqual(json.loads("".join(p["function"].get("arguments") or "" for p in parts)), ARGUMENTS)
        self.assertEqual(got[-1]["choices"][0]["finish_reason"], "tool_calls")

    @case("GW-CHAT-009", "an assistant tool call and its tool result are accepted and reach the vendor", E2E_TOOLS)
    def test_009_tool_result_turn(self):
        rig = self.world.rig("chat-tool-turn")
        made = self.status(self.chat(rig, tools=[WEATHER]), 200).json["choices"][0]["message"]
        turn = [
            *user("hello there"),
            {"role": "assistant", "content": None, "tool_calls": made["tool_calls"]},
            {"role": "tool", "tool_call_id": made["tool_calls"][0]["id"], "content": "rain"},
        ]
        r = self.chat(rig, tools=[WEATHER], messages=turn)
        self.assertEqual(self.content(r), "Tool said: rain")
        sent = self.dispatched(rig, 2)[-1]["body"]["messages"]
        self.assertEqual([m["role"] for m in sent], ["user", "assistant", "tool"])

    @case("GW-CHAT-010", "tool_choice names a tool or turns tools off", E2E_TOOLS)
    def test_010_tool_choice(self):
        named = {"type": "function", "function": {"name": "clock"}}
        r = self.status(self.chat(self.rig, tools=[WEATHER, CLOCK], tool_choice=named), 200)
        self.assertEqual(r.json["choices"][0]["message"]["tool_calls"][0]["function"]["name"], "clock")
        r = self.status(self.chat(self.rig, tools=[WEATHER], tool_choice="none"), 200)
        self.assertEqual(r.json["choices"][0]["finish_reason"], "stop")

    @case("GW-CHAT-011", "a strict json_schema response format reaches the vendor and returns matching JSON", E2E_FORMAT)
    def test_011_json_schema(self):
        rig = self.world.rig("chat-schema")
        self.assertEqual(json.loads(self.content(self.chat(rig, response_format=form(SCHEMA)))), ARGUMENTS)
        sent = self.dispatched(rig, 1)[0]["body"]["response_format"]
        self.assertEqual((sent["type"], sent["json_schema"]["name"]), ("json_schema", "forecast"))

    @case("GW-CHAT-012", "structured output works over SSE: the deltas join into the same JSON", E2E_FORMAT)
    def test_012_json_schema_stream(self):
        got = self.chunks(self.chat(self.rig, response_format=form(SCHEMA), stream=True))
        self.assertEqual(json.loads(self.stream_text(got)), ARGUMENTS)

    @case("GW-CHAT-013", "a connection without structured output refuses response_format before any dispatch", "crates/resources/src/capabilities/mod.rs")
    def test_013_schema_unsupported(self):
        rig = self.world.rig("chat-plain", connection="plain")
        self.status(self.chat(rig), 200)
        self.openai_error(self.chat(rig, response_format=form(SCHEMA)), 400, kind="invalid_request_error")
        self.dispatched(rig, 1)

    @case("GW-CHAT-014", "a strict schema without additionalProperties false is refused", FORMAT)
    def test_014_strict_schema_rules(self):
        loose = {k: v for k, v in SCHEMA.items() if k != "additionalProperties"}
        self.refused(response_format=form(loose))

    @case("GW-CHAT-015", "a response format name outside the allowed characters is refused", FORMAT)
    def test_015_schema_name(self):
        self.refused(response_format=form(SCHEMA, name="has spaces!"))

    @case("GW-CHAT-016", "max_tokens of zero is refused and names the parameter", PARSE)
    def test_016_max_tokens_zero(self):
        self.refused("max_tokens", max_tokens=0)

    @case("GW-CHAT-017", "max_tokens above the deployment limit is refused and names the parameter", PARSE)
    def test_017_max_tokens_over(self):
        self.refused("max_tokens", max_tokens=100_000_000)

    @case("GW-CHAT-018", "n other than 1 is refused and names the parameter", PARSE)
    def test_018_n(self):
        self.refused("n", n=2)
        self.status(self.chat(self.rig, n=1), 200)

    @case("GW-CHAT-019", "the token cap reaches the vendor and a cut answer has finish_reason length", GATEWAY)
    def test_019_length(self):
        choice = self.status(self.chat(self.rig, "one two three four", max_tokens=2), 200).json["choices"][0]
        self.assertEqual((choice["message"]["content"], choice["finish_reason"]), ("Echo: one", "length"))

    @case("GW-CHAT-020", "stop strings are forwarded; more than four are refused", PARSE)
    def test_020_stop(self):
        self.assertEqual(self.content(self.chat(self.rig, "keep this drop", stop=[" drop"])), "Echo: keep this")
        self.refused(stop=["a", "b", "c", "d", "e"])

    @case("GW-CHAT-021", "an empty messages list is refused", PARSE)
    def test_021_no_messages(self):
        self.refused(messages=[])

    @case("GW-CHAT-022", "a missing model is refused", PARSE)
    def test_022_no_model(self):
        self.refused(model=None)

    @case("GW-CHAT-023", "an unknown message role is refused", PARSE)
    def test_023_bad_role(self):
        self.refused(messages=[{"role": "narrator", "content": "hi"}])

    @case("GW-CHAT-024", "a tool message that answers no tool call is refused", TOOLS)
    def test_024_orphan_tool_message(self):
        self.refused(messages=[*user("hi"), {"role": "tool", "tool_call_id": "call_x", "content": "rain"}])

    @case("GW-CHAT-025", "temperature outside 0 to 2 and top_p outside 0 to 1 are refused", "crates/resources/src/model/sampling.rs")
    def test_025_sampling(self):
        self.refused(temperature=2.5)
        self.refused(top_p=1.5)
        self.status(self.chat(self.rig, temperature=0.5), 200)

    @case("GW-CHAT-026", "system and user messages both reach the vendor", GATEWAY)
    def test_026_system_message(self):
        rig = self.world.rig("chat-system")
        self.status(self.chat(rig, messages=[{"role": "system", "content": "Be brief."}, *user("hi")]), 200)
        sent = self.dispatched(rig, 1)[0]["body"]["messages"]
        self.assertEqual([(m["role"], m["content"]) for m in sent], [("system", "Be brief."), ("user", "hi")])

    @case("GW-CHAT-027", "responses carry the request id and the serving model in x-kurokeep headers", META)
    def test_027_meta_headers(self):
        for stream in (False, True):
            r = self.status(self.chat(self.rig, stream=stream), 200)
            self.request_id(r)
            self.assertEqual(r.header("x-kurokeep-model"), self.rig.resource)
            self.assertIsNone(r.header("x-kurokeep-route"))

    @case("GW-CHAT-028", "a vendor that hangs up mid-stream yields an in-stream error event, not a clean finish", STREAM)
    def test_028_mid_stream_disconnect(self):
        rig = self.world.rig("chat-cut", model="fault-disconnect")
        r = self.status(self.chat(rig, "one two three four five", stream=True), 200)
        data = [e.data for e in r.events]
        self.assertEqual(data[-1], "[DONE]", str(r))
        errors = [json.loads(d)["error"] for d in data[:-1] if "error" in json.loads(d)]
        self.assertEqual([e["type"] for e in errors], ["upstream_error"])
        finishes = [c["finish_reason"] for d in data[:-1] for c in json.loads(d).get("choices", [])]
        self.assertFalse(any(finishes), finishes)

    @case("GW-CHAT-029", "the caller's gateway key is never sent to the vendor", "crates/resources/src/model/http.rs")
    def test_029_key_stays_here(self):
        rig = self.world.rig("chat-no-leak")
        self.status(self.chat(rig), 200)
        seen = self.dispatched(rig, 1)[0]
        self.assertFalse(seen["has_credential"])
        self.assertNotIn(rig.key, json.dumps(seen))

    @case("GW-CHAT-030", "a model the key has no grant for and a model that does not exist are both 403", "crates/kernel/src/authz.rs")
    def test_030_unknown_model(self):
        other, vendor = self.world.resource("chat-ungranted")
        hidden = self.openai_error(self.chat(self.rig, model=other), 403, kind="permission_error")
        absent = self.openai_error(self.chat(self.rig, model=self.world.id("absent")), 403, kind="permission_error")
        self.assertEqual(hidden["message"], absent["message"])
        self.assertEqual(self.world.dispatches(vendor), [])
