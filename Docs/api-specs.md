# API Specification

**Medical Operations and Process Governance Middle Platform API Service**

All routes are prefixed with `/api/v1`.  The OpenAPI schema is served at
`/api/v1/openapi.json` when `ALLOW_HTTP=true` (disabled automatically in
production).

---

## Conventions

### Authentication
All endpoints except `POST /auth/register`, `POST /auth/login`, and the two
password-reset endpoints require a bearer token:

```
Authorization: Bearer <access_token>
```

### Organization scope
Every tenant-scoped endpoint (everything except `/auth/*` and
`/organizations/{join,list}`) additionally requires the header:

```
X-Organization-Id: <uuid>
```

The user must be a member of the organization, otherwise the API returns
`403 You do not belong to this organization`.

### Role / permission model
Permissions follow the `resource:action` pattern. Default roles and their
granted permissions:

| Role       | Permissions (summary)                                                                                             |
|------------|-------------------------------------------------------------------------------------------------------------------|
| `admin`    | All user / org / role / audit / attachment / workflow / export / metrics / validation / version / search rights   |
| `reviewer` | Read on identity + audit + attachment; `workflow:read`, `workflow:approve`; read on export/metrics/validation/version; read on patient/doctor/appointment/expense |
| `user`     | Read identity; `attachment:create`+read; `workflow:create`+read; `metrics:read`; create+read on patient/appointment/expense; read on doctor |
| `auditor`  | Read-only on identity, org, role, audit, workflow, export, metrics, validation, version, patient/doctor/appointment/expense |

When a user holds multiple roles the *most restrictive* role is used for
response masking (order: `auditor > user > reviewer > admin`).

### Common error responses

| Status | Meaning                                                             |
|--------|---------------------------------------------------------------------|
| `400`  | `{"detail": "..."}` — validation or business-rule failure            |
| `401`  | `{"detail": "Invalid or expired token"}` — missing/expired JWT       |
| `403`  | `{"detail": "Missing permission: <resource>:<action>"}` — RBAC denial or `"You do not belong to this organization"` |
| `404`  | `{"detail": "Not found"}` — requested resource does not exist        |
| `409`  | `{"detail": "..."}` — conflict (duplicate, locked row, etc.)         |
| `422`  | `{"detail": [{"loc":[...], "msg":"...", "type":"..."}]}` — pydantic validation error |
| `423`  | `{"detail": "Account is locked"}` — too many failed logins           |
| `429`  | `{"detail": "Too many requests"}` — rate-limiting (reset flow)       |

---

# 1. Authentication

## `POST /api/v1/auth/register`
Register a new user.  Email and full name are encrypted at rest using Fernet
(AES-128).  Password is bcrypt-hashed.

**Authentication**: Public
**Permissions**: None

### Request body
```json
{
  "username": "jane.doe",
  "email": "jane.doe@example.com",
  "password": "Password123",
  "full_name": "Jane Doe"
}
```

| Field        | Type   | Rules                                                                 |
|--------------|--------|-----------------------------------------------------------------------|
| `username`   | string | 3..150 chars, unique                                                  |
| `email`      | string | ≤255 chars                                                            |
| `password`   | string | 8..128 chars, must contain at least one letter AND one digit          |
| `full_name`  | string | optional, ≤255 chars                                                  |

### Response — `201 Created`
```json
{
  "id": "a8c2c6c1-5f6b-4d8b-8db1-3c9a3d4f0e11",
  "username": "jane.doe",
  "email": "jane.doe@example.com",
  "full_name": "Jane Doe",
  "is_active": true,
  "created_at": "2026-04-15T10:00:00Z"
}
```

### Errors
* `400` — username/email already exists, or password policy violation
* `422` — schema validation error

---

## `POST /api/v1/auth/login`
Exchange credentials for a JWT (HS256, 60-min expiry).

**Authentication**: Public
**Permissions**: None

### Request body
```json
{ "username": "jane.doe", "password": "Password123" }
```

### Response — `200 OK`
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer"
}
```

### Errors
* `400` — invalid credentials
* `423` — account locked after 5 failed attempts within 10 minutes (lockout
  lasts 30 minutes)

---

## `POST /api/v1/auth/logout`
Records a logout audit entry.  JWTs are stateless; the client discards the
token.

**Authentication**: Required
**Permissions**: Any authenticated user

### Request body
*None*

### Response — `200 OK`
```json
{ "message": "Successfully logged out" }
```

---

## `GET /api/v1/auth/me`
Return the current user's profile.

**Authentication**: Required
**Permissions**: Any authenticated user

### Response — `200 OK`
```json
{
  "id": "a8c2c6c1-5f6b-4d8b-8db1-3c9a3d4f0e11",
  "username": "jane.doe",
  "email": "jane.doe@example.com",
  "full_name": "Jane Doe",
  "is_active": true,
  "created_at": "2026-04-15T10:00:00Z"
}
```

---

## `POST /api/v1/auth/password-reset/request`
Request a password-reset token (one-time, 30-minute TTL).  Token is delivered
inline only when `PASSWORD_RESET_DELIVER_INLINE=true`; in production the token
is emailed out-of-band.

**Authentication**: Public
**Permissions**: None

### Request body
```json
{ "email": "jane.doe@example.com" }
```
or
```json
{ "username": "jane.doe" }
```

Exactly one of `email` / `username` is required.

### Response — `200 OK`
```json
{
  "message": "If the account exists, a password reset link has been sent.",
  "reset_token": "b4f3a2...."   // only when PASSWORD_RESET_DELIVER_INLINE is true
}
```

---

## `POST /api/v1/auth/password-reset/confirm`
Consume a reset token and set a new password.

**Authentication**: Public
**Permissions**: None

### Request body
```json
{
  "token": "b4f3a2...",
  "new_password": "NewPassword123"
}
```

### Response — `200 OK`
```json
{ "message": "Password successfully reset" }
```

### Errors
* `400` — token invalid / expired / already used, or password policy violation

---

# 2. Organizations

## `POST /api/v1/organizations/`
Create a tenant and automatically seed the four default roles and all default
permissions. The creator is added as the admin of the new organization.

**Authentication**: Required
**Permissions**: Any authenticated user (self-service org creation)

### Request body
```json
{
  "name": "Riverside General Hospital",
  "code": "riverside-gen",
  "description": "Main campus operations tenant"
}
```

| Field         | Type   | Rules                                                 |
|---------------|--------|-------------------------------------------------------|
| `name`        | string | 1..255 chars                                          |
| `code`        | string | 1..100 chars, `[a-zA-Z0-9_-]+`, globally unique       |
| `description` | string | optional                                              |

### Response — `201 Created`
```json
{
  "id": "c4ae84ce-8c64-4a0d-9d53-a0b2c1e9cbaf",
  "name": "Riverside General Hospital",
  "code": "riverside-gen",
  "description": "Main campus operations tenant",
  "created_at": "2026-04-15T10:05:00Z",
  "updated_at": "2026-04-15T10:05:00Z"
}
```

---

## `POST /api/v1/organizations/join`
Join an existing organization. The caller is granted the default `user` role.

**Authentication**: Required
**Permissions**: Any authenticated user

### Request body
```json
{ "organization_id": "c4ae84ce-8c64-4a0d-9d53-a0b2c1e9cbaf" }
```

### Response — `200 OK`
```json
{
  "id": "11111111-2222-3333-4444-555555555555",
  "user_id": "a8c2c6c1-5f6b-4d8b-8db1-3c9a3d4f0e11",
  "organization_id": "c4ae84ce-8c64-4a0d-9d53-a0b2c1e9cbaf",
  "created_at": "2026-04-15T10:06:00Z"
}
```

---

## `GET /api/v1/organizations/`
List the caller's organizations.

**Authentication**: Required
**Permissions**: Any authenticated user

### Response — `200 OK`
```json
[
  {
    "id": "c4ae84ce-8c64-4a0d-9d53-a0b2c1e9cbaf",
    "name": "Riverside General Hospital",
    "code": "riverside-gen",
    "description": "Main campus operations tenant",
    "created_at": "2026-04-15T10:05:00Z",
    "updated_at": "2026-04-15T10:05:00Z"
  }
]
```

---

# 3. Roles & Permissions (RBAC)

## `GET /api/v1/roles/`
List the roles defined for the active organization.

**Authentication**: Required
**Permissions**: `role:read`

### Response — `200 OK`
```json
[
  {
    "id": "e4...",
    "name": "admin",
    "description": "Administrative role",
    "organization_id": "c4ae84ce-...",
    "created_at": "2026-04-15T10:05:00Z"
  }
]
```

---

## `GET /api/v1/roles/me`
Return the caller's role assignments within the active organization.

**Authentication**: Required
**Permissions**: Any authenticated member of the org

### Response — `200 OK`
```json
[
  {
    "id": "33...",
    "user_id": "a8c2c6c1-...",
    "role_id": "e4...",
    "organization_id": "c4ae84ce-...",
    "created_at": "2026-04-15T10:05:00Z"
  }
]
```

---

## `POST /api/v1/roles/assign`
Assign a role to a user (who must already be a member of the org).

**Authentication**: Required
**Permissions**: `role:assign` (admin by default)

### Request body
```json
{
  "user_id": "a8c2c6c1-5f6b-4d8b-8db1-3c9a3d4f0e11",
  "role_name": "reviewer"
}
```

### Response — `200 OK`
```json
{
  "id": "55...",
  "user_id": "a8c2c6c1-...",
  "role_id": "66...",
  "organization_id": "c4ae84ce-...",
  "created_at": "2026-04-15T10:10:00Z"
}
```

---

## `POST /api/v1/roles/revoke`
Revoke a role from a user.

**Authentication**: Required
**Permissions**: `role:revoke` (admin by default)

### Request body
```json
{
  "user_id": "a8c2c6c1-5f6b-4d8b-8db1-3c9a3d4f0e11",
  "role_name": "reviewer"
}
```

### Response — `200 OK`
```json
{ "message": "Role revoked successfully" }
```

---

## `GET /api/v1/roles/permissions`
List all permission rows in the system.

**Authentication**: Required
**Permissions**: `role:read`

### Response — `200 OK`
```json
[
  { "id": "77...", "resource": "workflow", "action": "approve", "description": null },
  { "id": "88...", "resource": "export",   "action": "create",  "description": null }
]
```

---

# 4. Workflows (Process Definitions, Instances, Tasks, Comments)

## `POST /api/v1/workflows/definitions`
Create a new workflow definition. Versions auto-increment per (org, name).
At least one `start` and one `end` node are required; transitions may carry
condition expressions evaluated against the instance's `context_data`.

**Authentication**: Required
**Permissions**: `workflow:create`

### Request body
```json
{
  "name": "Resource Application",
  "type": "resource_application",
  "nodes": [
    { "name": "start",  "type": "start",    "ordering": 0 },
    { "name": "review", "type": "approval", "ordering": 1, "config": { "strategy": "all" } },
    { "name": "end",    "type": "end",      "ordering": 2 }
  ],
  "transitions": [
    { "from_node_name": "start",  "to_node_name": "review" },
    { "from_node_name": "review", "to_node_name": "end",
      "condition_expression": { "op": "eq", "field": "amount_category", "value": "low" } }
  ]
}
```

| Field                                   | Rules                                               |
|-----------------------------------------|-----------------------------------------------------|
| `type`                                  | `resource_application` \| `credit_change`           |
| `nodes[*].type`                         | `start` \| `approval` \| `condition` \| `end`       |
| `nodes[*].config.strategy`              | `all` \| `majority` \| `any` (approval nodes only)  |
| `transitions[*].condition_expression`   | optional JSON: `{op, field, value}` or `{and/or: [...]}` |

### Response — `201 Created`
```json
{
  "id": "d1...",
  "organization_id": "c4...",
  "name": "Resource Application",
  "type": "resource_application",
  "version": 1,
  "is_active": true,
  "created_at": "2026-04-15T10:15:00Z",
  "updated_at": "2026-04-15T10:15:00Z"
}
```

### Errors
* `400` — no start/end node, malformed `condition_expression`

---

## `GET /api/v1/workflows/definitions`
List workflow definitions for the active org.

**Authentication**: Required
**Permissions**: `workflow:read`

### Query params
| Name           | Type   | Default | Notes                                    |
|----------------|--------|---------|------------------------------------------|
| `process_type` | string | —       | `resource_application` \| `credit_change`|
| `active_only`  | bool   | `true`  |                                          |

### Response — `200 OK`
```json
[ { "id": "...", "name": "Resource Application", "version": 1, "...": "..." } ]
```

---

## `GET /api/v1/workflows/definitions/{definition_id}`
Return a definition with its nodes and transitions expanded.

**Permissions**: `workflow:read`

### Response — `200 OK`
```json
{
  "id": "d1...",
  "name": "Resource Application",
  "type": "resource_application",
  "version": 1,
  "is_active": true,
  "nodes": [
    { "id": "n1...", "name": "start",  "type": "start",    "ordering": 0, "config": null,
      "created_at": "2026-04-15T10:15:00Z" }
  ],
  "transitions": [
    { "id": "t1...", "from_node_id": "n1...", "to_node_id": "n2...",
      "condition_expression": null }
  ],
  "created_at": "2026-04-15T10:15:00Z",
  "updated_at": "2026-04-15T10:15:00Z",
  "organization_id": "c4..."
}
```

---

## `POST /api/v1/workflows/instances`
Start an approval instance for a definition.  A deadline is computed from
`DEFAULT_SLA_HOURS` (48 h).  Submitting the same `business_number` within
the idempotency window returns the existing instance.

**Permissions**: `workflow:create`

### Request body
```json
{
  "process_definition_id": "d1...",
  "business_number": "RES-2026-0001",
  "context_data": { "amount_category": "low" },
  "assignee_user_ids": ["a8c2c6c1-..."]
}
```

### Response — `201 Created`
```json
{
  "id": "ai1...",
  "process_definition_id": "d1...",
  "organization_id": "c4...",
  "status": "in_progress",
  "business_number": "RES-2026-0001",
  "created_by": "a8...",
  "current_node_id": "n2...",
  "context_data": { "amount_category": "low" },
  "deadline_at": "2026-04-17T10:20:00Z",
  "reminder_sent_at": null,
  "escalation_level": 0,
  "last_escalated_at": null,
  "created_at": "2026-04-15T10:20:00Z",
  "updated_at": "2026-04-15T10:20:00Z"
}
```

---

## `GET /api/v1/workflows/instances`
List approval instances.

**Permissions**: `workflow:read`

### Query params
| Name          | Type   | Default | Range        |
|---------------|--------|---------|--------------|
| `status`      | string | —       | `pending`/`in_progress`/`approved`/`rejected` |
| `created_by`  | uuid   | —       |              |
| `offset`      | int    | `0`     | `>=0`        |
| `limit`       | int    | `50`    | `1..200`     |

### Response — `200 OK` — array of `ApprovalInstanceResponse` objects.

---

## `GET /api/v1/workflows/instances/{instance_id}`
Return a full instance including its task assignments.

**Permissions**: `workflow:read`

### Response — `200 OK`
```json
{
  "id": "ai1...",
  "status": "in_progress",
  "business_number": "RES-2026-0001",
  "created_by": "a8...",
  "current_node_id": "n2...",
  "context_data": { "amount_category": "low" },
  "deadline_at": "2026-04-17T10:20:00Z",
  "escalation_level": 0,
  "task_assignments": [
    {
      "id": "ta1...",
      "approval_instance_id": "ai1...",
      "node_id": "n2...",
      "assigned_to_user_id": "a8...",
      "status": "pending",
      "assigned_at": "2026-04-15T10:20:00Z",
      "completed_at": null,
      "comment": null
    }
  ],
  "...": "..."
}
```

---

## `GET /api/v1/workflows/tasks/me`
Return the caller's open tasks.

**Permissions**: `workflow:read`

### Query params
`status` (`pending`/`approved`/`rejected`), `offset`, `limit` (1..200).

### Response — `200 OK` — array of `TaskAssignmentResponse`.

---

## `POST /api/v1/workflows/tasks/{task_id}/approve`
Approve a task.  The engine evaluates the multi-assignee strategy
(`all`/`majority`/`any`) and advances the instance to the next node, applying
any condition expressions on outgoing transitions.

**Permissions**: `workflow:approve`

### Request body
```json
{ "comment": "Approved — budget within policy." }
```

### Response — `200 OK` — updated `TaskAssignmentResponse`.

### Errors
* `400` — task not pending, or caller is not the assignee

---

## `POST /api/v1/workflows/tasks/{task_id}/reject`
Reject a task and mark the instance as `rejected`.

**Permissions**: `workflow:approve`

### Request body
```json
{ "comment": "Rejected — insufficient justification." }
```

### Response — `200 OK` — updated `TaskAssignmentResponse`.

---

## `POST /api/v1/workflows/instances/{instance_id}/comments`
Attach a free-form comment to an instance, optionally scoped to a node.

**Permissions**: `workflow:read`

### Request body
```json
{ "content": "Context attached as uploaded doc.", "node_id": "n2..." }
```

### Response — `201 Created`
```json
{
  "id": "cm1...",
  "approval_instance_id": "ai1...",
  "node_id": "n2...",
  "user_id": "a8...",
  "content": "Context attached as uploaded doc.",
  "created_at": "2026-04-15T10:22:00Z"
}
```

---

## `GET /api/v1/workflows/instances/{instance_id}/comments`
List comments for an instance.

**Permissions**: `workflow:read`

### Response — `200 OK` — array of `ApprovalCommentResponse`.

---

# 5. Tasks
*(Task assignments live under `/api/v1/workflows/tasks/me` and the
`/approve`/`/reject` routes above.  No separate `/tasks` root exists — tasks
are first-class entities within the workflow domain.)*

---

# 6. SLA
The SLA system is driven by background loops that mutate
`ApprovalInstance.reminder_sent_at`, `escalation_level`, and
`last_escalated_at` based on elapsed time. SLA state is exposed through the
workflow instance endpoints (`deadline_at`, `reminder_sent_at`,
`escalation_level`, `last_escalated_at`).  SLA events also appear in
`/audit-logs` with actions `workflow.sla.reminder` and
`workflow.sla.escalation`.

Configuration (see `app.core.config.settings`):

| Setting                             | Default | Meaning                                   |
|-------------------------------------|---------|-------------------------------------------|
| `DEFAULT_SLA_HOURS`                 | `48`    | Deadline = `created_at + N` hours         |
| `SLA_REMINDER_THRESHOLD`            | `0.8`   | Reminder fires at 80 % elapsed            |
| `SLA_CHECK_INTERVAL_SECONDS`        | `300`   | Background sweep cadence                  |
| `SLA_MAX_ESCALATION_LEVEL`          | `5`     | Escalation increment ceiling              |
| `SLA_ESCALATION_COOLDOWN_SECONDS`   | `3600`  | Minimum interval between increments       |

There is no direct client-invoked SLA endpoint; all SLA state changes are
initiated server-side.

---

# 7. Exports & Export Governance

## `POST /api/v1/exports/`
Request an export job.  Jobs are queued with status `pending`; the background
job loop (or an explicit `/process` call) materialises `result_data` with
field whitelisting + role-based masking applied.

**Permissions**: `export:create`

### Request body
```json
{
  "entity_type": "approval_instance",
  "filters": { "status": "approved", "date_from": "2026-04-01" }
}
```

| Field         | Rules                                                                 |
|---------------|-----------------------------------------------------------------------|
| `entity_type` | one of `user` \| `organization` \| `approval_instance` \| `workflow` \| `metric` |
| `filters`     | optional JSON                                                         |

### Response — `201 Created`
```json
{
  "id": "ex1...",
  "organization_id": "c4...",
  "requested_by": "a8...",
  "entity_type": "approval_instance",
  "filters": { "status": "approved" },
  "status": "pending",
  "row_count": null,
  "error_message": null,
  "created_at": "2026-04-15T10:30:00Z",
  "completed_at": null
}
```

---

## `GET /api/v1/exports/`
List export jobs. **Permissions**: `export:read`. Query: `offset`, `limit`.

---

## `GET /api/v1/exports/{job_id}`
Fetch one job including `result_data` (already masked per requester's role).

**Permissions**: `export:read`

### Response — `200 OK`
```json
{
  "id": "ex1...",
  "status": "done",
  "row_count": 128,
  "result_data": { "rows": [ { "id": "...", "status": "approved" } ] },
  "...": "..."
}
```

---

## `POST /api/v1/exports/{job_id}/process`
Manually trigger processing of a pending export job (normally done by the
background worker).

**Permissions**: `export:create`

### Response — `200 OK` — updated `ExportJobResponse` (status → `done` or `failed`).

---

## `POST /api/v1/exports/policies`
Create a per-org / per-role / per-entity field whitelist used by the export
engine to remove unauthorised fields before masking.

**Permissions**: `export:create`

### Request body
```json
{
  "entity_type": "patient",
  "role_name": "auditor",
  "allowed_fields": ["id", "full_name", "status", "created_at"]
}
```

### Response — `201 Created`
```json
{
  "id": "pol1...",
  "organization_id": "c4...",
  "entity_type": "patient",
  "role_name": "auditor",
  "allowed_fields": ["id", "full_name", "status", "created_at"],
  "created_at": "2026-04-15T10:33:00Z"
}
```

---

## `GET /api/v1/exports/policies`
List field policies for the org. **Permissions**: `export:read`.

---

# 8. Metrics & Analytics

## `GET /api/v1/metrics/`
List historical metric snapshots.

**Permissions**: `metrics:read`

### Query params

| Name          | Type | Default | Range     |
|---------------|------|---------|-----------|
| `date_from`   | date |  —      |           |
| `date_to`     | date |  —      |           |
| `metric_name` | str  |  —      |           |
| `offset`      | int  | `0`     | `>=0`     |
| `limit`       | int  | `100`   | `1..500`  |

### Response — `200 OK`
```json
[
  {
    "id": "m1...",
    "organization_id": "c4...",
    "metric_date": "2026-04-14",
    "metric_name": "approvals_completed",
    "metric_value": 42.0,
    "metric_metadata": { "by_node": { "review": 42 } },
    "created_at": "2026-04-15T00:00:00Z"
  }
]
```

---

## `GET /api/v1/metrics/summary`
Return the latest value per metric for the org dashboard.

**Permissions**: `metrics:read`

### Response — `200 OK`
```json
[
  {
    "metric_name": "approvals_completed",
    "latest_value": 42.0,
    "metric_date": "2026-04-14",
    "metric_metadata": { "by_node": { "review": 42 } }
  }
]
```

---

## `POST /api/v1/metrics/snapshot`
Manually trigger generation of a daily snapshot for a specific date.
Normally handled by the hourly background job.

**Permissions**: `metrics:create`

### Query params
`target_date=YYYY-MM-DD` (required).

### Response — `201 Created` — array of `MetricSnapshotResponse` rows for that date.

---

# 9. Validation

## `POST /api/v1/validation/rules`
Register a validation rule.

**Permissions**: `validation:create`

### Request body
```json
{
  "entity_type": "patient",
  "rule_type": "missing",
  "rule_config": { "required_fields": ["full_name", "medical_record_number"] },
  "description": "Patients must have an MRN"
}
```

| Field         | Rules                                                         |
|---------------|---------------------------------------------------------------|
| `rule_type`   | `missing` \| `duplicate` \| `range` \| `custom`               |
| `rule_config` | free-form JSON interpreted by the rule engine per `rule_type` |

### Response — `201 Created`
```json
{
  "id": "vr1...",
  "organization_id": "c4...",
  "entity_type": "patient",
  "rule_type": "missing",
  "rule_config": { "required_fields": ["full_name", "medical_record_number"] },
  "is_active": true,
  "description": "Patients must have an MRN",
  "created_at": "2026-04-15T10:40:00Z"
}
```

---

## `GET /api/v1/validation/rules`
List validation rules. `entity_type` optional filter.

**Permissions**: `validation:read`

---

## `POST /api/v1/validation/run`
Execute all active rules for an entity type across the org's data set.
Newly discovered errors are persisted and returned.

**Permissions**: `validation:create`

### Request body
```json
{ "entity_type": "patient" }
```

### Response — `200 OK` — array of `ValidationErrorLogResponse`.

---

## `GET /api/v1/validation/errors`
List validation errors. **Permissions**: `validation:read`.

### Query params: `entity_type`, `error_type`, `is_resolved`, `offset`, `limit` (1..200).

### Response — `200 OK`
```json
[
  {
    "id": "ve1...",
    "organization_id": "c4...",
    "entity_type": "patient",
    "record_id": "pa1...",
    "rule_id": "vr1...",
    "error_type": "missing",
    "error_details": { "field": "medical_record_number" },
    "is_resolved": false,
    "created_at": "2026-04-15T10:41:00Z"
  }
]
```

---

## `POST /api/v1/validation/errors/resolve`
Bulk-resolve validation errors; records a resolution row per error log.

**Permissions**: `validation:create`

### Request body
```json
{ "error_ids": ["ve1...", "ve2..."] }
```

### Response — `200 OK`
```json
{ "message": "2 error(s) resolved" }
```

---

# 10. Versioning & Rollback

## `GET /api/v1/versions/`
List snapshots for a given entity.

**Permissions**: `version:read`

### Query params (required)
`entity_type=<string>` and `entity_id=<uuid>`.

### Response — `200 OK`
```json
[
  {
    "id": "dv1...",
    "organization_id": "c4...",
    "entity_type": "patient",
    "entity_id": "pa1...",
    "version_number": 3,
    "snapshot_data": { "full_name": "Jane Doe", "status": "active", "...": "..." },
    "created_by": "a8...",
    "created_at": "2026-04-15T10:45:00Z"
  }
]
```

---

## `GET /api/v1/versions/{version_id}`
Return a specific snapshot.

**Permissions**: `version:read`

### Response — `200 OK` — single `DataVersionResponse`.

---

## `POST /api/v1/versions/snapshot?entity_type=<string>&entity_id=<uuid>`
Create a fresh snapshot of the target entity.

**Permissions**: `version:create`

### Response — `201 Created` — new `DataVersionResponse`.

---

## `POST /api/v1/versions/rollback?entity_type=<string>&entity_id=<uuid>`
Roll the entity (and graph) back to `version_number`. A new snapshot is
recorded after the rollback to preserve the audit trail.

**Permissions**: `version:rollback`

### Request body
```json
{ "version_number": 2 }
```

### Response — `200 OK` — newly written `DataVersionResponse`.

---

# 11. File Governance

## `POST /api/v1/governance/files/validate`
Pre-validate a file upload (check size, MIME, extension-to-MIME, dedup).
Used by clients before streaming the body.

**Permissions**: `attachment:create`

### Request body
```json
{
  "file_name": "lab_report.pdf",
  "file_size": 412055,
  "file_type": "application/pdf",
  "file_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
}
```

### Response — `200 OK`
```json
{
  "valid": true,
  "errors": [],
  "duplicate_of": null
}
```

If `valid=false`, `errors` is populated with reasons such as `file_too_large`,
`unsupported_mime`, or `extension_mime_mismatch`.  When `duplicate_of` is a
UUID the file already exists for this org and the client should reuse it.

---

## `POST /api/v1/governance/files/upload`
Stream-upload a file. Validates via the same rules as `/validate`; persists
metadata and ownership linkage.

**Permissions**: `attachment:create`

### Form data
| Field                    | Type              | Notes                                    |
|--------------------------|-------------------|------------------------------------------|
| `file`                   | multipart file    | required, ≤ 20 MB                        |
| `business_record_type`   | query, optional   | e.g. `appointment`, `expense`            |
| `business_record_id`     | query, optional   | UUID of the owning record                |
| `approval_instance_id`   | query, optional   | Attach to an approval instance           |

### Response — `201 Created`
```json
{
  "id": "at1...",
  "file_name": "lab_report.pdf",
  "file_size": 412055,
  "file_type": "application/pdf",
  "file_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "organization_id": "c4...",
  "uploaded_by": "a8...",
  "approval_instance_id": null,
  "business_record_type": "appointment",
  "business_record_id": "ap1...",
  "created_at": "2026-04-15T10:50:00Z"
}
```

---

## `GET /api/v1/governance/files`
List attachments the caller has access to.

**Permissions**: `attachment:read`

### Query params: `offset`, `limit`.

---

## `GET /api/v1/governance/files/{attachment_id}`
Retrieve attachment metadata. Access is limited to the uploader, workflow
participants, or owners of the linked business record.

**Permissions**: `attachment:read`

---

## `POST /api/v1/governance/files/{attachment_id}/access`
Record a file access event (for audit).

**Permissions**: `attachment:read`

### Query params
`access_type=download|view|preview` (default `download`).

### Response — `200 OK`
```json
{
  "id": "fa1...",
  "attachment_id": "at1...",
  "user_id": "a8...",
  "organization_id": "c4...",
  "access_type": "download",
  "ip_address": "203.0.113.17",
  "timestamp": "2026-04-15T10:55:00Z"
}
```

---

## `GET /api/v1/governance/files/access-logs`
List file access events. **Permissions**: `audit:read`.

### Query params: `attachment_id`, `user_id`, `offset`, `limit` (1..200).

---

# 12. Operational Search & Dashboard

Responses from search routes are passed through `mask_response_fields(...)`
with the caller's most-restrictive role, so PII fields such as
`phone`, `email`, `address`, `date_of_birth`, and `full_name` appear masked
for non-admins.

## `POST /api/v1/search/patients`
Create a patient record. **Permissions**: `patient:create`.

### Request body
```json
{
  "full_name": "John Smith",
  "date_of_birth": "1980-05-12",
  "gender": "male",
  "phone": "+1-555-0100",
  "email": "john.smith@example.com",
  "address": "221B Baker Street",
  "medical_record_number": "MRN-0001"
}
```

### Response — `201 Created` — masked `PatientResponse` (admins see unmasked).

---

## `GET /api/v1/search/patients`
Search patients. **Permissions**: `patient:read`.
Filters: `name`, `status`, `gender`, `mrn`, `offset`, `limit`.

### Response — `200 OK` — masked array.

---

## `POST /api/v1/search/doctors`
Create a doctor. **Permissions**: `doctor:create`.

### Request body
```json
{
  "full_name": "Dr. Alice Chen",
  "specialization": "Cardiology",
  "license_number": "LIC-CC-33221",
  "phone": "+1-555-0200",
  "email": "a.chen@example.com",
  "department": "Internal Medicine"
}
```

### Response — `201 Created` — masked `DoctorResponse`.

---

## `GET /api/v1/search/doctors`
Search doctors. **Permissions**: `doctor:read`.
Filters: `name`, `specialization`, `department`, `status`, `offset`, `limit`.

---

## `POST /api/v1/search/appointments`
Create an appointment. **Permissions**: `appointment:create`.

### Request body
```json
{
  "patient_id": "pa1...",
  "doctor_id":  "do1...",
  "scheduled_at": "2026-04-20T09:00:00Z",
  "duration_minutes": 30,
  "appointment_type": "consultation",
  "notes": "Follow-up for April cardiology visit"
}
```

### Response — `201 Created` — `AppointmentResponse` (no PII masking).

---

## `GET /api/v1/search/appointments`
Search appointments. **Permissions**: `appointment:read`.
Filters: `patient_id`, `doctor_id`, `status`, `date_from`, `date_to`,
`appointment_type`, `offset`, `limit`.

---

## `POST /api/v1/search/expenses`
Create an expense. **Permissions**: `expense:create`.

### Request body
```json
{
  "category": "pharmacy",
  "description": "Monthly insulin order",
  "amount": 4215.75,
  "currency": "USD",
  "expense_date": "2026-04-10",
  "vendor": "MedSupply Co.",
  "department": "Pharmacy"
}
```

### Response — `201 Created` — `ExpenseResponse`.

---

## `GET /api/v1/search/expenses`
Search expenses. **Permissions**: `expense:read`.
Filters: `category`, `department`, `approval_status`, `date_from`, `date_to`,
`min_amount`, `max_amount`, `offset`, `limit`.

---

## `GET /api/v1/search/dashboard`
Return aggregated operational counters for the org.

**Permissions**: `metrics:read`

### Response — `200 OK`
```json
{
  "total_patients": 128,
  "total_doctors": 14,
  "total_appointments": 402,
  "upcoming_appointments": 37,
  "total_expenses": 58421.50,
  "pending_expenses": 5,
  "appointments_today": 8
}
```

---

# 13. Data Dictionary

## `POST /api/v1/data-dictionary/`
Register a field definition for the governance catalogue.

**Permissions**: `validation:create`

### Request body
```json
{
  "entity_type": "patient",
  "field_name": "medical_record_number",
  "data_type": "string",
  "display_name": "MRN",
  "description": "Medical Record Number",
  "is_required": true,
  "is_sensitive": false,
  "validation_rules": { "pattern": "^MRN-\\d{4,}$" },
  "allowed_values": null,
  "default_value": null,
  "owner": "records-team"
}
```

| Field       | Rules                                                               |
|-------------|---------------------------------------------------------------------|
| `data_type` | `string` \| `integer` \| `float` \| `date` \| `datetime` \| `boolean` \| `uuid` \| `json` |

### Response — `201 Created`
```json
{
  "id": "dd1...",
  "organization_id": "c4...",
  "entity_type": "patient",
  "field_name": "medical_record_number",
  "display_name": "MRN",
  "description": "Medical Record Number",
  "data_type": "string",
  "is_required": true,
  "is_sensitive": false,
  "validation_rules": { "pattern": "^MRN-\\d{4,}$" },
  "allowed_values": null,
  "default_value": null,
  "owner": "records-team",
  "is_active": true,
  "created_at": "2026-04-15T11:00:00Z"
}
```

---

## `GET /api/v1/data-dictionary/`
List dictionary entries. **Permissions**: `validation:read`.
Filters: `entity_type`, `is_sensitive`, `offset`, `limit` (1..500).

---

## `GET /api/v1/data-dictionary/{entry_id}`
Fetch a single entry. **Permissions**: `validation:read`.

---

## `PATCH /api/v1/data-dictionary/{entry_id}`
Update mutable fields on an entry.

**Permissions**: `validation:create`

### Request body (any subset)
```json
{
  "display_name": "MRN (hospital-wide)",
  "is_sensitive": true,
  "is_active": true
}
```

### Response — `200 OK` — updated `DataDictionaryResponse`.

---

# 14. Import Governance (Batches)

## `POST /api/v1/import-batches/`
Create an import batch — an envelope for a bulk load of records, including
data-lineage metadata.

**Permissions**: `validation:create`

### Request body
```json
{
  "entity_type": "patient",
  "source_name": "epic-export-2026-04-15.csv",
  "total_rows": 5000,
  "lineage_metadata": { "source_system": "Epic", "checksum": "sha256:..." }
}
```

### Response — `201 Created`
```json
{
  "id": "ib1...",
  "organization_id": "c4...",
  "entity_type": "patient",
  "source_name": "epic-export-2026-04-15.csv",
  "status": "pending",
  "total_rows": 5000,
  "success_count": 0,
  "error_count": 0,
  "imported_by": "a8...",
  "started_at": null,
  "completed_at": null,
  "error_summary": null,
  "lineage_metadata": { "source_system": "Epic", "checksum": "sha256:..." },
  "created_at": "2026-04-15T11:10:00Z"
}
```

---

## `GET /api/v1/import-batches/`
List batches. Filters: `entity_type`, `offset`, `limit` (1..200).

**Permissions**: `validation:read`

---

## `GET /api/v1/import-batches/{batch_id}`
Fetch one batch header. **Permissions**: `validation:read`.

---

## `GET /api/v1/import-batches/{batch_id}/details`
List per-row results.  **Permissions**: `validation:read`.
Filters: `status`, `offset`, `limit` (1..500).

### Response — `200 OK`
```json
[
  {
    "id": "ibd1...",
    "batch_id": "ib1...",
    "row_number": 42,
    "status": "error",
    "source_data": { "full_name": "", "mrn": "MRN-0042" },
    "error_details": { "missing": ["full_name"] },
    "created_entity_id": null,
    "validation_error_id": "ve1...",
    "created_at": "2026-04-15T11:12:00Z"
  }
]
```

---

## `POST /api/v1/import-batches/{batch_id}/rows`
Ingest a batch of rows. Each row is validated against the batch's
`entity_type`; successes are created, failures are recorded with linked
`validation_error_log` entries.

**Permissions**: `validation:create`

### Request body
```json
{
  "rows": [
    { "full_name": "Jane Roe", "medical_record_number": "MRN-0100" },
    { "full_name": "",          "medical_record_number": "MRN-0101" }
  ]
}
```

### Response — `200 OK`
```json
{
  "total": 2,
  "success": 1,
  "errors": 1,
  "details": [
    { "row_number": 1, "status": "success", "created_entity_id": "pa2..." },
    { "row_number": 2, "status": "error",   "error_details": { "missing": ["full_name"] } }
  ]
}
```

---

## `POST /api/v1/import-batches/{batch_id}/complete`
Close a batch; sets `status=completed` and `completed_at=<now>`.

**Permissions**: `validation:create`

### Response — `200 OK` — updated `ImportBatchResponse`.

---

# 15. Audit Logs

## `GET /api/v1/audit-logs/`
List audit events for the active organization. Audit logs are append-only and
immutable at the DB layer (PostgreSQL trigger blocks `UPDATE`/`DELETE`).

**Permissions**: `audit:read`

### Query params
| Name      | Type   | Default | Notes                                                     |
|-----------|--------|---------|-----------------------------------------------------------|
| `action`  | string |  —      | e.g. `user.login`, `workflow.task.approve`                |
| `user_id` | uuid   |  —      |                                                           |
| `offset`  | int    | `0`     | `>=0`                                                     |
| `limit`   | int    | `50`    | `1..200`                                                  |

### Response — `200 OK`
```json
[
  {
    "id": "au1...",
    "user_id": "a8...",
    "organization_id": "c4...",
    "action": "workflow.task.approve",
    "resource_type": "task_assignment",
    "resource_id": "ta1...",
    "metadata_json": { "comment": "Approved" },
    "ip_address": "203.0.113.17",
    "timestamp": "2026-04-15T11:15:00Z"
  }
]
```

### Known audit `action` values
```
user.register, user.login, user.login_failed, user.logout, user.locked,
org.create, org.join,
role.assign, role.revoke, permission.assign, permission.revoke,
workflow.definition.create, workflow.instance.create,
workflow.node.transition, workflow.task.approve, workflow.task.reject,
workflow.instance.complete,
workflow.sla.reminder, workflow.sla.escalation, workflow.comment.add,
export.requested, export.completed, export.failed,
metrics.snapshot,
validation.run, validation.rule.create,
version.snapshot, version.rollback,
file.access, file.uploaded,
file.upload.validated, file.upload.rejected,
password.reset.requested, password.reset.completed, password.reset.failed,
backup.completed, backup.failed, archive.retention.enforced,
data_dictionary.create, data_dictionary.update,
import_batch.create, import_batch.complete,
export.field_policy.create, export.field_policy.update,
patient.create, doctor.create, appointment.create, expense.create
```

---

# 16. Health

## `GET /health`
Unauthenticated liveness probe. Returns `{"status":"ok"}`. Used by Docker
healthchecks and load balancers. Not under `/api/v1`.

---

# Appendix A — Permission matrix

Permissions are stored as (`resource`, `action`) pairs and mapped to roles by
`role_permissions`. The seed data below is applied whenever a new organization
is created (see `app.services.rbac_service.seed_default_roles`).

| Permission            | admin | reviewer | user | auditor |
|-----------------------|:-----:|:--------:|:----:|:-------:|
| `user:create`         |  ✓    |          |      |         |
| `user:read`           |  ✓    |   ✓      |  ✓   |   ✓     |
| `user:update`         |  ✓    |          |      |         |
| `user:delete`         |  ✓    |          |      |         |
| `org:create`          |  ✓    |          |      |         |
| `org:read`            |  ✓    |   ✓      |  ✓   |   ✓     |
| `org:update`          |  ✓    |          |      |         |
| `org:delete`          |  ✓    |          |      |         |
| `role:create`         |  ✓    |          |      |         |
| `role:read`           |  ✓    |   ✓      |      |   ✓     |
| `role:update`         |  ✓    |          |      |         |
| `role:delete`         |  ✓    |          |      |         |
| `role:assign`         |  ✓    |          |      |         |
| `role:revoke`         |  ✓    |          |      |         |
| `audit:read`          |  ✓    |   ✓      |      |   ✓     |
| `attachment:create`   |  ✓    |          |  ✓   |         |
| `attachment:read`     |  ✓    |   ✓      |  ✓   |         |
| `attachment:delete`   |  ✓    |          |      |         |
| `workflow:create`     |  ✓    |          |  ✓   |         |
| `workflow:read`       |  ✓    |   ✓      |  ✓   |   ✓     |
| `workflow:update`     |  ✓    |          |      |         |
| `workflow:delete`     |  ✓    |          |      |         |
| `workflow:approve`    |  ✓    |   ✓      |      |         |
| `workflow:assign`     |  ✓    |          |      |         |
| `export:create`       |  ✓    |          |      |         |
| `export:read`         |  ✓    |   ✓      |      |   ✓     |
| `metrics:create`      |  ✓    |          |      |         |
| `metrics:read`        |  ✓    |   ✓      |  ✓   |   ✓     |
| `validation:create`   |  ✓    |          |      |         |
| `validation:read`     |  ✓    |   ✓      |      |   ✓     |
| `version:create`      |  ✓    |          |      |         |
| `version:read`        |  ✓    |   ✓      |      |   ✓     |
| `version:rollback`    |  ✓    |          |      |         |
| `patient:create`      |  ✓    |          |  ✓   |         |
| `patient:read`        |  ✓    |   ✓      |  ✓   |   ✓     |
| `doctor:create`       |  ✓    |          |      |         |
| `doctor:read`         |  ✓    |   ✓      |  ✓   |   ✓     |
| `appointment:create`  |  ✓    |          |  ✓   |         |
| `appointment:read`    |  ✓    |   ✓      |  ✓   |   ✓     |
| `expense:create`      |  ✓    |          |  ✓   |         |
| `expense:read`        |  ✓    |   ✓      |  ✓   |   ✓     |

---

# Appendix B — Masking behaviour

Applied by `app.services.masking_service.mask_response_fields`:

| Field                                 | admin | reviewer | user | auditor |
|---------------------------------------|:-----:|:--------:|:----:|:-------:|
| `id_number`                           | none  | partial  | partial | **full** |
| `phone`                               | none  | partial  | partial | partial |
| `email`                               | none  | partial  | partial | partial |
| `full_name`                           | none  | none     | none  | partial |
| `address`, `ssn`, `passport`, `date_of_birth` (default) | none | **full** | **full** | **full** |

- `none`   → value returned as-is
- `partial` → e.g. `"12345678"` → `"12****78"`
- `full`    → replaced with `"***"`

---

# Appendix C — Pagination convention

All list endpoints accept `offset` (default `0`, `>=0`) and `limit`
(default `50` unless otherwise documented; per-endpoint maxima apply).
Responses are plain JSON arrays sorted by descending `created_at` unless
stated otherwise.
