"""Role-based data desensitization service.

Applies field-level masking based on the user's role:
  - admin  → no masking (full data)
  - reviewer → partial masking on PII
  - user → partial masking on PII
  - auditor → full masking on PII, partial on contact

Masking levels:
  - none:    return the original value
  - partial: show first/last characters, mask the middle  (e.g. "12345678" → "12****78")
  - full:    replace entire value with "***"
"""

import logging
from typing import Any

logger = logging.getLogger("masking_service")

from app.core.constants import MaskingLevel, RoleType

# ── Policy: role → field → masking level ──
# Fields not listed here are returned unmasked.
_MASKING_POLICY: dict[str, dict[str, MaskingLevel]] = {
    RoleType.ADMIN: {},  # admin sees everything
    RoleType.REVIEWER: {
        "id_number": MaskingLevel.PARTIAL,
        "phone": MaskingLevel.PARTIAL,
        "email": MaskingLevel.PARTIAL,
        "full_name": MaskingLevel.NONE,
    },
    RoleType.USER: {
        "id_number": MaskingLevel.PARTIAL,
        "phone": MaskingLevel.PARTIAL,
        "email": MaskingLevel.PARTIAL,
        "full_name": MaskingLevel.NONE,
    },
    RoleType.AUDITOR: {
        "id_number": MaskingLevel.FULL,
        "phone": MaskingLevel.PARTIAL,
        "email": MaskingLevel.PARTIAL,
        "full_name": MaskingLevel.PARTIAL,
    },
}

# Canonical set of sensitive field names
SENSITIVE_FIELDS: set[str] = {
    "id_number", "phone", "email", "full_name",
    "address", "ssn", "passport", "date_of_birth",
}


def _mask_full(value: str) -> str:
    return "***"


def _mask_partial(value: str) -> str:
    if len(value) <= 4:
        return "***"
    show = max(1, len(value) // 4)
    return value[:show] + "*" * (len(value) - show * 2) + value[-show:]


def mask_value(value: Any, level: MaskingLevel) -> Any:
    """Apply a masking level to a single value."""
    if value is None or level == MaskingLevel.NONE:
        return value
    s = str(value)
    if level == MaskingLevel.FULL:
        return _mask_full(s)
    return _mask_partial(s)


def get_field_masking_level(role: str, field_name: str) -> MaskingLevel:
    """Return the masking level for a given role and field name."""
    policy = _MASKING_POLICY.get(role, {})
    if field_name in policy:
        return policy[field_name]
    # Fields in SENSITIVE_FIELDS not explicitly in the role policy
    # default to FULL masking for safety — except for admin
    if role == RoleType.ADMIN:
        return MaskingLevel.NONE
    if field_name in SENSITIVE_FIELDS:
        return MaskingLevel.FULL
    return MaskingLevel.NONE


def mask_record(record: dict, role: str) -> dict:
    """Apply role-based masking to all fields of a flat dict record."""
    result = {}
    for key, value in record.items():
        level = get_field_masking_level(role, key)
        result[key] = mask_value(value, level)
    return result


def mask_records(records: list[dict], role: str) -> list[dict]:
    """Apply role-based masking to a list of records."""
    return [mask_record(r, role) for r in records]


def mask_response_fields(data: dict, role: str) -> dict:
    """Apply role-based masking to an API response dict.

    This is used for direct API responses (not just exports) to ensure
    sensitive fields are desensitized based on the caller's role.
    """
    return mask_record(data, role)
