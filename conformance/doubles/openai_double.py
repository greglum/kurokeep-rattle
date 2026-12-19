"""OpenAI-compatible model and embeddings server: JSON and SSE, tool calls, usage, faults."""

import base64
import json
import struct

from . import content
from .base import CREATED, DoubleHandler, stable_id, usage_asked

MODELS = ("echo", "embed")


def chat_reply(body):
    """The assistant message, finish reason and usage for a chat request."""
    messages = [m for m in body.get("messages", []) if isinstance(m, dict)]
    last = messages[-1] if messages else {}
    said = content.text_of(last.get("content"))
    call = None
    if last.get("role") != "tool":
        call = tool_call(body)
    form = body.get("response_format") or {}
    if call:
        text, finish = "", "tool_calls"
        spent = content.count_tokens(call["function"]["arguments"])
    else:
        if last.get("role") == "tool":
            text = f"Tool said: {said}"
        elif form.get("type") == "json_schema":
            schema = (form.get("json_schema") or {}).get("schema")
            text = json.dumps(content.from_schema(schema), separators=(",", ":"))
        elif form.get("type") == "json_object":
            text = json.dumps({"echo": said}, separators=(",", ":"))
        else:
            text = content.echo(said)
        cap = body.get("max_completion_tokens") or body.get("max_tokens")
        stops = body.get("stop")
        text, cut_by = content.clip(text, cap, [stops] if isinstance(stops, str) else stops)
        finish = "length" if cut_by == "length" else "stop"
        spent = content.count_tokens(text)
    prompt = sum(content.count_tokens(content.text_of(m.get("content"))) for m in messages)
    asked = usage_asked(body)
    usage = {
        "prompt_tokens": prompt,
        "completion_tokens": spent,
        "total_tokens": prompt + spent,
        "prompt_tokens_details": {"cached_tokens": asked.get("read", 0)},
        "completion_tokens_details": {"reasoning_tokens": asked.get("reason", 0)},
    }
    return text, call, finish, usage


def tool_call(body):
    """Call the named tool, or the first one, with arguments built from its schema."""
    tools = [t.get("function", {}) for t in body.get("tools") or [] if isinstance(t, dict)]
    choice = body.get("tool_choice")
    if not tools or choice == "none":
        return None
    wanted = (choice.get("function") or {}).get("name") if isinstance(choice, dict) else None
    tool = next((t for t in tools if t.get("name") == wanted), tools[0])
    arguments = json.dumps(content.from_schema(tool.get("parameters") or {"type": "object"}))
    return {
        "id": stable_id("call_", body),
        "type": "function",
        "function": {"name": tool.get("name"), "arguments": arguments},
    }


class OpenAIHandler(DoubleHandler):
    GET = {"/v1/models": "models"}
    POST = {"/v1/chat/completions": "chat", "/v1/embeddings": "embeddings"}

    def vendor_error(self, status, message, headers=None):
        kind = {429: "rate_limit_error", 401: "authentication_error"}.get(
            status, "server_error" if status >= 500 else "invalid_request_error"
        )
        self.send_json(status, {"error": {"message": message, "type": kind, "param": None, "code": None}}, headers)

    def models(self):
        items = [{"id": m, "object": "model", "created": CREATED, "owned_by": "double"} for m in MODELS]
        self.send_json(200, {"object": "list", "data": items})

    def chat(self):
        body = self.read_json()
        if body is None:
            return
        self.record(body)
        if not body.get("model") or not body.get("messages"):
            return self.vendor_error(400, "model and messages are required.")
        fault = self.fault(body)
        if self.early_fault(fault):
            return
        text, call, finish, usage = chat_reply(body)
        head = {"id": stable_id("chatcmpl-", body), "created": CREATED, "model": body["model"]}
        if body.get("stream"):
            wants_usage = (body.get("stream_options") or {}).get("include_usage") and fault != "nousage"
            return self.stream_chat(head, text, call, finish, usage if wants_usage else None, fault)
        message = {"role": "assistant", "content": text or None}
        if call:
            message["tool_calls"] = [call]
        value = {
            **head,
            "object": "chat.completion",
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        }
        if fault != "nousage":
            value["usage"] = usage
        if fault in ("malformed", "disconnect"):
            return self.send_broken_json(value, fault)
        self.send_json(200, value)

    def stream_chat(self, head, text, call, finish, usage, fault):
        def chunk(delta, reason=None):
            choice = {"index": 0, "delta": delta, "finish_reason": reason}
            self.sse({**head, "object": "chat.completion.chunk", "choices": [choice]})

        self.start_sse()
        if fault == "malformed":
            self.sse('{"id": "broken", "choices": [')
            return self.end_sse()
        chunk({"role": "assistant", "content": None if call else ""})
        if call:
            name, arguments = call["function"]["name"], call["function"]["arguments"]
            first = {"index": 0, "id": call["id"], "type": "function", "function": {"name": name, "arguments": ""}}
            chunk({"tool_calls": [first]})
            half = len(arguments) // 2
            for part in (arguments[:half], arguments[half:]):
                chunk({"tool_calls": [{"index": 0, "function": {"arguments": part}}]})
        else:
            for i, part in enumerate(content.pieces(text)):
                if fault == "disconnect" and i == 2:
                    break
                chunk({"content": part})
        if fault == "disconnect":
            return self.hang_up()
        chunk({}, finish)
        if usage:
            self.sse({**head, "object": "chat.completion.chunk", "choices": [], "usage": usage})
        self.sse("[DONE]")
        self.end_sse()

    def embeddings(self):
        body = self.read_json()
        if body is None:
            return
        self.record(body)
        texts = body.get("input")
        texts = [texts] if isinstance(texts, str) else texts
        if not body.get("model") or not isinstance(texts, list) or not texts:
            return self.vendor_error(400, "model and input are required.")
        fault = self.fault(body)
        if self.early_fault(fault):
            return
        size = content.dimensions_for(body["model"], body.get("dimensions"))
        data = []
        # Reverse order on purpose: a caller must place vectors by index, not by position.
        for i, text in reversed(list(enumerate(texts))):
            vec = content.vector(str(text), size)
            if body.get("encoding_format") == "base64":
                vec = base64.b64encode(struct.pack(f"<{size}f", *vec)).decode()
            data.append({"object": "embedding", "index": i, "embedding": vec})
        value = {"object": "list", "model": body["model"], "data": data}
        if fault != "nousage":
            spent = sum(content.count_tokens(str(t)) for t in texts)
            value["usage"] = {"prompt_tokens": spent, "total_tokens": spent}
        if fault in ("malformed", "disconnect"):
            return self.send_broken_json(value, fault)
        self.send_json(200, value)
