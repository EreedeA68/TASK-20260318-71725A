"""Versioning tests: snapshot, listing, rollback, integrity."""

import uuid


class TestVersionSnapshot:
    def test_create_snapshot(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        resp = client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["version_number"] == 1
        assert data["entity_type"] == "process_definition"
        assert "definition" in data["snapshot_data"]

    def test_snapshot_increments_version(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        r2 = client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        assert r2.json()["version_number"] == 2


class TestVersionListing:
    def test_list_versions(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        resp = client.get(
            f"/api/v1/versions/?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_get_single_version(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        v = client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        ).json()
        resp = client.get(f"/api/v1/versions/{v['id']}", headers=oh)
        assert resp.status_code == 200
        assert resp.json()["id"] == v["id"]

    def test_get_nonexistent_version(self, client, admin_org):
        _, oh = admin_org
        resp = client.get(f"/api/v1/versions/{uuid.uuid4()}", headers=oh)
        assert resp.status_code == 404


class TestRollback:
    def test_rollback_process_definition(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        # Create snapshot v1
        client.post(
            f"/api/v1/versions/snapshot?entity_type=process_definition&entity_id={defn_id}",
            headers=oh,
        )
        # Rollback to v1
        resp = client.post(
            f"/api/v1/versions/rollback?entity_type=process_definition&entity_id={defn_id}",
            json={"version_number": 1},
            headers=oh,
        )
        assert resp.status_code == 200

    def test_rollback_nonexistent_version(self, client, admin_org, workflow_definition):
        _, oh = admin_org
        defn_id = workflow_definition["id"]
        resp = client.post(
            f"/api/v1/versions/rollback?entity_type=process_definition&entity_id={defn_id}",
            json={"version_number": 999},
            headers=oh,
        )
        assert resp.status_code == 404

    def test_regular_user_cannot_rollback(self, client, admin_org,
                                           workflow_definition, regular_user_in_org):
        _, oh_user = regular_user_in_org
        defn_id = workflow_definition["id"]
        resp = client.post(
            f"/api/v1/versions/rollback?entity_type=process_definition&entity_id={defn_id}",
            json={"version_number": 1},
            headers=oh_user,
        )
        assert resp.status_code == 403
