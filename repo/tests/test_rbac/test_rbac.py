"""RBAC tests: role assignment, permission checks, forbidden access."""

import uuid

from tests.conftest import _org_headers, _register_and_login


class TestRoleAssignment:
    def test_admin_can_assign_role(self, client, admin_org):
        org, admin_oh = admin_org
        user_data, _, headers = _register_and_login(
            client, f"assignee_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=headers)
        resp = client.post("/api/v1/roles/assign", json={
            "user_id": user_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        assert resp.status_code == 200

    def test_assign_duplicate_role(self, client, admin_org):
        org, admin_oh = admin_org
        user_data, _, headers = _register_and_login(
            client, f"duprole_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=headers)
        client.post("/api/v1/roles/assign", json={
            "user_id": user_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        resp = client.post("/api/v1/roles/assign", json={
            "user_id": user_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        assert resp.status_code == 409

    def test_assign_nonexistent_role(self, client, admin_org):
        org, admin_oh = admin_org
        user_data, _, headers = _register_and_login(
            client, f"norole_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=headers)
        resp = client.post("/api/v1/roles/assign", json={
            "user_id": user_data["id"], "role_name": "superadmin",
        }, headers=admin_oh)
        assert resp.status_code == 404

    def test_assign_to_non_member(self, client, admin_org):
        _, admin_oh = admin_org
        outsider, _, _ = _register_and_login(
            client, f"outside_{uuid.uuid4().hex[:6]}")
        resp = client.post("/api/v1/roles/assign", json={
            "user_id": outsider["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        assert resp.status_code == 400


class TestRoleRevocation:
    def test_admin_can_revoke_role(self, client, admin_org, reviewer_in_org):
        _, admin_oh = admin_org
        reviewer_data, _ = reviewer_in_org
        resp = client.post("/api/v1/roles/revoke", json={
            "user_id": reviewer_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        assert resp.status_code == 200

    def test_revoke_nonexistent_assignment(self, client, admin_org, regular_user_in_org):
        _, admin_oh = admin_org
        user_data, _ = regular_user_in_org
        resp = client.post("/api/v1/roles/revoke", json={
            "user_id": user_data["id"], "role_name": "auditor",
        }, headers=admin_oh)
        assert resp.status_code == 404


class TestPermissionEnforcement:
    def test_admin_can_read_roles(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/roles/", headers=oh)
        assert resp.status_code == 200
        names = [r["name"] for r in resp.json()]
        assert "admin" in names

    def test_regular_user_cannot_read_roles(self, client, regular_user_in_org):
        """Regular user has no role:read permission."""
        _, oh = regular_user_in_org
        resp = client.get("/api/v1/roles/", headers=oh)
        assert resp.status_code == 403

    def test_regular_user_cannot_assign_roles(self, client, admin_org, regular_user_in_org):
        org, _ = admin_org
        user_data, oh = regular_user_in_org
        resp = client.post("/api/v1/roles/assign", json={
            "user_id": user_data["id"], "role_name": "admin",
        }, headers=oh)
        assert resp.status_code == 403

    def test_reviewer_can_read_roles(self, client, reviewer_in_org):
        _, oh = reviewer_in_org
        resp = client.get("/api/v1/roles/", headers=oh)
        assert resp.status_code == 200

    def test_auditor_can_read_audit_logs(self, client, auditor_in_org):
        _, oh = auditor_in_org
        resp = client.get("/api/v1/audit-logs/", headers=oh)
        assert resp.status_code == 200

    def test_regular_user_cannot_read_audit(self, client, regular_user_in_org):
        _, oh = regular_user_in_org
        resp = client.get("/api/v1/audit-logs/", headers=oh)
        assert resp.status_code == 403

    def test_get_my_roles(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/roles/me", headers=oh)
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_get_permissions(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/roles/permissions", headers=oh)
        assert resp.status_code == 200
        assert len(resp.json()) > 0
