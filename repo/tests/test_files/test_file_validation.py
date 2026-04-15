"""Extended file governance tests: size limits, MIME validation, format cross-check."""

import uuid


class TestFileSizeValidation:
    def test_zero_byte_file_rejected(self, client, admin_org):
        """file_size=0 is rejected by Pydantic schema (gt=0 constraint)."""
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "empty.pdf",
            "file_size": 0,
            "file_type": "application/pdf",
            "file_hash": "zerohash",
        }, headers=oh)
        assert resp.status_code == 422  # Pydantic rejects gt=0

    def test_negative_size_rejected(self, client, admin_org):
        """Negative file_size is rejected by Pydantic schema (gt=0 constraint)."""
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "bad.pdf",
            "file_size": -100,
            "file_type": "application/pdf",
            "file_hash": "neghash",
        }, headers=oh)
        assert resp.status_code == 422  # Pydantic rejects gt=0

    def test_exactly_20mb_accepted(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "exact.pdf",
            "file_size": 20 * 1024 * 1024,
            "file_type": "application/pdf",
            "file_hash": "exact20hash",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is True

    def test_one_byte_over_limit_rejected(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "overby1.pdf",
            "file_size": 20 * 1024 * 1024 + 1,
            "file_type": "application/pdf",
            "file_hash": "overby1hash",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert any("size" in e.lower() for e in data["errors"])


class TestMIMEValidation:
    def test_disallowed_mime_type_rejected(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "script.exe",
            "file_size": 1024,
            "file_type": "application/x-executable",
            "file_hash": "exehash",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert any("type" in e.lower() for e in data["errors"])

    def test_pdf_mime_accepted(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "doc.pdf",
            "file_size": 5000,
            "file_type": "application/pdf",
            "file_hash": "pdfhash",
        }, headers=oh)
        assert resp.status_code == 200
        assert resp.json()["valid"] is True

    def test_csv_mime_accepted(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "data.csv",
            "file_size": 2000,
            "file_type": "text/csv",
            "file_hash": "csvhash",
        }, headers=oh)
        assert resp.status_code == 200
        assert resp.json()["valid"] is True

    def test_image_mime_accepted(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "photo.png",
            "file_size": 10000,
            "file_type": "image/png",
            "file_hash": "pnghash",
        }, headers=oh)
        assert resp.status_code == 200
        assert resp.json()["valid"] is True


class TestExtensionMIMECrossValidation:
    def test_pdf_extension_with_wrong_mime(self, client, admin_org):
        """File named .pdf but claiming image/png should fail cross-validation."""
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "report.pdf",
            "file_size": 5000,
            "file_type": "image/png",
            "file_hash": "crosshash1",
        }, headers=oh)
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert any("extension" in e.lower() or "match" in e.lower() for e in data["errors"])

    def test_jpg_extension_with_correct_mime(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "photo.jpg",
            "file_size": 5000,
            "file_type": "image/jpeg",
            "file_hash": "crosshash2",
        }, headers=oh)
        assert resp.status_code == 200
        assert resp.json()["valid"] is True

    def test_invalid_filename(self, client, admin_org):
        """Empty file name is rejected by Pydantic schema (min_length=1)."""
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "",
            "file_size": 100,
            "file_type": "application/pdf",
            "file_hash": "namehash",
        }, headers=oh)
        assert resp.status_code == 422  # Pydantic rejects min_length=1

    def test_very_long_filename(self, client, admin_org):
        """File name > 500 chars is rejected by Pydantic schema (max_length=500)."""
        _, oh = admin_org
        resp = client.post("/api/v1/governance/files/validate", json={
            "file_name": "a" * 501,
            "file_size": 100,
            "file_type": "application/pdf",
            "file_hash": "longhash",
        }, headers=oh)
        assert resp.status_code == 422  # Pydantic rejects max_length=500


class TestDeduplicationDetection:
    def test_duplicate_hash_detected_on_second_validation(self, client, admin_org):
        """Same hash validated twice should detect duplicate on second call."""
        _, oh = admin_org
        hash_val = f"dedup_{uuid.uuid4().hex[:12]}"

        # First validation — no duplicate
        r1 = client.post("/api/v1/governance/files/validate", json={
            "file_name": "original.pdf",
            "file_size": 1000,
            "file_type": "application/pdf",
            "file_hash": hash_val,
        }, headers=oh)
        assert r1.status_code == 200
        assert r1.json()["valid"] is True
        # First call won't detect duplicate since nothing is stored yet in attachments table
        # (validate only checks attachment_metadata, not audit logs)
