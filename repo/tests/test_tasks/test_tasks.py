"""Task assignment tests: approval, rejection, ownership, parallel."""

import uuid

from tests.conftest import _org_headers, _register_and_login, SIMPLE_WORKFLOW_PAYLOAD


class TestTaskApproval:
    def test_approve_task(self, client, admin_org, approval_instance):
        instance, reviewer_oh = approval_instance
        tasks = instance.get("task_assignments") or []
        if not tasks:
            _, admin_oh = admin_org
            detail = client.get(
                f"/api/v1/workflows/instances/{instance['id']}",
                headers=admin_oh).json()
            tasks = detail["task_assignments"]

        task = tasks[0]
        resp = client.post(
            f"/api/v1/workflows/tasks/{task['id']}/approve",
            json={"comment": "Looks good"},
            headers=reviewer_oh,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"

    def test_reject_task(self, client, admin_org, workflow_definition, reviewer_in_org):
        _, admin_oh = admin_org
        reviewer_data, reviewer_oh = reviewer_in_org
        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": workflow_definition["id"],
            "business_number": f"REJ-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [reviewer_data["id"]],
        }, headers=admin_oh).json()

        detail = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        task = detail["task_assignments"][0]

        resp = client.post(
            f"/api/v1/workflows/tasks/{task['id']}/reject",
            json={"comment": "Not acceptable"},
            headers=reviewer_oh,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"

        # Instance should now be rejected
        inst_resp = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        assert inst_resp["status"] == "rejected"


class TestTaskOwnership:
    def test_wrong_user_cannot_approve(self, client, admin_org,
                                        workflow_definition, reviewer_in_org):
        _, admin_oh = admin_org
        reviewer_data, _ = reviewer_in_org

        # Create instance assigned to reviewer
        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": workflow_definition["id"],
            "business_number": f"OWN-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [reviewer_data["id"]],
        }, headers=admin_oh).json()

        detail = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        task = detail["task_assignments"][0]

        # Admin (different user) tries to approve
        resp = client.post(
            f"/api/v1/workflows/tasks/{task['id']}/approve",
            json={}, headers=admin_oh,
        )
        assert resp.status_code == 403

    def test_approve_already_approved_task(self, client, admin_org, approval_instance):
        instance, reviewer_oh = approval_instance
        _, admin_oh = admin_org
        detail = client.get(
            f"/api/v1/workflows/instances/{instance['id']}",
            headers=admin_oh).json()
        task = detail["task_assignments"][0]

        client.post(f"/api/v1/workflows/tasks/{task['id']}/approve",
                     json={}, headers=reviewer_oh)

        resp = client.post(f"/api/v1/workflows/tasks/{task['id']}/approve",
                           json={}, headers=reviewer_oh)
        assert resp.status_code == 409

    def test_nonexistent_task(self, client, reviewer_in_org):
        _, oh = reviewer_in_org
        resp = client.post(
            f"/api/v1/workflows/tasks/{uuid.uuid4()}/approve",
            json={}, headers=oh,
        )
        assert resp.status_code == 404


class TestParallelApproval:
    def test_all_strategy_requires_all_approvals(self, client, admin_org):
        _, admin_oh = admin_org
        # Create two reviewers
        r1, _, h1 = _register_and_login(client, f"par1_{uuid.uuid4().hex[:6]}")
        r2, _, h2 = _register_and_login(client, f"par2_{uuid.uuid4().hex[:6]}")
        org, _ = admin_org
        for h in [h1, h2]:
            client.post("/api/v1/organizations/join",
                         json={"organization_id": org["id"]}, headers=h)
        for u in [r1, r2]:
            client.post("/api/v1/roles/assign", json={
                "user_id": u["id"], "role_name": "reviewer",
            }, headers=admin_oh)

        # Create definition with strategy=all
        defn = client.post("/api/v1/workflows/definitions", json={
            "name": "Parallel All", "type": "resource_application",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "review", "type": "approval", "ordering": 1,
                 "config": {"strategy": "all"}},
                {"name": "end", "type": "end", "ordering": 2},
            ],
            "transitions": [
                {"from_node_name": "start", "to_node_name": "review"},
                {"from_node_name": "review", "to_node_name": "end"},
            ],
        }, headers=admin_oh).json()

        inst = client.post("/api/v1/workflows/instances", json={
            "process_definition_id": defn["id"],
            "business_number": f"PAR-{uuid.uuid4().hex[:6]}",
            "assignee_user_ids": [r1["id"], r2["id"]],
        }, headers=admin_oh).json()

        detail = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        tasks = detail["task_assignments"]
        assert len(tasks) == 2

        # First approval: instance should stay in_progress
        oh1 = {**_org_headers(h1, org["id"])}
        oh2 = {**_org_headers(h2, org["id"])}
        t1 = [t for t in tasks if t["assigned_to_user_id"] == r1["id"]][0]
        t2 = [t for t in tasks if t["assigned_to_user_id"] == r2["id"]][0]

        client.post(f"/api/v1/workflows/tasks/{t1['id']}/approve",
                     json={}, headers=oh1)
        inst_after_1 = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        assert inst_after_1["status"] == "in_progress"

        # Second approval: should complete
        client.post(f"/api/v1/workflows/tasks/{t2['id']}/approve",
                     json={}, headers=oh2)
        inst_after_2 = client.get(
            f"/api/v1/workflows/instances/{inst['id']}",
            headers=admin_oh).json()
        assert inst_after_2["status"] == "approved"


class TestMyTasks:
    def test_list_my_tasks(self, client, approval_instance):
        _, reviewer_oh = approval_instance
        resp = client.get("/api/v1/workflows/tasks/me", headers=reviewer_oh)
        assert resp.status_code == 200
        assert len(resp.json()) >= 1


class TestComments:
    def test_add_comment(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        _, admin_oh = admin_org
        resp = client.post(
            f"/api/v1/workflows/instances/{instance['id']}/comments",
            json={"content": "This needs review"},
            headers=admin_oh,
        )
        assert resp.status_code == 201

    def test_list_comments(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        _, admin_oh = admin_org
        client.post(
            f"/api/v1/workflows/instances/{instance['id']}/comments",
            json={"content": "A comment"},
            headers=admin_oh,
        )
        resp = client.get(
            f"/api/v1/workflows/instances/{instance['id']}/comments",
            headers=admin_oh,
        )
        assert resp.status_code == 200
        assert len(resp.json()) >= 1
