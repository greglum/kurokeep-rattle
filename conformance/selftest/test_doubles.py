"""Start each vendor double and exercise every endpoint and fault knob."""

import base64
import http.client
import json
import struct
import time
import unittest

from doubles.anthropic_double import AnthropicHandler
from doubles.base import DoubleServer
from doubles.openai_double import OpenAIHandler

SLOW = 0.3
TOOL_SCHEMA = {"type": "object", "properties": {"city": {"type": "string"}, "days": {"type": "integer"}}}


def call(port, method, path, body=None, headers=None):
    """(status, headers, body bytes, complete). `complete` is False when the peer cut the body."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        raw = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        conn.request(method, path, raw, {"content-type": "application/json", **(headers or {})})
        r = conn.getresponse()
        try:
            return r.status, dict(r.getheaders()), r.read(), True
        except http.client.IncompleteRead as e:
            return r.status, dict(r.getheaders()), e.partial, False
    finally:
        conn.close()


def events(raw):
    """[(event name or None, data string)] of an SSE body."""
    out = []
    for frame in raw.decode().split("\n\n"):
        name, data = None, None
        for line in frame.split("\n"):
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if data is not None:
            out.append((name, data))
    return out


class Doubled(unittest.TestCase):
    handler = None

    def setUp(self):
        self.server = DoubleServer(("127.0.0.1", 0), self.handler, slow_seconds=SLOW).start()
        self.addCleanup(self.server.stop)

    def call(self, method, path, body=None, headers=None):
        return call(self.server.port, method, path, body, headers)

    def same_twice(self, path, body, headers=None):
        """The response is a pure function of the request."""
        first = self.call("POST", path, body, headers)
        second = self.call("POST", path, body, headers)
        self.assertEqual((first[0], first[2]), (second[0], second[2]))
        return first

    def check_common_faults(self, path, body, headers=None):
        """Fault knobs that mean the same on every endpoint, by model name and by header."""
        base = headers or {}
        for fault in ("429", "500", "503", "400"):
            by_name = self.call("POST", path, {**body, "model": f"m-fault-{fault}"}, base)
            by_header = self.call("POST", path, body, {**base, "x-double-fault": fault})
            self.assertEqual((by_name[0], by_header[0]), (int(fault), int(fault)))
            self.assertIn("error", json.loads(by_name[2]))
        self.assertEqual(self.call("POST", path, {**body, "model": "fault-429"}, base)[1]["retry-after"], "1")
        begun = time.monotonic()
        status, _, _, complete = self.call("POST", path, {**body, "model": "fault-slow"}, base)
        self.assertEqual((status, complete), (200, True))
        self.assertGreaterEqual(time.monotonic() - begun, SLOW)
        status, _, raw, _ = self.call("POST", path, {**body, "model": "fault-malformed"}, base)
        self.assertEqual(status, 200)
        self.assertRaises(ValueError, json.loads, raw)
        status, _, raw, complete = self.call("POST", path, {**body, "model": "fault-disconnect"}, base)
        self.assertEqual((status, complete), (200, False))
        self.assertTrue(raw)

    def check_recorder(self, path, body, headers=None):
        self.call("POST", path, {**body, "model": "seen"}, {**(headers or {}), "authorization": "Bearer value"})
        self.call("POST", path, {**body, "model": "other"}, headers)
        raw = self.call("GET", "/_double/requests?model=seen")[2]
        items = json.loads(raw)["items"]
        self.assertEqual([(i["path"], i["model"], i["has_credential"]) for i in items], [(path, "seen", True)])
        self.assertNotIn(b"Bearer value", raw)
        self.assertEqual(self.call("DELETE", "/_double/requests")[0], 200)
        self.assertEqual(json.loads(self.call("GET", "/_double/requests")[2]), {"items": []})
        self.assertEqual(self.call("GET", "/_double/healthz")[0], 200)

    def check_head(self, path, status):
        """HEAD answers like GET but sends no body, so the next request on the connection works."""
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        self.addCleanup(conn.close)
        for method in ("HEAD", "GET"):
            conn.request(method, path)
            r = conn.getresponse()
            body = r.read()
            self.assertEqual((r.status, bool(body)), (status, method == "GET"), method)
            self.assertGreater(int(r.getheader("content-length")), 0)


class OpenAIDouble(Doubled):
    handler = OpenAIHandler
    CHAT = "/v1/chat/completions"
    BODY = {"model": "echo", "messages": [{"role": "user", "content": "hello there"}]}

    def test_models(self):
        status, _, raw, _ = self.call("GET", "/v1/models")
        self.assertEqual((status, [m["id"] for m in json.loads(raw)["data"]]), (200, ["echo", "embed"]))

    def test_head(self):
        self.check_head("/v1", 404)
        self.check_head("/v1/models", 200)

    def test_chat_json(self):
        status, _, raw, _ = self.same_twice(self.CHAT, self.BODY)
        v = json.loads(raw)
        self.assertEqual((status, v["object"], v["created"]), (200, "chat.completion", 1_700_000_000))
        self.assertEqual(v["choices"][0]["message"]["content"], "Echo: hello there")
        self.assertEqual(v["choices"][0]["finish_reason"], "stop")
        u = v["usage"]
        self.assertEqual((u["prompt_tokens"], u["completion_tokens"], u["total_tokens"]), (2, 3, 5))

    def test_usage_details(self):
        body = {**self.BODY, "model": "usage-read-3-usage-reason-90", "stream_options": {"include_usage": True}}
        whole = json.loads(self.same_twice(self.CHAT, body)[2])["usage"]
        streamed = json.loads(events(self.call("POST", self.CHAT, {**body, "stream": True})[2])[-2][1])["usage"]
        self.assertEqual(whole, streamed)
        self.assertEqual((whole["prompt_tokens"], whole["completion_tokens"]), (2, 3))
        self.assertEqual(whole["prompt_tokens_details"], {"cached_tokens": 3})
        self.assertEqual(whole["completion_tokens_details"], {"reasoning_tokens": 90})

    def test_chat_caps_and_stops(self):
        v = json.loads(self.call("POST", self.CHAT, {**self.BODY, "max_tokens": 2})[2])
        self.assertEqual((v["choices"][0]["message"]["content"], v["choices"][0]["finish_reason"]), ("Echo: hello", "length"))
        v = json.loads(self.call("POST", self.CHAT, {**self.BODY, "stop": " there"})[2])
        self.assertEqual((v["choices"][0]["message"]["content"], v["choices"][0]["finish_reason"]), ("Echo: hello", "stop"))

    def test_chat_stream(self):
        body = {**self.BODY, "stream": True, "stream_options": {"include_usage": True}}
        status, headers, raw, complete = self.same_twice(self.CHAT, body)
        self.assertEqual((status, headers["content-type"], complete), (200, "text/event-stream", True))
        got = [d for _, d in events(raw)]
        self.assertEqual(got[-1], "[DONE]")
        chunks = [json.loads(d) for d in got[:-1]]
        self.assertEqual(chunks[0]["choices"][0]["delta"], {"role": "assistant", "content": ""})
        text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])
        self.assertEqual(text, "Echo: hello there")
        self.assertEqual((chunks[-1]["choices"], chunks[-1]["usage"]["total_tokens"]), ([], 5))
        plain = [json.loads(d) for _, d in events(self.call("POST", self.CHAT, {**self.BODY, "stream": True})[2])[:-1]]
        self.assertFalse(any("usage" in c for c in plain))

    def test_tool_calls(self):
        tools = [{"type": "function", "function": {"name": n, "parameters": TOOL_SCHEMA}} for n in ("first", "second")]
        body = {**self.BODY, "tools": tools}
        v = json.loads(self.same_twice(self.CHAT, body)[2])
        made = v["choices"][0]["message"]["tool_calls"][0]
        self.assertEqual((v["choices"][0]["finish_reason"], made["function"]["name"]), ("tool_calls", "first"))
        self.assertEqual(json.loads(made["function"]["arguments"]), {"city": "sample", "days": 7})
        named = {**body, "tool_choice": {"type": "function", "function": {"name": "second"}}}
        v = json.loads(self.call("POST", self.CHAT, named)[2])
        self.assertEqual(v["choices"][0]["message"]["tool_calls"][0]["function"]["name"], "second")
        v = json.loads(self.call("POST", self.CHAT, {**body, "tool_choice": "none"})[2])
        self.assertEqual(v["choices"][0]["finish_reason"], "stop")
        answered = {**body, "messages": [*self.BODY["messages"], {"role": "tool", "tool_call_id": "x", "content": "rain"}]}
        v = json.loads(self.call("POST", self.CHAT, answered)[2])
        self.assertEqual(v["choices"][0]["message"]["content"], "Tool said: rain")
        chunks = [json.loads(d) for _, d in events(self.call("POST", self.CHAT, {**body, "stream": True})[2])[:-1]]
        self.assertEqual(chunks[0]["choices"][0]["delta"], {"role": "assistant", "content": None})
        parts = [t for c in chunks for t in c["choices"][0]["delta"].get("tool_calls", [])]
        self.assertEqual(parts[0]["function"]["name"], "first")
        self.assertEqual(json.loads("".join(p["function"]["arguments"] for p in parts)), {"city": "sample", "days": 7})

    def test_structured_output(self):
        form = {"type": "json_schema", "json_schema": {"name": "t", "schema": TOOL_SCHEMA}}
        v = json.loads(self.same_twice(self.CHAT, {**self.BODY, "response_format": form})[2])
        self.assertEqual(json.loads(v["choices"][0]["message"]["content"]), {"city": "sample", "days": 7})
        v = json.loads(self.call("POST", self.CHAT, {**self.BODY, "response_format": {"type": "json_object"}})[2])
        self.assertEqual(json.loads(v["choices"][0]["message"]["content"]), {"echo": "hello there"})

    def test_chat_faults(self):
        self.check_common_faults(self.CHAT, self.BODY)
        self.assertNotIn("usage", json.loads(self.call("POST", self.CHAT, {**self.BODY, "model": "fault-nousage"})[2]))

    def test_chat_stream_faults(self):
        body = {**self.BODY, "stream": True, "stream_options": {"include_usage": True}}
        status, _, raw, complete = self.call("POST", self.CHAT, {**body, "model": "fault-disconnect"})
        self.assertEqual((status, complete), (200, False))
        self.assertIn(b"Echo: ", raw)
        self.assertNotIn(b"[DONE]", raw)
        status, _, raw, complete = self.call("POST", self.CHAT, {**body, "model": "fault-malformed"})
        self.assertEqual((status, complete), (200, True))
        self.assertRaises(ValueError, json.loads, events(raw)[0][1])
        raw = self.call("POST", self.CHAT, {**body, "model": "fault-nousage"})[2]
        self.assertIn(b"[DONE]", raw)
        self.assertNotIn(b'"usage"', raw)
        self.assertEqual(self.call("POST", self.CHAT, {**body, "model": "fault-500"})[0], 500)

    def test_embeddings(self):
        body = {"model": "embed", "input": ["one two", "three"]}
        status, _, raw, _ = self.same_twice("/v1/embeddings", body)
        v = json.loads(raw)
        self.assertEqual((status, [d["index"] for d in v["data"]]), (200, [1, 0]))
        self.assertEqual([len(d["embedding"]) for d in v["data"]], [64, 64])
        self.assertEqual(v["usage"], {"prompt_tokens": 3, "total_tokens": 3})
        sized = json.loads(self.call("POST", "/v1/embeddings", {**body, "dimensions": 8})[2])
        named = json.loads(self.call("POST", "/v1/embeddings", {**body, "model": "embed-dim-8"})[2])
        self.assertEqual(sized["data"], named["data"])
        packed = json.loads(self.call("POST", "/v1/embeddings", {**body, "dimensions": 8, "encoding_format": "base64"})[2])
        floats = struct.unpack("<8f", base64.b64decode(packed["data"][0]["embedding"]))
        for a, b in zip(floats, sized["data"][0]["embedding"], strict=True):
            self.assertAlmostEqual(a, b, places=5)

    def test_embedding_faults(self):
        self.check_common_faults("/v1/embeddings", {"model": "embed", "input": "one"})
        raw = self.call("POST", "/v1/embeddings", {"model": "fault-nousage", "input": "one"})[2]
        self.assertNotIn("usage", json.loads(raw))

    def test_refusals_and_recorder(self):
        self.assertEqual(self.call("POST", self.CHAT, b"{")[0], 400)
        self.assertEqual(self.call("POST", self.CHAT, {"model": "echo"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/embeddings", {"model": "embed", "input": []})[0], 400)
        self.assertEqual(self.call("GET", "/nope")[0], 404)
        self.check_recorder(self.CHAT, self.BODY)


class AnthropicDouble(Doubled):
    handler = AnthropicHandler
    PATH = "/v1/messages"
    VERSION = {"anthropic-version": "2023-06-01"}
    BODY = {"model": "echo", "max_tokens": 50, "messages": [{"role": "user", "content": "hello there"}]}

    def test_json(self):
        status, _, raw, _ = self.same_twice(self.PATH, self.BODY, self.VERSION)
        v = json.loads(raw)
        self.assertEqual((status, v["type"], v["stop_reason"]), (200, "message", "end_turn"))
        self.assertEqual(v["content"], [{"type": "text", "text": "Echo: hello there"}])
        self.assertEqual(v["usage"], {"input_tokens": 2, "output_tokens": 3})

    def test_head(self):
        self.check_head("/v1", 404)

    def test_caps_and_stops(self):
        v = json.loads(self.call("POST", self.PATH, {**self.BODY, "max_tokens": 1}, self.VERSION)[2])
        self.assertEqual((v["content"][0]["text"], v["stop_reason"]), ("Echo:", "max_tokens"))
        v = json.loads(self.call("POST", self.PATH, {**self.BODY, "stop_sequences": [" there"]}, self.VERSION)[2])
        self.assertEqual((v["stop_reason"], v["stop_sequence"]), ("stop_sequence", " there"))

    def test_stream(self):
        status, headers, raw, complete = self.same_twice(self.PATH, {**self.BODY, "stream": True}, self.VERSION)
        self.assertEqual((status, headers["content-type"], complete), (200, "text/event-stream", True))
        got = events(raw)
        self.assertEqual([n for n, _ in got][:3], ["message_start", "content_block_start", "ping"])
        self.assertEqual([n for n, _ in got][-3:], ["content_block_stop", "message_delta", "message_stop"])
        text = "".join(json.loads(d)["delta"]["text"] for n, d in got if n == "content_block_delta")
        self.assertEqual(text, "Echo: hello there")

    def test_usage_details(self):
        body = {**self.BODY, "model": "usage-read-3-usage-write-4"}
        cached = {"input_tokens": 2, "cache_read_input_tokens": 3, "cache_creation_input_tokens": 4}
        whole = json.loads(self.same_twice(self.PATH, body, self.VERSION)[2])["usage"]
        self.assertEqual(whole, {**cached, "output_tokens": 3})
        first = json.loads(events(self.call("POST", self.PATH, {**body, "stream": True}, self.VERSION)[2])[0][1])
        self.assertEqual(first["message"]["usage"], {**cached, "output_tokens": 1})

    def test_tool_use(self):
        body = {**self.BODY, "tools": [{"name": "weather", "input_schema": TOOL_SCHEMA}]}
        v = json.loads(self.same_twice(self.PATH, body, self.VERSION)[2])
        self.assertEqual((v["stop_reason"], v["content"][0]["name"]), ("tool_use", "weather"))
        self.assertEqual(v["content"][0]["input"], {"city": "sample", "days": 7})
        got = events(self.call("POST", self.PATH, {**body, "stream": True}, self.VERSION)[2])
        raw = "".join(json.loads(d)["delta"]["partial_json"] for n, d in got if n == "content_block_delta")
        self.assertEqual(json.loads(raw), {"city": "sample", "days": 7})
        result = {"type": "tool_result", "tool_use_id": "x", "content": "rain"}
        turn = {**body, "messages": [*self.BODY["messages"], {"role": "user", "content": [result]}]}
        v = json.loads(self.call("POST", self.PATH, turn, self.VERSION)[2])
        self.assertEqual(v["content"][0]["text"], "Tool said: rain")

    def test_count_tokens(self):
        body = {"model": "echo", "system": "be kind", "messages": self.BODY["messages"]}
        status, _, raw, _ = self.same_twice("/v1/messages/count_tokens", body, self.VERSION)
        self.assertEqual((status, json.loads(raw)), (200, {"input_tokens": 4}))

    def test_faults(self):
        self.check_common_faults(self.PATH, self.BODY, self.VERSION)
        v = json.loads(self.call("POST", self.PATH, {**self.BODY, "model": "fault-nousage"}, self.VERSION)[2])
        self.assertNotIn("usage", v)

    def test_stream_faults(self):
        body = {**self.BODY, "stream": True}
        status, _, raw, complete = self.call("POST", self.PATH, {**body, "model": "fault-disconnect"}, self.VERSION)
        self.assertEqual((status, complete), (200, False))
        self.assertIn(b"content_block_delta", raw)
        self.assertNotIn(b"message_stop", raw)
        raw = self.call("POST", self.PATH, {**body, "model": "fault-malformed"}, self.VERSION)[2]
        self.assertRaises(ValueError, json.loads, events(raw)[0][1])
        raw = self.call("POST", self.PATH, {**body, "model": "fault-nousage"}, self.VERSION)[2]
        self.assertNotIn(b"usage", raw.replace(b"fault-nousage", b""))

    def test_refusals_and_recorder(self):
        self.assertEqual(self.call("POST", self.PATH, self.BODY)[0], 400)
        no_cap = {k: v for k, v in self.BODY.items() if k != "max_tokens"}
        self.assertEqual(self.call("POST", self.PATH, no_cap, self.VERSION)[0], 400)
        self.assertEqual(self.call("POST", self.PATH, b"[]", self.VERSION)[0], 400)
        self.check_recorder(self.PATH, self.BODY, self.VERSION)


if __name__ == "__main__":
    unittest.main()
