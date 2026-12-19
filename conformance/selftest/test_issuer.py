"""Start the OIDC issuer double and the launcher, and exercise every endpoint and refusal."""

import base64
import json
import os
import pathlib
import subprocess
import sys
import unittest
import urllib.parse

from doubles import rs256
from doubles.oidc_double import OidcServer

from .test_doubles import call

ROOT = pathlib.Path(__file__).resolve().parent.parent
REDIRECT = "http://console.localhost:8080/auth/callback"
VERIFIER = "v" * 64
CLIENT, SECRET = "client", "test-value"


def challenge(verifier=VERIFIER):
    import hashlib

    return rs256.b64url(hashlib.sha256(verifier.encode()).digest())


class Issuer(unittest.TestCase):
    def setUp(self):
        self.server = OidcServer(
            ("127.0.0.1", 0),
            client_id=CLIENT,
            client_secret=SECRET,
            redirect_uris=[REDIRECT],
            subjects=["operator-1", "user-1"],
        ).start()
        self.addCleanup(self.server.stop)

    def authorize(self, **change):
        q = {
            "client_id": CLIENT,
            "redirect_uri": REDIRECT,
            "response_type": "code",
            "scope": "openid profile",
            "state": "state-1",
            "nonce": "nonce-1",
            "code_challenge": challenge(),
            "code_challenge_method": "S256",
            "login_hint": "user-1",
            **change,
        }
        q = {k: v for k, v in q.items() if v is not None}
        status, headers, raw, _ = call(self.server.port, "GET", "/authorize?" + urllib.parse.urlencode(q))
        at = urllib.parse.urlsplit(headers.get("location", ""))
        return status, dict(urllib.parse.parse_qsl(at.query)), raw

    def token(self, code, secret=SECRET, **change):
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": VERIFIER,
            **change,
        }
        basic = base64.b64encode(f"{CLIENT}:{secret}".encode()).decode()
        headers = {"authorization": f"Basic {basic}", "content-type": "application/x-www-form-urlencoded"}
        raw = urllib.parse.urlencode(form).encode()
        status, _, out, _ = call(self.server.port, "POST", "/token", raw, headers)
        return status, json.loads(out)

    def test_discovery_and_keys(self):
        status, _, raw, _ = call(self.server.port, "GET", "/.well-known/openid-configuration")
        doc = json.loads(raw)
        self.assertEqual((status, doc["issuer"]), (200, f"http://127.0.0.1:{self.server.port}"))
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint"):
            self.assertTrue(doc[name].startswith(doc["issuer"]))
        first = call(self.server.port, "GET", "/jwks")[2]
        self.assertEqual(first, call(self.server.port, "GET", "/jwks")[2])
        self.assertEqual(json.loads(first)["keys"][0]["kid"], rs256.KEY_ID)
        self.assertEqual(call(self.server.port, "GET", "/logout")[0], 200)

    def test_code_flow(self):
        status, got, _ = self.authorize()
        self.assertEqual((status, got["state"], got["iss"]), (302, "state-1", self.server.issuer))
        status, out = self.token(got["code"])
        self.assertEqual((status, out["token_type"]), (200, "Bearer"))
        claims = rs256.verify_jwt(out["id_token"])
        self.assertEqual((claims["sub"], claims["aud"], claims["nonce"]), ("user-1", CLIENT, "nonce-1"))
        self.assertEqual((claims["iss"], claims["exp"] - claims["iat"]), (self.server.issuer, 300))
        self.assertEqual(self.token(got["code"]), (400, self.refused("invalid_grant")))

    def refused(self, code):
        texts = {"invalid_grant": "The code is unknown, used, expired or mismatched."}
        return {"error": code, "error_description": texts[code]}

    def test_authorize_refusals(self):
        self.assertEqual(self.authorize(client_id="other")[0], 400)
        self.assertEqual(self.authorize(redirect_uri="http://elsewhere.test/")[0], 400)
        for bad in ({"response_type": "token"}, {"scope": "email"}, {"code_challenge": "short"}, {"code_challenge_method": "plain"}):
            self.assertEqual(self.authorize(**bad)[1]["error"], "invalid_request")
        self.assertEqual(self.authorize(login_hint="stranger")[1]["error"], "access_denied")
        status, _, page = self.authorize(login_hint=None)
        self.assertEqual(status, 200)
        self.assertIn(b"login_hint=operator-1", page)

    def test_token_refusals(self):
        code = self.authorize()[1]["code"]
        self.assertEqual(self.token(code, secret="wrong")[0], 401)
        self.assertEqual(self.token(code, grant_type="password")[1]["error"], "unsupported_grant_type")
        self.assertEqual(self.token(code, code_verifier="x" * 64)[1]["error"], "invalid_grant")
        code = self.authorize()[1]["code"]
        self.assertEqual(self.token(code, redirect_uri="http://elsewhere.test/")[1]["error"], "invalid_grant")

    def test_signature_check_catches_tampering(self):
        head, body, signature = rs256.sign_jwt({"sub": "a"}).split(".")
        self.assertEqual(rs256.verify_jwt(f"{head}.{body}.{signature}"), {"sub": "a"})
        other = rs256.b64url(json.dumps({"sub": "b"}).encode())
        self.assertRaises(ValueError, rs256.verify_jwt, f"{head}.{other}.{signature}")


class Launcher(unittest.TestCase):
    def start(self, *args):
        ports = ["--openai-port", "0", "--anthropic-port", "0", "--oidc-port", "0"]
        p = subprocess.Popen(
            [sys.executable, "-m", "doubles", *ports, *args],
            cwd=ROOT,
            env=os.environ,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(p.stderr.close)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        return p

    def test_starts_serves_and_stops(self):
        p = self.start()
        urls = {}
        for line in p.stdout:
            if line.strip() == "ready":
                break
            name, url = line.split()
            urls[name] = url
        self.assertEqual(set(urls), {"openai", "anthropic", "oidc"})
        for url in urls.values():
            port = urllib.parse.urlsplit(url).port
            self.assertEqual(call(port, "GET", "/_double/healthz")[0], 200)
        p.terminate()
        self.assertEqual(p.wait(10), 0)

    def test_taken_port_is_a_hard_error(self):
        first = self.start("--no-oidc")
        taken = first.stdout.readline().split()[1].rsplit(":", 1)[1]
        second = self.start("--openai-port", taken)
        self.assertEqual(second.wait(10), 1)
        self.assertIn("cannot bind openai", second.stderr.read())


if __name__ == "__main__":
    unittest.main()
