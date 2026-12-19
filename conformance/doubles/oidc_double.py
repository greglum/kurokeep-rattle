"""Minimal OIDC issuer: discovery, JWKS, authorization code with S256 PKCE, RS256 id_token.

Unlike the vendor doubles this one cannot be a pure function of the request: codes are single use
and tokens carry the current time. Everything else (key, subjects, claims) is fixed.
"""

import base64
import hashlib
import hmac
import html
import itertools
import re
import threading
import time
import urllib.parse

from . import rs256
from .base import DoubleHandler, DoubleServer

CODE_SECONDS = 60
TOKEN_SECONDS = 300
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")


class OidcServer(DoubleServer):
    def __init__(self, address, *, issuer=None, client_id, client_secret, redirect_uris, subjects, **options):
        super().__init__(address, OidcHandler, **options)
        self.issuer = (issuer or f"http://127.0.0.1:{self.port}").rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uris = set(redirect_uris)
        self.subjects = list(subjects)
        self._codes = {}
        self._lock = threading.Lock()
        self._serial = itertools.count(1)
        rs256.key()

    def issue_code(self, grant):
        with self._lock:
            serial = next(self._serial)
            code = hashlib.sha256(f"{serial}:{grant['sub']}:{grant['state']}".encode()).hexdigest()
            self._codes[code] = {**grant, "expires": time.time() + CODE_SECONDS}
            return code

    def redeem(self, code):
        with self._lock:
            grant = self._codes.pop(code, None)
        return grant if grant and grant["expires"] >= time.time() else None


class OidcHandler(DoubleHandler):
    GET = {
        "/.well-known/openid-configuration": "discovery",
        "/jwks": "keys",
        "/authorize": "authorize",
        "/logout": "logout",
    }
    POST = {"/token": "token"}

    def vendor_error(self, status, message, headers=None):
        self.oauth_error(status, "invalid_request", message, headers)

    def oauth_error(self, status, code, message, headers=None):
        self.send_json(status, {"error": code, "error_description": message}, headers)

    def discovery(self):
        base = self.server.issuer
        self.send_json(
            200,
            {
                "issuer": base,
                "authorization_endpoint": f"{base}/authorize",
                "token_endpoint": f"{base}/token",
                "jwks_uri": f"{base}/jwks",
                "end_session_endpoint": f"{base}/logout",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code"],
                "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["RS256"],
                "scopes_supported": ["openid", "profile", "email"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic"],
                "code_challenge_methods_supported": ["S256"],
                "authorization_response_iss_parameter_supported": True,
            },
        )

    def keys(self):
        self.send_json(200, rs256.jwks())

    def logout(self):
        self.send_bytes(200, b"Signed out.", "text/plain; charset=utf-8")

    def authorize(self):
        q = self.query()
        target = q.get("redirect_uri")
        if q.get("client_id") != self.server.client_id:
            return self.oauth_error(400, "invalid_client", "Unknown client_id.")
        if target not in self.server.redirect_uris:
            return self.oauth_error(400, "invalid_request", "redirect_uri is not registered.")
        valid = (
            q.get("response_type") == "code"
            and "openid" in q.get("scope", "").split()
            and q.get("code_challenge_method") == "S256"
            and _CHALLENGE.match(q.get("code_challenge", ""))
        )
        if not valid:
            return self.back(target, q, error="invalid_request")
        subject = q.get("login_hint")
        if not subject:
            return self.chooser()
        if subject not in self.server.subjects:
            return self.back(target, q, error="access_denied")
        code = self.server.issue_code(
            {
                "sub": subject,
                "state": q.get("state", ""),
                "nonce": q.get("nonce"),
                "challenge": q["code_challenge"],
                "redirect_uri": target,
            }
        )
        return self.back(target, q, code=code)

    def back(self, target, q, **fields):
        fields["iss"] = self.server.issuer
        if "state" in q:
            fields["state"] = q["state"]
        joiner = "&" if "?" in target else "?"
        self.send_bytes(302, b"", "text/plain", {"location": target + joiner + urllib.parse.urlencode(fields)})

    def chooser(self):
        links = "".join(
            f'<li><a href="{html.escape(self.path)}&amp;login_hint={html.escape(s)}">{html.escape(s)}</a></li>'
            for s in self.server.subjects
        )
        page = f"<!doctype html><title>Test issuer</title><h1>Choose a test subject</h1><ul>{links}</ul>"
        self.send_bytes(200, page.encode(), "text/html; charset=utf-8")

    def client_ok(self):
        scheme, _, raw = (self.headers.get("authorization") or "").partition(" ")
        if scheme.lower() != "basic":
            return False
        try:
            user, _, secret = base64.b64decode(raw, validate=True).decode().partition(":")
        except ValueError:
            return False
        pair = (urllib.parse.unquote_plus(user), urllib.parse.unquote_plus(secret))
        return pair[0] == self.server.client_id and hmac.compare_digest(pair[1], self.server.client_secret)

    def token(self):
        form = dict(urllib.parse.parse_qsl(self.read_body().decode("utf-8", "replace")))
        if not self.client_ok():
            return self.oauth_error(401, "invalid_client", "Bad client credentials.", {"www-authenticate": "Basic"})
        if form.get("grant_type") != "authorization_code":
            return self.oauth_error(400, "unsupported_grant_type", "Only authorization_code is supported.")
        grant = self.server.redeem(form.get("code", ""))
        digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
        if (
            grant is None
            or grant["redirect_uri"] != form.get("redirect_uri")
            or grant["challenge"] != rs256.b64url(digest)
        ):
            return self.oauth_error(400, "invalid_grant", "The code is unknown, used, expired or mismatched.")
        now = int(time.time())
        claims = {
            "iss": self.server.issuer,
            "sub": grant["sub"],
            "aud": self.server.client_id,
            "iat": now,
            "exp": now + TOKEN_SECONDS,
            "email": f"{grant['sub']}@example.test",
            "name": grant["sub"],
        }
        if grant["nonce"] is not None:
            claims["nonce"] = grant["nonce"]
        self.send_json(
            200,
            {
                "access_token": hashlib.sha256(form["code"].encode()).hexdigest(),
                "token_type": "Bearer",
                "expires_in": TOKEN_SECONDS,
                "id_token": rs256.sign_jwt(claims),
            },
            {"cache-control": "no-store"},
        )
