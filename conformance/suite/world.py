"""What cases need on the target, created once per run through the public API.

Every id carries the run id, so runs do not collide and nothing needs cleaning up first. Each
fixture is built on first use. A failed build is remembered and raised again for every case that
needs it, so those cases end as errors and the target is not asked again.
"""

import hashlib
import json
import urllib.parse
from dataclasses import dataclass

from . import config as settings
from . import wire
from .session import SetupFailed, sign_in

INPUT_MICROS = 1  # per token; the pricing below makes every cost a whole number
OUTPUT_MICROS = 2
PRICING = {
    "input_micros_per_mtok": INPUT_MICROS * 1_000_000,
    "output_micros_per_mtok": OUTPUT_MICROS * 1_000_000,
}
AMPLE = {"token_limit": 10_000_000, "cost_limit_micros": 1_000_000_000, "max_concurrent": 100}
ADMIN = "/api/v1/admin"


def cost_of(prompt_tokens, completion_tokens):
    return prompt_tokens * INPUT_MICROS + completion_tokens * OUTPUT_MICROS


@dataclass
class Rig:
    """An app, a model resource behind it, and a key that may call it."""

    app: str
    resource: str
    vendor_model: str  # unique per rig, so the double's recorder can count its dispatches
    key: str
    key_id: str
    connection: str


class World:
    def __init__(self, config):
        self.config = config
        self.run = config.run_id
        self._made = {}

    def once(self, name, build):
        if name not in self._made:
            try:
                self._made[name] = (build(), None)
            except Exception as e:
                self._made[name] = (None, f"{type(e).__name__}: {e}")
        value, failure = self._made[name]
        if failure:
            raise SetupFailed(f"{name}: {failure}")
        return value

    def forget(self, *names):
        """Drop fixtures a case has ended on the target, so the next use builds them again."""
        for name in names:
            self._made.pop(name, None)

    def id(self, label):
        """An id of at most 40 characters that is unique to this run and label."""
        name = f"cf-{label}-{self.run}"
        if len(name) > 40:
            short = hashlib.sha256(label.encode()).hexdigest()[:6]
            name = f"cf-{label[: 40 - len(self.run) - 11]}-{short}-{self.run}"
        return name

    # Sessions.
    @property
    def operator(self):
        return self.once("operator session", lambda: self._console(self.config.operator))

    @property
    def user(self):
        """The subject keys are issued to. Has no operator rights."""
        return self.once("user session", lambda: self._console(self.config.user))

    @property
    def other_user(self):
        return self.once("second user session", lambda: self._console(self.config.other_user))

    def _console(self, subject):
        s = sign_in(self.config, self.config.mgmt, subject)
        me = s.call("GET", "/api/v1/me")
        if me.status != 200:
            raise SetupFailed(f"{subject} cannot read /api/v1/me: {me}")
        s.csrf = me.json["csrf_token"]
        s.principal_id = me.json["principal"]["id"]
        return s

    def app_session(self, subject_name):
        """A session on the application origin for "user" or "other_user", with access granted."""

        def build():
            person = getattr(self, subject_name)
            self.site_app()
            self.grant(type="user_app", principal_id=person.principal_id, app_id=self.config.app_id)
            s = sign_in(self.config, self.config.app, getattr(self.config, subject_name), "/_mw")
            info = s.call("GET", "/_mw/api/v1/app")
            if info.status != 200:
                raise SetupFailed(f"{subject_name} cannot read the app: {info}")
            s.csrf = info.json["csrf_token"]
            s.principal_id = person.principal_id
            return s

        return self.once(f"app session of {subject_name}", build)

    # Admin API.
    def admin(self, method, path, body=None, expect=(200, 201, 204)):
        """An operator call that must succeed for the case to make sense."""
        r = self.operator.call(method, ADMIN + path, body)
        if r.status not in expect:
            raise SetupFailed(str(r))
        return r

    def items(self, path):
        """Every item of an admin list, page after page. One page misses rows on a busy target."""
        found, cursor = [], ""
        while True:
            page = self.admin("GET", f"{path}{'&' if '?' in path else '?'}limit=200{cursor}").json
            found += page["items"]
            if not page.get("next_cursor"):
                return found
            if cursor == (cursor := f"&cursor={urllib.parse.quote(str(page['next_cursor']), safe='')}"):
                raise SetupFailed(f"{path} answers the same next_cursor twice")

    def grant(self, **body):
        self.admin("POST", "/grants", body)

    def site_app(self):
        """The app bound to the application origin. It may exist already; its policy is set."""

        def build():
            app, fields = self.config.app_id, {"display_name": "Conformance site", "store_threads": True}
            self.admin("POST", "/apps", {"id": app, **fields, "asset_visibility": "protected"}, expect=(201, 409))
            self.admin("PATCH", f"/apps/{app}", {**fields, "asset_visibility": "protected"})
            self.admin("PUT", f"/budgets/{app}", AMPLE)
            return app

        return self.once("site app", build)

    def app(self, label, budget=AMPLE, user=True, **fields):
        app = self.id(label)
        self.admin("POST", "/apps", {"id": app, "display_name": f"Conformance {label}", **fields})
        if budget:
            self.admin("PUT", f"/budgets/{app}", budget)
        if user:
            self.grant(type="user_app", principal_id=self.user.principal_id, app_id=app)
        return app

    def keep_conversations(self, app, on):
        self.admin("PATCH", f"/apps/{app}", {"store_threads": on})

    def connection(self, kind):
        """Shared connections to the doubles. No case may disable or change them."""
        c = self.config
        made = {
            "openai": {"protocol": "openai_compatible", "preset": "vllm", "base_url": f"{c.openai_seen_by_target}/v1"},
            "plain": {"protocol": "openai_compatible", "base_url": f"{c.openai_seen_by_target}/v1"},
            "anthropic": {"protocol": "anthropic", "base_url": c.anthropic_seen_by_target},
            "dead": {"protocol": "openai_compatible", "preset": "vllm", "base_url": f"{c.dead_url}/v1"},
        }[kind]

        def build():
            cid = self.id(f"conn-{kind}")
            self.new_connection(cid, **made)
            return cid

        return self.once(f"{kind} connection", build)

    def new_connection(self, cid, **fields):
        body = {"id": cid, "display_name": cid, "auth": {"kind": "none"}, "allow_private_network": True, **fields}
        return self.admin("POST", "/connections", body)

    def resource(self, label, connection="openai", model="echo", embed=None, pricing=PRICING, **config):
        """A model resource. Returns (resource id, vendor model name)."""
        rid = self.id(label)
        vendor = f"{model}-{rid}"
        conn = connection if connection.startswith("cf-") else self.connection(connection)
        body = {"connection": conn, "pricing": pricing, **config}
        if embed:
            body["embed"] = {"model": vendor, "version": "1", "dimensions": embed}
        else:
            body["generate"] = {"model": vendor}
        self.admin("POST", "/resources", {"id": rid, "kind": "model", "display_name": label, "config": body})
        return rid, vendor

    def allow(self, app, resource, operation="model.generate", principal=None):
        self.grant(type="app_resource", app_id=app, resource_id=resource, operation=operation)
        who = principal or self.user.principal_id
        self.grant(type="user_resource", principal_id=who, resource_id=resource, operation=operation)

    def key(self, app, principal=None, name="conformance", **fields):
        """A new key. Returns the 201 body, with the one-time `token`."""
        body = {"name": name, "app_id": app, "principal_id": principal or self.user.principal_id, **fields}
        return self.admin("POST", "/api-keys", body, expect=(201,)).json

    def rig(self, label, *, app=None, budget=AMPLE, key=None, app_fields=None, **resource):
        """A private app, resource and key for one case."""
        app = app or self.app(f"{label}-a", budget, **(app_fields or {}))
        rid, vendor = self.resource(f"{label}-r", **resource)
        self.allow(app, rid, "model.embed" if resource.get("embed") else "model.generate")
        made = self.key(app, **(key or {}))
        return Rig(app, rid, vendor, made["token"], made["id"], resource.get("connection", "openai"))

    def shared(self, kind="chat"):
        """Rigs for cases that only read or validate and leave no state another case reads."""
        options = {
            "chat": {},
            "plain": {"connection": "plain"},
            "anthropic": {"connection": "anthropic"},
            "embed": {"embed": 64, "model": "embed"},
        }[kind]
        return self.once(f"shared {kind} rig", lambda: self.rig(f"shared-{kind}", **options))

    # Evidence.
    def dispatches(self, rig_or_model, double="openai"):
        """Requests the vendor double received for one model name."""
        model = getattr(rig_or_model, "vendor_model", rig_or_model)
        if getattr(rig_or_model, "connection", None) == "anthropic":
            double = "anthropic"
        base = getattr(self.config, f"{double}_seen_by_suite")
        host, _, port = base.removeprefix("http://").partition(":")
        r = wire.send((host, int(port or 80)), "GET", f"{base}/_double/requests?model={model}", timeout=5)
        if r.status != 200:
            raise SetupFailed(f"the double's recorder did not answer: {r}")
        return json.loads(r.body)["items"]

    def usage(self, app):
        """The one usage row of an app, or None before its first call."""
        items = self.admin("GET", f"/usage?app={app}").json["items"]
        return next((i for i in items if i["app_id"] == app), None)

    def attempts(self, request_id):
        return self.admin("GET", f"/requests/{request_id}").json["attempts"]


_world = None


def current():
    global _world
    if _world is None:
        _world = World(settings.load())
    return _world
