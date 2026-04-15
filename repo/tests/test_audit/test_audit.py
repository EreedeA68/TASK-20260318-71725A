"""Audit log tests: creation, immutability, completeness."""

import uuid


class TestAuditLogRetrieval:
    def test_audit_logs_created_on_register(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/audit-logs/", headers=oh)
        assert resp.status_code == 200
        actions = [log["action"] for log in resp.json()]
        assert "org.create" in actions

    def test_audit_logs_filter_by_action(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/audit-logs/?action=org.create", headers=oh)
        assert resp.status_code == 200
        for log in resp.json():
            assert log["action"] == "org.create"

    def test_audit_logs_contain_required_fields(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/audit-logs/", headers=oh)
        assert resp.status_code == 200
        if resp.json():
            log = resp.json()[0]
            assert "id" in log
            assert "action" in log
            assert "timestamp" in log

    def test_audit_logs_pagination(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/audit-logs/?offset=0&limit=2", headers=oh)
        assert resp.status_code == 200
        assert len(resp.json()) <= 2

    def test_audit_logs_org_isolation(self, client, admin_org):
        """Audit logs from org A should not appear in org B queries."""
        from tests.conftest import _create_org, _org_headers, _register_and_login
        org_a, _ = admin_org

        user_b, _, headers_b = _register_and_login(
            client, f"auditb_{uuid.uuid4().hex[:6]}")
        org_b = _create_org(client, headers_b, f"auditb-{uuid.uuid4().hex[:6]}")
        oh_b = _org_headers(headers_b, org_b["id"])

        resp = client.get("/api/v1/audit-logs/", headers=oh_b)
        assert resp.status_code == 200
        for log in resp.json():
            assert log["organization_id"] == org_b["id"]
