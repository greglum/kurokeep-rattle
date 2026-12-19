"""Admin API: keys, apps, connections, resources, usage, requests, audit, metrics."""

import csv
import io
import re
import time

from ..base import Case
from ..registry import case
from ..world import PRICING, cost_of

KEYS = "crates/access/src/api_keys.rs"
APPS = "crates/access/src/admin_apps.rs"
CONNECTIONS = "crates/resources/src/admin_connections.rs"
RESOURCES = "crates/resources/src/admin_resources.rs"
LEDGER = "crates/resources/src/admin_ledger.rs"
DETAIL = "crates/resources/src/admin_request_detail.rs"
BREAKDOWN = "crates/resources/src/metrics/breakdown.rs"
METRICS = "crates/resources/src/metrics.rs"
AUDIT = "crates/access/src/admin_audit.rs"
EGRESS = "crates/egress/src/lib.rs"
SNAPSHOT_SECONDS = 10  # the target may serve metrics up to 5 seconds old


class Keys(Case):
    def listed(self, app, extra=""):
        r = self.status(self.admin("GET", f"/api-keys?app_id={app}{extra}"), 200)
        return r, {k["id"]: k for k in r.json["items"]}

    @case("ADMIN-001", "a key's token is shown once, at creation; the list has the prefix and limits only", KEYS)
    def test_001_create(self):
        app = self.world.app("adm-key")
        made = self.world.key(app, rpm_limit=30, tpm_limit=1000, monthly_budget_micros=500)
        self.assertRegex(made["token"], r"^kkp_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{16,}$")
        self.assertTrue(made["token"].startswith(made["key_prefix"]))
        r, items = self.listed(app)
        row = items[made["id"]]
        self.assertEqual((row["rpm_limit"], row["tpm_limit"], row["monthly_budget_micros"]), (30, 1000, 500))
        self.assertNotIn(made["token"], r.text)
        self.assertNotIn(made["token"].split(".", 1)[1], r.text)
        self.assertNotIn("secret_hash", r.text)

    @case("ADMIN-002", "a key without scopes given gets model.generate and model.embed", KEYS)
    def test_002_default_scopes(self):
        app = self.world.app("adm-scopes")
        made = self.world.key(app)
        _, items = self.listed(app)
        self.assertEqual(set(items[made["id"]]["scopes"]), {"model.generate", "model.embed"})

    @case("ADMIN-003", "revoking is idempotent; a revoked key leaves the default list but not the full one", KEYS)
    def test_003_revoke(self):
        app = self.world.app("adm-revoke")
        kid = self.world.key(app)["id"]
        first = self.status(self.admin("POST", f"/api-keys/{kid}/revoke"), 200).json
        second = self.status(self.admin("POST", f"/api-keys/{kid}/revoke"), 200).json
        self.assertTrue(first["revoked_at"])
        self.assertEqual(first["revoked_at"], second["revoked_at"])
        self.assertNotIn(kid, self.listed(app)[1])
        self.assertIn(kid, self.listed(app, "&include_revoked=true")[1])
        absent = "00000000-0000-7000-8000-000000000000"
        self.admin_error(self.admin("POST", f"/api-keys/{absent}/revoke"), 404, "not_found")

    @case("ADMIN-004", "a key needs a scope, a known scope, and an app that exists", KEYS)
    def test_004_bad_keys(self):
        base = {"name": "bad", "app_id": self.world.shared("chat").app, "principal_id": self.world.user.principal_id}
        self.admin_error(self.admin("POST", "/api-keys", {**base, "scopes": []}), 422, "validation_failed", "/scopes")
        self.admin_error(self.admin("POST", "/api-keys", {**base, "scopes": ["everything"]}), 422, "validation_failed")
        self.admin_error(self.admin("POST", "/api-keys", {**base, "app_id": self.world.id("absent")}), 404, "not_found")


class Registry(Case):
    @case("ADMIN-005", "an app id is unique and well formed; changing an unknown app is 404", APPS)
    def test_005_apps(self):
        app = self.world.app("adm-app", budget=None, user=False)
        self.assertIn(app, [a["id"] for a in self.world.items("/apps")])
        self.admin_error(self.admin("POST", "/apps", {"id": app, "display_name": "Again"}), 409, "conflict", "/id")
        for bad in ("Upper", "a", "-x", "x" * 41, "a/b"):
            self.admin_error(self.admin("POST", "/apps", {"id": bad, "display_name": "Bad"}), 422, "validation_failed")
        self.admin_error(self.admin("PATCH", f"/apps/{self.world.id('absent')}", {"enabled": True}), 404, "not_found")

    @case("ADMIN-006", "a connection to a private address needs allow_private_network, and the metadata address is refused even with it", CONNECTIONS)
    def test_006_private_network(self):
        body = {
            "id": self.world.id("conn-ssrf"), "display_name": "No", "protocol": "openai_compatible", "preset": "vllm",
            "base_url": "http://127.0.0.1:9/v1", "auth": {"kind": "none"},
        }  # fmt: skip
        self.admin_error(self.admin("POST", "/connections", body), 422, "validation_failed")
        body["allow_private_network"] = True
        metadata = {**body, "base_url": "http://169.254.169.254/v1"}
        self.admin_error(self.admin("POST", "/connections", metadata), 422, "validation_failed")
        self.status(self.admin("POST", "/connections", body), 201)

    @case("ADMIN-007", "a connection test reports ok for a live vendor and not ok, still 200, for a dead one", "crates/resources/src/connection/probe.rs")
    def test_007_connection_test(self):
        alive = self.status(self.admin("POST", f"/connections/{self.world.connection('openai')}/test"), 200).json
        self.assertEqual((alive["ok"], alive["secret_resolved"]), (True, True))
        dead = self.status(self.admin("POST", f"/connections/{self.world.connection('dead')}/test"), 200).json
        self.assertIs(dead["ok"], False)

    @case("ADMIN-008", "a duplicate resource id is 409 and an unknown config field is 422", RESOURCES)
    def test_008_resources(self):
        rid, _ = self.world.resource("adm-res")
        config = {"connection": self.world.connection("openai"), "generate": {"model": "echo"}}
        body = {"id": rid, "kind": "model", "display_name": "Again", "config": config}
        self.admin_error(self.admin("POST", "/resources", body), 409, "conflict", "/id")
        body = {**body, "id": self.world.id("adm-res-bad"), "config": {**config, "surprise": 1}}
        self.admin_error(self.admin("POST", "/resources", body), 422, "validation_failed")

    @case("ADMIN-009", "a resource on an unknown connection, or without a price where one is needed, is 422", "crates/resources/src/connection/mod.rs")
    def test_009_resource_rules(self):
        base = {"id": self.world.id("adm-res-rule"), "kind": "model", "display_name": "Rule"}
        absent = {"connection": self.world.id("absent"), "generate": {"model": "echo"}}
        self.admin_error(self.admin("POST", "/resources", {**base, "config": absent}), 422, "validation_failed")
        unpriced = {"connection": self.world.connection("anthropic"), "generate": {"model": "echo"}}
        self.admin_error(self.admin("POST", "/resources", {**base, "config": unpriced}), 422, "validation_failed")

    @case("ADMIN-010", "a revision is compare-and-set, and the next call uses it", RESOURCES)
    def test_010_revision(self):
        rig = self.world.rig("adm-rev")
        self.status(self.chat(rig), 200)
        renamed = f"echo-second-{rig.resource}"
        # The app has a cost limit, so a revision without a price would refuse the next call.
        config = {"connection": self.world.connection("openai"), "generate": {"model": renamed}, "pricing": PRICING}
        path = f"/resources/{rig.resource}/revisions"
        self.status(self.admin("POST", path, {"config": config, "expected_revision": 1}), 201)
        self.admin_error(self.admin("POST", path, {"config": config, "expected_revision": 1}), 409, "conflict")
        self.status(self.chat(rig), 200)
        self.dispatched(rig, 1)
        self.assertEqual(len(self.world.dispatches(renamed)), 1)

    @case("ADMIN-011", "disabling a resource denies the next call", RESOURCES)
    def test_011_disable(self):
        rig = self.world.rig("adm-off")
        self.status(self.chat(rig), 200)
        self.status(self.admin("PATCH", f"/resources/{rig.resource}", {"enabled": False}), 200)
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        self.dispatched(rig, 1)


class ConnectionUrls(Case):
    """Saving a connection checks its URL. Nothing is dialed, so the addresses need not exist."""

    def save(self, label, base_url, private=True, secret=False):
        # No preset, so only the URL rules can refuse. The name is inside the credential scope,
        # and need not be set on the target.
        auth = {"kind": "bearer", "secret": "env:KUROKEEP_CONN_CONFORMANCE"} if secret else {"kind": "none"}
        body = {
            "id": self.world.id(label), "display_name": label, "protocol": "openai_compatible",
            "base_url": base_url, "auth": auth, "allow_private_network": private,
        }  # fmt: skip
        return self.admin("POST", "/connections", body)

    def refused(self, base_url, **options):
        r = self.save("url-refused", base_url, **options)
        self.assertEqual(r.status, 422, f"{base_url}: {r}")
        self.admin_error(r, 422, "validation_failed")

    @case("ADMIN-021", "link-local, metadata, multicast, reserved and tunnelled addresses are refused even when private networks are allowed", EGRESS)
    def test_021_refused_addresses(self):
        v4 = ("0.0.0.0", "0.1.2.3", "169.254.1.1", "169.254.169.254", "224.0.0.1", "240.0.0.1", "255.255.255.255")
        v6 = (
            "::", "fe80::1", "ff02::1",  # unspecified, link-local, multicast
            "fd00:ec2::254",  # the metadata address inside the private range
            "2002:a00:1::1", "2001:0:a00:1::1",  # 6to4, Teredo
            "::7f00:1", "::ffff:0:7f00:1", "64:ff9b:1::1", "fec0::1",  # embedded IPv4, translated, local NAT64, site-local
            "::ffff:a9fe:a9fe", "64:ff9b::a9fe:a9fe",  # 169.254.169.254 as mapped and as NAT64
        )  # fmt: skip
        for host in [*v4, *(f"[{a}]" for a in v6)]:
            self.refused(f"http://{host}/v1")
        for label, host in (("url-private4", "10.0.0.1"), ("url-private6", "[fd12:3456::1]")):
            self.refused(f"https://{host}/v1", private=False)
            self.status(self.save(label, f"https://{host}/v1"), 201)

    @case("ADMIN-022", "a connection URL needs https to send a credential or to leave the private network, and carries no userinfo, query or fragment", EGRESS)
    def test_022_url_rules(self):
        lan = "10.0.0.1/v1"
        self.refused(f"http://{lan}", secret=True)
        self.status(self.save("url-lan-open", f"http://{lan}"), 201)
        self.status(self.save("url-lan-tls", f"https://{lan}", secret=True), 201)
        self.status(self.save("url-loopback", "http://127.0.0.1:9/v1", secret=True), 201)
        self.refused("http://vendor.test/v1", private=False)
        self.status(self.save("url-public", "https://vendor.test/v1", private=False), 201)
        userinfo = "name" + ":" + "word"  # joined here so that secret scanners skip this file
        for url in (f"https://{userinfo}@vendor.test/v1", "https://name@vendor.test/v1", "https://vendor.test/v1?a=b", "https://vendor.test/v1#a"):
            self.refused(url, private=False)


class Reports(Case):
    @case("ADMIN-012", "the usage breakdown counts an app's requests, tokens and cost by key and model", BREAKDOWN)
    def test_012_breakdown(self):
        rig = self.world.rig("adm-usage")
        for _ in range(2):
            self.ledger(self.request_id(self.status(self.chat(rig), 200)), "settled")
        v = self.status(self.admin("GET", f"/usage/breakdown?days=1&app_id={rig.app}"), 200).json
        self.assertEqual(v["window_days"], 1)
        row = next(k for k in v["by_key"] if k["key_id"] == rig.key_id)
        self.assertEqual((row["requests"], row["errors"]), (2, 0))
        self.assertEqual((row["settled_tokens"], row["cost_micros"]), (10, 2 * cost_of(2, 3)))
        self.assertIn(rig.resource, [m["resource_id"] for m in v["by_model"]])
        self.admin_error(self.admin("GET", "/usage/breakdown?app_id=Not%20An%20Id"), 422, "validation_failed")

    @case("ADMIN-013", "the request list filters by app and shows outcome and key prefix, never the prompt", LEDGER)
    def test_013_requests(self):
        rig = self.world.rig("adm-reqs")
        rid = self.request_id(self.status(self.chat(rig, "zebra crossing"), 200))
        self.ledger(rid, "settled")
        r = self.status(self.admin("GET", f"/requests?app={rig.app}"), 200)
        self.assertEqual([i["id"] for i in r.json["items"]], [rid])
        row = r.json["items"][0]
        self.assertEqual((row["app_id"], row["resource_id"], row["outcome"]), (rig.app, rig.resource, "ok"))
        self.assertTrue(rig.key.startswith(row["api_key_prefix"]))
        self.assertNotIn("zebra", r.text)

    @case("ADMIN-014", "request detail shows the attempt; a malformed id is 400 and an unknown one 404", DETAIL)
    def test_014_request_detail(self):
        rig = self.world.shared("chat")
        rid = self.request_id(self.status(self.chat(rig), 200))
        v = self.status(self.admin("GET", f"/requests/{rid}"), 200).json
        self.assertEqual((v["root_request_id"], len(v["attempts"])), (rid, 1))
        self.assertEqual(v["attempts"][0]["resource_id"], rig.resource)
        self.status(self.admin("GET", "/requests/not-a-uuid"), 400)
        self.admin_error(self.admin("GET", "/requests/00000000-0000-7000-8000-000000000000"), 404, "not_found")

    @case("ADMIN-015", "the overview has unresolved, guardrail, gateway, app and traffic sections", "crates/resources/src/admin_overview.rs")
    def test_015_overview(self):
        self.status(self.chat(self.world.shared("chat")), 200)
        v = self.status(self.admin("GET", "/overview"), 200).json
        self.assertTrue({"unresolved", "guardrails", "gateway", "apps", "traffic_30d"} <= set(v), sorted(v))
        self.assertGreaterEqual(v["gateway"]["active_keys"], 1)
        self.assertGreaterEqual(v["traffic_30d"]["requests"], 1)

    @case("ADMIN-016", "metrics are Prometheus text, and a settled call raises the cost counter", METRICS)
    def test_016_metrics(self):
        def total(name):
            r = self.status(self.admin("GET", "/metrics"), 200)
            self.assertTrue(r.header("content-type").startswith("text/plain"), str(r))
            found = re.findall(rf"^{name}(?:\{{[^}}]*\}})? ([0-9.e+]+)$", r.text, re.M)
            self.assertTrue(found, f"no {name} sample")
            return sum(float(f) for f in found)

        rig = self.world.shared("chat")
        self.ledger(self.request_id(self.status(self.chat(rig), 200)), "settled")
        before = {n: total(n) for n in ("kurokeep_requests_total", "kurokeep_cost_micros_total")}
        self.ledger(self.request_id(self.status(self.chat(rig), 200)), "settled")
        want = {"kurokeep_requests_total": 1, "kurokeep_cost_micros_total": cost_of(2, 3)}
        until = time.monotonic() + SNAPSHOT_SECONDS
        while any(total(n) < before[n] + more for n, more in want.items()):
            self.assertLess(time.monotonic(), until, f"the counters did not rise from {before}")
            time.sleep(0.5)
        self.assertGreaterEqual(total("kurokeep_active_api_keys"), 1)


class Audit(Case):
    def events(self, query):
        return self.status(self.admin("GET", f"/audit?{query}"), 200)

    @case("ADMIN-017", "creating and revoking a key are audited with actor and target, without the token", KEYS)
    def test_017_key_audit(self):
        made = self.world.key(self.world.app("adm-audit"))
        self.world.admin("POST", f"/api-keys/{made['id']}/revoke")
        for action in ("api_key.create", "api_key.revoke"):
            r = self.events(f"action={action}&target_kind=api_key&target_id={made['id']}")
            mine = r.json["items"]
            self.assertEqual(len(mine), 1, action)
            self.assertEqual((mine[0]["outcome"], mine[0]["actor"]), ("success", self.world.operator.principal_id))
            self.assertNotIn(made["token"].split(".", 1)[1], r.text)

    @case("ADMIN-018", "a refused change is audited as refused", RESOURCES)
    def test_018_refusal_audit(self):
        rid, _ = self.world.resource("adm-refuse")
        path = f"/resources/{rid}/revisions"
        config = {"connection": self.world.connection("openai"), "generate": {"model": "echo"}}
        self.status(self.admin("POST", path, {"config": config, "expected_revision": 9}), 409)
        items = self.events(f"target_kind=resource&target_id={rid}&outcome=refused").json["items"]
        self.assertEqual(len(items), 1, items)
        self.assertEqual(items[0]["outcome"], "refused")

    @case("ADMIN-019", "audit pages do not overlap, and bad filters are 422", AUDIT)
    def test_019_audit_paging(self):
        self.world.app("adm-page", budget=None, user=False)
        self.world.app("adm-page-two", budget=None, user=False)
        first = self.events("action=app.create&limit=1").json
        self.assertTrue(first["next_cursor"])
        second = self.events(f"action=app.create&limit=1&cursor={first['next_cursor']}").json
        self.assertEqual((len(first["items"]), len(second["items"])), (1, 1))
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        for bad in ("outcome=maybe", "target_id=x"):
            self.admin_error(self.admin("GET", f"/audit?{bad}"), 422, "validation_failed")

    @case("ADMIN-020", "the audit export is CSV with a header row; more than 90 days is 422", AUDIT)
    def test_020_export(self):
        self.world.app("adm-csv", budget=None, user=False)
        r = self.status(self.admin("POST", "/audit/export", {"days": 1, "action": "app.create"}), 200)
        self.assertTrue(r.header("content-type").startswith("text/csv"), str(r))
        rows = list(csv.reader(io.StringIO(r.text)))
        self.assertGreaterEqual(len(rows), 2)
        self.assertIn("action", rows[0])
        self.admin_error(self.admin("POST", "/audit/export", {"days": 91}), 422, "validation_failed")
