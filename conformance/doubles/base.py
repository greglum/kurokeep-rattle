"""Shared HTTP plumbing for the doubles: JSON bodies, chunked SSE, fault knobs, request recorder.

A double answers from the request alone: same request, same bytes. The only state is the
recorder, which is served under `/_double/` and never changes a vendor response.
"""

import hashlib
import json
import re
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAULT_HEADER = "x-double-fault"
CREATED = 1_700_000_000
MAX_BODY = 8 << 20
MAX_RECORDS = 5000
_USAGE_IN_MODEL = re.compile(r"usage-(read|write|reason)-(\d+)")
_FAULT_IN_MODEL = re.compile(r"fault-(\d{3}|slow|disconnect|malformed|nousage)")


class Recorder:
    """What reached this double, so a case can prove a dispatch did or did not happen."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items = []
        self._seq = 0

    def add(self, item):
        with self._lock:
            self._seq += 1
            self._items.append({"seq": self._seq, **item})
            del self._items[:-MAX_RECORDS]

    def find(self, model=None):
        with self._lock:
            return [i for i in self._items if model is None or i["model"] == model]

    def clear(self):
        with self._lock:
            self._items.clear()


class DoubleServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, address, handler, **options):
        super().__init__(address, handler)
        self.recorder = Recorder()
        self.options = {"slow_seconds": 3.0, **options}

    def handle_error(self, request, client_address):
        """A caller that hangs up is expected here (timeouts, disconnect cases)."""

    @property
    def port(self):
        return self.server_address[1]

    def start(self):
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def stop(self):
        self.shutdown()
        self.server_close()


def usage_asked(body):
    """Token details the model name asks for: `usage-read-3-usage-reason-2` gives read 3, reason 2.

    They may exceed the totals on purpose, because a vendor can report nonsense.
    """
    return {kind: int(n) for kind, n in _USAGE_IN_MODEL.findall(str(body.get("model") or ""))}


def stable_id(prefix, body):
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return prefix + hashlib.sha256(raw).hexdigest()[:24]


class DoubleHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "conformance-double"
    sys_version = ""

    def log_message(self, format, *args):
        pass

    # Routing: subclasses fill GET and POST maps of path -> method name.
    GET = {}
    POST = {}

    def do_GET(self):
        self._route(self.GET)

    def do_HEAD(self):
        """The GET answer without its body. A connection probe sends HEAD to the base URL."""
        self._route(self.GET)

    def do_POST(self):
        self._route(self.POST)

    def do_DELETE(self):
        if self._path() == "/_double/requests":
            self.server.recorder.clear()
            self.send_json(200, {"cleared": True})
        else:
            self.vendor_error(404, "Unknown path.")

    def _path(self):
        return urllib.parse.urlsplit(self.path).path

    def query(self):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))

    def _route(self, table):
        path = self._path()
        if self.command in ("GET", "HEAD") and path == "/_double/healthz":
            return self.send_json(200, {"ok": True})
        if self.command == "GET" and path == "/_double/requests":
            return self.send_json(200, {"items": self.server.recorder.find(self.query().get("model"))})
        name = table.get(path)
        if name is None:
            self.read_body()
            return self.vendor_error(404, "Unknown path.")
        return getattr(self, name)()

    # Bodies.
    def read_body(self):
        if "chunked" in (self.headers.get("transfer-encoding") or "").lower():
            out = b""
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline().strip():
                        pass
                    return out
                out += self.rfile.read(size)
                self.rfile.read(2)
                if len(out) > MAX_BODY:
                    raise ValueError("body too large")
        length = int(self.headers.get("content-length") or 0)
        return self.rfile.read(min(length, MAX_BODY))

    def read_json(self):
        """The request object, or None after a 400 was sent."""
        try:
            body = json.loads(self.read_body())
        except ValueError:
            body = None
        if not isinstance(body, dict):
            self.vendor_error(400, "The body must be a JSON object.")
            return None
        return body

    def record(self, body):
        self.server.recorder.add(
            {
                "path": self._path(),
                "model": body.get("model"),
                "stream": bool(body.get("stream")),
                "has_credential": bool(self.headers.get("authorization") or self.headers.get("x-api-key")),
                "headers": {
                    k: v
                    for k, v in ((k.lower(), v) for k, v in self.headers.items())
                    if k in ("anthropic-version", "content-type", "accept")
                },
                "body": body,
            }
        )

    # Faults.
    def fault(self, body):
        """The fault this request asks for, by header first and then by model name."""
        named = self.headers.get(FAULT_HEADER)
        if named:
            return named.strip().lower()
        found = _FAULT_IN_MODEL.search(str(body.get("model") or ""))
        return found.group(1) if found else None

    def early_fault(self, fault):
        """Apply a fault that happens before any output. True when the response was sent."""
        if fault and fault.isdigit():
            headers = {"retry-after": "1"} if fault == "429" else {}
            self.vendor_error(int(fault), f"Injected fault {fault}.", headers)
            return True
        if fault == "slow":
            time.sleep(self.server.options["slow_seconds"])
        return False

    def vendor_error(self, status, message, headers=None):
        self.send_json(status, {"error": {"message": message}}, headers)

    # Responses.
    def send_json(self, status, value, headers=None):
        self.send_bytes(status, json.dumps(value).encode(), "application/json", headers)

    def send_bytes(self, status, data, content_type, headers=None):
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_broken_json(self, value, fault):
        """`malformed`: a whole response that is not JSON. `disconnect`: a body cut half way."""
        data = json.dumps(value).encode()
        half = data[: len(data) // 2]
        if fault == "malformed":
            return self.send_bytes(200, half, "application/json")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(half)
        return self.hang_up()

    def start_sse(self):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("transfer-encoding", "chunked")
        self.end_headers()

    def sse(self, data, event=None):
        text = data if isinstance(data, str) else json.dumps(data)
        frame = (f"event: {event}\n" if event else "") + f"data: {text}\n\n"
        raw = frame.encode()
        self.wfile.write(b"%x\r\n%s\r\n" % (len(raw), raw))
        self.wfile.flush()

    def end_sse(self):
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

    def hang_up(self):
        """Close the connection without the terminal chunk or the promised bytes."""
        self.wfile.flush()
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_WR)
        except OSError:
            pass
