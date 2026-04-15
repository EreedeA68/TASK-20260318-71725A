# Medical Operations and Process Governance Middle Platform

This workspace contains the backend API service for managing medical operations, workflow approvals, data governance, and compliance.

## Workspace Structure

```
task/
  repo/           # Application source code, tests, and configuration
  Docs/           # Architecture and design documentation
  metadata.json   # Project metadata
```

## Getting Started

All application code lives in the `repo/` directory. See [`repo/README.md`](repo/README.md) for full setup, run, and test instructions.

### Quick Start

```bash
cd repo

# Create virtual environment
python -m venv .venv
source .venv/bin/activate    # Linux/macOS
# .venv\Scripts\activate     # Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.dev.example .env     # Local development
# cp .env.example .env       # Production (edit with real secrets)

# Run database migrations
alembic upgrade head

# Start the server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Running Tests

```bash
cd repo
pytest                                          # Full test suite
pytest --cov=app --cov-report=term-missing      # With coverage
```

## Documentation

- **[Design & Architecture](Docs/design.md)** - Domain model, API structure, security model
- **[Application README](repo/README.md)** - Detailed setup, configuration, and domain overview

## Key Features

- **Identity & Auth**: JWT authentication, bcrypt hashing, account lockout, password recovery
- **Multi-Tenant RBAC**: Organization isolation, four-tier roles (admin, reviewer, user, auditor)
- **Workflow Engine**: DAG-based approval flows, conditional branching, SLA enforcement
- **Data Governance**: Validation rules, data versioning, import tracking, field-level encryption
- **Export Controls**: Field whitelisting, role-based PII masking
- **File Governance**: Upload validation, MIME checks, SHA-256 deduplication, access logging
- **Backup & Archive**: Daily full backups with 30-day retention and integrity verification

## Technology Stack

- **Runtime**: Python 3.11+
- **Framework**: FastAPI + Uvicorn
- **ORM**: SQLAlchemy 2.0 + Alembic migrations
- **Database**: PostgreSQL 15+ (SQLite for testing)
- **Auth**: JWT (python-jose) + bcrypt
- **Encryption**: Fernet/AES-128 for PII fields
- **Testing**: pytest with in-memory SQLite
