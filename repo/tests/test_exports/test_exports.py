"""Export system tests: creation, processing, field policies, masking."""

import uuid

from tests.conftest import _register_and_login


class TestExportJobCreation:
    def test_admin_can_create_export(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/exports/", json={
            "entity_type": "user",
        }, headers=oh)
        assert resp.status_code == 201
        assert resp.json()["status"] == "pending"

    def test_regular_user_cannot_create_export(self, client, regular_user_in_org):
        _, oh = regular_user_in_org
        resp = client.post("/api/v1/exports/", json={
            "entity_type": "user",
        }, headers=oh)
        assert resp.status_code == 403

    def test_invalid_entity_type(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/exports/", json={
            "entity_type": "invalid_type",
        }, headers=oh)
        assert resp.status_code == 422


class TestExportProcessing:
    def test_process_export(self, client, admin_org):
        _, oh = admin_org
        job = client.post("/api/v1/exports/", json={
            "entity_type": "user",
        }, headers=oh).json()

        resp = client.post(f"/api/v1/exports/{job['id']}/process", headers=oh)
        assert resp.status_code == 200
        assert resp.json()["status"] == "done"

    def test_export_has_row_count(self, client, admin_org):
        _, oh = admin_org
        job = client.post("/api/v1/exports/", json={
            "entity_type": "user",
        }, headers=oh).json()
        processed = client.post(f"/api/v1/exports/{job['id']}/process",
                                headers=oh).json()
        assert processed["row_count"] is not None
        assert processed["row_count"] >= 0


class TestExportListing:
    def test_list_exports(self, client, admin_org):
        _, oh = admin_org
        client.post("/api/v1/exports/", json={"entity_type": "user"}, headers=oh)
        resp = client.get("/api/v1/exports/", headers=oh)
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_get_export_detail(self, client, admin_org):
        _, oh = admin_org
        job = client.post("/api/v1/exports/", json={
            "entity_type": "user",
        }, headers=oh).json()
        resp = client.get(f"/api/v1/exports/{job['id']}", headers=oh)
        assert resp.status_code == 200

    def test_get_nonexistent_export(self, client, admin_org):
        _, oh = admin_org
        resp = client.get(f"/api/v1/exports/{uuid.uuid4()}", headers=oh)
        assert resp.status_code == 404


class TestFieldPolicies:
    def test_create_field_policy(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/exports/policies", json={
            "entity_type": "user",
            "role_name": "reviewer",
            "allowed_fields": ["id", "username", "email"],
        }, headers=oh)
        assert resp.status_code == 201

    def test_list_field_policies(self, client, admin_org):
        _, oh = admin_org
        created = client.post("/api/v1/exports/policies", json={
            "entity_type": "user",
            "role_name": "admin",
            "allowed_fields": ["id", "username"],
        }, headers=oh)
        assert created.status_code == 201
        resp = client.get("/api/v1/exports/policies", headers=oh)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)
        assert len(resp.json()) >= 1

    def test_upsert_field_policy(self, client, admin_org):
        _, oh = admin_org
        client.post("/api/v1/exports/policies", json={
            "entity_type": "user", "role_name": "auditor",
            "allowed_fields": ["id"],
        }, headers=oh)
        resp = client.post("/api/v1/exports/policies", json={
            "entity_type": "user", "role_name": "auditor",
            "allowed_fields": ["id", "username"],
        }, headers=oh)
        assert resp.status_code == 201
        assert resp.json()["allowed_fields"] == ["id", "username"]


class TestMasking:
    def test_admin_sees_full_data(self):
        from app.services.masking_service import mask_record
        record = {"email": "test@example.com", "id_number": "123456789"}
        masked = mask_record(record, "admin")
        assert masked["email"] == "test@example.com"
        assert masked["id_number"] == "123456789"

    def test_auditor_sees_masked_pii(self):
        from app.services.masking_service import mask_record
        record = {"email": "test@example.com", "id_number": "123456789"}
        masked = mask_record(record, "auditor")
        assert masked["id_number"] == "***"
        assert "***" in masked["email"] or "*" in masked["email"]

    def test_reviewer_partial_masking(self):
        from app.services.masking_service import mask_record
        record = {"phone": "1234567890", "full_name": "John Doe"}
        masked = mask_record(record, "reviewer")
        assert "*" in masked["phone"]
        assert masked["full_name"] == "John Doe"  # NONE masking

    def test_mask_none_value(self):
        from app.services.masking_service import mask_value, MaskingLevel
        assert mask_value(None, MaskingLevel.FULL) is None

    def test_mask_short_value(self):
        from app.services.masking_service import mask_value, MaskingLevel
        assert mask_value("ab", MaskingLevel.PARTIAL) == "***"
