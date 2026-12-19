"""Gateway keys, scopes, operator tokens, OIDC sign-in and CSRF."""

import urllib.parse

from ..base import Case
from ..registry import case
from ..session import Session, cookie_parts, cookies_from, sign_in, start_login, visit_issuer
from ..world import ADMIN

KEYS = "crates/access/src/api_key_auth.rs"
ADMIN_KEYS = "crates/access/src/api_keys.rs"
LOGIN = "crates/access/src/login.rs"
SESSION = "crates/access/src/session.rs"
BEARER = "crates/access/src/operator_bearer.rs"
TOKENS = "crates/access/src/operator_tokens.rs"
CHAT = "crates/resources/src/openai_gateway/chat.rs"


class GatewayKeys(Case):
    def denied(self, response, status, code, kind="authentication_error"):
        return self.openai_error(response, status, kind=kind, code=code)

    @case("AUTH-001", "a request without a key is 401 invalid_api_key", KEYS)
    def test_001_missing(self):
        rig = self.world.shared("chat")
        body = {"model": rig.resource, "messages": [{"role": "user", "content": "hi"}]}
        self.denied(self.gateway("POST", "/v1/chat/completions", None, body), 401, "invalid_api_key")

    @case("AUTH-002", "a key with the right prefix and a wrong secret is 401", KEYS)
    def test_002_wrong_secret(self):
        rig = self.world.shared("chat")
        self.status(self.chat(rig), 200)
        self.denied(self.chat(rig, key=rig.key[:-6] + "AAAAAA"), 401, "invalid_api_key")

    @case("AUTH-003", "tokens that are not gateway keys are 401", KEYS)
    def test_003_malformed(self):
        rig = self.world.shared("chat")
        for token in ("x", "kkp_", "kkp_short", "kko_" + "a" * 40, "a" * 4000):
            self.denied(self.chat(rig, key=token), 401, "invalid_api_key")

    @case("AUTH-004", "a revoked key stops working on the next call with code api_key_revoked", KEYS)
    def test_004_revoked(self):
        rig = self.world.rig("auth-revoked")
        self.status(self.chat(rig), 200)
        self.world.admin("POST", f"/api-keys/{rig.key_id}/revoke")
        self.denied(self.chat(rig), 401, "api_key_revoked")
        self.dispatched(rig, 1)

    @case("AUTH-005", "a key of a disabled app is 403 app_disabled and works again once enabled", KEYS)
    def test_005_app_disabled(self):
        rig = self.world.rig("auth-app-off")
        self.world.admin("PATCH", f"/apps/{rig.app}", {"enabled": False})
        self.denied(self.chat(rig), 403, "app_disabled", "permission_error")
        self.world.admin("PATCH", f"/apps/{rig.app}", {"enabled": True})
        self.status(self.chat(rig), 200)

    @case("AUTH-006", "a key of one app is refused on another app's origin with origin_mismatch", KEYS)
    def test_006_origin_mismatch(self):
        self.world.site_app()
        r = self.gateway("GET", "/v1/models", self.world.shared("chat"), origin=self.config.app)
        self.denied(r, 403, "origin_mismatch", "permission_error")

    @case("AUTH-007", "a key works on its own app's origin", KEYS)
    def test_007_own_origin(self):
        self.world.app_session("user")
        key = self.world.key(self.world.site_app())["token"]
        self.status(self.gateway("GET", "/v1/models", key, origin=self.config.app), 200)

    @case("AUTH-008", "the preview origin serves no gateway: 404 in the OpenAI envelope", "crates/server/src/origin_paths.rs")
    def test_008_preview(self):
        r = self.gateway("GET", "/v1/models", self.world.shared("chat"), origin=self.config.preview)
        self.openai_error(r, 404, kind="invalid_request_error", code="not_found")

    @case("AUTH-009", "x-api-key is not a credential on the OpenAI surface", KEYS)
    def test_009_x_api_key(self):
        rig = self.world.shared("chat")
        self.denied(self.gateway("GET", "/v1/models", None, headers={"x-api-key": rig.key}), 401, "invalid_api_key")
        self.status(self.gateway("GET", "/v1/models", rig), 200)

    @case("AUTH-010", "a key without model.generate is refused on chat and responses before any dispatch", CHAT)
    def test_010_scope(self):
        rig = self.world.rig("auth-scope", key={"scopes": ["model.embed"]})
        for r in (self.chat(rig), self.responses(rig)):
            error = self.openai_error(r, 403, kind="permission_error")
            self.assertIn("model.generate", error["message"])
        self.dispatched(rig, 0)

    @case("AUTH-011", "a signed-in operator's cookie is not a gateway credential", SESSION)
    def test_011_cookie_is_not_a_key(self):
        r = self.world.operator.call("GET", "/v1/models")
        self.denied(r, 401, "invalid_api_key")

    @case("AUTH-012", "a gateway key is not an admin credential", BEARER)
    def test_012_key_is_not_operator(self):
        r = self.gateway("GET", f"{ADMIN}/overview", self.world.shared("chat"))
        self.admin_error(r, 401, "unauthenticated")


class SignIn(Case):
    @case("AUTH-020", "sign-in redirects to the issuer with state, nonce and an S256 challenge", LOGIN)
    def test_020_redirect(self):
        r = self.status(start_login(self.config, self.config.mgmt, "/auth/login"), 302, 303)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.header("location")).query))
        self.assertEqual((q["response_type"], q["code_challenge_method"]), ("code", "S256"))
        self.assertEqual(q["redirect_uri"], f"{self.config.mgmt}/auth/callback")
        self.assertIn("openid", q["scope"].split())
        self.assertTrue(q["client_id"] and q["state"] and q["nonce"])
        self.assertGreaterEqual(len(q["code_challenge"]), 43)

    @case("AUTH-021", "return_to must stay on this origin: absolute and scheme-relative targets are refused", LOGIN)
    def test_021_open_redirect(self):
        for target in ("//other.test/", "https://other.test/", "/\\other.test"):
            r = start_login(self.config, self.config.mgmt, "/auth/login", return_to=target)
            self.admin_error(r, 422, "validation_failed")

    def begin(self):
        """Start a sign-in. Returns (the issuer's URL, the browser with its binding cookie)."""
        begun = self.status(start_login(self.config, self.config.mgmt, "/auth/login"), 302, 303)
        jar = cookies_from(begun, {})
        self.assertTrue(jar, "sign-in set no browser binding cookie")
        return begun.header("location"), Session(self.config, self.config.mgmt, jar)

    def callback(self, location):
        """Sign in at the issuer and return the path of the callback it sends the browser to."""
        back = visit_issuer(location, self.config.other_user, self.config.timeout)
        return back.removeprefix(self.config.mgmt)

    def signs_nobody_in(self, response):
        self.status(response, 401)
        self.assertEqual(cookies_from(response, {}), {}, "a refused callback set a cookie")

    @case("AUTH-022", "a callback with an unknown state signs nobody in, even with a valid binding cookie", LOGIN)
    def test_022_bad_state(self):
        _, browser = self.begin()
        self.signs_nobody_in(browser.call("GET", "/auth/callback?code=x&state=y"))

    @case("AUTH-023", "a callback works once, and only in the browser that started sign-in", LOGIN)
    def test_023_callback_once(self):
        location, browser = self.begin()
        path = self.callback(location)
        _, another = self.begin()  # its binding cookie is real, but belongs to another sign-in
        for stranger in (Session(self.config, self.config.mgmt, {}), another):
            self.signs_nobody_in(stranger.call("GET", path))
        self.status(browser.call("GET", path), 302, 303)
        self.signs_nobody_in(browser.call("GET", path))

    @case("AUTH-024", "/api/v1/me names the principal, operator right and CSRF token, and is not cached", "crates/access/src/principals.rs")
    def test_024_me(self):
        r = self.status(self.world.operator.call("GET", "/api/v1/me"), 200)
        me = r.json
        self.assertEqual((me["is_operator"], me["auth_mode"]), (True, "cookie"))
        self.assertEqual(me["principal"]["subject"], self.config.operator)
        self.assertTrue(me["csrf_token"])
        self.assertEqual(r.header("cache-control"), "no-store")
        self.assertIs(self.status(self.world.user.call("GET", "/api/v1/me"), 200).json["is_operator"], False)

    @case("AUTH-025", "admin and session routes are 401 without a session", SESSION)
    def test_025_anonymous(self):
        for path in ("/api/v1/me", f"{ADMIN}/apps"):
            self.admin_error(self.gateway("GET", path), 401, "unauthenticated")

    @case("AUTH-026", "a signed-in person who is not an operator gets 403 on admin routes", "crates/kernel/src/context.rs")
    def test_026_not_operator(self):
        self.admin_error(self.world.user.call("GET", f"{ADMIN}/apps"), 403, "forbidden")
        app = self.world.id("auth-nonop")
        r = self.world.user.call("POST", f"{ADMIN}/apps", {"id": app, "display_name": "No"})
        self.admin_error(r, 403, "forbidden")
        self.assertNotIn(app, [a["id"] for a in self.world.items("/apps")])

    @case("AUTH-027", "a cookie mutation without the CSRF token, or with a wrong one, is 403 csrf_failed", SESSION)
    def test_027_csrf(self):
        for token in (None, "wrong"):
            r = self.admin("POST", "/apps", {"id": self.world.id("auth-csrf"), "display_name": "No"}, {"x-csrf-token": token})
            self.admin_error(r, 403, "csrf_failed")

    @case("AUTH-028", "a cookie mutation from another Origin, or with none, is 403 csrf_failed", SESSION)
    def test_028_origin(self):
        for origin in (None, "http://other.test", self.config.app):
            r = self.admin("POST", "/apps", {"id": self.world.id("auth-origin"), "display_name": "No"}, {"origin": origin})
            self.admin_error(r, 403, "csrf_failed")

    @case("AUTH-029", "logout ends the session on the server, not only in the browser", LOGIN)
    def test_029_logout(self):
        s = sign_in(self.config, self.config.mgmt, self.config.other_user)
        s.csrf = self.status(s.call("GET", "/api/v1/me"), 200).json["csrf_token"]
        self.assertTrue(self.status(s.call("POST", "/auth/logout"), 200).json["redirect"])
        self.admin_error(s.call("GET", "/api/v1/me"), 401, "unauthenticated")

    @case("AUTH-030", "the session cookie is HttpOnly, host-only, for every path, SameSite=Lax, and expires", SESSION)
    def test_030_cookie_flags(self):
        location, browser = self.begin()
        done = self.status(browser.call("GET", self.callback(location)), 302, 303)
        # The same response clears the binding cookie. The session cookie is the one that signs in.
        signed_in = []
        for line in done.all("set-cookie"):
            name, value, _ = cookie_parts(line)
            if value and Session(self.config, self.config.mgmt, {name: value}).call("GET", "/api/v1/me").status == 200:
                signed_in.append(line)
        self.assertEqual(len(signed_in), 1, "the callback must set exactly one session cookie")
        _, _, flags = cookie_parts(signed_in[0])
        self.assertIn("httponly", flags)
        self.assertEqual((flags.get("path"), flags.get("samesite")), ("/", "lax"))
        self.assertNotIn("domain", flags)
        self.assertGreater(int(flags.get("max-age", 0)), 0)

    @case("AUTH-031", "a session works only on the origin it was made for: console and app cookies do not cross", SESSION)
    def test_031_origin_bound(self):
        console, app = self.world.operator, self.world.app_session("user")
        for session, home, path, other, other_path in (
            (console, self.config.mgmt, "/api/v1/me", self.config.app, "/_mw/api/v1/app"),
            (app, self.config.app, "/_mw/api/v1/app", self.config.mgmt, "/api/v1/me"),
        ):
            self.status(Session(self.config, home, dict(session.cookies)).call("GET", path), 200)
            crossed = Session(self.config, other, dict(session.cookies)).call("GET", other_path)
            self.admin_error(crossed, 401, "unauthenticated")

    @case("AUTH-032", "disabling a person ends their console and app sessions; enabling does not revive them", "crates/access/src/principal_disable.rs")
    def test_032_disabled_person(self):
        w = self.world
        console, app = w.other_user, w.app_session("other_user")
        calls = ((console, "/api/v1/me"), (app, "/_mw/api/v1/app"))
        for session, path in calls:
            self.status(session.call("GET", path), 200)
        person = f"/principals/{console.principal_id}"
        # Cleanups run last first: enable the person, then let later cases sign in again.
        self.addCleanup(w.forget, "second user session", "app session of other_user")
        self.addCleanup(w.admin, "POST", f"{person}/enable")
        self.assertGreaterEqual(w.admin("POST", f"{person}/disable").json["sessions_ended"], 2)
        for session, path in calls:
            self.admin_error(session.call("GET", path), 401, "unauthenticated")
        self.assertIsNone(w.admin("POST", f"{person}/enable").json["disabled_at"])
        for session, path in calls:
            self.admin_error(session.call("GET", path), 401, "unauthenticated")
        again = sign_in(self.config, self.config.mgmt, self.config.other_user)
        self.status(again.call("GET", "/api/v1/me"), 200)


class OperatorTokens(Case):
    def token(self, scopes, label):
        body = {"name": self.world.id(label), "scopes": scopes, "ttl_hours": 1}
        return self.world.admin("POST", "/operator-tokens", body, expect=(201,)).json

    def bearer(self, token, method, path, body=None, headers=None):
        return self.gateway(method, path, token, body, headers)

    @case("AUTH-040", "an admin.read operator token reads admin data without cookies and names itself in /me", BEARER)
    def test_040_read(self):
        made = self.token(["admin.read"], "tok-read")
        self.assertTrue(made["token"].startswith("kko_"))
        me = self.status(self.bearer(made["token"], "GET", "/api/v1/me"), 200).json
        self.assertEqual((me["auth_mode"], me["scopes"]), ("operator_token", ["admin.read"]))
        self.status(self.bearer(made["token"], "GET", f"{ADMIN}/apps"), 200)

    @case("AUTH-041", "an operator token cannot create keys, apps or grants", BEARER)
    def test_041_no_mutation(self):
        token = self.token(["admin.read", "admin.ops"], "tok-mut")["token"]
        app = self.world.shared("chat").app
        who = self.world.user.principal_id
        for path, body in (
            ("/api-keys", {"name": "no", "app_id": app, "principal_id": who}),
            ("/apps", {"id": self.world.id("tok-app"), "display_name": "No"}),
            ("/grants", {"type": "user_app", "principal_id": who, "app_id": app}),
        ):
            self.admin_error(self.bearer(token, "POST", ADMIN + path, body), 403, "forbidden")

    @case("AUTH-042", "metrics need the metrics.scrape scope", BEARER)
    def test_042_metrics_scope(self):
        reader = self.token(["admin.read"], "tok-nometrics")["token"]
        scraper = self.token(["metrics.scrape"], "tok-metrics")["token"]
        self.admin_error(self.bearer(reader, "GET", f"{ADMIN}/metrics"), 403, "forbidden")
        self.status(self.bearer(scraper, "GET", f"{ADMIN}/metrics"), 200)
        self.admin_error(self.bearer(scraper, "GET", f"{ADMIN}/apps"), 403, "forbidden")

    @case("AUTH-043", "a revoked operator token is 401 on the next call", TOKENS)
    def test_043_revoke(self):
        made = self.token(["admin.read"], "tok-revoke")
        self.status(self.bearer(made["token"], "GET", f"{ADMIN}/apps"), 200)
        self.world.admin("POST", f"/operator-tokens/{made['id']}/revoke")
        self.admin_error(self.bearer(made["token"], "GET", f"{ADMIN}/apps"), 401, "unauthenticated")

    @case("AUTH-044", "a session cookie and a bearer token together are refused", SESSION)
    def test_044_both(self):
        token = self.token(["admin.read"], "tok-both")["token"]
        r = self.world.operator.call("GET", "/api/v1/me", headers={"authorization": f"Bearer {token}"})
        self.admin_error(r, 401, "unauthenticated")

    @case("AUTH-045", "operator tokens need at least one scope and are listed without their secret", TOKENS)
    def test_045_create_rules(self):
        r = self.admin("POST", "/operator-tokens", {"name": "none", "scopes": []})
        self.admin_error(r, 422, "validation_failed", "/scopes")
        made = self.token(["admin.read"], "tok-list")
        listed = self.status(self.admin("GET", "/operator-tokens"), 200)
        self.assertIn(made["id"], [t["id"] for t in listed.json["items"]])
        self.assertNotIn(made["token"], listed.text)
