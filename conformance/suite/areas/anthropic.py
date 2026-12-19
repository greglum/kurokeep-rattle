"""Anthropic messages: JSON, SSE, both auth headers, tools, token counting, validation."""

import json

from ..base import Case, idempotency_key, user
from ..registry import case
from .chat import ARGUMENTS, SCHEMA

GATEWAY = "crates/resources/src/anthropic_gateway/mod.rs"
PARSE = "crates/resources/src/anthropic_gateway/parse.rs"
STREAM = "crates/resources/src/anthropic_gateway/stream.rs"
COUNT = "crates/resources/src/anthropic_gateway/count_tokens.rs"
KEYS = "crates/access/src/api_key_auth.rs"
E2E = "crates/server/tests/it/anthropic_messages.rs"

TOOL = {"name": "weather", "description": "Forecast.", "input_schema": SCHEMA}


class Messages(Case):
    @property
    def rig(self):
        return self.world.shared("anthropic")

    def refused(self, **fields):
        return self.anthropic_error(self.messages(self.rig, **fields), 400, "invalid_request_error")

    def events(self, response):
        self.status(response, 200)
        self.assertTrue(response.header("content-type").startswith("text/event-stream"), str(response))
        out = response.events
        self.assertTrue(all(e.name == e.json["type"] for e in out), str(response))
        return out

    @case("GW-ANTH-001", "JSON message has the Anthropic object shape, the vendor's text and stop_reason end_turn", GATEWAY)
    def test_001_json_shape(self):
        v = self.status(self.messages(self.rig), 200).json
        self.assertTrue(v["id"].startswith("msg_"), v["id"])
        self.assertEqual((v["type"], v["role"], v["model"]), ("message", "assistant", self.rig.resource))
        self.assertEqual(v["content"], [{"type": "text", "text": "Echo: hello there"}])
        self.assertEqual((v["stop_reason"], v["stop_sequence"]), ("end_turn", None))

    @case("GW-ANTH-002", "usage reports the vendor's input and output tokens", GATEWAY)
    def test_002_usage(self):
        u = self.status(self.messages(self.rig, "one two three four"), 200).json["usage"]
        self.assertEqual((u["input_tokens"], u["output_tokens"]), (4, 5))

    @case("GW-ANTH-003", "SSE sends the named events in protocol order", STREAM)
    def test_003_sse_order(self):
        names = [e.name for e in self.events(self.messages(self.rig, stream=True)) if e.name != "ping"]
        self.assertEqual(names[:2], ["message_start", "content_block_start"])
        self.assertEqual(names[-3:], ["content_block_stop", "message_delta", "message_stop"])
        self.assertEqual(set(names[2:-3]), {"content_block_delta"})

    @case("GW-ANTH-004", "streamed text deltas join into the text; message_delta has stop_reason and output tokens", STREAM)
    def test_004_sse_text(self):
        got = self.events(self.messages(self.rig, "a stream of words", stream=True))
        text = "".join(e.json["delta"]["text"] for e in got if e.name == "content_block_delta")
        self.assertEqual(text, "Echo: a stream of words")
        last = next(e.json for e in got if e.name == "message_delta")
        self.assertEqual((last["delta"]["stop_reason"], last["usage"]["output_tokens"]), ("end_turn", 5))

    @case("GW-ANTH-005", "the key is accepted in x-api-key and in Authorization Bearer", KEYS)
    def test_005_both_headers(self):
        body = {"model": self.rig.resource, "messages": user("hi"), "max_tokens": 20}
        for headers in ({"x-api-key": self.rig.key}, {"authorization": f"Bearer {self.rig.key}"}):
            self.status(self.gateway("POST", "/v1/messages", None, body, headers), 200)

    @case("GW-ANTH-006", "two different keys in the two headers are refused; the same key twice is accepted", KEYS)
    def test_006_conflicting_headers(self):
        other = self.world.shared("chat").key
        r = self.messages(self.rig, headers={"x-api-key": other})
        self.anthropic_error(r, 401, "authentication_error")
        self.status(self.messages(self.rig, headers={"x-api-key": self.rig.key}), 200)

    @case("GW-ANTH-007", "a missing key and a wrong key are 401 in the Anthropic error envelope", KEYS)
    def test_007_unauthenticated(self):
        body = {"model": self.rig.resource, "messages": user("hi"), "max_tokens": 20}
        self.anthropic_error(self.gateway("POST", "/v1/messages", None, body), 401, "authentication_error")
        wrong = {"x-api-key": self.rig.key[:-4] + "0000"}
        self.anthropic_error(self.gateway("POST", "/v1/messages", None, body, wrong), 401, "authentication_error")

    @case("GW-ANTH-008", "tool use comes back as a tool_use block with an input object", E2E)
    def test_008_tool_use(self):
        v = self.status(self.messages(self.rig, tools=[TOOL]), 200).json
        block = v["content"][-1]
        self.assertEqual((v["stop_reason"], block["type"], block["name"]), ("tool_use", "tool_use", "weather"))
        self.assertTrue(block["id"])
        self.assertEqual(block["input"], ARGUMENTS)

    @case("GW-ANTH-009", "streamed input_json_delta parts join into the tool input", STREAM)
    def test_009_tool_use_stream(self):
        got = self.events(self.messages(self.rig, tools=[TOOL], stream=True))
        start = next(e.json for e in got if e.name == "content_block_start")
        self.assertEqual((start["content_block"]["type"], start["content_block"]["name"]), ("tool_use", "weather"))
        raw = "".join(e.json["delta"]["partial_json"] for e in got if e.name == "content_block_delta")
        self.assertEqual(json.loads(raw), ARGUMENTS)
        self.assertEqual(next(e.json for e in got if e.name == "message_delta")["delta"]["stop_reason"], "tool_use")

    @case("GW-ANTH-010", "a tool_result turn is accepted and reaches the vendor", E2E)
    def test_010_tool_result(self):
        block = self.status(self.messages(self.rig, tools=[TOOL]), 200).json["content"][-1]
        turn = [
            *user("hello there"),
            {"role": "assistant", "content": [block]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": block["id"], "content": "rain"}]},
        ]
        v = self.status(self.messages(self.rig, tools=[TOOL], messages=turn), 200).json
        self.assertEqual(v["content"][0]["text"], "Tool said: rain")

    @case("GW-ANTH-011", "the system prompt reaches the vendor", GATEWAY)
    def test_011_system(self):
        rig = self.world.rig("anth-system", connection="anthropic")
        self.status(self.messages(rig, system="Be brief."), 200)
        self.assertIn("Be brief.", json.dumps(self.dispatched(rig, 1)[0]["body"]["system"]))

    @case("GW-ANTH-012", "max_tokens is required and must be at least 1", PARSE)
    def test_012_max_tokens(self):
        self.refused(max_tokens=None)
        self.refused(max_tokens=0)

    @case("GW-ANTH-013", "only anthropic-version 2023-06-01 is accepted; the header may be absent", PARSE)
    def test_013_version(self):
        self.status(self.messages(self.rig), 200)
        self.status(self.messages(self.rig, headers={"anthropic-version": "2023-06-01"}), 200)
        r = self.messages(self.rig, headers={"anthropic-version": "2022-01-01"})
        self.anthropic_error(r, 400, "invalid_request_error")

    @case("GW-ANTH-014", "an empty messages list and a system role inside messages are refused", PARSE)
    def test_014_bad_messages(self):
        self.refused(messages=[])
        self.refused(messages=[{"role": "system", "content": "x"}])

    @case("GW-ANTH-015", "a cut answer has stop_reason max_tokens", GATEWAY)
    def test_015_cut(self):
        v = self.status(self.messages(self.rig, "one two three", max_tokens=2), 200).json
        self.assertEqual((v["stop_reason"], v["content"][0]["text"]), ("max_tokens", "Echo: one"))

    @case("GW-ANTH-016", "count_tokens returns a positive input_tokens without a vendor call", COUNT)
    def test_016_count_tokens(self):
        rig = self.world.rig("anth-count", connection="anthropic")
        body = {"model": rig.resource, "messages": user("one two three")}
        short = self.status(self.gateway("POST", "/v1/messages/count_tokens", rig, body), 200).json["input_tokens"]
        body["messages"] = user("one two three " * 20)
        long = self.status(self.gateway("POST", "/v1/messages/count_tokens", rig, body), 200).json["input_tokens"]
        self.assertGreater(short, 0)
        self.assertGreater(long, short)
        self.dispatched(rig, 0)

    @case("GW-ANTH-017", "a key without the model.generate scope gets 403 permission_error", GATEWAY)
    def test_017_scope(self):
        rig = self.world.rig("anth-scope", connection="anthropic", key={"scopes": ["model.embed"]})
        self.anthropic_error(self.messages(rig), 403, "permission_error")
        self.dispatched(rig, 0)

    @case("GW-ANTH-018", "a vendor error becomes 502 api_error in the Anthropic envelope", GATEWAY)
    def test_018_vendor_error(self):
        rig = self.world.rig("anth-500", connection="anthropic", model="fault-500")
        self.anthropic_error(self.messages(rig), 502, "api_error")

    @case("GW-ANTH-019", "a vendor that hangs up mid-stream yields an error event and no message_stop", STREAM)
    def test_019_mid_stream_disconnect(self):
        rig = self.world.rig("anth-cut", connection="anthropic", model="fault-disconnect")
        names = [e.name for e in self.events(self.messages(rig, "one two three four five", stream=True))]
        self.assertIn("content_block_delta", names)
        self.assertEqual(names[-1], "error")
        self.assertNotIn("message_stop", names)

    @case("GW-ANTH-020", "the Anthropic surface also serves an OpenAI-compatible model", E2E)
    def test_020_cross_protocol(self):
        v = self.status(self.messages(self.world.shared("chat")), 200).json
        self.assertEqual((v["type"], v["content"][0]["text"]), ("message", "Echo: hello there"))

    @case("GW-ANTH-021", "the OpenAI surface also serves an Anthropic model", "crates/resources/src/gateway_dispatch.rs")
    def test_021_cross_protocol_back(self):
        self.assertEqual(self.content(self.chat(self.rig)), "Echo: hello there")
        got = self.chunks(self.chat(self.rig, stream=True))
        self.assertEqual(self.stream_text(got), "Echo: hello there")

    @case("GW-ANTH-022", "a message repeated under one idempotency key reaches the vendor once", GATEWAY)
    def test_022_idempotent(self):
        rig = self.world.rig("anth-idem", connection="anthropic")
        key = {"idempotency-key": idempotency_key()}
        self.status(self.messages(rig, headers=key), 200)
        self.assertIs(self.status(self.messages(rig, headers=key), 200).json.get("duplicate"), True)
        self.dispatched(rig, 1)
