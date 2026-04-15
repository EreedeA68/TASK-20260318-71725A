# Medical Operations and Process Governance Middle Platform

A FastAPI-based backend that unifies **hospital operations**, **workflow
automation**, and **data governance** behind a single multi-tenant API. It
covers identity & RBAC, a pluggable workflow engine (with conditional
branching and SLA enforcement), export governance, data validation, entity
versioning & rollback, file governance, operational search (patients,
doctors, appointments, expenses), and an immutable audit trail.

Full reference material:

| Document           | Purpose                                         |
|--------------------|-------------------------------------------------|
| `api-specs.md`     | Complete REST API reference (all endpoints)     |
| `design.md`        | System architecture & design document           |

---

## Tech Stack

| Layer            | Technology                                                 |
|------------------|------------------------------------------------------------|
| Language         | Python 3.11                                                |
| Web framework    | FastAPI 0.111 / Uvicorn                                    |
| ORM              | SQLAlchemy 2.0                                             |
| Migrations       | Alembic 1.13                                               |
| Database         | PostgreSQL 15 (production), SQLite in-memory (tests)       |
| Auth             | JWT (HS256) via `python-jose`; bcrypt password hashing     |
| Encryption       | Fernet (AES-128-CBC) for field-level PII at rest           |
| Validation       | Pydantic 2.7                                               |
| Testing          | pytest, pytest-cov, httpx, FastAPI TestClient              |
| Packaging        | Docker + Docker Compose                                    |

---

## Project Structure

```
repo/
├── Dockerfile                   # API + test-runner image
├── docker-compose.yml           # postgres + api + tests services
├── run_tests.sh                 # canonical test entry point (Dockerized)
├── api-specs.md                 # detailed API specification
├── design.md                    # system architecture & design
├── README.md                    # this file
├── requirements.txt
├── alembic.ini
├── alembic/                     # schema migrations
├── app/
│   ├── main.py                  # FastAPI application root
│   ├── api/                     # HTTP routers, one per domain
│   ├── core/                    # config, security, constants, encryption, logging
│   ├── db/                      # engine + SessionLocal
│   ├── dependencies/            # auth, organization, RBAC deps
│   ├── middleware/              # HTTPS enforcement, audit context
│   ├── models/                  # SQLAlchemy ORM models
│   ├── schemas/                 # Pydantic request/response models
│   └── services/                # business logic (workflow, governance, SLA, …)
└── tests/                       # pytest suite (≥90% coverage)
```

---

## Setup (Docker-based — recommended)

### 1. Clone & enter

```bash
cd repo
```

### 2. Build & start the stack

```bash
docker compose up --build api
```

This launches:

* `medops_postgres` — PostgreSQL 15, waiting for a healthy
  `pg_isready` probe.
* `medops_api` — applies Alembic migrations, then starts Uvicorn on
  `0.0.0.0:8000`.

API base URL: `http://localhost:8000/api/v1`
Health probe:  `http://localhost:8000/health`
OpenAPI UI:    `http://localhost:8000/api/v1/docs` (dev mode only)

### 3. Environment overrides

The compose file seeds development-friendly defaults.  For production
override them via the shell or a `.env` file (see
[`.env.example`](./.env.example)):

| Variable                          | Purpose                                             |
|-----------------------------------|-----------------------------------------------------|
| `DATABASE_URL`                    | SQLAlchemy URL (PostgreSQL)                         |
| `SECRET_KEY`                      | JWT signer + Fernet key material (≥32 chars)        |
| `ALLOW_HTTP`                      | `true` only in dev/test — HTTPS enforced otherwise  |
| `ALLOWED_ORIGINS`                 | Comma-separated CORS allow-list                     |
| `ACCESS_TOKEN_EXPIRE_MINUTES`     | JWT TTL (default 60)                                |
| `DEFAULT_SLA_HOURS`               | Workflow SLA default (48)                           |
| `MAX_UPLOAD_SIZE_BYTES`           | File upload cap (default 20 MB)                     |
| `EXPORT_MAX_ROWS`                 | Export result row cap (default 50000)               |
| `BACKUP_RETENTION_DAYS`           | Backup retention (default 30)                       |
| `PASSWORD_RESET_DELIVER_INLINE`   | `true` in dev so the reset flow can be completed    |

---

## Running Tests (MANDATORY: inside Docker)

Tests **must** run inside the dedicated `tests` container — they are never
executed directly on the host. The test suite uses an in-memory SQLite
database configured via `tests/conftest.py`, so no database service is
required for testing.

### Canonical entry point

```bash
./run_tests.sh
```

The script:

1. Detects `docker compose` (v2) or `docker-compose` (v1).
2. Builds the test image via `docker compose build tests`.
3. Runs the full suite inside the container:
   ```
   pytest -v --cov=app --cov-report=term-missing --cov-report=xml:/app/coverage.xml
   ```
4. Tears down the stack (`docker compose down --remove-orphans`).
5. Exits with pytest's exit code — `0` on success, non-zero on failure.

Extra arguments are forwarded to pytest:

```bash
./run_tests.sh -k test_auth                      # run just the auth subset
./run_tests.sh tests/test_workflows -x           # stop on first failure
```

### Equivalent without the helper script

```bash
docker compose run --rm --build tests
```

---

## API Overview

All routes live under `/api/v1`.  See [`api-specs.md`](./api-specs.md) for
full schemas, payload examples, and per-endpoint permission requirements.

| Domain              | Router prefix              | Key operations                                                       |
|---------------------|----------------------------|----------------------------------------------------------------------|
| Auth                | `/auth`                    | register, login, logout, password-reset request/confirm, `me`        |
| Organizations       | `/organizations`           | create, join, list my orgs                                           |
| Roles & RBAC        | `/roles`                   | list roles, my roles, assign, revoke, list permissions               |
| Workflows           | `/workflows`               | definitions, instances, tasks (approve/reject), comments             |
| Tasks               | `/workflows/tasks`         | `my tasks`, approve, reject — SLA fields on the parent instance      |
| SLA                 | background + instance state| `deadline_at`, `reminder_sent_at`, `escalation_level` on instances   |
| Exports             | `/exports`                 | request/list/fetch/process export jobs + field policies              |
| Metrics & Analytics | `/metrics`                 | list snapshots, summary, trigger daily snapshot                      |
| Validation          | `/validation`              | rules, run, errors, resolve                                          |
| Versioning          | `/versions`                | list, get, snapshot, rollback                                        |
| File Governance     | `/governance`              | validate upload, upload, list/get, access + access logs              |
| Operational Search  | `/search`                  | patients, doctors, appointments, expenses, dashboard                 |
| Data Dictionary     | `/data-dictionary`         | CRUD on field catalogue                                              |
| Import Governance   | `/import-batches`          | create, rows, complete, details                                      |
| Audit Logs          | `/audit-logs`              | list immutable audit events                                          |
| Health              | `/health`                  | liveness probe (outside `/api/v1`)                                   |

### Authentication

```
Authorization: Bearer <access_token>
X-Organization-Id: <uuid>           # required on tenant-scoped routes
```

### Default roles

`admin`, `reviewer`, `user`, `auditor` — the full permission matrix is in
[`api-specs.md` Appendix A](./api-specs.md#appendix-a--permission-matrix).

---

## Security Highlights

* **JWT bearer tokens** (HS256, 60-minute lifetime), bcrypt password hashes.
* **Field-level encryption** (Fernet / AES) for PII on users, patients,
  and doctors — transparent via Pydantic validators.
* **Role-based masking** applied on every response that can carry PII;
  the most-restrictive role held by the user is used.
* **HTTPS enforcement middleware** (HSTS) when `ALLOW_HTTP=false`.
* **Immutable audit log** — PostgreSQL trigger blocks
  `UPDATE`/`DELETE` on `audit_logs`.
* **Account lockout** — 5 failed logins in 10 minutes → 30-minute lock.
* **HTTPS-only in prod** — `SECRET_KEY` validated at startup;
  known-insecure defaults are rejected.

---

## License

Internal — all rights reserved.
