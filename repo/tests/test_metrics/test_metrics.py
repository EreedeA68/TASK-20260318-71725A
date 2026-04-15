"""Metrics tests: snapshot generation, retrieval, summary, isolation."""

import uuid
from datetime import date, timedelta


class TestMetricsSnapshot:
    def test_trigger_snapshot(self, client, admin_org):
        _, oh = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        resp = client.post(
            f"/api/v1/metrics/snapshot?target_date={yesterday}", headers=oh)
        assert resp.status_code == 201
        data = resp.json()
        assert len(data) > 0
        names = [m["metric_name"] for m in data]
        assert "workflow_instance_count" in names
        assert "sla_compliance_rate" in names

    def test_snapshot_idempotent(self, client, admin_org):
        _, oh = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        r1 = client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}",
                         headers=oh).json()
        r2 = client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}",
                         headers=oh).json()
        # Same metrics, but different UUIDs (re-generated)
        assert len(r1) == len(r2)


class TestMetricsRetrieval:
    def test_list_metrics(self, client, admin_org):
        _, oh = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}", headers=oh)
        resp = client.get("/api/v1/metrics/", headers=oh)
        assert resp.status_code == 200

    def test_filter_by_name(self, client, admin_org):
        _, oh = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}", headers=oh)
        resp = client.get(
            "/api/v1/metrics/?metric_name=workflow_instance_count", headers=oh)
        assert resp.status_code == 200
        for m in resp.json():
            assert m["metric_name"] == "workflow_instance_count"

    def test_summary(self, client, admin_org):
        _, oh = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}", headers=oh)
        resp = client.get("/api/v1/metrics/summary", headers=oh)
        assert resp.status_code == 200

    def test_regular_user_can_read_metrics(self, client, regular_user_in_org):
        _, oh = regular_user_in_org
        resp = client.get("/api/v1/metrics/", headers=oh)
        assert resp.status_code == 200


class TestMetricsIsolation:
    def test_metrics_scoped_to_org(self, client, admin_org):
        from tests.conftest import _create_org, _org_headers, _register_and_login
        org_a, oh_a = admin_org
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        client.post(f"/api/v1/metrics/snapshot?target_date={yesterday}", headers=oh_a)

        user_b, _, headers_b = _register_and_login(
            client, f"metb_{uuid.uuid4().hex[:6]}")
        org_b = _create_org(client, headers_b, f"metb-{uuid.uuid4().hex[:6]}")
        oh_b = _org_headers(headers_b, org_b["id"])

        resp = client.get("/api/v1/metrics/", headers=oh_b)
        for m in resp.json():
            assert m["organization_id"] == org_b["id"]
