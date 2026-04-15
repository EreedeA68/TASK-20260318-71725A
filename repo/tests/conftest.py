"""Global test fixtures for the Medical Operations Governance Platform."""

import os
import uuid

# Set test config BEFORE any app imports — this controls app.core.config.settings
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["ALLOW_HTTP"] = "true"
os.environ["PASSWORD_RESET_DELIVER_INLINE"] = "true"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app as fastapi_app

# ── In-memory SQLite for tests ──

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Import all models to register them on Base.metadata
import app.models  # noqa: F401


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    """Create all tables once per test session."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db():
    """Provide a transactional DB session that rolls back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db):
    """FastAPI TestClient that uses the test DB session."""
    def _override_get_db():
        yield db

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(fastapi_app) as c:
        yield c
    fastapi_app.dependency_overrides.clear()


# ── Helper: register + login + return (user_data, token, headers) ──

def _register_and_login(client, username, password="Secure123", full_name=None):
    """Register a user, login, return (response_data, token, auth_headers)."""
    reg = client.post("/api/v1/auth/register", json={
        "username": username,
        "email": f"{username}@test.com",
        "password": password,
        "full_name": full_name or username.title(),
    })
    assert reg.status_code == 201, reg.text
    user_data = reg.json()

    login = client.post("/api/v1/auth/login", json={
        "username": username,
        "password": password,
    })
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return user_data, token, headers


def _create_org(client, headers, code=None):
    """Create an org and return its response JSON."""
    code = code or f"org-{uuid.uuid4().hex[:8]}"
    resp = client.post("/api/v1/organizations/", json={
        "name": f"Test Org {code}",
        "code": code,
        "description": "Test organization",
    }, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _org_headers(headers, org_id):
    """Return headers with X-Organization-Id added."""
    return {**headers, "X-Organization-Id": str(org_id)}


# ── Fixtures: admin user + org ──

@pytest.fixture()
def admin_user(client):
    """Register an admin user and return (user_data, token, auth_headers)."""
    return _register_and_login(client, f"admin_{uuid.uuid4().hex[:6]}")


@pytest.fixture()
def admin_org(client, admin_user):
    """Create an org with the admin user as owner.
    Returns (org_data, org_headers).
    """
    user_data, token, headers = admin_user
    org = _create_org(client, headers)
    oh = _org_headers(headers, org["id"])
    return org, oh


@pytest.fixture()
def reviewer_in_org(client, admin_org):
    """Register a reviewer, join the admin's org, get assigned 'reviewer' role.
    Returns (user_data, org_headers).
    """
    org, admin_oh = admin_org
    user_data, _, headers = _register_and_login(client, f"reviewer_{uuid.uuid4().hex[:6]}")

    # Join org
    client.post("/api/v1/organizations/join", json={
        "organization_id": org["id"],
    }, headers=headers)

    # Admin assigns reviewer role
    client.post("/api/v1/roles/assign", json={
        "user_id": user_data["id"],
        "role_name": "reviewer",
    }, headers=admin_oh)

    oh = _org_headers(headers, org["id"])
    return user_data, oh


@pytest.fixture()
def regular_user_in_org(client, admin_org):
    """Register a regular user, join the admin's org (auto-gets 'user' role).
    Returns (user_data, org_headers).
    """
    org, _ = admin_org
    user_data, _, headers = _register_and_login(client, f"user_{uuid.uuid4().hex[:6]}")
    client.post("/api/v1/organizations/join", json={
        "organization_id": org["id"],
    }, headers=headers)
    oh = _org_headers(headers, org["id"])
    return user_data, oh


@pytest.fixture()
def auditor_in_org(client, admin_org):
    """Register an auditor, join org, get assigned 'auditor' role.
    Returns (user_data, org_headers).
    """
    org, admin_oh = admin_org
    user_data, _, headers = _register_and_login(client, f"auditor_{uuid.uuid4().hex[:6]}")
    client.post("/api/v1/organizations/join", json={
        "organization_id": org["id"],
    }, headers=headers)
    client.post("/api/v1/roles/assign", json={
        "user_id": user_data["id"],
        "role_name": "auditor",
    }, headers=admin_oh)
    oh = _org_headers(headers, org["id"])
    return user_data, oh


# ── Workflow fixtures ──

SIMPLE_WORKFLOW_PAYLOAD = {
    "name": "Simple Approval",
    "type": "resource_application",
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
}


@pytest.fixture()
def workflow_definition(client, admin_org):
    """Create a simple workflow definition, return its response JSON."""
    _, oh = admin_org
    resp = client.post("/api/v1/workflows/definitions",
                       json=SIMPLE_WORKFLOW_PAYLOAD, headers=oh)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture()
def approval_instance(client, admin_org, workflow_definition, reviewer_in_org):
    """Start an approval instance assigned to the reviewer.
    Returns (instance_data, reviewer_org_headers).
    """
    _, admin_oh = admin_org
    reviewer_data, reviewer_oh = reviewer_in_org

    resp = client.post("/api/v1/workflows/instances", json={
        "process_definition_id": workflow_definition["id"],
        "business_number": f"BN-{uuid.uuid4().hex[:8]}",
        "assignee_user_ids": [reviewer_data["id"]],
    }, headers=admin_oh)
    assert resp.status_code == 201, resp.text
    return resp.json(), reviewer_oh
