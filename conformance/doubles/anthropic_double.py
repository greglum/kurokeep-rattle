"""Anthropic Messages server: JSON and SSE, tool use, usage, token counting, faults."""

import json

from . import content
from .base import DoubleHandler, stable_id, usage_asked

VERSION = "2023-06-01"
ERROR_TYPES = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    404: "not_found_error",
    429: "rate_limit_error",
    529: "overloaded_error",
}


def input_tokens(body):
    total = content.count_tokens(content.text_of(body.get("system")))
    for m in body.get("messages", []):
        said = m.get("content")
        total += content.count_tokens(content.text_of(said))
        if isinstance(said, list):
            total += sum(content.count_tokens(content.text_of(p.get("content"))) for p in said if isinstance(p, dict))
    return total


def cache_usage(body):
    """Cache counts, which this protocol reports beside `input_tokens`. Left out unless asked for."""
    names = {"read": "cache_read_input_tokens", "write": "cache_creation_input_tokens"}
    asked = usage_asked(body)
    return {field: asked[kind] for kind, field in names.items() if kind in asked}


def reply(body):
    """The content block, stop reason, stop sequence and output tokens for a messages request."""
    last = (body.get("messages") or [{}])[-1]
    said = last.get("content")
    results = [p for p in said if isinstance(p, dict) and p.get("type") == "tool_result"] if isinstance(said, list) else []
    tools = body.get("tools") or []
    choice = body.get("tool_choice") or {}
    if tools and not results and choice.get("type") != "none":
        tool = next((t for t in tools if t.get("name") == choice.get("name")), tools[0])
        value = content.from_schema(tool.get("input_schema") or {"type": "object"})
        block = {"type": "tool_use", "id": stable_id("toolu_", body), "name": tool.get("name"), "input": value}
        return block, "tool_use", None, content.count_tokens(json.dumps(value))
    if results:
        text = f"Tool said: {content.text_of(results[0].get('content'))}"
    else:
        text = content.echo(content.text_of(said))
    stops = body.get("stop_sequences") or []
    matched = next((s for s in stops if s in text), None)
    text, cut_by = content.clip(text, body.get("max_tokens"), stops)
    reason = {"length": "max_tokens", "stop": "stop_sequence"}.get(cut_by, "end_turn")
    matched = matched if reason == "stop_sequence" else None
    return {"type": "text", "text": text}, reason, matched, content.count_tokens(text)


class AnthropicHandler(DoubleHandler):
    POST = {"/v1/messages": "messages", "/v1/messages/count_tokens": "count"}

    def vendor_error(self, status, message, headers=None):
        kind = ERROR_TYPES.get(status, "api_error")
        self.send_json(status, {"type": "error", "error": {"type": kind, "message": message}}, headers)

    def accept(self):
        """A valid request body, or None after an error was sent."""
        body = self.read_json()
        if body is None:
            return None
        self.record(body)
        if self.headers.get("anthropic-version") != VERSION:
            self.vendor_error(400, f"anthropic-version must be {VERSION}.")
            return None
        if not body.get("model") or not body.get("messages"):
            self.vendor_error(400, "model and messages are required.")
            return None
        return body

    def count(self):
        body = self.accept()
        if body is not None:
            self.send_json(200, {"input_tokens": input_tokens(body)})

    def messages(self):
        body = self.accept()
        if body is None:
            return
        if not isinstance(body.get("max_tokens"), int) or body["max_tokens"] < 1:
            return self.vendor_error(400, "max_tokens is required.")
        fault = self.fault(body)
        if self.early_fault(fault):
            return
        block, reason, matched, spent = reply(body)
        head = {"id": stable_id("msg_", body), "type": "message", "role": "assistant", "model": body["model"]}
        usage = {"input_tokens": input_tokens(body), **cache_usage(body), "output_tokens": spent}
        if body.get("stream"):
            return self.stream_message(head, block, reason, matched, usage, fault)
        value = {**head, "content": [block], "stop_reason": reason, "stop_sequence": matched}
        if fault != "nousage":
            value["usage"] = usage
        if fault in ("malformed", "disconnect"):
            return self.send_broken_json(value, fault)
        self.send_json(200, value)

    def stream_message(self, head, block, reason, matched, usage, fault):
        def send(kind, **fields):
            self.sse({"type": kind, **fields}, event=kind)

        with_usage = fault != "nousage"
        self.start_sse()
        if fault == "malformed":
            self.sse('{"type": "message_start", "message": {', event="message_start")
            return self.end_sse()
        message = {**head, "content": [], "stop_reason": None, "stop_sequence": None}
        if with_usage:
            message["usage"] = {**usage, "output_tokens": 1}
        send("message_start", message=message)
        if block["type"] == "tool_use":
            send("content_block_start", index=0, content_block={**block, "input": {}})
            raw = json.dumps(block["input"])
            half = len(raw) // 2
            deltas = [{"type": "input_json_delta", "partial_json": p} for p in (raw[:half], raw[half:])]
        else:
            send("content_block_start", index=0, content_block={"type": "text", "text": ""})
            deltas = [{"type": "text_delta", "text": p} for p in content.pieces(block["text"])]
        send("ping")
        for i, delta in enumerate(deltas):
            if fault == "disconnect" and i == 2:
                break
            send("content_block_delta", index=0, delta=delta)
        if fault == "disconnect":
            return self.hang_up()
        send("content_block_stop", index=0)
        ending = {"delta": {"stop_reason": reason, "stop_sequence": matched}}
        if with_usage:
            ending["usage"] = {"output_tokens": usage["output_tokens"]}
        send("message_delta", **ending)
        send("message_stop")
        self.end_sse()
