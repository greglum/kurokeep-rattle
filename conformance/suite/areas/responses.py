"""OpenAI responses: JSON, SSE event order, tools, structured output, storage and chaining."""

import json
import re

from ..base import Case
from ..registry import case
from .chat import ARGUMENTS, SCHEMA

GATEWAY = "crates/resources/src/responses_gateway/mod.rs"
PARSE = "crates/resources/src/responses_gateway/parse.rs"
STREAM = "crates/resources/src/responses_gateway/stream.rs"
STORE = "crates/resources/src/responses_gateway/store.rs"
E2E = "crates/server/tests/it/openai_responses/mod.rs"

TOOL = {"type": "function", "name": "weather", "parameters": SCHEMA}


def said(value):
    """The joined output_text of a response object."""
    return "".join(
        part["text"]
        for item in value["output"]
        if item["type"] == "message"
        for part in item["content"]
        if part["type"] == "output_text"
    )


class Responses(Case):
    @property
    def rig(self):
        return self.world.shared("chat")

    @property
    def storing(self):
        """A rig whose app stores conversations."""
        return self.world.once(
            "storing rig", lambda: self.world.rig("resp-store", app_fields={"store_threads": True})
        )

    def get(self, rig, response_id, key=None):
        return self.gateway("GET", f"/v1/responses/{response_id}", key or rig)

    def events(self, response):
        self.status(response, 200)
        self.assertTrue(response.header("content-type").startswith("text/event-stream"), str(response))
        out = [e.json for e in response.events if e.data != "[DONE]"]
        self.assertTrue(out, str(response))
        return out

    @case("GW-RESP-001", "JSON response has the responses object shape, the vendor's text and status completed", E2E)
    def test_001_json_shape(self):
        v = self.status(self.responses(self.rig), 200).json
        self.assertRegex(v["id"], re.compile(r"^resp_[0-9a-f]{32}$"))
        self.assertEqual((v["object"], v["status"], v["model"]), ("response", "completed", self.rig.resource))
        self.assertIsInstance(v["created_at"], int)
        self.assertEqual((v["output"][0]["type"], v["output"][0]["role"]), ("message", "assistant"))
        self.assertEqual(said(v), "Echo: hello there")
        self.assertIsNone(v["error"])

    @case("GW-RESP-002", "usage reports input, output and total tokens with both detail objects", E2E)
    def test_002_usage(self):
        u = self.status(self.responses(self.rig), 200).json["usage"]
        self.assertEqual((u["input_tokens"], u["output_tokens"], u["total_tokens"]), (2, 3, 5))
        self.assertEqual(u["input_tokens_details"]["cached_tokens"], 0)
        self.assertEqual(u["output_tokens_details"]["reasoning_tokens"], 0)

    @case("GW-RESP-003", "SSE runs from response.created to response.completed with named events and rising sequence numbers", STREAM)
    def test_003_sse_order(self):
        r = self.responses(self.rig, stream=True)
        got = self.events(r)
        kinds = [e["type"] for e in got]
        self.assertEqual(kinds[:2], ["response.created", "response.in_progress"])
        self.assertEqual(kinds[-1], "response.completed")
        for kind in ("response.output_item.added", "response.content_part.added", "response.output_text.done"):
            self.assertIn(kind, kinds)
        numbers = [e["sequence_number"] for e in got]
        self.assertEqual(numbers, sorted(set(numbers)))
        named = [(e.name, e.json["type"]) for e in r.events if e.data != "[DONE]"]
        self.assertEqual([name for name, _ in named], [kind for _, kind in named], "event: lines")

    @case("GW-RESP-004", "streamed text deltas join into the text of the completed response", STREAM)
    def test_004_sse_text(self):
        got = self.events(self.responses(self.rig, "a stream of words", stream=True))
        text = "".join(e["delta"] for e in got if e["type"] == "response.output_text.delta")
        self.assertEqual(text, "Echo: a stream of words")
        self.assertEqual(said(got[-1]["response"]), text)
        self.assertEqual(got[-1]["response"]["usage"]["total_tokens"], 9)

    @case("GW-RESP-005", "a function tool call comes back as a function_call item with JSON arguments", E2E)
    def test_005_tool_call(self):
        item = self.status(self.responses(self.rig, tools=[TOOL]), 200).json["output"][0]
        self.assertEqual((item["type"], item["name"]), ("function_call", "weather"))
        self.assertTrue(item["call_id"])
        self.assertEqual(json.loads(item["arguments"]), ARGUMENTS)

    @case("GW-RESP-006", "streamed function call arguments join into the arguments of the done event", STREAM)
    def test_006_tool_call_stream(self):
        got = self.events(self.responses(self.rig, tools=[TOOL], stream=True))
        raw = "".join(e["delta"] for e in got if e["type"] == "response.function_call_arguments.delta")
        self.assertEqual(json.loads(raw), ARGUMENTS)
        done = [e for e in got if e["type"] == "response.function_call_arguments.done"]
        self.assertEqual([json.loads(e["arguments"]) for e in done], [ARGUMENTS])

    @case("GW-RESP-007", "a function_call_output item answers the call in a stateless turn", E2E)
    def test_007_tool_output_turn(self):
        made = self.status(self.responses(self.rig, tools=[TOOL]), 200).json["output"][0]
        items = [
            {"type": "message", "role": "user", "content": "hello there"},
            {k: made[k] for k in ("type", "call_id", "name", "arguments")},
            {"type": "function_call_output", "call_id": made["call_id"], "output": "rain"},
        ]
        v = self.status(self.responses(self.rig, tools=[TOOL], input=items), 200).json
        self.assertEqual(said(v), "Tool said: rain")

    @case("GW-RESP-008", "text.format json_schema returns JSON that fits the schema", E2E)
    def test_008_structured(self):
        text = {"format": {"type": "json_schema", "name": "forecast", "strict": True, "schema": SCHEMA}}
        v = self.status(self.responses(self.rig, text=text), 200).json
        self.assertEqual(json.loads(said(v)), ARGUMENTS)
        self.assertEqual(v["text"]["format"]["type"], "json_schema")

    @case("GW-RESP-009", "an answer cut by max_output_tokens has status incomplete with the reason", GATEWAY)
    def test_009_incomplete(self):
        v = self.status(self.responses(self.rig, "one two three four", max_output_tokens=2), 200).json
        self.assertEqual((v["status"], said(v)), ("incomplete", "Echo: one"))
        self.assertEqual(v["incomplete_details"]["reason"], "max_output_tokens")

    @case("GW-RESP-010", "max_output_tokens of zero is refused and names the parameter", PARSE)
    def test_010_max_output_tokens(self):
        self.openai_error(
            self.responses(self.rig, max_output_tokens=0), 400, kind="invalid_request_error", param="max_output_tokens"
        )

    @case("GW-RESP-011", "metadata with more than 16 entries is refused; 16 are echoed", PARSE)
    def test_011_metadata(self):
        fields = {f"k{i}": "v" for i in range(16)}
        self.assertEqual(self.status(self.responses(self.rig, metadata=fields), 200).json["metadata"], fields)
        self.openai_error(self.responses(self.rig, metadata={**fields, "k16": "v"}), 400, kind="invalid_request_error")

    @case("GW-RESP-012", "a tool type other than function is refused", PARSE)
    def test_012_hosted_tool(self):
        self.openai_error(self.responses(self.rig, tools=[{"type": "web_search"}]), 400, kind="invalid_request_error")

    @case("GW-RESP-013", "instructions reach the vendor as the system message", GATEWAY)
    def test_013_instructions(self):
        rig = self.world.rig("resp-instr")
        self.status(self.responses(rig, instructions="Be brief."), 200)
        sent = self.dispatched(rig, 1)[0]["body"]["messages"]
        self.assertEqual((sent[0]["role"], sent[0]["content"]), ("system", "Be brief."))

    @case("GW-RESP-014", "a stored response can be read back by its owner", STORE)
    def test_014_store_and_get(self):
        made = self.status(self.responses(self.storing, store=True), 200).json
        back = self.status(self.get(self.storing, made["id"]), 200).json
        self.assertEqual((back["id"], said(back)), (made["id"], said(made)))

    @case("GW-RESP-015", "store false keeps nothing: the id answers 404", STORE)
    def test_015_store_false(self):
        made = self.status(self.responses(self.storing, store=False), 200).json
        self.openai_error(self.get(self.storing, made["id"]), 404)

    @case("GW-RESP-016", "store true is refused with 403 when the app does not store conversations", STORE)
    def test_016_store_disabled(self):
        rig = self.world.rig("resp-nostore", app_fields={"store_threads": False})
        self.status(self.responses(rig), 200)
        self.openai_error(self.responses(rig, store=True), 403, kind="permission_error")
        self.dispatched(rig, 1)

    @case("GW-RESP-017", "previous_response_id sends the earlier turns to the vendor", "crates/resources/src/responses_gateway/chain.rs")
    def test_017_chaining(self):
        first = self.status(self.responses(self.storing, "first turn", store=True), 200).json
        second = self.status(
            self.responses(self.storing, "second turn", store=True, previous_response_id=first["id"]), 200
        ).json
        self.assertEqual(second["previous_response_id"], first["id"])
        sent = self.world.dispatches(self.storing)[-1]["body"]["messages"]
        self.assertEqual(
            [(m["role"], m["content"]) for m in sent],
            [("user", "first turn"), ("assistant", "Echo: first turn"), ("user", "second turn")],
        )

    @case("GW-RESP-018", "an unknown previous_response_id is 404 and a malformed one is 400", E2E)
    def test_018_bad_previous(self):
        unknown = "resp_" + "0" * 32
        self.openai_error(self.responses(self.storing, previous_response_id=unknown), 404)
        self.openai_error(self.responses(self.storing, previous_response_id="nope"), 400)

    @case("GW-RESP-019", "another person's key on the same app cannot read or chain a stored response", STORE)
    def test_019_other_principal(self):
        w, rig = self.world, self.storing
        made = self.status(self.responses(rig, store=True), 200).json
        other = w.other_user.principal_id
        w.grant(type="user_app", principal_id=other, app_id=rig.app)
        w.allow(rig.app, rig.resource, principal=other)
        key = w.key(rig.app, principal=other)["token"]
        self.status(self.responses(rig, key=key), 200)
        self.openai_error(self.get(rig, made["id"], key), 404)
        self.openai_error(self.responses(rig, key=key, previous_response_id=made["id"]), 404)

    @case("GW-RESP-020", "a deleted response answers 404 to reads and to a second delete", STORE)
    def test_020_delete(self):
        made = self.status(self.responses(self.storing, store=True), 200).json
        path = f"/v1/responses/{made['id']}"
        gone = self.status(self.gateway("DELETE", path, self.storing), 200).json
        self.assertEqual(gone, {"id": made["id"], "object": "response", "deleted": True})
        self.openai_error(self.get(self.storing, made["id"]), 404)
        self.openai_error(self.gateway("DELETE", path, self.storing), 404)

    @case("GW-RESP-021", "stored text is redacted: a social security number is not read back", STORE)
    def test_021_storage_redaction(self):
        made = self.status(self.responses(self.storing, "number 123-45-6789 end", store=True), 200).json
        self.assertIn("123-45-6789", said(made))
        back = self.status(self.get(self.storing, made["id"]), 200)
        self.assertNotIn("123-45-6789", back.text)
        self.assertIn("[REDACTED:SSN]", back.text)

    @case("GW-RESP-022", "a vendor that hangs up mid-stream ends the stream with response.failed", STREAM)
    def test_022_mid_stream_disconnect(self):
        rig = self.world.rig("resp-cut", model="fault-disconnect")
        got = self.events(self.responses(rig, "one two three four five", stream=True))
        self.assertEqual(got[-1]["type"], "response.failed")
        self.assertEqual(got[-1]["response"]["status"], "failed")
        self.assertNotIn("response.completed", [e["type"] for e in got])

    @case("GW-RESP-023", "switching storage off ends every stored response for good: on again, the id is 404 to reads and chains", STORE)
    def test_023_generation(self):
        rig = self.world.rig("resp-gen", app_fields={"store_threads": True})
        made = self.status(self.responses(rig, store=True), 200).json["id"]
        self.status(self.get(rig, made), 200)
        self.world.keep_conversations(rig.app, False)
        self.openai_error(self.get(rig, made), 403, kind="permission_error")
        self.openai_error(self.responses(rig, previous_response_id=made), 403, kind="permission_error")
        self.world.keep_conversations(rig.app, True)
        self.openai_error(self.get(rig, made), 404)
        self.openai_error(self.responses(rig, previous_response_id=made), 404)
        self.dispatched(rig, 1)
        fresh = self.status(self.responses(rig, store=True), 200).json["id"]
        self.status(self.get(rig, fresh), 200)

    @case("GW-RESP-024", "a call that was running when storage was switched off fails to store, even if it is on again", STORE)
    def test_024_generation_in_flight(self):
        rig = self.world.rig("resp-gen-open", model="fault-slow", app_fields={"store_threads": True})

        def off_and_on():
            for on in (False, True):
                self.world.keep_conversations(rig.app, on)

        def call():
            return self.responses(rig, store=True, stream=True)

        got = self.events(self.in_flight(rig, call, off_and_on))
        self.assertEqual(got[-1]["type"], "response.failed")
        self.openai_error(self.get(rig, got[0]["response"]["id"]), 404)
        got = self.events(call())
        self.assertEqual(got[-1]["type"], "response.completed")
        self.status(self.get(rig, got[0]["response"]["id"]), 200)

    @case("GW-RESP-025", "with storage off a stored response cannot be read but can still be deleted", GATEWAY)
    def test_025_erase_when_off(self):
        rig = self.world.rig("resp-erase", app_fields={"store_threads": True})
        made = self.status(self.responses(rig, store=True), 200).json["id"]
        self.world.keep_conversations(rig.app, False)
        self.openai_error(self.get(rig, made), 403, kind="permission_error")
        path = f"/v1/responses/{made}"
        gone = self.status(self.gateway("DELETE", path, rig), 200).json
        self.assertEqual(gone, {"id": made, "object": "response", "deleted": True})
        self.openai_error(self.gateway("DELETE", path, rig), 404)
