"""JWT token expiration and validation tests."""

from datetime import timedelta

from app.core.security import create_access_token, decode_access_token


class TestJWTExpiration:
    def test_valid_token_decodes(self):
        token = create_access_token(data={"sub": "user-123", "username": "test"})
        payload = decode_access_token(token)
        assert payload is not None
        assert payload["sub"] == "user-123"
        assert payload["username"] == "test"
        assert "exp" in payload

    def test_expired_token_returns_none(self):
        """A token with a negative expiry should immediately be expired."""
        token = create_access_token(
            data={"sub": "user-456"},
            expires_delta=timedelta(seconds=-10),
        )
        payload = decode_access_token(token)
        assert payload is None

    def test_tampered_token_returns_none(self):
        """Modifying a token's payload should invalidate the signature."""
        token = create_access_token(data={"sub": "user-789"})
        # Tamper with the token by flipping a character in the payload
        parts = token.split(".")
        tampered_payload = parts[1][:-1] + ("A" if parts[1][-1] != "A" else "B")
        tampered_token = f"{parts[0]}.{tampered_payload}.{parts[2]}"
        payload = decode_access_token(tampered_token)
        assert payload is None

    def test_malformed_token_returns_none(self):
        payload = decode_access_token("not.a.valid.jwt.token")
        assert payload is None

    def test_empty_token_returns_none(self):
        payload = decode_access_token("")
        assert payload is None

    def test_token_contains_expiry(self):
        token = create_access_token(data={"sub": "check-exp"})
        payload = decode_access_token(token)
        assert "exp" in payload

    def test_expired_token_rejected_by_api(self, client):
        """An expired JWT should be rejected at the API level."""
        token = create_access_token(
            data={"sub": "expired-user", "username": "expired"},
            expires_delta=timedelta(seconds=-10),
        )
        headers = {"Authorization": f"Bearer {token}"}
        resp = client.get("/api/v1/auth/me", headers=headers)
        assert resp.status_code == 401
