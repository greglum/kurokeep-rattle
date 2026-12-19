"""HTTP to the target: one request per connection, SSE parsing, and raw sockets.

A refused or dropped connection raises an OSError or HTTPException, so a case without a response
ends as an error. No helper turns a network failure into a value a case could accept.
"""

import http.client
import json
import re
import select
import socket
import urllib.parse

_SECRET = re.compile(r"\b(kk[a-z]_[A-Za-z0-9]{4,12})[A-Za-z0-9._-]{8,}")


def redact(text):
    """Cut one-time tokens out of text that may reach a log or the scorecard."""
    return _SECRET.sub(r"\1...", text)


class Event:
    """One SSE frame."""

    def __init__(self, name, data):
        self.name = name
        self.data = data

    @property
    def json(self):
        return json.loads(self.data)


class Response:
    def __init__(self, status, headers, body, complete=True, label=""):
        self.status = status
        self.headers = headers
        self.body = body
        self.complete = complete
        self.label = label

    def header(self, name, default=None):
        for k, v in self.headers:
            if k.lower() == name.lower():
                return v
        return default

    def all(self, name):
        return [v for k, v in self.headers if k.lower() == name.lower()]

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    @property
    def json(self):
        try:
            return json.loads(self.body)
        except ValueError:
            raise AssertionError(f"the body is not JSON: {self}") from None

    @property
    def events(self):
        out = []
        for frame in re.split(r"\r?\n\r?\n", self.text):
            name, data = None, []
            for line in frame.splitlines():
                field, _, value = line.partition(":")
                value = value.removeprefix(" ")
                if field == "event":
                    name = value
                elif field == "data":
                    data.append(value)
            if data:
                out.append(Event(name, "\n".join(data)))
        return out

    def __str__(self):
        return redact(f"{self.label} -> {self.status} {self.text[:400]!r}")


def send(address, method, url, headers=None, body=None, timeout=30.0):
    """Send one request to `address`; the URL only supplies the Host header and the path."""
    at = urllib.parse.urlsplit(url)
    path = (at.path or "/") + (f"?{at.query}" if at.query else "")
    conn = http.client.HTTPConnection(*address, timeout=timeout)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", at.netloc)
        for k, v in (headers or {}).items():
            for one in v if isinstance(v, list) else [v]:
                conn.putheader(k, one)
        if body is not None or method in ("POST", "PUT", "PATCH"):
            conn.putheader("Content-Length", str(len(body or b"")))
        conn.putheader("Connection", "close")
        conn.endheaders(body)
        r = conn.getresponse()
        complete = True
        try:
            data = r.read()
        except http.client.IncompleteRead as e:
            data, complete = e.partial, False
        return Response(r.status, r.getheaders(), data, complete, f"{method} {at.netloc}{path}")
    finally:
        conn.close()


def encode(value):
    """bytes stay as they are; anything else becomes JSON. None means no body."""
    if value is None or isinstance(value, bytes):
        return value
    return json.dumps(value).encode()


class RawReply:
    """What came back on one socket: every status line seen, and whether the peer closed it."""

    def __init__(self, data, closed):
        self.data = data
        self.closed = closed
        self.statuses = [int(s) for s in re.findall(rb"HTTP/1\.[01] (\d{3}) ", data)]

    def __str__(self):
        return redact(f"statuses={self.statuses} closed={self.closed} data={self.data[:300]!r}")


def raw(address, payload, timeout=5.0, body=b""):
    """Write bytes to a fresh connection and read until close or `timeout`.

    Connecting must work, so a closed port raises. A peer that stops reading early is fine: its
    reply is still collected. `body` is sent only when no reply to `payload` comes within a
    second, so a refusal of the headers is not lost in the reset that follows unread bytes.
    """
    with socket.create_connection(address, timeout=timeout) as s:
        try:
            s.sendall(payload)
            if body and not select.select([s], [], [], 1.0)[0]:
                s.sendall(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        data, closed = b"", False
        while True:
            try:
                got = s.recv(65536)
            except TimeoutError:
                break
            except ConnectionResetError:
                closed = True
                break
            if not got:
                closed = True
                break
            data += got
        return RawReply(data, closed)
