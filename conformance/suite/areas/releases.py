"""Release hosting: stage, activate with compare-and-set, roll back, retire, serve."""

import gzip
import hashlib
import io
import json
import tarfile
import urllib.parse

from .. import wire
from ..base import Case
from ..registry import case
from ..session import cookie_parts

ADMIN = "crates/releases/src/admin.rs"
UPLOAD = "crates/releases/src/upload.rs"
STAGE = "crates/releases/src/stage.rs"
MANIFEST = "crates/releases/src/manifest.rs"
ARCHIVE = "crates/releases/src/archive.rs"
SERVE = "crates/releases/src/app_origin.rs"
ROUTING = "crates/releases/src/routing.rs"
FILES = "crates/releases/src/files.rs"
PREVIEW = "crates/releases/src/preview.rs"
E2E = "scripts/e2e/checks_releases.py"

# Fetch Metadata a browser sends: (site, mode, destination).
NEW_TAB = ("none", "navigate", "document")
FRAME = ("cross-site", "navigate", "iframe")
OWN_SCRIPT = ("same-origin", "no-cors", "script")


def archive(app, release, content, changes=None, extra=()):
    """A deterministic .tar.gz: manifest.json first, then the files. `changes` replace manifest fields."""
    manifest = {
        "schema": 1,
        "app": app,
        "release": release,
        "base": f"/_r/{release}/",
        "entry": "index.html",
        "files": {n: {"sha256": hashlib.sha256(d).hexdigest(), "size": len(d)} for n, d in content.items()},
        "routing": {},
        "stable_paths": [],
        "cache": [],
        "cross_origin_resource": [],
        **(changes or {}),
    }
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for name, data in [("manifest.json", json.dumps(manifest).encode()), *content.items(), *extra]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), mtime=0)


def site(label):
    """A two file site whose content names the release."""
    return {
        "index.html": f"<!doctype html><title>{label}</title><h1>{label}</h1>".encode(),
        "app.js": f'console.log("{label}");'.encode(),
    }


class Hosting(Case):
    def release(self, label):
        return f"rel-{label}-{self.world.run}"

    def upload(self, app, data, session=None):
        s = session or self.world.operator
        return s.call("POST", f"/api/v1/admin/apps/{app}/releases", data, {"content-type": "application/gzip"})

    def stage(self, app, label, changes=None):
        rel = self.release(label)
        self.status(self.upload(app, archive(app, rel, site(label), changes)), 201)
        return rel

    def head(self, app):
        v = self.status(self.admin("GET", f"/apps/{app}/releases?limit=200"), 200).json
        return v

    def activate(self, app, release, version):
        return self.admin("POST", f"/apps/{app}/activate", {"release": release, "expected_version": version})

    def go_live(self, app, release):
        self.status(self.activate(app, release, self.head(app)["release_version"]), 200)

    def open_site(self, path, headers=None):
        """A browser request to the app origin without a session."""
        return wire.send(self.config.address, "GET", self.config.app + path, headers, timeout=self.config.timeout)

    def public_site(self):
        """Make the site app public for this case; it is protected again afterwards."""
        app = self.world.site_app()
        self.world.admin("PATCH", f"/apps/{app}", {"asset_visibility": "public"})
        self.addCleanup(self.world.admin, "PATCH", f"/apps/{app}", {"asset_visibility": "protected"})
        return app


class Releases(Hosting):
    @case("REL-001", "a valid archive is stored as validated and is not live", UPLOAD)
    def test_001_stage(self):
        app, rel = self.world.app("rel-stage", user=False), self.release("stage")
        data = archive(app, rel, site("stage"))
        v = self.status(self.upload(app, data), 201).json
        self.assertEqual((v["app"], v["release"], v["state"], v["file_count"]), (app, rel, "validated", 2))
        self.assertEqual(v["archive_sha256"], hashlib.sha256(data).hexdigest())
        head = self.head(app)
        self.assertIsNone(head["active_release"])
        self.assertEqual([(i["release"], i["active"]) for i in head["items"]], [(rel, False)])

    @case("REL-002", "a file whose digest does not match the manifest is refused, recorded as rejected, and cannot go live", E2E)
    def test_002_tampered(self):
        app, rel = self.world.app("rel-tamper", user=False), self.release("tamper")
        files = {"index.html": b"tampered\n"}
        bad = {"index.html": {"sha256": "0" * 64, "size": 9}}
        self.admin_error(self.upload(app, archive(app, rel, files, {"files": bad})), 422, "validation_failed")
        self.assertEqual([i["state"] for i in self.head(app)["items"]], ["rejected"])
        self.admin_error(self.activate(app, rel, 0), 404, "not_found")

    @case("REL-003", "a manifest for another app, a wrong base or a missing entry is refused", MANIFEST)
    def test_003_bad_manifest(self):
        app = self.world.app("rel-manifest", user=False)
        changes = ({"app": "another-app"}, {"base": "/elsewhere/"}, {"entry": "absent.html"}, {"schema": 99})
        for n, change in enumerate(changes):
            r = self.upload(app, archive(app, self.release(f"manifest-{n}"), site("x"), change))
            self.admin_error(r, 422, "validation_failed")

    @case("REL-004", "path traversal and files the manifest does not list are refused", ARCHIVE)
    def test_004_bad_paths(self):
        app, rel = self.world.app("rel-paths", user=False), self.release("paths")
        self.admin_error(self.upload(app, archive(app, rel, {**site("x"), "../evil.txt": b"x"})), 422, "validation_failed")
        self.admin_error(self.upload(app, archive(app, rel, {**site("x"), "/evil.txt": b"x"})), 422, "validation_failed")
        self.admin_error(self.upload(app, archive(app, rel, site("x"), extra=[("unlisted.txt", b"x")])), 422, "validation_failed")

    @case("REL-005", "bytes that are not an archive are refused", ARCHIVE)
    def test_005_not_an_archive(self):
        app = self.world.app("rel-junk", user=False)
        self.admin_error(self.upload(app, b"this is not a tar file" * 50), 422, "validation_failed")

    @case("REL-006", "a release id can be used once per app", STAGE)
    def test_006_duplicate(self):
        app = self.world.app("rel-dup", user=False)
        rel = self.stage(app, "dup")
        self.admin_error(self.upload(app, archive(app, rel, site("other"))), 409, "conflict")

    @case("REL-007", "activation is compare-and-set: it raises the version, and a stale version is 409", ADMIN)
    def test_007_activate(self):
        app = self.world.app("rel-cas", user=False)
        one, two = self.stage(app, "cas-one"), self.stage(app, "cas-two")
        v = self.status(self.activate(app, one, 0), 200).json
        self.assertEqual((v["app"], v["active_release"], v["release_version"]), (app, one, 1))
        self.admin_error(self.activate(app, two, 0), 409, "conflict")
        head = self.head(app)
        self.assertEqual((head["active_release"], head["release_version"]), (one, 1))
        self.assertEqual(self.status(self.activate(app, two, 1), 200).json["release_version"], 2)

    @case("REL-008", "rollback is activating the older release, and the version still goes up", ADMIN)
    def test_008_rollback(self):
        app = self.world.app("rel-back", user=False)
        one, two = self.stage(app, "back-one"), self.stage(app, "back-two")
        for version, rel in enumerate((one, two, one)):
            self.assertEqual(self.status(self.activate(app, rel, version), 200).json["release_version"], version + 1)
        self.assertEqual([i["release"] for i in self.head(app)["items"] if i["active"]], [one])

    @case("REL-009", "an unknown release cannot be activated: 404", ADMIN)
    def test_009_unknown(self):
        app = self.world.app("rel-unknown", user=False)
        self.admin_error(self.activate(app, "never-uploaded", 0), 404, "not_found")

    @case("REL-010", "the active release cannot be retired; a retired one cannot be activated", ADMIN)
    def test_010_retire(self):
        app = self.world.app("rel-retire", user=False)
        one, two = self.stage(app, "ret-one"), self.stage(app, "ret-two")
        self.status(self.activate(app, one, 0), 200)
        retire = f"/apps/{app}/releases/{{}}/retire"
        self.admin_error(self.admin("POST", retire.format(one)), 409, "conflict")
        self.assertEqual(self.status(self.admin("POST", retire.format(two)), 200).json["state"], "retired")
        self.admin_error(self.activate(app, two, 1), 422, "validation_failed")

    @case("REL-011", "only a publisher of the app may upload and activate", UPLOAD)
    def test_011_publisher(self):
        w = self.world
        app, rel = w.app("rel-pub", user=False), self.release("pub")
        data = archive(app, rel, site("pub"))
        self.admin_error(self.upload(app, data, w.user), 403, "forbidden")
        w.grant(type="publisher", principal_id=w.user.principal_id, app_id=app)
        self.status(self.upload(app, data, w.user), 201)
        path = f"/api/v1/admin/apps/{app}/activate"
        self.status(w.user.call("POST", path, {"release": rel, "expected_version": 0}), 200)
        other = w.app("rel-pub-other", user=False)
        self.admin_error(self.upload(other, archive(other, rel, site("pub")), w.user), 403, "forbidden")

    @case("REL-012", "upload and activation are audited, refusals included", ADMIN)
    def test_012_audit(self):
        app = self.world.app("rel-audit", user=False)
        rel = self.stage(app, "audit")
        self.status(self.activate(app, rel, 5), 409)
        self.status(self.activate(app, rel, 0), 200)
        items = self.status(self.admin("GET", f"/audit?target_kind=app&target_id={app}&limit=50"), 200).json["items"]
        seen = [(e["action"], e["outcome"]) for e in items]
        for want in (("upload", "success"), ("activate", "refused"), ("activate", "success")):
            self.assertIn((f"release.{want[0]}", want[1]), seen)

    @case("REL-013", "the app origin serves the active release, and activation and rollback switch it at once", E2E)
    def test_013_serve(self):
        app = self.public_site()
        one, two = self.stage(app, "live-one"), self.stage(app, "live-two")
        for rel, label in ((one, "live-one"), (two, "live-two"), (one, "live-one")):
            self.go_live(app, rel)
            r = self.status(self.open_site("/"), 200)
            self.assertEqual(r.header("x-mw-release"), f"{app}@{rel}")
            self.assertEqual(r.body, site(label)["index.html"])
            self.assertTrue(r.header("content-type").startswith("text/html"))

    @case("REL-014", "release-pinned files keep serving after a later activation and are immutable", SERVE)
    def test_014_pinned(self):
        app = self.public_site()
        one, two = self.stage(app, "pin-one"), self.stage(app, "pin-two")
        self.go_live(app, one)
        self.go_live(app, two)
        r = self.status(self.open_site(f"/_r/{one}/app.js"), 200)
        self.assertEqual(r.body, site("pin-one")["app.js"])
        self.assertIn("immutable", r.header("cache-control"))
        self.assertIn("javascript", r.header("content-type"))

    @case("REL-015", "a staged release that was never activated is not served on the app origin", SERVE)
    def test_015_staged_not_served(self):
        app = self.public_site()
        self.go_live(app, self.stage(app, "seen"))
        hidden = self.stage(app, "hidden")
        self.status(self.open_site(f"/_r/{hidden}/app.js"), 404)

    @case("REL-016", "files are served only under their release or a listed stable path; traversal, the manifest and unknown files are 404", ROUTING)
    def test_016_missing(self):
        app = self.public_site()
        rel = self.stage(app, "miss")
        self.go_live(app, rel)
        pin = f"/_r/{rel}"
        self.status(self.open_site(f"{pin}/app.js"), 200)
        paths = (
            "/app.js", "/manifest.json", "/%2e%2e/%2e%2e/etc/passwd",
            f"{pin}/absent.js", f"{pin}/manifest.json", f"{pin}/../../manifest.json",
        )  # fmt: skip
        for path in paths:
            r = self.open_site(path)
            self.assertEqual(r.status, 404, f"{path}: {r}")

    @case("REL-017", "with spa_fallback an extensionless path serves the entry; a missing asset is still 404", ROUTING)
    def test_017_spa(self):
        app = self.public_site()
        rel = self.stage(app, "spa", {"routing": {"spa_fallback": "index.html"}})
        self.go_live(app, rel)
        self.assertEqual(self.status(self.open_site("/deep/link"), 200).body, site("spa")["index.html"])
        self.status(self.open_site("/deep/absent.js"), 404)

    @case("REL-018", "a listed stable path is served at the root, and a repeat request with its ETag is 304 without a body", FILES)
    def test_018_etag(self):
        app = self.public_site()
        rel = self.stage(app, "etag", {"stable_paths": ["app.js"]})
        self.go_live(app, rel)
        etag = self.status(self.open_site("/app.js"), 200).header("etag")
        self.assertTrue(etag)
        r = self.status(self.open_site("/app.js", {"if-none-match": etag}), 304)
        self.assertEqual(r.body, b"")

    @case("REL-019", "a protected app sends documents to sign-in, answers 401 to other requests, and serves people with access", SERVE)
    def test_019_protected(self):
        app = self.world.site_app()
        rel = self.stage(app, "guarded")
        self.go_live(app, rel)
        page = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
        r = self.status(self.open_site("/", page), 302, 303)
        self.assertTrue(r.header("location").startswith("/_mw/auth/login?return_to="), str(r))
        self.status(self.open_site(f"/_r/{rel}/app.js", {"accept": "*/*"}), 401)
        inside = self.status(self.world.app_session("user").call("GET", "/"), 200)
        self.assertEqual(inside.header("x-mw-release"), f"{app}@{rel}")

    @case("REL-020", "a protected app refuses subresource requests from another site or a sibling, even with a session", SERVE)
    def test_020_fetch_site(self):
        app = self.world.site_app()
        rel = self.stage(app, "fetchsite")
        self.go_live(app, rel)
        me, script = self.world.app_session("user"), f"/_r/{rel}/app.js"
        for site, mode, path, status in (
            ("same-origin", "no-cors", script, 200),
            ("same-site", "no-cors", script, 403),
            ("cross-site", "no-cors", script, 403),
            ("cross-site", "cors", script, 403),
            ("same-site", "navigate", "/", 200),
            (None, None, script, 200),
        ):
            r = me.call("GET", path, headers={"sec-fetch-site": site, "sec-fetch-mode": mode})
            self.assertEqual(r.status, status, f"{site} {mode} {path}: {r}")
            self.assertEqual(b"fetchsite" in r.body, status == 200, f"{site} {mode} {path}")


class Previews(Hosting):
    """Operator previews: a one-time link to a host of its own, then a cookie for that host."""

    def staged(self, label):
        app = self.world.app(f"prev-{label}", user=False)
        return app, self.stage(app, label)

    def link(self, app, rel):
        return self.status(self.admin("POST", "/previews", {"app": app, "release": rel}), 201).json["url"]

    def visit(self, url, fetch=NEW_TAB, cookie=None):
        """One browser request. `fetch` is its Fetch Metadata, or None to send none."""
        headers = dict(zip(("sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest"), fetch or (), strict=False))
        if cookie:
            headers["cookie"] = cookie
        return wire.send(self.config.address, "GET", url, headers, timeout=self.config.timeout)

    def enter(self, url, fetch=NEW_TAB):
        """Open a link. Returns (the preview's origin, cookie pair, cookie name, cookie attributes)."""
        r = self.status(self.visit(url, fetch), 302)
        self.assertEqual(r.header("location"), "/")
        self.assertEqual(len(r.all("set-cookie")), 1, str(r))
        name, value, flags = cookie_parts(r.all("set-cookie")[0])
        self.assertRegex(value, r"^[0-9a-f]{64}$")
        return url.split("/_preview/")[0], f"{name}={value}", name, flags

    @case("REL-021", "an operator gets a 60 second preview link on a host derived from its token; others get none", PREVIEW)
    def test_021_preview_link(self):
        app, rel = self.staged("link")
        body = {"app": app, "release": rel}
        made = self.status(self.admin("POST", "/previews", body), 201).json
        self.assertEqual(made["expires_in"], 60)
        token = made["url"].rpartition("/")[2]
        self.assertRegex(token, r"^[0-9a-f]{64}$")
        hashed = hashlib.sha256(token.encode()).hexdigest()
        label = hashlib.sha256(f"preview-label:{hashed}".encode()).hexdigest()[:32]
        base = urllib.parse.urlsplit(self.config.preview)
        self.assertEqual(made["url"], f"{base.scheme}://pv-{label}.{base.netloc}/_preview/{token}")
        self.admin_error(self.world.user.call("POST", "/api/v1/admin/previews", body), 403, "forbidden")
        self.admin_error(self.gateway("POST", "/api/v1/admin/previews", None, body), 401, "unauthenticated")
        absent = {"app": app, "release": "never-uploaded"}
        self.admin_error(self.admin("POST", "/previews", absent), 404, "not_found")

    @case("REL-022", "a link opened in a tab works once and gives a 30 minute cookie that shows the staged release", PREVIEW)
    def test_022_preview_tab(self):
        app, rel = self.staged("tab")
        url = self.link(app, rel)
        origin, cookie, name, flags = self.enter(url)
        self.assertTrue(name.endswith("mw_preview"), name)
        self.assertIn("httponly", flags)
        self.assertEqual((flags["path"], flags["max-age"], flags["samesite"]), ("/", "1800", "lax"))
        self.assertNotIn("domain", flags)
        self.assertNotIn("partitioned", flags)
        self.status(self.visit(url), 403)
        page = self.status(self.visit(f"{origin}/", cookie=cookie), 200)
        self.assertEqual((page.body, page.header("x-mw-release")), (site("tab")["index.html"], f"{app}@{rel}"))
        self.assertEqual(page.header("cache-control"), "no-store")
        self.assertIn(f"frame-ancestors {self.config.mgmt}", page.header("content-security-policy"))
        self.status(self.visit(f"{origin}/"), 403)
        self.assertIsNone(self.head(app)["active_release"])

    @case("REL-023", "a link opened in a frame gives a partitioned cookie that works in a frame and not in a tab", PREVIEW)
    def test_023_preview_frame(self):
        app, rel = self.staged("frame")
        origin, cookie, name, flags = self.enter(self.link(app, rel), FRAME)
        self.assertTrue(name.endswith("mw_preview_frame"), name)
        self.assertEqual((flags["path"], flags["max-age"], flags["samesite"]), ("/", "1800", "none"))
        self.assertTrue({"httponly", "secure", "partitioned"} <= set(flags), flags)
        self.assertNotIn("domain", flags)
        self.assertEqual(self.status(self.visit(f"{origin}/", FRAME, cookie), 200).body, site("frame")["index.html"])
        self.status(self.visit(f"{origin}/", NEW_TAB, cookie), 403)
        tab_origin, tab_cookie, _, _ = self.enter(self.link(app, rel))
        self.status(self.visit(f"{tab_origin}/", FRAME, tab_cookie), 403)

    @case("REL-024", "a preview link and its cookie work only on their own host, and only from a browser navigation", PREVIEW)
    def test_024_preview_isolation(self):
        app, rel = self.staged("isolate")
        one, two = self.link(app, rel), self.link(app, rel)
        path = urllib.parse.urlsplit(one).path
        other = two.split("/_preview/")[0]
        for wrong in (f"{other}{path}", f"{self.config.preview}{path}"):
            self.status(self.visit(wrong), 403)
        self.status(self.visit(one, None), 403)
        self.status(self.visit(one, OWN_SCRIPT), 403)
        origin, cookie, _, _ = self.enter(one)  # the refusals above did not use the link up
        self.enter(two)
        self.status(self.visit(f"{origin}/", cookie=cookie), 200)
        for wrong in (other, self.config.preview):
            self.status(self.visit(f"{wrong}/", cookie=cookie), 403)
        script = f"{origin}/_r/{rel}/app.js"
        self.assertEqual(self.status(self.visit(script, OWN_SCRIPT, cookie), 200).body, site("isolate")["app.js"])
        for sender in ("same-site", "cross-site"):
            self.status(self.visit(script, (sender, "no-cors", "script"), cookie), 403)

    @case("REL-025", "a preview host serves no platform route, and retiring the release ends its previews", PREVIEW)
    def test_025_preview_end(self):
        app, rel = self.staged("end")
        origin, cookie, _, _ = self.enter(self.link(app, rel))
        unused = self.link(app, rel)
        self.status(self.visit(f"{origin}/", cookie=cookie), 200)
        self.status(self.visit(f"{origin}/_mw/api/v1/app", cookie=cookie), 404)
        self.world.admin("POST", f"/apps/{app}/releases/{rel}/retire")
        self.status(self.visit(f"{origin}/", cookie=cookie), 403)
        self.admin_error(self.admin("POST", "/previews", {"app": app, "release": rel}), 404, "not_found")
        # A link made before still opens, but the cookie it gives shows nothing.
        late, late_cookie, _, _ = self.enter(unused)
        self.status(self.visit(f"{late}/", cookie=late_cookie), 403)
