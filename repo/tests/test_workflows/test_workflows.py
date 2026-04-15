"""Workflow engine tests: definitions, instances, conditions, versioning."""

import uuid

from tests.conftest import SIMPLE_WORKFLOW_PAYLOAD, _register_and_login


class TestProcessDefinition:
    def test_create_definition(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh)
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Simple Approval"
        assert data["version"] == 1
        assert data["is_active"] is True

    def test_definition_auto_version(self, client, admin_org):
        _, oh = admin_org
        client.post("/api/v1/workflows/definitions",
                    json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh)
        resp = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh)
        assert resp.status_code == 201
        assert resp.json()["version"] == 2

    def test_definition_no_start_node(self, client, admin_org):
        _, oh = admin_org
        bad = {
            "name": "Bad", "type": "resource_application",
            "nodes": [
                {"name": "review", "type": "approval", "ordering": 0},
                {"name": "end", "type": "end", "ordering": 1},
            ],
            "transitions": [{"from_node_name": "review", "to_node_name": "end"}],
        }
        resp = client.post("/api/v1/workflows/definitions", json=bad, headers=oh)
        assert resp.status_code == 400

    def test_definition_no_end_node(self, client, admin_org):
        _, oh = admin_org
        bad = {
            "name": "NoEnd", "type": "resource_application",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "review", "type": "approval", "ordering": 1},
            ],
            "transitions": [{"from_node_name": "start", "to_node_name": "review"}],
        }
        resp = client.post("/api/v1/workflows/definitions", json=bad, headers=oh)
        assert resp.status_code == 400

    def test_definition_bad_transition_ref(self, client, admin_org):
        _, oh = admin_org
        bad = {
            "name": "BadRef", "type": "resource_application",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "end", "type": "end", "ordering": 1},
            ],
            "transitions": [{"from_node_name": "start", "to_node_name": "ghost"}],
        }
        resp = client.post("/api/v1/workflows/definitions", json=bad, headers=oh)
        assert resp.status_code == 400

    def test_list_definitions(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        resp = client.get("/api/v1/workflows/definitions", headers=oh)
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_get_definition_detail(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        resp = client.get(f"/api/v1/workflows/definitions/{defn_id}", headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["nodes"]) == 3
        assert len(data["transitions"]) == 2

    def test_get_nonexistent_definition(self, client, admin_org):
        _, oh = admin_org
        resp = client.get(f"/api/v1/workflows/definitions/{uuid.uuid4()}", headers=oh)
        assert resp.status_code == 404

    def test_regular_user_can_create_definition(self, client, regular_user_in_org):
        """Regular user has workflow:create permission."""
        _, oh = regular_user_in_org
        resp = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh)
        assert resp.status_code == 201

    def test_unauthenticated_cannot_create_definition(self, client):
        """Unauthenticated user cannot create workflow definitions."""
        resp = client.post("/api/v1/workflows/definitions",
                           json=SIMPLE_WORKFLOW_PAYLOAD)
        assert resp.status_code in (401, 403)


class TestApprovalInstance:
    def test_create_instance(self, client, admin_org, workflow_definition, reviewer_in_org):
        _, admin_oh = admin_org
        reviewer_data, _ = reviewer_in_org
        resp = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": workflow_definition["id"],
            "business_number": f"BN-{uuid.uuid4().hex[:8]}",
            "assignee_user_ids": [reviewer_data["id"]],
        }, headers=admin_oh)
        assert resp.status_code == 201
        assert resp.json()["status"] == "in_progress"

    def test_idempotency_same_business_number(self, client, admin_org,
                                               workflow_definition, reviewer_in_org):
        _, admin_oh = admin_org
        reviewer_data, _ = reviewer_in_org
        bn = f"BN-IDEM-{uuid.uuid4().hex[:6]}"
        payload = {
            "process_definition_id": workflow_definition["id"],
            "business_number": bn,
            "assignee_user_ids": [reviewer_data["id"]],
        }
        r1 = client.post("/api/v1/workflows/instances", json=payload, headers=admin_oh)
        r2 = client.post("/api/v1/workflows/instances", json=payload, headers=admin_oh)
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]

    def test_list_instances(self, client, admin_org, approval_instance):
        _, admin_oh = admin_org
        resp = client.get("/api/v1/workflows/instances", headers=admin_oh)
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_get_instance_detail(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        _, admin_oh = admin_org
        resp = client.get(
            f"/api/v1/workflows/instances/{instance['id']}", headers=admin_oh)
        assert resp.status_code == 200
        assert "task_assignments" in resp.json()

    def test_get_nonexistent_instance(self, client, admin_org):
        _, oh = admin_org
        resp = client.get(f"/api/v1/workflows/instances/{uuid.uuid4()}", headers=oh)
        assert resp.status_code == 404


class TestConditionalBranching:
    def test_condition_node_workflow(self, client, admin_org, reviewer_in_org):
        """Workflow with a condition node that auto-advances based on context."""
        _, admin_oh = admin_org
        reviewer_data, _ = reviewer_in_org

        payload = {
            "name": "Conditional Flow",
            "type": "credit_change",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "check_amount", "type": "condition", "ordering": 1},
                {"name": "review", "type": "approval", "ordering": 2},
                {"name": "end", "type": "end", "ordering": 3},
            ],
            "transitions": [
                {"from_node_name": "start", "to_node_name": "check_amount"},
                {"from_node_name": "check_amount", "to_node_name": "review",
                 "condition_expression": {"field": "amount", "op": "gt", "value": 100}},
                {"from_node_name": "check_amount", "to_node_name": "end",
                 "condition_expression": {"field": "amount", "op": "lte", "value": 100}},
                {"from_node_name": "review", "to_node_name": "end"},
            ],
        }
        defn = client.post("/api/v1/workflows/definitions",
                           json=payload, headers=admin_oh)
        assert defn.status_code == 201

        # Small amount → should skip review, go straight to end → approved
        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": defn.json()["id"],
            "business_number": f"COND-SMALL-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [reviewer_data["id"]],
            "context_data": {"amount": 50},
        }, headers=admin_oh)
        assert inst.status_code == 201
        assert inst.json()["status"] == "approved"

        # Large amount → should stop at review node → in_progress
        inst2 = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": defn.json()["id"],
            "business_number": f"COND-LARGE-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [reviewer_data["id"]],
            "context_data": {"amount": 5000},
        }, headers=admin_oh)
        assert inst2.status_code == 201
        assert inst2.json()["status"] == "in_progress"
