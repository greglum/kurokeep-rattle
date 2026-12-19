"""Base class of every case: calls to the gateway surfaces and the shared assertions."""

import secrets
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from . import wire
from . import world as worlds


def idempotency_key(at=None):
    """A fresh key: `v1.<unix seconds>.<random part>`."""
    return f"v1.{int(time.time() if at is None else at)}.{secrets.token_hex(16)}"


def user(text):
    return [{"role": "user", "content": text}]


class Case(unittest.TestCase):
    maxDiff = 800

    @property
    def world(self):
        return worlds.current()

    @property
    def config(self):
        return self.world.config

    # Calls. `key` is a token, a Rig, or None for no credential.
    def gateway(self, method, path, key=None, body=None, headers=None, origin=None):
        token = getattr(key, "key", key)
        sent = {"accept": "application/json"}
        if body is not None:
            sent["content-type"] = "application/json"
        if token:
            sent["authorization"] = f"Bearer {token}"
        sent.update(headers or {})
        url = (origin or self.config.mgmt) + path
        return wire.send(self.config.address, method, url, sent, wire.encode(body), self.config.timeout)

    def chat(self, rig, text="hello there", headers=None, key=None, **fields):
        body = {"model": rig.resource, "messages": user(text), "max_tokens": 50, **fields}
        body = {k: v for k, v in body.items() if v is not None}
        return self.gateway("POST", "/v1/chat/completions", key or rig, body, headers)

    def messages(self, rig, text="hello there", headers=None, key=None, **fields):
        body = {"model": rig.resource, "messages": user(text), "max_tokens": 50, **fields}
        body = {k: v for k, v in body.items() if v is not None}
        return self.gateway("POST", "/v1/messages", key or rig, body, headers)

    def responses(self, rig, say="hello there", headers=None, key=None, **fields):
        """The prompt is `say` here, because `text` is a field of this API."""
        body = {"model": rig.resource, "input": say, "max_output_tokens": 50, **fields}
        return self.gateway("POST", "/v1/responses", key or rig, body, headers)

    def admin(self, method, path, body=None, headers=None):
        """An operator call whose outcome the case asserts."""
        return self.world.operator.call(method, worlds.ADMIN + path, body, headers)

    # Assertions.
    def status(self, response, *expected):
        self.assertIn(response.status, expected, str(response))
        return response

    def openai_error(self, response, status, kind=None, code=None, param=None):
        """An error in the OpenAI envelope."""
        self.status(response, status)
        error = response.json.get("error")
        self.assertIsInstance(error, dict, str(response))
        self.assertTrue(error.get("message"), str(response))
        for name, want in (("type", kind), ("code", code), ("param", param)):
            if want is not None:
                self.assertEqual(error.get(name), want, str(response))
        return error

    def anthropic_error(self, response, status, kind):
        self.status(response, status)
        self.assertEqual(response.json.get("type"), "error", str(response))
        self.assertEqual(response.json["error"].get("type"), kind, str(response))
        self.assertTrue(response.json["error"].get("message"), str(response))
        return response.json["error"]

    def admin_error(self, response, status, code, field=None):
        """An error in the admin and app envelope."""
        self.status(response, status)
        error = response.json.get("error")
        self.assertIsInstance(error, dict, str(response))
        self.assertEqual(error.get("code"), code, str(response))
        self.assertTrue(error.get("message"), str(response))
        if field is not None:
            self.assertEqual(error.get("field"), field, str(response))
        return error

    def content(self, response):
        """The assistant text of a JSON chat completion."""
        self.status(response, 200)
        return response.json["choices"][0]["message"]["content"]

    def chunks(self, response):
        """The chat completion chunks of a whole SSE response that ended with [DONE]."""
        self.status(response, 200)
        self.assertTrue((response.header("content-type") or "").startswith("text/event-stream"), str(response))
        data = [e.data for e in response.events]
        self.assertTrue(data and data[-1] == "[DONE]", str(response))
        return [e.json for e in response.events[:-1]]

    def stream_text(self, chunks):
        return "".join(
            c["choices"][0]["delta"].get("content") or "" for c in chunks if c.get("choices")
        )

    def request_id(self, response):
        rid = response.header("x-kurokeep-request-id")
        self.assertTrue(rid, f"no x-kurokeep-request-id: {response}")
        return rid

    def ledger(self, request_id, want_state, within=5.0):
        """The ledger row of the last attempt, once it reaches `want_state`.

        Settlement may finish just after the response does, so this polls for a short time.
        """
        until = time.monotonic() + within
        while True:
            attempts = self.world.attempts(request_id)
            row = attempts[-1]["ledger"] if attempts else None
            if row and row["state"] == want_state:
                return row
            if time.monotonic() > until:
                self.fail(f"request {request_id} did not reach {want_state}: {attempts}")
            time.sleep(0.1)

    def in_flight(self, rig_or_model, call, act):
        """Run `act` while `call` waits at a slow vendor double. Returns the response of `call`."""
        before = len(self.world.dispatches(rig_or_model))
        with ThreadPoolExecutor(1) as pool:
            waiting = pool.submit(call)
            until = time.monotonic() + 10
            while len(self.world.dispatches(rig_or_model)) == before:
                if waiting.done() or time.monotonic() > until:
                    self.fail(f"the call never waited at the vendor: {waiting.result()}")
                time.sleep(0.05)
            act()
            self.assertFalse(waiting.done(), "the call ended before the change was made")
            return waiting.result()

    def dispatched(self, rig, count):
        """Exactly `count` requests for this rig reached the vendor double."""
        seen = self.world.dispatches(rig)
        self.assertEqual(len(seen), count, f"vendor dispatches for {rig.resource}")
        return seen
