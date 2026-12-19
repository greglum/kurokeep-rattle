"""Browser-style sessions: OIDC sign-in, cookies, CSRF token and Origin header."""

import threading
import time
import urllib.parse

from . import wire

SIGN_IN_ROUTES = ("/auth/login", "/auth/callback", "/auth/logout")


class SetupFailed(Exception):
    """A precondition of a case could not be created on the target."""


class Pace:
    """Keeps this client inside the target's sign-in limit: 10 calls at once, then one a second.

    The limit is fixed in Kurokeep (crates/access/src/ratelimit.rs:20) and counts every sign-in
    route together. A refusal is never retried: that would hide a target that refuses too early.
    The count starts at zero, because an earlier run may just have used the allowance, and it
    grows a little slower than the target's, so it never claims a call the target would refuse.
    """

    MOST = 9
    EVERY = 1.1  # seconds per call

    def __init__(self):
        self._lock = threading.Lock()
        self._left = 0.0
        self._at = time.monotonic()

    def send(self, address, method, url, *rest, **options):
        """`wire.send`, after a wait when the URL is a sign-in route and the allowance is used."""
        if not urllib.parse.urlsplit(url).path.endswith(SIGN_IN_ROUTES):
            return wire.send(address, method, url, *rest, **options)
        with self._lock:
            self._grow()
            if self._left < 1:
                time.sleep((1 - self._left) * self.EVERY)
                self._grow()
            response = wire.send(address, method, url, *rest, **options)  # no answer uses nothing
            self._left = max(0.0, self._left - 1)
            return response

    def _grow(self):
        now = time.monotonic()
        self._left = min(self.MOST, self._left + (now - self._at) / self.EVERY)
        self._at = now


PACE = Pace()


def cookies_from(response, jar):
    for line in response.all("set-cookie"):
        pair = line.split(";", 1)[0]
        name, _, value = pair.partition("=")
        if value:
            jar[name.strip()] = value.strip()
        else:
            jar.pop(name.strip(), None)
    return jar


def cookie_parts(line):
    """(name, value, {lower-case attribute: lower-case value}) of one Set-Cookie line."""
    pair, *rest = line.split(";")
    name, _, value = pair.partition("=")
    return name.strip(), value.strip(), dict(a.strip().lower().partition("=")[::2] for a in rest)


class Session:
    """A signed-in browser on one origin."""

    def __init__(self, config, origin, cookies, csrf=None):
        self.config = config
        self.origin = origin
        self.cookies = cookies
        self.csrf = csrf

    def call(self, method, path, body=None, headers=None, timeout=None):
        """`headers` override the defaults; a None value removes that header."""
        sent = {"accept": "application/json"}
        if self.cookies:
            sent["cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if body is not None:
            sent["content-type"] = "application/json"
        if method != "GET":
            sent["origin"] = self.origin
            if self.csrf:
                sent["x-csrf-token"] = self.csrf
        sent.update(headers or {})
        sent = {k: v for k, v in sent.items() if v is not None}
        return PACE.send(
            self.config.address,
            method,
            self.origin + path,
            sent,
            wire.encode(body),
            timeout or self.config.timeout,
        )


def start_login(config, origin, path, return_to="/"):
    query = urllib.parse.urlencode({"return_to": return_to})
    return PACE.send(config.address, "GET", f"{origin}{path}?{query}", timeout=config.timeout)


def visit_issuer(location, subject, timeout):
    """Open the authorize URL the target redirected to, as `subject`; return the callback URL."""
    at = urllib.parse.urlsplit(location)
    if not at.hostname:
        raise SetupFailed(f"sign-in did not redirect to an issuer: {location!r}")
    url = f"{location}&{urllib.parse.urlencode({'login_hint': subject})}"
    r = wire.send((at.hostname, at.port or 80), "GET", url, timeout=timeout)
    back = r.header("location")
    if r.status not in (302, 303) or not back:  # both are ordinary redirects; issuers differ
        raise SetupFailed(f"the issuer did not return a code: {r}")
    return back


def sign_in(config, origin, subject, prefix=""):
    """Authorization code flow. `prefix` is `/_mw` on an application origin."""
    start = start_login(config, origin, f"{prefix}/auth/login")
    if start.status not in (302, 303) or not start.header("location"):
        raise SetupFailed(f"sign-in did not start: {start}")
    jar = cookies_from(start, {})
    back = visit_issuer(start.header("location"), subject, config.timeout)
    cookie = "; ".join(f"{k}={v}" for k, v in jar.items())
    done = PACE.send(config.address, "GET", back, {"cookie": cookie}, timeout=config.timeout)
    if done.status not in (302, 303):
        raise SetupFailed(f"the sign-in callback was refused: {done}")
    cookies_from(done, jar)
    return Session(config, origin, jar)
