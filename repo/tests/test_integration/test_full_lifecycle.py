"""Full lifecycle integration tests.

End-to-end flows that cross multiple modules:
  1. Register → Join Org → Login → Create Workflow → Submit Request
     → Approval → Export → Metrics
  2. Multi-user org with role-based access
  3. Validation + versioning across workflow lifecycle
"""

import uuid
from datetime import date, timedelta

from tests.conftest import (
    _create_org,
    _org_headers,
    _register_and_login,
    SIMPLE_WORKFLOW_PAYLOAD,
)


class TestFullWorkflowLifecycle:
    """Register → create org → define workflow → start instance
    → approve → verify completed → generate metrics → export data."""

    def test_complete_lifecycle(self, client):
        # 1. Register admin
        admin_data, admin_token, admin_headers = _register_and_login(
            client, f"lifecycle_admin_{uuid.uuid4().hex[:6]}")

        # 2. Create organization
        org = _create_org(client, admin_headers, f"lifecycle-{uuid.uuid4().hex[:6]}")
        admin_oh = _org_headers(admin_headers, org["id"])

        # 3. Register reviewer + join org + assign role
        rev_data, _, rev_headers = _register_and_login(
            client, f"lifecycle_rev_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=rev_headers)
        client.post("/api/v1/roles/assign", json={
            "user_id": rev_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        rev_oh = _org_headers(rev_headers, org["id"])

        # 4. Create workflow definition
        defn = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=admin_oh)
        assert defn.status_code == 201
        defn_id = defn.json()["id"]

        # 5. Start approval instance
        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": defn_id,
            "business_number": f"LIFE-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [rev_data["id"]],
            "context_data": {"department": "operations"},
        }, headers=admin_oh)
        assert inst.status_code == 201
        inst_id = inst.json()["id"]
        assert inst.json()["status"] == "in_progress"

        # 6. Add comment
        comment = client.post(
            f"/api/v1/workflows/instances/{inst_id}/comments",
            json={"content": "Please review urgently"},
            headers=admin_oh)
        assert comment.status_code == 201

        # 7. Reviewer approves task
        detail = client.get(
            f"/api/v1/workflows/instances/{inst_id}", headers=admin_oh).json()
        task_id = detail["task_assignments"][0]["id"]

        approve = client.post(
            f"/api/v1/workflows/tasks/{task_id}/approve",
            json={"comment": "Approved after review"},
            headers=rev_oh)
        assert approve.status_code == 200

        # 8. Instance should now be approved
        final = client.get(
            f"/api/v1/workflows/instances/{inst_id}", headers=admin_oh).json()
        assert final["status"] == "approved"

        # 9. Generate metrics snapshot
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        metrics = client.post(
            f"/api/v1/metrics/snapshot?target_date={yesterday}",
            headers=admin_oh)
        assert metrics.status_code == 201

        # 10. Request data export
        export = client.post("/api/v1/exports/", json={
            "entity_type": "approval_instance",
        }, headers=admin_oh)
        assert export.status_code == 201
        export_id = export.json()["id"]

        # 11. Process the export
        processed = client.post(
            f"/api/v1/exports/{export_id}/process", headers=admin_oh)
        assert processed.status_code == 200
        assert processed.json()["status"] == "done"

        # 12. Verify audit trail has entries
        audit = client.get("/api/v1/audit-logs/", headers=admin_oh)
        assert audit.status_code == 200
        actions = [log["action"] for log in audit.json()]
        assert "workflow.definition.create" in actions
        assert "workflow.instance.create" in actions
        assert "workflow.task.approve" in actions


class TestMultiUserOrgIsolation:
    """Two organizations with different users — verify strict isolation."""

    def test_cross_org_isolation(self, client):
        # Org A
        a_user, _, a_headers = _register_and_login(
            client, f"isoa_{uuid.uuid4().hex[:6]}")
        org_a = _create_org(client, a_headers, f"iso-a-{uuid.uuid4().hex[:6]}")
        a_oh = _org_headers(a_headers, org_a["id"])

        # Org B
        b_user, _, b_headers = _register_and_login(
            client, f"isob_{uuid.uuid4().hex[:6]}")
        org_b = _create_org(client, b_headers, f"iso-b-{uuid.uuid4().hex[:6]}")
        b_oh = _org_headers(b_headers, org_b["id"])

        # Create workflow in Org A
        defn = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=a_oh)
        assert defn.status_code == 201

        # User B cannot see Org A's definitions
        resp = client.get("/api/v1/workflows/definitions",
                          headers=_org_headers(b_headers, org_a["id"]))
        assert resp.status_code == 403  # Not a member

        # User B cannot use Org A's X-Organization-Id
        resp = client.get("/api/v1/audit-logs/",
                          headers=_org_headers(b_headers, org_a["id"]))
        assert resp.status_code == 403


class TestValidationAndVersioningFlow:
    """Create workflow → snapshot → run validation → verify versions."""

    def test_validation_versioning_flow(self, client):
        admin_data, _, admin_headers = _register_and_login(
            client, f"valver_{uuid.uuid4().hex[:6]}")
        org = _create_org(client, admin_headers, f"valver-{uuid.uuid4().hex[:6]}")
        oh = _org_headers(admin_headers, org["id"])

        # Create workflow
        defn = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh).json()

        # Create version snapshot
        v1 = client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn['id']}",
            headers=oh)
        assert v1.status_code == 201
        assert v1.json()["version_number"] == 1

        # Create validation rule
        rule = client.post("/api/v1/validation/rules", json={
            "entity_type": "user",
            "rule_type": "missing",
            "rule_config": {"fields": ["full_name"]},
        }, headers=oh)
        assert rule.status_code == 201

        # Run validation
        errors = client.post("/api/v1/validation/run", json={
            "entity_type": "user",
        }, headers=oh)
        assert errors.status_code == 200

        # List versions
        versions = client.get(
            f"/api/v1/versions/?entity_type=process_definition&entity_id={defn['id']}",
            headers=oh)
        assert versions.status_code == 200
        assert len(versions.json()) >= 1


class TestRejectionFlow:
    """Full rejection workflow and its audit trail."""

    def test_rejection_audit(self, client):
        admin_data, _, admin_headers = _register_and_login(
            client, f"rejaudit_{uuid.uuid4().hex[:6]}")
        org = _create_org(client, admin_headers, f"rej-{uuid.uuid4().hex[:6]}")
        admin_oh = _org_headers(admin_headers, org["id"])

        rev_data, _, rev_headers = _register_and_login(
            client, f"rejrev_{uuid.uuid4().hex[:6]}")
        client.post("/api/v1/organizations/join",
                     json={"organization_id": org["id"]}, headers=rev_headers)
        client.post("/api/v1/roles/assign", json={
            "user_id": rev_data["id"], "role_name": "reviewer",
        }, headers=admin_oh)
        rev_oh = _org_headers(rev_headers, org["id"])

        defn = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=admin_oh).json()

        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": defn["id"],
            "business_number": f"REJ-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [rev_data["id"]],
        }, headers=admin_oh).json()

        detail = client.get(
            f"/api/v1/workflows/instances/{inst['id']}", headers=admin_oh).json()
        task_id = detail["task_assignments"][0]["id"]

        client.post(f"/api/v1/workflows/tasks/{task_id}/reject",
                     json={"comment": "Rejected for compliance"},
                     headers=rev_oh)

        final = client.get(
            f"/api/v1/workflows/instances/{inst['id']}", headers=admin_oh).json()
        assert final["status"] == "rejected"

        audit = client.get("/api/v1/audit-logs/?action=workflow.task.reject",
                           headers=admin_oh).json()
        assert len(audit) >= 1
