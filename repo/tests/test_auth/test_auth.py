"""Authentication tests: register, login, logout, lockout, JWT, password rules."""

import uuid

import pytest

from tests.conftest import _register_and_login


class TestRegistration:
    def test_register_success(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "username": f"newuser_{uuid.uuid4().hex[:6]}",
            "email": "new@test.com",
            "password": "Secure123",
            "full_name": "New User",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert "id" in data
        assert data["is_active"] is True

    def test_register_duplicate_username(self, client):
        uname = f"dup_{uuid.uuid4().hex[:6]}"
        client.post("/api/v1/auth/register", json={
            "username": uname, "email": "a@b.com",
            "password": "Secure123",
        })
        resp = client.post("/api/v1/auth/register", json={
            "username": uname, "email": "c@d.com",
            "password": "Secure123",
        })
        assert resp.status_code == 409

    def test_register_password_no_digits(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "username": "testpwd1", "email": "a@b.com",
            "password": "NoDigitsHere",
        })
        assert resp.status_code == 422

    def test_register_password_no_letters(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "username": "testpwd2", "email": "a@b.com",
            "password": "12345678",
        })
        assert resp.status_code == 422

    def test_register_password_too_short(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "username": "testpwd3", "email": "a@b.com",
            "password": "Ab1",
        })
        assert resp.status_code == 422


class TestLogin:
    def test_login_success(self, client):
        uname = f"loginok_{uuid.uuid4().hex[:6]}"
        _register_and_login(client, uname)

    def test_login_wrong_password(self, client):
        uname = f"loginbad_{uuid.uuid4().hex[:6]}"
        client.post("/api/v1/auth/register", json={
            "username": uname, "email": "x@x.com", "password": "Secure123",
        })
        resp = client.post("/api/v1/auth/login", json={
            "username": uname, "password": "WrongPass1",
        })
        assert resp.status_code == 401

    def test_login_nonexistent_user(self, client):
        resp = client.post("/api/v1/auth/login", json={
            "username": "nobody_here", "password": "Secure123",
        })
        assert resp.status_code == 401


class TestLogoutAndMe:
    def test_logout(self, client, admin_user):
        _, _, headers = admin_user
        resp = client.post("/api/v1/auth/logout", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["message"] == "Successfully logged out"

    def test_me(self, client, admin_user):
        user_data, _, headers = admin_user
        resp = client.get("/api/v1/auth/me", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["username"] == user_data["username"]


class TestJWT:
    def test_no_token(self, client):
        resp = client.get("/api/v1/auth/me")
        # HTTPBearer scheme returns 403 when no credentials are provided
        assert resp.status_code in (401, 403)

    def test_invalid_token(self, client):
        resp = client.get("/api/v1/auth/me",
                          headers={"Authorization": "Bearer garbage.token.here"})
        assert resp.status_code == 401

    def test_malformed_auth_header(self, client):
        resp = client.get("/api/v1/auth/me",
                          headers={"Authorization": "NotBearer token"})
        assert resp.status_code in (401, 403)


class TestAccountLockout:
    def test_lockout_after_5_failures(self, client):
        uname = f"lockme_{uuid.uuid4().hex[:6]}"
        client.post("/api/v1/auth/register", json={
            "username": uname, "email": "lock@test.com", "password": "Secure123",
        })
        # Send wrong password attempts — the 5th should return 423
        statuses = []
        for i in range(6):
            resp = client.post("/api/v1/auth/login", json={
                "username": uname, "password": "WrongPass1",
            })
            statuses.append(resp.status_code)

        # Must have seen at least one 423 (locked)
        assert 423 in statuses, f"Expected 423 in {statuses}"

        # After lockout, even correct password should fail
        final = client.post("/api/v1/auth/login", json={
            "username": uname, "password": "Secure123",
        })
        assert final.status_code == 423
