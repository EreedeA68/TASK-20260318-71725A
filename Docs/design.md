# System Design Document

**Medical Operations and Process Governance Middle Platform API Service**

---

## 1. System Overview

### 1.1 Purpose

The Medical Operations and Process Governance Middle Platform is a
multi-tenant backend that unifies **hospital operations**, **workflow
automation**, and **data governance** behind a single FastAPI service.
It provides:

* A flexible **workflow engine** (BPMN-style process definitions with
  approval, condition, start, and end nodes) to model every governance-
  sensitive hospital process.
* A **governance layer** covering audit logging, field-level encryption of
  PII, role-based masking, data validation rules, versioning + rollback,
  data dictionary, export controls, and file-upload governance.
* An **operational search** surface for the core clinical entities
  (patients, doctors, appointments, expenses) with the same RBAC + masking
  guarantees as governance data.
* **Background orchestration** for SLA monitoring, daily metrics snapshots,
  export job processing, and retention-policy enforcement.

The system is designed as a "middle platform" — it does not render UI and
expects to be consumed by front-end applications and integration jobs via
HTTPS + JWT.  Every mutation is auditable, every tenant is isolated, and
every external output is policy-gated.

### 1.2 Domain breakdown

| Domain              | Purpose                                                                              |
|---------------------|--------------------------------------------------------------------------------------|
| Identity & Auth     | User registration, login, password recovery, session token issuance                  |
| Organizations       | Tenant creation, membership                                                           |
| RBAC                | Roles, permissions, assignments within an org                                         |
| Workflow Engine     | Process definitions, approval instances, task assignments, comments, SLA             |
| Operational Search  | Patients, doctors, appointments, expenses — day-to-day hospital ops                   |
| Metrics & Analytics | Daily metric snapshots, summary dashboards                                            |
| Exports             | Async export jobs with field-whitelisting + role-based masking                        |
| Validation          | Rule definitions (missing / duplicate / range / custom) + error log + resolutions    |
| Versioning          | Per-entity snapshots with full rollback                                               |
| Data Dictionary     | Centralised field catalogue (governance metadata)                                     |
| Import Governance   | Bulk import batches with per-row results & lineage metadata                           |
| File Governance     | Upload validation, dedup, metadata, access logs                                       |
| Audit               | Append-only immutable event log                                                       |
| Backup & Archive    | Daily full backups with retention enforcement                                         |

---

## 2. Architecture Layers

The code base is strictly layered. The layering is enforced by import
direction — routes never reach into ORM models without a service step, and
services never build HTTP responses.

```
┌──────────────────────── HTTP ────────────────────────┐
│                                                      │
│    app/main.py                 — application root    │
│       └─ routers: app/api/*.py — one router/domain   │
│                                                      │
└───── FastAPI dependencies (auth/org/permission) ─────┘
                         │
                         ▼
┌──────────────────── Service layer ───────────────────┐
│    app/services/*.py                                 │
│       • domain logic, multi-model transactions       │
│       • calls the workflow / condition / masking     │
│         / validation engines                         │
└──────────────────────────────────────────────────────┘
                         │
                         ▼
┌───────────────────── Data layer ─────────────────────┐
│    app/models/*.py   — SQLAlchemy ORM                │
│    app/db/session.py — engine + SessionLocal         │
│    alembic/          — schema migrations             │
└──────────────────────────────────────────────────────┘
                         │
                         ▼
                    PostgreSQL
```

### 2.1 API Layer (`app/api/*.py`)

* FastAPI `APIRouter` per domain (auth, organizations, roles, workflows,
  metrics, exports, validation, versioning, governance, search,
  data_dictionary, import_batches, audit).
* Every route declares its dependencies explicitly:
  - `Depends(get_current_user)` for JWT resolution
  - `Depends(validate_org_membership)` → pulls `X-Organization-Id`
    header and ensures the user is a member
  - `Depends(PermissionRequired("<resource>", "<action>"))` for RBAC
* Route handlers are **thin** — they validate input via Pydantic,
  translate query / header inputs, invoke a service function, and return
  a response model.
* No business logic or multi-model DB reads live in this layer.

### 2.2 Service Layer (`app/services/*.py`)

* Stateless functions that accept a `Session` and typed keyword args.
* Own the transactional boundaries — each high-level operation is a
  single session (commit or rollback at the end of the request).
* Collaborate with specialised sub-engines:
  - `workflow_engine.py` — definitions, instance lifecycle, transitions
  - `condition_engine.py` — JSON expression validator + evaluator
  - `masking_service.py` — role-based PII desensitization
  - `validation_service.py` — rule engine (missing/duplicate/range/custom)
  - `versioning_service.py` — snapshot / rollback
  - `sla_service.py` — reminder + escalation logic
  - `export_service.py` — export materialisation + field policies
  - `file_governance_service.py` — upload validation + access logging
  - `backup_service.py` — full backup + retention
  - `metrics_service.py` — daily snapshot + summary
  - `audit_service.py` — write-only audit recorder

### 2.3 Data Layer (`app/models/*.py`, `app/db/*.py`, `alembic/`)

* SQLAlchemy 2.x declarative models, one module per table.
* Common base (`app/db/base.py`) provides `TimestampMixin` (UUID id +
  `created_at`/`updated_at`).
* Alembic holds a single consolidated initial migration
  (`alembic/versions/0001_initial_schema.py`) which also installs an
  audit-log immutability trigger on PostgreSQL.
* `app/db/session.py` builds the engine from `DATABASE_URL` with a
  sensible pool; SQLite is supported only for tests.

### 2.4 Workflow Engine

A specialised sub-system under `app/services/workflow_engine.py`:

* **Definitions**: DAG of `process_nodes` connected by
  `process_transitions`. Exactly one `start` and at least one `end`
  node are required.
* **Instances**: An `approval_instance` walks from the current node
  through one transition at a time.  Transitions may carry a JSON
  `condition_expression` evaluated at runtime against the instance's
  `context_data`.
* **Task strategies**: `all` (everyone must approve), `majority`
  (>50%), `any` (first approval wins). Implemented as a deterministic
  reducer over the `task_assignments` for the current node.
* **Versioning**: `process_definitions.version` auto-increments per
  (org, name) so existing instances on an older version continue
  unaffected.
* **Idempotency**: submitting the same `business_number` within the
  `IDEMPOTENCY_WINDOW_HOURS` returns the existing instance rather than
  duplicating work.

### 2.5 Governance Layer

Governance cuts across domains and is delivered by multiple services:

* `audit_service.create_audit_log(...)` is called from every mutation —
  writes to `audit_logs`, which is UPDATE/DELETE-blocked by a
  PostgreSQL trigger.
* `masking_service.mask_response_fields(...)` is applied *after*
  serialisation on search endpoints and on export `result_data`.
* `export_service.process_export_job(...)` first filters by
  `export_field_policies` then masks.
* `validation_service.run_validation(...)` produces
  `validation_error_logs` entries consumed by the import batch engine.
* `file_governance_service.upload_file(...)` enforces MIME,
  size, ext-to-MIME, and SHA-256 dedup before persisting.
* `versioning_service.create_version_snapshot(...)` and `rollback_entity`
  serialise the full graph of related objects (e.g. a process
  definition + nodes + transitions) into `data_versions.snapshot_data`.

---

## 3. Core Components

### 3.1 Authentication & RBAC

**Authentication** (`app/services/auth_service.py`, `app/core/security.py`)

* Passwords hashed with bcrypt (cost 12).
* JWTs are HS256 signed with `SECRET_KEY`, 60-minute lifetime.
* PII (email, full_name) encrypted at rest via Fernet (AES-128-CBC),
  transparently decrypted by the `UserResponse` schema.
* Failed logins tracked in `users.failed_login_attempts` /
  `first_failed_login_at` / `locked_until`; five failures in ten
  minutes triggers a 30-minute lock.
* Password reset: SHA-256 hashed tokens written to
  `password_reset_tokens`, single-use, 30-minute expiry.

**RBAC** (`app/services/rbac_service.py`, `app/dependencies/permissions.py`)

* Tenants seed the four default roles (`admin`, `reviewer`, `user`,
  `auditor`) and all declared `permissions` rows on creation.
* Role → permissions mapping is defined in
  `app.core.constants.DEFAULT_ROLE_PERMISSIONS` and seeded via
  `role_permissions`.
* `PermissionRequired("resource", "action")` is a reusable FastAPI
  dependency chained into every protected route.
* Membership enforcement goes through `validate_org_membership` so a
  token valid for one org cannot read another.

### 3.2 Workflow Engine (nodes, transitions, condition engine)

**Nodes** — `process_nodes`

* `type ∈ {start, approval, condition, end}`
* `ordering` is advisory (used for deterministic traversal when multiple
  outgoing transitions exist without conditions)
* `config` carries `{strategy: all|majority|any}` for approval nodes.

**Transitions** — `process_transitions`

* Connect `from_node_id → to_node_id`.
* Optional `condition_expression` (see below).

**Condition Engine** — `app/services/condition_engine.py`

Supports a nested JSON DSL:

```json
{ "op": "and", "conditions": [
    { "op": "eq", "field": "amount_category", "value": "low" },
    { "op": "in", "field": "region",          "value": ["us-east", "us-west"] }
] }
```

* Leaf ops: `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`,
  `contains`.
* Combinators: `and`, `or`, `not`.
* Dot-path field lookup into `instance.context_data`.
* `validate_condition_schema(...)` rejects malformed DSL *at definition
  creation time* so instance runtime cannot hit schema errors.
* Malformed leaves *at runtime* fail-safe to `False` to avoid accidental
  routing.

**Instance lifecycle**

```
pending ──▶ in_progress ──▶ approved
                     └────▶ rejected
```

* On instance start: deadline = `created_at + DEFAULT_SLA_HOURS`, task
  assignments created for the approval node.
* On approve/reject: `task_assignments.status` flips; the reducer for
  the current node's strategy decides whether to advance.
* On advance: the engine picks the outgoing transition whose
  `condition_expression` evaluates true (or the only unconditional
  transition).
* On end: `approval_instance.status` becomes `approved`/`rejected` and
  the `workflow.instance.complete` audit is written.

### 3.3 SLA System (`app/services/sla_service.py`)

Background asyncio loop (registered in `app/main.py` via `lifespan`):

1. Pull all instances in `pending|in_progress` with a non-null deadline.
2. Compute `ratio = elapsed / total`.
3. If `ratio ≥ SLA_REMINDER_THRESHOLD` and `reminder_sent_at is None`,
   stamp it and emit a `workflow.sla.reminder` audit log.
4. If `now ≥ deadline`:
   * check the cap (`SLA_MAX_ESCALATION_LEVEL`)
   * check cooldown (`SLA_ESCALATION_COOLDOWN_SECONDS`)
   * increment `escalation_level`, stamp `last_escalated_at`, emit
     `workflow.sla.escalation`.
5. Sleep `SLA_CHECK_INTERVAL_SECONDS` and repeat.

### 3.4 Export System

* Client submits a job (`POST /exports/`).
* Job is persisted as `pending`, with the requester's **most-restrictive
  role** frozen in `export_jobs.requester_role`.
* Background processor (or explicit `/process` trigger):
  1. Load export-field policy for `(org, entity_type, requester_role)`.
     If no policy exists the processor falls back to the role's default
     whitelist.
  2. Fetch rows; project them down to the allowed fields.
  3. Apply `mask_response_fields(...)` with the requester's role.
  4. Write the result into `export_jobs.result_data`, flip status to
     `done`, stamp `completed_at`, emit `export.completed`.
* Row limit enforced by `settings.EXPORT_MAX_ROWS` (50 000).

### 3.5 Validation System

* Rules (`validation_rules`) declared per `(org, entity_type, rule_type)`.
* `rule_config` is free-form JSON interpreted by the rule engine:
  - `missing`   → `{required_fields: [...]}`
  - `duplicate` → `{on: [...]}` (composite-key dedup)
  - `range`     → `{field: name, min: x, max: y}`
  - `custom`    → `{expression: <condition-DSL>}`
* `run_validation` walks the entity's table and writes
  `validation_error_logs` rows keyed by `record_id`.
* `resolve_validation_errors` inserts matching `validation_resolutions`
  rows and flips `is_resolved=true`.
* Import batches (`import_batches` + `import_batch_details`) use the
  same engine on a per-row basis so CSV imports emit the same error logs
  as live validation runs.

### 3.6 Versioning System

* `versioning_service.create_version_snapshot(entity_type, entity_id,
  ...)` serialises the entity **plus its child graph** (e.g. a
  process_definition pulls in its nodes and transitions) into
  `data_versions.snapshot_data` and assigns the next
  `version_number`.
* `rollback_entity(...)` re-materialises the recorded state, leaving
  the historical snapshot chain intact (rollback itself produces a new
  snapshot).
* Every snapshot / rollback emits an audit log for traceability.

### 3.7 File Governance

* `upload_file(...)` accepts a FastAPI `UploadFile`:
  1. Enforce `settings.MAX_UPLOAD_SIZE_BYTES` (20 MB).
  2. Enforce MIME via `content_type` and cross-check against the
     extension (rejects `script.exe` disguised as `application/pdf`).
  3. SHA-256 the streamed bytes → `file_hash` (per-org unique).
  4. Store the hashed filename on disk under `uploads/`.
  5. Persist `attachment_metadata`, optionally linking the file to a
     `business_record_*`, `approval_instance_id`, or `process_node_id`.
  6. Write `audit_logs(action="file.uploaded")`.
* Every *read* of an attachment goes through an access check:
  uploader, assignee on a related approval instance, or owner of the
  referenced business record. Access events are logged in
  `file_access_logs` for auditor review.

---

## 4. Data Flow

### 4.1 Request lifecycle (generic authenticated mutation)

```
Client ──▶ HTTPS middleware
        ──▶ CORS middleware
        ──▶ AuditContextMiddleware (captures IP, user-agent into request.state)
        ──▶ Router handler
            │
            ├── get_current_user         — resolve JWT → User
            ├── validate_org_membership  — X-Organization-Id + membership
            ├── PermissionRequired       — RBAC check
            │
            ├── service_function(db, ...)
            │     ├── model reads/writes
            │     ├── emits audit_service.create_audit_log(...)
            │     └── returns ORM object(s)
            │
            ├── Pydantic response_model (decrypts PII where applicable)
            └── mask_response_fields(...)   — only on search routes
Client ◀── 200/201 + JSON body
```

All failures raise `HTTPException`, which FastAPI serialises into the
standard `{"detail": ...}` envelope.  Errors never leak internals —
expected validation errors return 4xx, unexpected errors log the full
trace and return 500.

### 4.2 Workflow execution lifecycle

```
POST /workflows/definitions
   └── workflow_engine.create_process_definition
         ├── version bump
         ├── validate start/end
         ├── persist nodes
         ├── validate_condition_schema per transition
         └── persist transitions

POST /workflows/instances
   └── workflow_engine.start_approval_instance
         ├── idempotency check on (org, business_number, 24h)
         ├── create approval_instance (status=in_progress, current_node=start)
         ├── advance to first approval node
         └── create task_assignments for each assignee

POST /workflows/tasks/{id}/approve|reject
   └── workflow_engine.approve_task | reject_task
         ├── flip task_assignment.status
         ├── strategy reducer on current node
         │     ├── ALL      → advance if all completed & approved
         │     ├── MAJORITY → advance if >50% approved
         │     └── ANY      → advance on first approval
         ├── advance via outgoing transition
         │     └── pick edge whose condition evaluates true
         ├── if next node is end → instance.status=approved/rejected
         └── audit each transition

Background SLA loop (every 5 min)
   └── sla_service._check_sla
         ├── reminders at 80% elapsed
         ├── escalation past deadline (capped + cooldown)
         └── audit each event
```

### 4.3 Approval process lifecycle

```
Instance created (in_progress)
      │
      ▼
Task assignments issued to approvers of current approval node
      │
      ▼
Approvers act  ─────▶  task_assignment.status = approved | rejected
      │
      ▼  (per-node strategy reducer)
       ┌────────────── all / majority / any  ────────────┐
       │                                                 │
       ▼ all agreed                                ▼ any rejected (all/majority) / majority rejected (majority) / no approvals (any)
Instance advances to next node ─── transition            Instance status = rejected
       │
       ▼ if next is end
Instance status = approved
       │
       ▼
audit: workflow.instance.complete
```

---

## 5. Database Design

### 5.1 Major tables

**Identity**
* `users (id, username*, email*, hashed_password, full_name,
  is_active, failed_login_attempts, first_failed_login_at, locked_until,
  created_at, updated_at)`
* `password_reset_tokens (id, user_id →users, token_hash*, expires_at,
  used, created_at)`

**Tenancy & RBAC**
* `organizations (id, name, code*, description, created_at, updated_at)`
* `user_organizations (id, user_id →users, organization_id →orgs, UNIQUE(user_id, org_id))`
* `roles (id, name, description, organization_id →orgs, UNIQUE(name, org_id))`
* `permissions (id, resource, action, UNIQUE(resource, action))`
* `role_permissions (id, role_id →roles, permission_id →permissions)`
* `user_roles (id, user_id →users, role_id →roles, organization_id →orgs, assigned_by)`

**Audit**
* `audit_logs (id, user_id, organization_id, action, resource_type,
  resource_id, metadata_json, ip_address, user_agent, timestamp)`
  — **immutable** via PostgreSQL trigger `trg_audit_logs_immutable`
  (blocks `UPDATE` and `DELETE`).

**Workflow**
* `process_definitions (id, organization_id, name, type, version,
  is_active, UNIQUE(org_id, name, version))`
* `process_nodes (id, process_definition_id, name, type, ordering, config)`
* `process_transitions (id, from_node_id, to_node_id, condition_expression)`
* `approval_instances (id, process_definition_id, organization_id,
  status CHECK, business_number, created_by, current_node_id,
  context_data, deadline_at, reminder_sent_at, escalation_level,
  idempotency_key*)`
* `task_assignments (id, approval_instance_id, node_id,
  assigned_to_user_id, status CHECK, assigned_at, completed_at, comment)`
* `approval_comments (id, approval_instance_id, node_id, user_id, content)`

**Governance**
* `metric_snapshots (id, organization_id, metric_date, metric_name,
  metric_value, metric_metadata)`
* `export_jobs (id, organization_id, requested_by, entity_type,
  filters, status, result_data, row_count, error_message,
  requester_role, completed_at)`
* `export_field_policies (id, organization_id, entity_type, role_name,
  allowed_fields)`
* `validation_rules (id, organization_id, entity_type, rule_type,
  rule_config, is_active, description)`
* `validation_error_logs (id, organization_id, entity_type, record_id,
  rule_id, error_type, error_details, is_resolved)`
* `validation_resolutions (id, error_log_id, organization_id,
  resolved_by, resolution_note, resolved_at)`
* `data_versions (id, organization_id, entity_type, entity_id,
  version_number, snapshot_data, created_by)`

**File governance**
* `attachment_metadata (id, file_name, file_size, file_type, file_hash,
  organization_id, uploaded_by, approval_instance_id, process_node_id,
  business_record_type, business_record_id, UNIQUE(org_id, file_hash))`
* `file_access_logs (id, attachment_id, user_id, organization_id,
  access_type, ip_address, timestamp)`

**Operational search domain**
* `patients (id, organization_id, full_name, date_of_birth, gender,
  phone*, email*, address*, medical_record_number, status)`
  *Encrypted-at-rest fields: phone, email, address*
* `doctors (id, organization_id, full_name, specialization,
  license_number, phone*, email*, department, status)`
  *Encrypted-at-rest fields: phone, email*
* `appointments (id, organization_id, patient_id, doctor_id,
  scheduled_at, duration_minutes, appointment_type, status CHECK, notes)`
* `expenses (id, organization_id, category, description, amount,
  currency, expense_date, submitted_by, approval_status CHECK,
  vendor, department)`

**Catalogue / import**
* `data_dictionary (id, organization_id, entity_type, field_name,
  display_name, description, data_type, is_required, is_sensitive,
  validation_rules, allowed_values, default_value, owner, is_active,
  UNIQUE(org, entity_type, field_name))`
* `import_batches (id, organization_id, entity_type, source_name,
  status, total_rows, success_count, error_count, imported_by,
  started_at, completed_at, error_summary, lineage_metadata)`
* `import_batch_details (id, batch_id, row_number, status, source_data,
  error_details, created_entity_id, validation_error_id)`

**Backup**
* `backup_records (id, backup_type, status, started_at, completed_at,
  file_path, file_size_bytes, checksum, retain_until, is_archived,
  error_message, metadata_json)`

### 5.2 Relationships (high level)

```
organizations ─┬─< user_organizations >─ users
               ├─< roles ─< role_permissions >─ permissions
               ├─< user_roles >─ users
               ├─< process_definitions ─< process_nodes ─< process_transitions
               │                       └─< approval_instances ─< task_assignments
               │                                               └─< approval_comments
               ├─< metric_snapshots
               ├─< export_jobs
               ├─< export_field_policies
               ├─< validation_rules ─< validation_error_logs ─< validation_resolutions
               ├─< data_versions
               ├─< attachment_metadata ─< file_access_logs
               ├─< patients ─< appointments >─ doctors
               ├─< expenses
               ├─< data_dictionary
               └─< import_batches ─< import_batch_details
```

### 5.3 Indexing strategy

* **Primary keys** — every table uses UUID primary keys (server-generated).
* **Tenant scoping** — composite (btree) indexes on `(organization_id,
  created_at DESC)` for every tenant-scoped table used by list endpoints
  (approval_instances, metric_snapshots, export_jobs, validation_error_logs,
  audit_logs, attachment_metadata, patients, doctors, appointments,
  expenses).
* **RBAC lookup** — `user_roles(user_id, organization_id)` and
  `role_permissions(role_id)` are the hot path for permission checks.
* **Workflow state** — `approval_instances(status, deadline_at)` supports
  the SLA scan; `task_assignments(assigned_to_user_id, status)` supports
  the "my tasks" endpoint.
* **Deduplication** — `attachment_metadata(organization_id, file_hash)`
  is `UNIQUE` to enforce dedup at the DB layer.
* **Idempotency** — `approval_instances(idempotency_key)` is `UNIQUE` to
  enforce duplicate submission collapse.
* **Audit pagination** — `audit_logs(organization_id, timestamp DESC)`.

### 5.4 Constraints & invariants

* `UNIQUE(user_id, organization_id)` on `user_organizations` — one
  membership row per tenant.
* `UNIQUE(name, organization_id)` on `roles`.
* `UNIQUE(resource, action)` on `permissions`.
* `UNIQUE(organization_id, name, version)` on `process_definitions`.
* `CHECK` constraints on `approval_instances.status`,
  `task_assignments.status`, `appointments.status`,
  `expenses.approval_status`.
* `FOREIGN KEY` with `ON DELETE CASCADE` for dependent hierarchies
  (e.g. `process_transitions → process_nodes`), `ON DELETE RESTRICT`
  for instance/user references to prevent orphaning live state,
  `ON DELETE SET NULL` for audit-like pointers (e.g.
  `attachment_metadata.uploaded_by`).

---

## 6. Security Design

### 6.1 RBAC enforcement

* FastAPI dependency chain (`get_current_user` → `validate_org_membership`
  → `PermissionRequired("resource", "action")`) runs before every
  protected handler.
* `check_permission(...)` executes a join
  `user_roles ⋈ role_permissions ⋈ permissions` filtered by
  `(user_id, organization_id, resource, action)` and returns a boolean.
* Missing permission → `403 Missing permission: <resource>:<action>`.
* Cross-tenant access attempts → `403 You do not belong to this
  organization`.
* Role-assignment endpoints themselves require `role:assign` /
  `role:revoke`, preventing a user from self-escalating.

### 6.2 Masking strategy

* All PII (`phone`, `email`, `address`, `full_name`, `date_of_birth`,
  `ssn`, `id_number`, `passport`) is classified as sensitive.
* The **most-restrictive role** the user holds for the org is the one
  used at response time (order: auditor > user > reviewer > admin) so a
  multi-role user can never leak more data than their most constrained
  persona.
* `mask_response_fields(...)` produces three levels: `none` (verbatim),
  `partial` (first/last slice visible, middle starred), `full` (`"***"`).
* Export jobs additionally filter by `export_field_policies` *before*
  masking so disallowed fields never reach the output.

### 6.3 Audit logging

* Every mutation (success or failure) calls
  `audit_service.create_audit_log` with a typed `action` (see
  `AuditAction` enum), `resource_type`, `resource_id`, `ip_address`, and
  an optional `metadata_json` payload (sanitised — sensitive fields
  scrubbed by `_sanitize_metadata`).
* `audit_logs` is append-only: on PostgreSQL an installer-time trigger
  `trg_audit_logs_immutable` raises on `UPDATE`/`DELETE`, providing
  defence-in-depth even if an admin DB user is compromised.
* Logins and login failures are audited separately (`user.login`,
  `user.login_failed`, `user.locked`) so brute-force activity shows up
  in the trail.

### 6.4 Login protection

* Per-user counters in `users.failed_login_attempts` /
  `first_failed_login_at`.
* After `MAX_LOGIN_ATTEMPTS` (5) failures within
  `LOGIN_ATTEMPT_WINDOW_MINUTES` (10), the user is locked for
  `ACCOUNT_LOCKOUT_MINUTES` (30).
* Lock state is stored in `users.locked_until` and gates subsequent
  login attempts with HTTP 423.
* Successful login resets the counters.
* Password reset tokens are one-time, SHA-256 hashed, 30-minute TTL,
  and audited.

### 6.5 Transport & secret hygiene

* `HTTPSEnforcementMiddleware` redirects HTTP → HTTPS when
  `ALLOW_HTTP=false`. HSTS headers applied on production responses.
* CORS origins are strict — `ALLOWED_ORIGINS` is comma-separated; when
  `*` is present and credentials would be enabled, the middleware force-
  disables credentials and warns.
* `SECRET_KEY` is validated at startup — known-insecure defaults are
  rejected unless `ALLOW_HTTP=true` (dev/test mode).
* Fernet key is derived from `SECRET_KEY` via SHA-256, so rotating
  `SECRET_KEY` also rotates the field-encryption key (plan DB
  re-encryption accordingly).

---

## 7. Background Jobs

All background loops are launched from the FastAPI `lifespan` handler
in `app/main.py` and cancelled on shutdown.

### 7.1 SLA monitoring (`sla_service.sla_background_loop`)

* Cadence: `SLA_CHECK_INTERVAL_SECONDS` (default 300 s).
* Responsibilities: reminders at 80% elapsed, escalation past deadline,
  both capped and cooldown-gated.
* Errors in a single pass are logged but never halt the loop.

### 7.2 Metrics snapshot (`background_jobs.governance_background_loop` →
`metrics_service.generate_daily_snapshot`)

* Cadence: `METRICS_SNAPSHOT_INTERVAL_SECONDS` (default 3600 s).
* Computes per-org, per-metric daily values (e.g. approvals
  completed, average approval duration, exports run, active tasks).
* Idempotent per `(organization_id, metric_date, metric_name)` —
  re-runs update rather than duplicate.

### 7.3 Export processing (`background_jobs.governance_background_loop` →
`export_service.process_export_job`)

* Picks up `status="pending"` export jobs.
* Applies field whitelist + masking, writes `result_data`, flips
  status to `done` or `failed`.
* Uses the generic retry wrapper `_run_with_retry` (up to
  `BACKGROUND_JOB_MAX_RETRIES=3`, exponential backoff).

### 7.4 Backup & retention (`background_jobs.governance_background_loop` →
`backup_service.perform_daily_backup`, `enforce_retention_policy`)

* Cadence: `BACKUP_INTERVAL_SECONDS` (default 86 400 s).
* Exports org-scoped data to JSON files under `backups/`.
* Retention: older than `BACKUP_RETENTION_DAYS` (30) are archived /
  purged and audited as `archive.retention.enforced`.

### 7.5 Retry strategy

`_run_with_retry(fn, job_name)` in `app/services/background_jobs.py`:

* Up to `BACKGROUND_JOB_MAX_RETRIES` attempts (default 3).
* Exponential backoff (`1s, 2s, 4s, …`) using `asyncio.sleep` so the
  event loop is never blocked.
* Each attempt opens its own short-lived `SessionLocal`.
* Exhausted retries log at ERROR and emit the per-job audit failure
  action (e.g. `export.failed`).

---

## 8. Deployment & Configuration

### 8.1 Runtime

* Python 3.11 + FastAPI + SQLAlchemy 2 + Alembic + psycopg2.
* Packaged as a Docker image (see `Dockerfile`): uvicorn serves
  `app.main:app` on port 8000; Alembic runs `upgrade head` at
  container start-up.
* Reverse proxy terminates TLS in production; the
  `HTTPSEnforcementMiddleware` is a belt-and-braces against
  misconfiguration.

### 8.2 Configuration surface

Driven by `pydantic-settings` (`app/core/config.py`). Every value has a
safe production default except `DATABASE_URL` and `SECRET_KEY` which
**must** be supplied in production. Notable keys:

| Key                                     | Purpose                                        |
|-----------------------------------------|------------------------------------------------|
| `DATABASE_URL`                          | SQLAlchemy URL (PostgreSQL in prod)            |
| `SECRET_KEY`                            | JWT signer + Fernet key material               |
| `ALLOW_HTTP`                            | `true` only for local dev/test                 |
| `ALLOWED_ORIGINS`                       | CORS allow-list                                |
| `ACCESS_TOKEN_EXPIRE_MINUTES`           | JWT TTL (default 60)                           |
| `DEFAULT_SLA_HOURS`                     | Workflow deadline default                      |
| `MAX_UPLOAD_SIZE_BYTES`                 | File upload cap                                |
| `EXPORT_MAX_ROWS`                       | Export row cap                                 |
| `BACKUP_RETENTION_DAYS`                 | Backup lifecycle                               |
| `PASSWORD_RESET_DELIVER_INLINE`         | Dev-only reset delivery                        |

### 8.3 Dockerized test execution

* Dedicated `tests` service in `docker-compose.yml` runs pytest with
  coverage against an in-memory SQLite (via `conftest.py`).
* `run_tests.sh` is the canonical entry point: it builds the image,
  runs the `tests` service, and tears down afterwards.

---

## 9. Non-Functional Design Properties

| Property         | How we achieve it                                                                      |
|------------------|----------------------------------------------------------------------------------------|
| Multi-tenancy    | Every tenant-scoped query is filtered by `organization_id`; membership enforced per request |
| Auditability     | Append-only `audit_logs` + DB-layer UPDATE/DELETE trigger                              |
| Observability    | Structured logging (`app.core.logging_config`) with per-service loggers                |
| Reliability      | Background jobs retry with backoff; failures are audited and surfaced via status fields |
| Data protection  | Fernet at-rest encryption of PII + role-based masking on response path                  |
| Idempotency      | `business_number` + unique `idempotency_key` on `approval_instances` (24h window)       |
| Reversibility    | `data_versions` + `rollback_entity` provide a per-entity time machine                   |
| Testability      | 100% isolation-friendly — in-memory SQLite fixtures, transactional rollback per test     |

---

## 10. Future Extensions

The following hooks are already in place for downstream work:

* **Process versioning UX** — `process_definitions.version` + unique
  (org, name, version) supports publishing a new version without
  disturbing running instances.
* **Pluggable notification channels** — SLA + escalation emit audit
  events with enough metadata to drive email / Slack notifiers externally.
* **Column-level encryption for expenses / appointments** — the
  `encryption.py` helper is content-agnostic and can be applied to new
  sensitive fields as they are classified.
* **Fine-grained export policies** — `export_field_policies` already
  supports per-role, per-entity whitelists; new roles simply add rows.
* **Append-only ledger for clinical events** — the audit trigger pattern
  on PostgreSQL is reusable for any table needing strict immutability.
