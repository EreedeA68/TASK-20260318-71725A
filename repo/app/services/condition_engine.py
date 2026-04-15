"""Minimal JSON-based condition evaluator for workflow transitions.

Condition format (stored in ProcessTransition.condition_expression):

  Comparison:
    {"field": "amount", "op": "gt", "value": 10000}

  Logical AND:
    {"and": [<condition>, <condition>, ...]}

  Logical OR:
    {"or": [<condition>, <condition>, ...]}

  Logical NOT:
    {"not": <condition>}

  Always-true (default transition):
    null  or  {}

Supported operators: eq, neq, gt, gte, lt, lte, in, not_in, contains
"""

from typing import Any

_OPERATORS: dict[str, Any] = {
    "eq": lambda a, b: a == b,
    "neq": lambda a, b: a != b,
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
    "in": lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
    "contains": lambda a, b: b in a,
}


def _resolve_field(context: dict, field: str) -> Any:
    """Resolve a dotted field path from context.  e.g. 'request.amount'."""
    parts = field.split(".")
    current = context
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def evaluate_condition(condition: dict | None, context: dict) -> bool:
    """Evaluate a condition expression against a context dict.

    Returns True if the condition is satisfied (or is empty/null).
    """
    if not condition:
        return True

    # Logical combinators
    if "and" in condition:
        return all(evaluate_condition(c, context) for c in condition["and"])

    if "or" in condition:
        return any(evaluate_condition(c, context) for c in condition["or"])

    if "not" in condition:
        return not evaluate_condition(condition["not"], context)

    # Leaf comparison
    field = condition.get("field")
    op = condition.get("op")
    value = condition.get("value")

    if not field or not op:
        return False  # Malformed leaf condition fails-safe to prevent unintended routing

    operator_fn = _OPERATORS.get(op)
    if operator_fn is None:
        raise ValueError(f"Unknown condition operator: {op}")

    field_value = _resolve_field(context, field)
    if field_value is None:
        return False

    return operator_fn(field_value, value)


def validate_condition_schema(condition: dict | None) -> list[str]:
    """Validate a condition expression structure at definition time.

    Returns a list of error messages. An empty list means the schema is valid.
    This catches malformed conditions early — before they can silently
    affect workflow routing at runtime.
    """
    if not condition:
        return []  # null / {} is a valid default transition

    errors: list[str] = []

    # Logical combinators
    if "and" in condition:
        if not isinstance(condition["and"], list):
            return ['"and" value must be a list of conditions']
        for i, sub in enumerate(condition["and"]):
            for err in validate_condition_schema(sub):
                errors.append(f"and[{i}]: {err}")
        return errors

    if "or" in condition:
        if not isinstance(condition["or"], list):
            return ['"or" value must be a list of conditions']
        for i, sub in enumerate(condition["or"]):
            for err in validate_condition_schema(sub):
                errors.append(f"or[{i}]: {err}")
        return errors

    if "not" in condition:
        if not isinstance(condition["not"], dict):
            return ['"not" value must be a condition object']
        return [f"not: {err}" for err in validate_condition_schema(condition["not"])]

    # Leaf comparison — must have field, op, and value
    field = condition.get("field")
    op = condition.get("op")

    if not field:
        errors.append('Leaf condition missing required "field" key')
    if not op:
        errors.append('Leaf condition missing required "op" key')
    elif op not in _OPERATORS:
        errors.append(f'Unknown operator "{op}"; must be one of: {", ".join(sorted(_OPERATORS))}')
    if "value" not in condition:
        errors.append('Leaf condition missing required "value" key')

    return errors
