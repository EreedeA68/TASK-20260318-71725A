## Business Logic Questions Log (Simplified Format)

### 1. What defines the boundary of “offline environment”?
- **Problem:** Not clear whether internal network services (LAN, internal APIs) are allowed.
- **My Understanding:** System should not depend on external internet services but can operate within a local network.
- **Solution:** Design all services to run locally; allow LAN-based access but block any external API dependency.

---

### 2. How is organization-level data isolation enforced?
- **Problem:** Isolation is mentioned but not defined (row-level, schema-level, or database-level).
- **My Understanding:** Strong isolation is required to prevent cross-organization access.
- **Solution:** Enforce row-level isolation using `organization_id` in all tables with strict query scoping and middleware validation.

---

### 3. How are roles and permissions structured in detail?
- **Problem:** Roles are defined, but permission granularity (RBAC vs ABAC) is unclear.
- **My Understanding:** Permissions depend on both role and resource domain.
- **Solution:** Implement RBAC with resource-action mapping (e.g., `resource:action`) and enforce via middleware.

---

### 4. What constitutes “idempotent approval instance” behavior?
- **Problem:** Same business number within 24 hours must return same result, but handling logic is unclear.
- **My Understanding:** Duplicate submissions should not create new records.
- **Solution:** Use unique `(business_number, time_window)` constraint and return cached result for duplicates.

---

### 5. How are workflow definitions created and modified?
- **Problem:** No clarity on whether workflows are static or configurable at runtime.
- **My Understanding:** Must support dynamic business processes.
- **Solution:** Store workflow definitions in database with versioning; new instances bind to a fixed version.

---

### 6. How are SLA time limits enforced and escalated?
- **Problem:** SLA (48h default) is defined but escalation/reminder behavior is vague.
- **My Understanding:** System should track deadlines and notify/escalate.
- **Solution:** Use background scheduler to monitor deadlines, send reminders, and escalate overdue tasks.

---

### 7. What level of desensitization is required for exported data?
- **Problem:** Desensitization rules are mentioned but not specified (masking, hashing, partial visibility).
- **My Understanding:** Different roles see different levels of sensitive data.
- **Solution:** Implement role-based masking policies (e.g., partial masking for reviewers, full for auditors/admins).

---

### 8. How are operational metrics generated and updated?
- **Problem:** Metrics like activity, SLA, anomalies are listed but computation method is unclear.
- **My Understanding:** Metrics should be derived from system activity logs.
- **Solution:** Use scheduled jobs to compute and store snapshot tables for dashboard queries.

---

### 9. What defines “data quality validation rules”?
- **Problem:** Missing, duplicate, and out-of-bounds checks are mentioned but rules are not configurable.
- **My Understanding:** Validation must be flexible per dataset.
- **Solution:** Store validation rules in data dictionary tables and apply during import pipelines.

---

### 10. How is audit log immutability guaranteed?
- **Problem:** Logs must be immutable, but enforcement mechanism is not specified.
- **My Understanding:** Logs should not be editable or deletable.
- **Solution:** Use append-only tables with restricted permissions and hash chaining for integrity verification.

---

### 11. How are abnormal login attempts tracked across sessions?
- **Problem:** 5 failures in 10 minutes triggers lockout, but scope (IP, user, device) is unclear.
- **My Understanding:** Should be user-based with additional IP tracking.
- **Solution:** Track failed attempts per user + IP; enforce lockout at user level with timestamp checks.

---

### 12. How is attachment ownership validated?
- **Problem:** “Organizational and business ownership” is mentioned but not structurally defined.
- **My Understanding:** Attachments must belong to both an organization and a business record.
- **Solution:** Link attachments to `organization_id` and `business_id`; validate both before access.

---

### 13. How are workflow audit trails structured end-to-end?
- **Problem:** Full-chain audit trail is required but structure is not defined.
- **My Understanding:** Every action in workflow must be traceable.
- **Solution:** Store step-level logs (actor, action, timestamp, comments) linked to approval instance.

---

### 14. What is the retry strategy for failed scheduled tasks?
- **Problem:** “Maximum 3 retries” is defined but retry timing/backoff is unclear.
- **My Understanding:** Retries should not overload the system.
- **Solution:** Implement exponential backoff retry strategy with failure logging after max attempts.

---

### 15. How are file deduplication fingerprints generated?
- **Problem:** Deduplication is required but hashing method is not specified.
- **My Understanding:** Same file content should not be stored twice.
- **Solution:** Use SHA-256 hash of file content as fingerprint and enforce uniqueness.
