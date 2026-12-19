"""Grants: every link in the chain is needed, and revoking one takes effect on the next call."""

from ..base import Case
from ..registry import case

GRANTS = "crates/access/src/admin_grants.rs"
SPEC = "crates/access/src/grant_spec.rs"
AUTHZ = "crates/kernel/src/authz.rs"
GROUPS = "crates/access/src/admin_groups.rs"


class Grants(Case):
    def rig_without(self, label, *missing):
        """A rig, minus the named grants. Returns (rig, every grant body by type)."""
        rig = self.world.rig(label)
        bodies = self.bodies(rig)
        for kind in missing:
            self.world.admin("DELETE", "/grants", bodies[kind])
        return rig, bodies

    def bodies(self, rig):
        who, op = self.world.user.principal_id, "model.generate"
        return {
            "user_app": {"type": "user_app", "principal_id": who, "app_id": rig.app},
            "app_resource": {"type": "app_resource", "app_id": rig.app, "resource_id": rig.resource, "operation": op},
            "user_resource": {"type": "user_resource", "principal_id": who, "resource_id": rig.resource, "operation": op},
        }

    def needs(self, kind, label):
        rig, bodies = self.rig_without(label, kind)
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        self.dispatched(rig, 0)
        self.world.grant(**bodies[kind])
        self.status(self.chat(rig), 200)

    @case("GRANT-001", "a call without the person's app grant is 403 and works once granted", AUTHZ)
    def test_001_user_app(self):
        self.needs("user_app", "grant-ua")

    @case("GRANT-002", "a call without the app's resource grant is 403 and works once granted", AUTHZ)
    def test_002_app_resource(self):
        self.needs("app_resource", "grant-ar")

    @case("GRANT-003", "a call without the person's resource grant is 403 and works once granted", AUTHZ)
    def test_003_user_resource(self):
        self.needs("user_resource", "grant-ur")

    @case("GRANT-004", "deleting a grant denies the very next call of a key that was working", GRANTS)
    def test_004_revoke(self):
        rig = self.world.rig("grant-revoke")
        self.status(self.chat(rig), 200)
        self.world.admin("DELETE", "/grants", self.bodies(rig)["user_resource"])
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        self.dispatched(rig, 1)

    @case("GRANT-005", "creating a grant is 201 the first time and 200 with created false after that", GRANTS)
    def test_005_create_twice(self):
        app = self.world.app("grant-twice", user=False)
        body = {"type": "user_app", "principal_id": self.world.user.principal_id, "app_id": app}
        self.assertIs(self.status(self.admin("POST", "/grants", body), 201).json["created"], True)
        self.assertIs(self.status(self.admin("POST", "/grants", body), 200).json["created"], False)

    @case("GRANT-006", "deleting a grant is 204, and 404 when it does not exist", GRANTS)
    def test_006_delete_twice(self):
        app = self.world.app("grant-del")
        body = {"type": "user_app", "principal_id": self.world.user.principal_id, "app_id": app}
        self.status(self.admin("DELETE", "/grants", body), 204)
        self.admin_error(self.admin("DELETE", "/grants", body), 404, "not_found")

    @case("GRANT-007", "a grant with a field its type does not use, or an unknown operation, is 422", SPEC)
    def test_007_bad_body(self):
        rig = self.world.shared("chat")
        good = self.bodies(rig)
        self.admin_error(self.admin("POST", "/grants", {**good["user_app"], "resource_id": rig.resource}), 422, "validation_failed")
        self.admin_error(self.admin("POST", "/grants", {**good["app_resource"], "operation": "model.fly"}), 422, "validation_failed")
        self.admin_error(self.admin("POST", "/grants", {"type": "everything"}), 422, "validation_failed")

    @case("GRANT-008", "a grant on a resource that does not exist is 404", GRANTS)
    def test_008_unknown_target(self):
        body = {**self.bodies(self.world.shared("chat"))["app_resource"], "resource_id": self.world.id("absent")}
        self.admin_error(self.admin("POST", "/grants", body), 404, "not_found")

    @case("GRANT-009", "grants are listed by type", GRANTS)
    def test_009_list(self):
        rig = self.world.rig("grant-list")
        listed = self.world.items("/grants?type=app_resource")
        self.assertIn((rig.app, rig.resource), [(g["app_id"], g["resource_id"]) for g in listed])
        self.admin_error(self.admin("GET", "/grants?type=nonsense"), 422, "validation_failed")

    @case("GRANT-010", "app and resource access through a group works and ends with the membership", GROUPS)
    def test_010_group(self):
        w = self.world
        who = w.user.principal_id
        rig, _ = self.rig_without("grant-group", "user_app", "user_resource")
        group = w.id("grant-team")
        w.admin("POST", "/groups", {"id": group, "display_name": "Team"})
        w.grant(type="group_app", group_id=group, app_id=rig.app)
        w.grant(type="group_resource", group_id=group, resource_id=rig.resource, operation="model.generate")
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        w.admin("POST", f"/groups/{group}/members", {"principal_id": who})
        self.status(self.chat(rig), 200)
        w.admin("DELETE", f"/groups/{group}/members/{who}")
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        self.dispatched(rig, 1)

    @case("GRANT-011", "a grant for one operation is created but does not allow another", AUTHZ)
    def test_011_operation(self):
        rig, _ = self.rig_without("grant-op", "app_resource")
        # A grant is checked against the resource's kind only, so an embed grant on a model is accepted.
        body = {"type": "app_resource", "app_id": rig.app, "resource_id": rig.resource, "operation": "model.embed"}
        self.status(self.admin("POST", "/grants", body), 201)
        self.openai_error(self.chat(rig), 403, kind="permission_error")
        self.dispatched(rig, 0)

    @case("GRANT-012", "mcp.call cannot be granted on a model resource, to an app, a person or a group", SPEC)
    def test_012_mcp_call(self):
        w = self.world
        app, group = w.app("grant-mcp", user=False), w.id("grant-mcp-team")
        rid, _ = w.resource("grant-mcp-r")
        w.admin("POST", "/groups", {"id": group, "display_name": "Team"})
        for body in (
            {"type": "app_resource", "app_id": app},
            {"type": "user_resource", "principal_id": w.user.principal_id},
            {"type": "group_resource", "group_id": group},
        ):
            body["resource_id"] = rid
            refused = self.admin("POST", "/grants", {**body, "operation": "mcp.call"})
            self.admin_error(refused, 422, "validation_failed")
            self.status(self.admin("POST", "/grants", {**body, "operation": "model.generate"}), 201)
