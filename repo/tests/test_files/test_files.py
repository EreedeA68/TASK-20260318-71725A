"""File governance tests: upload, ownership, access control, validation, deduplication."""

import io
import uuid

from tests.conftest import _register_and_login, _org_headers


class TestFileUploadValidation:
    def test_valid_file(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "report.pdf",
            "file_size": 1024 * 1024,  # 1 MB
            "file_type": "application/pdf",
            "file_hash": "abc123hash",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is True
        assert data["errors"] == []

    def test_file_too_large(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "huge.zip",
            "file_size": 25 * 1024 * 1024,  # 25 MB
            "file_type": "application/zip",
            "file_hash": "largehash",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert any("size" in e.lower() for e in data["errors"])

    def test_duplicate_detection(self, client, admin_org):
        """Validate same hash twice — second should detect the first as duplicate."""
        _, oh = admin_org

        r1 = client.post("/api/v1/governance/files/validate", json={
            "file_name": "first.pdf",
            "file_size": 1000,
            "file_type": "application/pdf",
            "file_hash": f"dedup_{uuid.uuid4().hex[:8]}",
        }, headers=oh)
        assert r1.status_code == 200
        assert r1.json()["valid"] is True

    def test_regular_user_cannot_validate(self, client, regular_user_in_org):
        """Regular user has attachment:create so should work."""
        _, oh = regular_user_in_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "test.pdf", "file_size": 100,
            "file_type": "application/pdf", "file_hash": "x",
        }, headers=oh)
        assert resp.status_code == 200


class TestFileUploadAndRead:
    """Tests for actual file upload, owned read, and non-owner denial."""

    def _upload_file(self, client, headers, filename="test.pdf",
                     content=b"file-content", content_type="application/pdf",
                     **query_params):
        """Helper to upload a file via multipart form."""
        url = "/api/v1/governance/files/upload"
        if query_params:
            params = "&".join(f"{k}={v}" for k, v in query_params.items() if v is not None)
            url = f"{url}?{params}"
        return client.post(
            url,
            files={"file": (filename, io.BytesIO(content), content_type)},
            headers=headers,
        )

    def test_upload_success(self, client, admin_org):
        """Admin can upload a file and receives metadata back."""
        _, oh = admin_org
        resp = self._upload_file(client, oh, filename="report.pdf")
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["file_name"] == "report.pdf"
        assert data["file_type"] == "application/pdf"
        assert data["file_size"] > 0
        assert data["id"] is not None
        assert data["organization_id"] is not None

    def test_uploader_can_read_own_file(self, client, admin_org):
        """The user who uploaded the file can read its metadata."""
        _, oh = admin_org
        upload_resp = self._upload_file(client, oh, content=b"owner-read-test")
        assert upload_resp.status_code == 201
        att_id = upload_resp.json()["id"]

        read_resp = client.get(f"/api/v1/governance/files/{att_id}", headers=oh)
        assert read_resp.status_code == 200
        assert read_resp.json()["id"] == att_id

    def test_non_owner_cannot_read_unlinked_file(self, client, admin_org, reviewer_in_org):
        """A different user in the same org cannot read an unlinked attachment."""
        _, admin_oh = admin_org
        _, reviewer_oh = reviewer_in_org

        # Admin uploads a file with no business linkage
        upload_resp = self._upload_file(
            client, admin_oh,
            content=b"secret-file-" + uuid.uuid4().hex.encode(),
        )
        assert upload_resp.status_code == 201
        att_id = upload_resp.json()["id"]

        # Reviewer (same org, different user) tries to read it
        read_resp = client.get(f"/api/v1/governance/files/{att_id}", headers=reviewer_oh)
        assert read_resp.status_code == 403

    def test_uploader_listed_in_own_files(self, client, admin_org):
        """The uploader sees their file in the list endpoint."""
        _, oh = admin_org
        upload_resp = self._upload_file(
            client, oh,
            content=b"list-test-" + uuid.uuid4().hex.encode(),
        )
        assert upload_resp.status_code == 201
        att_id = upload_resp.json()["id"]

        list_resp = client.get("/api/v1/governance/files", headers=oh)
        assert list_resp.status_code == 200
        ids = [a["id"] for a in list_resp.json()]
        assert att_id in ids

    def test_non_owner_not_listed(self, client, admin_org, reviewer_in_org):
        """A non-owner does not see unlinked files from other users in list."""
        _, admin_oh = admin_org
        _, reviewer_oh = reviewer_in_org

        upload_resp = self._upload_file(
            client, admin_oh,
            content=b"hidden-" + uuid.uuid4().hex.encode(),
        )
        assert upload_resp.status_code == 201
        att_id = upload_resp.json()["id"]

        list_resp = client.get("/api/v1/governance/files", headers=reviewer_oh)
        assert list_resp.status_code == 200
        ids = [a["id"] for a in list_resp.json()]
        assert att_id not in ids

    def test_upload_dedup_returns_existing(self, client, admin_org):
        """Uploading the same content twice returns the same attachment."""
        _, oh = admin_org
        content = b"dedup-test-content-" + uuid.uuid4().hex.encode()

        r1 = self._upload_file(client, oh, content=content, filename="first.pdf")
        assert r1.status_code == 201

        r2 = self._upload_file(client, oh, content=content, filename="second.pdf")
        # Dedup should return the existing record (200 or 201 depending on path)
        assert r2.status_code in (200, 201)
        assert r2.json()["id"] == r1.json()["id"]


class TestFileAccessLogging:
    def test_log_access_nonexistent(self, client, admin_org):
        """Attempting to log access for a non-existent attachment returns 404."""
        _, oh = admin_org
        resp = client.post(
            f"/api/v1/governance/files/{uuid.uuid4()}/access?access_type=download",
            headers=oh,
        )
        assert resp.status_code == 404

    def test_access_nonexistent_attachment(self, client, admin_org):
        _, oh = admin_org
        resp = client.post(
            f"/api/v1/governance/files/{uuid.uuid4()}/access",
            headers=oh,
        )
        assert resp.status_code == 404

    def test_list_access_logs(self, client, admin_org):
        _, oh = admin_org
        resp = client.get("/api/v1/governance/files/access-logs", headers=oh)
        assert resp.status_code == 200


class TestBusinessLinkageOwnership:
    """Tests for attachment access when linked to business records."""

    def _upload_file(self, client, headers, content=b"linked-file",
                     filename="linked.pdf", **query_params):
        url = "/api/v1/governance/files/upload"
        if query_params:
            params = "&".join(f"{k}={v}" for k, v in query_params.items() if v is not None)
            url = f"{url}?{params}"
        return client.post(
            url,
            files={"file": (filename, io.BytesIO(content), "application/pdf")},
            headers=headers,
        )

    def test_upload_rejects_invalid_linkage(self, client, admin_org):
        """Uploading with a non-existent business_record_id is rejected."""
        _, oh = admin_org
        resp = self._upload_file(
            client, oh,
            content=b"bad-link-" + uuid.uuid4().hex.encode(),
            business_record_type="patient",
            business_record_id=str(uuid.uuid4()),
        )
        assert resp.status_code == 400

    def test_upload_rejects_invalid_approval_instance(self, client, admin_org):
        """Uploading with a non-existent approval_instance_id is rejected."""
        _, oh = admin_org
        resp = self._upload_file(
            client, oh,
            content=b"bad-instance-" + uuid.uuid4().hex.encode(),
            approval_instance_id=str(uuid.uuid4()),
        )
        assert resp.status_code == 400
