"""Organization tests: creation, joining, isolation, validation."""

import uuid

from tests.conftest import _create_org, _org_headers, _register_and_login


class TestOrganizationCreation:
    def test_create_org(self, client, admin_user):
        _, _, headers = admin_user
        org = _create_org(client, headers, f"myorg-{uuid.uuid4().hex[:6]}")
        assert "id" in org
        assert org["name"].startswith("Test Org")

    def test_create_org_duplicate_code(self, client, admin_user):
        _, _, headers = admin_user
        code = f"dup-{uuid.uuid4().hex[:6]}"
        _create_org(client, headers, code)
        resp = client.post("/api/v1/organizations/", json={
            "name": "Another", "code": code,
        }, headers=headers)
        assert resp.status_code == 409

    def test_create_org_invalid_code(self, client, admin_user):
        _, _, headers = admin_user
        resp = client.post("/api/v1/organizations/", json={
            "name": "Bad Code", "code": "has spaces!",
        }, headers=headers)
        assert resp.status_code == 422

    def test_create_org_unauthenticated(self, client):
        resp = client.post("/api/v1/organizations/", json={
            "name": "No Auth", "code": "noauth",
        })
        assert resp.status_code in (401, 403)


class TestOrganizationJoin:
    def test_join_org(self, client, admin_org):
        org, _ = admin_org
        user_data, _, headers = _register_and_login(
            client, f"joiner_{uuid.uuid4().hex[:6]}")
        resp = client.post("/api/v1/organizations/join", json={
            "organization_id": org["id"],
        }, headers=headers)
        assert resp.status_code == 200

    def test_join_org_twice(self, client, admin_org):
        org, _ = admin_org
        _, _, headers = _register_and_login(
            client, f"twice_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=headers)
        resp = client.post("/api/v1/organizations/join",
                           json={"organization_id": org["id"]}, headers=headers)
        assert resp.status_code == 409

    def test_join_nonexistent_org(self, client, admin_user):
        _, _, headers = admin_user
        resp = client.post("/api/v1/organizations/join", json={
            "organization_id": str(uuid.uuid4()),
        }, headers=headers)
        assert resp.status_code == 404


class TestOrganizationIsolation:
    def test_user_cannot_access_other_org(self, client, admin_org):
        """A user in org A cannot use org B's X-Organization-Id."""
        org_a, _ = admin_org

        # Create user in a different org
        user_b_data, _, user_b_headers = _register_and_login(
            client, f"orgb_{uuid.uuid4().hex[:6]}")
        org_b = _create_org(client, user_b_headers, f"orgb-{uuid.uuid4().hex[:6]}")

        # user_b tries to access org_a endpoints
        oh = _org_headers(user_b_headers, org_a["id"])
        resp = client.get("/api/v1/roles/me", headers=oh)
        assert resp.status_code == 403

    def test_invalid_org_id_header(self, client, admin_user):
        _, _, headers = admin_user
        resp = client.get("/api/v1/roles/me",
                          headers={**headers, "X-Organization-Id": "not-a-uuid"})
        assert resp.status_code == 400

    def test_list_my_orgs(self, client, admin_org):
        org, admin_oh = admin_org
        # admin_oh contains both auth + org headers; strip org for this call
        auth_only = {"Authorization": admin_oh["Authorization"]}
        resp = client.get("/api/v1/organizations/", headers=auth_only)
        assert resp.status_code == 200
        codes = [o["code"] for o in resp.json()]
        assert org["code"] in codes
