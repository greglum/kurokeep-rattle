"""HTTP hygiene: framing attacks, size limits, bad JSON, hosts and unknown routes.

Framing cases write raw bytes. Each one first sends a well formed request the same way and needs
its 200, so a target that drops every connection cannot pass.
"""

import json
import urllib.parse

from .. import wire
from ..base import Case, user
from ..registry import case
from ..world import ADMIN

# Kurokeep hands framing to its HTTP library, so these statuses were observed on a live target and
# hold for the version its lock file names.
LIBRARY = "crates/server/src/main.rs:165`, `Cargo.lock:1256"
PATHS = "crates/server/src/origin_paths.rs"
CONTEXT = "crates/kernel/src/context.rs"
HOST = "crates/kernel/src/context.rs:232"
ERRORS = "crates/kernel/src/error.rs"


class Framing(Case):
    def request(self, lines, body=b"", path="/v1/chat/completions", method="POST"):
        """Raw request bytes with exactly these header lines after Host."""
        host = urllib.parse.urlsplit(self.config.mgmt).netloc
        head = "\r\n".join([f"{method} {path} HTTP/1.1", f"Host: {host}", *lines])
        return head.encode() + b"\r\n\r\n" + body

    def raw(self, payload):
        return wire.raw(self.config.address, payload)

    def control(self):
        """A good request on a raw socket answers 200."""
        r = self.raw(self.request(["Connection: close"], path="/healthz", method="GET"))
        self.assertEqual(r.statuses, [200], str(r))

    def rejected(self, payload, status=400):
        """Exactly one response, with this status, and then the connection closes."""
        self.control()
        r = self.raw(payload)
        self.assertEqual(r.statuses, [status], str(r))
        self.assertTrue(r.closed, f"the connection stayed open: {r}")
        return r

    def chat_body(self, rig):
        return json.dumps({"model": rig.resource, "messages": user("hi"), "max_tokens": 20}).encode()

    @case("HTTP-001", "two different Content-Length headers are 400 and the connection closes", LIBRARY)
    def test_001_two_lengths(self):
        smuggled = b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n"
        for pair in ((0, len(smuggled)), (len(smuggled), 0)):
            self.rejected(self.request([f"Content-Length: {n}" for n in pair], smuggled))

    @case("HTTP-002", "with Content-Length and chunked together the body is read as chunked: one 400, never a second request", LIBRARY)
    def test_002_length_and_chunked(self):
        # Read as chunked this is one request with a bad body. Read by Content-Length, the chunk
        # data is a second request, which would answer 200. The outer request must not ask to
        # close: a target that frames by length would then drop the second one unseen.
        host = urllib.parse.urlsplit(self.config.mgmt).netloc
        inner = f"GET /healthz HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
        size = f"{len(inner):x}\r\n".encode()
        body = size + inner + b"\r\n0\r\n\r\n"
        key = self.world.shared("chat").key
        lines = [f"Authorization: Bearer {key}", "Content-Type: application/json"]
        lines += [f"Content-Length: {len(size)}", "Transfer-Encoding: chunked"]
        self.assertIn(b"validation_failed", self.rejected(self.request(lines, body)).data)

    @case("HTTP-003", "a Transfer-Encoding that does not end in chunked is 400", LIBRARY)
    def test_003_unknown_coding(self):
        self.rejected(self.request(["Transfer-Encoding: chunked, gzip"], b"0\r\n\r\n"))
        self.rejected(self.request(["Transfer-Encoding: xchunked"], b"0\r\n\r\n"))

    @case("HTTP-004", "a space before the colon of a header name is 400", LIBRARY)
    def test_004_space_before_colon(self):
        self.rejected(self.request(["Content-Length : 5"], b"hello"))

    @case("HTTP-005", "a folded header line is 400", LIBRARY)
    def test_005_folded(self):
        self.rejected(self.request(["X-Note: one", " two", "Content-Length: 0"]))

    @case("HTTP-006", "a negative, signed or non-numeric Content-Length is 400", LIBRARY)
    def test_006_bad_length(self):
        for value in ("-1", "+5", "5x", "0x5"):
            self.rejected(self.request([f"Content-Length: {value}"], b"hello"))

    @case("HTTP-007", "a malformed chunk size is 400 and reaches no vendor", LIBRARY)
    def test_007_bad_chunk(self):
        rig = self.world.rig("http-chunk")
        body = self.chat_body(rig)
        lines = [f"Authorization: Bearer {rig.key}", "Content-Type: application/json", "Transfer-Encoding: chunked"]
        good = f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n"
        ok = self.raw(self.request([*lines, "Connection: close"], good))
        self.assertEqual(ok.statuses, [200], str(ok))
        self.rejected(self.request(lines, b"zz\r\n" + body + b"\r\n0\r\n\r\n"))
        self.dispatched(rig, 1)

    @case("HTTP-008", "a request without Host, or with two, is 421 unknown_origin", HOST)
    def test_008_host_header(self):
        self.control()
        host = urllib.parse.urlsplit(self.config.mgmt).netloc
        for hosts in ((), (host, "other.test"), ("other.test", host), (host, host)):
            lines = "".join(f"Host: {h}\r\n" for h in hosts)
            r = self.raw(f"GET /healthz HTTP/1.1\r\n{lines}Connection: close\r\n\r\n".encode())
            self.assertEqual(r.statuses, [421], str(r))
            self.assertIn(b"unknown_origin", r.data)

    @case("HTTP-009", "a header block of 1 MiB is 431", LIBRARY)
    def test_009_huge_headers(self):
        self.rejected(self.request(["X-Big: " + "a" * (1 << 20)], method="GET", path="/healthz"), 431)


class Limits(Case):
    def oversized(self, path, key=None, chunked=False):
        """Send a body one byte over the limit on a raw socket and read the early answer."""
        host = urllib.parse.urlsplit(self.config.mgmt).netloc
        size = self.config.body_limit + 1
        lines = [f"POST {path} HTTP/1.1", f"Host: {host}", "Content-Type: application/json", "Connection: close"]
        if key:
            lines.append(f"Authorization: Bearer {key}")
        lines.append("Transfer-Encoding: chunked" if chunked else f"Content-Length: {size}")
        body = b" " * size
        if chunked:
            body = f"{size:x}\r\n".encode() + body + b"\r\n0\r\n\r\n"
        r = wire.raw(self.config.address, "\r\n".join(lines).encode() + b"\r\n\r\n", timeout=10, body=body)
        self.assertEqual(r.statuses, [413], str(r))
        return r.data

    @case("HTTP-010", "a gateway body over the limit is 413 payload_too_large and reaches no vendor", PATHS)
    def test_010_oversized(self):
        rig = self.world.rig("http-big")
        self.assertIn(b"payload_too_large", self.oversized("/v1/chat/completions", rig.key))
        self.assertIn(b"invalid_request_error", self.oversized("/v1/messages", rig.key))
        self.dispatched(rig, 0)

    @case("HTTP-011", "a chunked body has no declared length and is still cut off at the limit", PATHS)
    def test_011_oversized_chunked(self):
        rig = self.world.rig("http-bigchunk")
        self.oversized("/v1/chat/completions", rig.key, chunked=True)
        self.dispatched(rig, 0)


class Requests(Case):
    @case("HTTP-012", "a body that is not JSON is 400 in each gateway's own envelope", "crates/resources/src/openai_gateway/parse.rs")
    def test_012_bad_json_gateway(self):
        rig = self.world.shared("chat")
        for path in ("/v1/chat/completions", "/v1/responses", "/v1/embeddings"):
            for body in (b'{"model": ', b"[]", b""):
                self.openai_error(self.gateway("POST", path, rig, body), 400, kind="invalid_request_error")
        self.anthropic_error(self.gateway("POST", "/v1/messages", rig, b"{"), 400, "invalid_request_error")

    @case("HTTP-013", "admin bodies that are not JSON, have unknown fields or the wrong content type are 422", "crates/kernel/src/extract.rs")
    def test_013_bad_json_admin(self):
        good = {"id": self.world.id("http-body"), "display_name": "Body"}
        self.admin_error(self.admin("POST", "/apps", b'{"id": '), 422, "validation_failed")
        self.admin_error(self.admin("POST", "/apps", {**good, "surprise": 1}), 422, "validation_failed")
        self.admin_error(self.admin("POST", "/apps", good, {"content-type": "text/plain"}), 422, "validation_failed")

    @case("HTTP-014", "an unknown host name is 421 unknown_origin", CONTEXT)
    def test_014_unknown_host(self):
        self.admin_error(self.gateway("GET", "/healthz", origin="http://other.test"), 421, "unknown_origin")

    @case("HTTP-015", "unknown admin and gateway routes are 404 with a JSON body", "crates/releases/src/console.rs")
    def test_015_unknown_routes(self):
        self.admin_error(self.world.operator.call("GET", f"{ADMIN}/no-such-route"), 404, "not_found")
        r = self.status(self.gateway("POST", "/v1/no-such-route", self.world.shared("chat"), {}), 404)
        self.assertTrue(r.json["error"])

    @case("HTTP-016", "a known route with the wrong method is 405", "crates/resources/src/lib.rs")
    def test_016_wrong_method(self):
        rig = self.world.shared("chat")
        self.status(self.gateway("GET", "/v1/chat/completions", rig), 405)
        self.status(self.gateway("DELETE", "/v1/models", rig), 405)

    @case("HTTP-017", "admin routes do not exist on the app origin, nor app routes on the management origin", PATHS)
    def test_017_origin_paths(self):
        for path in (f"{ADMIN}/apps", "/api/v1/me", "/auth/login"):
            self.admin_error(self.gateway("GET", path, origin=self.config.app), 404, "not_found")
        for path in ("/_mw/api/v1/app", "/_mw/auth/login"):
            self.admin_error(self.gateway("GET", path), 404, "not_found")

    @case("HTTP-018", "health and readiness answer 200 on every origin", "crates/server/src/health.rs")
    def test_018_health(self):
        for origin in (self.config.mgmt, self.config.app, self.config.preview):
            self.assertEqual(self.status(self.gateway("GET", "/healthz", origin=origin), 200).text, "ok")
            self.status(self.gateway("GET", "/readyz", origin=origin), 200)

    @case("HTTP-019", "every response has its own x-mw-request-id, and an error body repeats it", CONTEXT)
    def test_019_request_id(self):
        first = self.gateway("GET", "/healthz")
        second = self.gateway("GET", f"{ADMIN}/apps")
        ids = [r.header("x-mw-request-id") for r in (first, second)]
        self.assertTrue(all(ids), ids)
        self.assertNotEqual(*ids)
        self.assertEqual(self.admin_error(second, 401, "unauthenticated")["request_id"], ids[1])

    @case("HTTP-020", "management responses set nosniff, deny framing, a content security policy and no referrer", "crates/server/src/management_headers.rs")
    def test_020_security_headers(self):
        r = self.status(self.admin("GET", "/apps"), 200)
        self.assertEqual(r.header("x-content-type-options"), "nosniff")
        self.assertEqual(r.header("x-frame-options"), "DENY")
        self.assertEqual(r.header("referrer-policy"), "no-referrer")
        self.assertTrue(r.header("content-security-policy"))

    @case("HTTP-021", "admin errors are not cached", ERRORS)
    def test_021_error_cache(self):
        r = self.gateway("GET", f"{ADMIN}/apps")
        self.admin_error(r, 401, "unauthenticated")
        self.assertEqual(r.header("cache-control"), "no-store")

    @case("HTTP-022", "responses carry a traceparent: a valid inbound trace id is kept, anything else starts a new trace", "crates/kernel/src/trace_context.rs")
    def test_022_traceparent(self):
        def trace(path="/healthz", sent=None):
            r = self.gateway("GET", path, headers={"traceparent": sent} if sent else None)
            self.assertRegex(r.header("x-mw-request-id") or "", r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
            lines = r.all("traceparent")
            self.assertEqual(len(lines), 1, str(r))
            self.assertRegex(lines[0], r"^00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]$")
            return lines[0].split("-")[1:3]

        for path in ("/healthz", f"{ADMIN}/apps", "/v1/models", "/no/such/page"):
            self.assertNotEqual(trace(path)[0], trace(path)[0], path)
        theirs, span = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
        for flags in ("00", "01", "ff"):  # only the sampled bit may come back
            kept, new_span = trace(sent=f"00-{theirs}-{span}-{flags}")
            self.assertEqual(kept, theirs)
            self.assertNotEqual(new_span, span)
        good = f"00-{theirs}-{span}-01"
        for bad in (good.upper(), f"00-{'0' * 32}-{span}-01", f"00-{theirs}-{'0' * 16}-01", "nonsense", [good, good]):
            self.assertNotIn(trace(sent=bad)[0], (theirs, "0" * 32), str(bad))
