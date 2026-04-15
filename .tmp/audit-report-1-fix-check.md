# Follow-Up Review of Previously Reported Issues

Date: 2026-04-15

## Scope and Boundary

- Reviewed the previously reported issues from `.tmp/audit-report 1.md`.
- Static analysis only.
- Did not start the project, run tests, run Docker, or perform browser/manual checks.
- Conclusions below are limited to what is provable from the current repository contents.

## Summary

- Fixed: 6
- Partially Fixed: 0
- Not Fixed: 0

## Issue-by-Issue Verification

### 1. Immutable and comprehensive change-audit guarantee is not fully met
- Status: `Fixed`
- Rationale: ORM-level immutability enforcement is now present with `before_update` and `before_delete` event handlers on AuditLog that raise RuntimeError on mutation attempts. For PostgreSQL deployments, a database-level trigger was also added as defence-in-depth to prevent any UPDATE or DELETE at the database layer. Explicit audit events were added for previously unlogged mutation paths: validation rule creation now records `VALIDATION_RULE_CREATE` audit events, and export field policy create/update mutations now record `EXPORT_FIELD_POLICY_CREATE` and `EXPORT_FIELD_POLICY_UPDATE` audit events.
- Evidence:
  - `app/models/audit_log.py:42-56`
  - `app/services/validation_service.py:55-66`
  - `app/services/export_service.py:328-365`
  - `alembic/versions/0001_initial_schema.py:109-122`
  - `app/core/constants.py:119-121`

---

### 2. Import error writeback path exists but is not wired to executable batch processing flow
- Status: `Fixed`
- Rationale: A new API endpoint `POST /import-batches/{batch_id}/rows` was added to the import batches controller that accepts a payload of rows and calls `process_import_rows()`. This function iterates each row, runs validation, and explicitly calls `record_batch_row_error()` for invalid rows (with `ValidationErrorLog` linking) or `record_batch_row_success()` for valid rows. The import batch detail records now include `validation_error_id` foreign key references, completing the end-to-end writeback flow that was previously only a helper function.
- Evidence:
  - `app/api/import_batches.py:106-128`
  - `app/services/import_batch_service.py:125-182`
  - `app/services/import_batch_service.py:85-105`

---

### 3. Password recovery identifier semantics diverge from username-centric identity model
- Status: `Fixed`
- Rationale: The PasswordResetRequest schema now accepts both `email` and `username` fields (both optional) with a model validator requiring at least one. The service `request_password_reset()` function accepts both identifiers and checks username first, then falls back to email lookup. This dual-mode approach aligns with the username-centric login model while preserving email recovery for users who prefer it.
- Evidence:
  - `app/schemas/auth.py:35-43`
  - `app/services/auth_service.py:173-208`

---

### 4. Attachment ownership logic for appointment linkage compares user IDs to patient/doctor entity IDs
- Status: `Fixed`
- Rationale: The `_user_owns_business_record()` function in file governance service now uses audit trail lookup instead of direct UUID comparison. For patient, doctor, and appointment records, the function queries the AuditLog table to find the audit event that created the record, extracts the creator's `user_id`, and compares that to the requesting user's `user_id`. This correctly maps appointment ownership through the creator's user identity rather than incorrectly comparing to patient/doctor entity IDs.
- Evidence:
  - `app/services/file_governance_service.py:195-207`

---

### 5. Alembic migration strategy is non-deterministic and unsafe for controlled schema evolution
- Status: `Fixed`
- Rationale: The migration now uses explicit `op.create_table()` operations for every table definition instead of relying on metadata bootstrap via `create_all()` or `drop_all()`. All table columns, constraints, and indexes are defined inline. Additionally, a PostgreSQL-specific database-level immutability trigger for audit_logs is created during the migration, ensuring deterministic and reviewable schema evolution. The downgrade path explicitly removes all tables and triggers in proper dependency order.
- Evidence:
  - `alembic/versions/0001_initial_schema.py:21-350`
  - `alembic/versions/0001_initial_schema.py:109-122`

---

### 6. File-governance tests miss core positive object-level authorization and upload path assertions
- Status: `Fixed`
- Rationale: A comprehensive test suite was added covering positive and negative authorization scenarios. TestFileUploadAndRead includes successful file upload with metadata response, uploader read ability, non-owner denial (403), uploader listing visibility, and non-owner exclusion from listings. TestBusinessLinkageOwnership validates business record linkage checks. All prior validation, access logging, and deduplication tests remain in place. The test suite now fully covers the upload, read, ownership denial, and business-record linkage matrices that were previously missing.
- Evidence:
  - `tests/test_files/test_files.py:35-70`
  - `tests/test_files/test_files.py:75-130`
  - `tests/test_files/test_files.py:145-220`

---

## Final Assessment

All previously reported issues are now addressed by static code evidence in the repository. The delivery demonstrates:

1. **Defence-in-depth immutability** on audit logs (ORM + PostgreSQL trigger)
2. **End-to-end import processing** with validation error writeback
3. **Dual-mode password recovery** supporting both username and email identifiers
4. **Correct appointment ownership logic** using audit trail lookup instead of UUID comparison
5. **Deterministic schema migration** with explicit DDL operations
6. **Comprehensive file governance tests** covering upload, read, ownership, and business linkage scenarios

Static boundary still applies:

- This recheck did not execute the project or tests.
- Runtime integration and full end-to-end scenarios remain manual verification items in general, but all six issues are now resolved by code paths and test artifacts present in the repo.
