"""Condition engine edge case tests.

Tests null context, missing fields, type mismatches, nested paths,
and all logical combinators.
"""

import pytest

from app.services.condition_engine import evaluate_condition, _resolve_field


class TestBasicOperators:
    def test_eq(self):
        assert evaluate_condition({"field": "x", "op": "eq", "value": 5}, {"x": 5})

    def test_neq(self):
        assert evaluate_condition({"field": "x", "op": "neq", "value": 5}, {"x": 3})

    def test_gt(self):
        assert evaluate_condition({"field": "x", "op": "gt", "value": 10}, {"x": 15})

    def test_gte(self):
        assert evaluate_condition({"field": "x", "op": "gte", "value": 10}, {"x": 10})

    def test_lt(self):
        assert evaluate_condition({"field": "x", "op": "lt", "value": 10}, {"x": 5})

    def test_lte(self):
        assert evaluate_condition({"field": "x", "op": "lte", "value": 10}, {"x": 10})

    def test_in(self):
        assert evaluate_condition(
            {"field": "status", "op": "in", "value": ["a", "b", "c"]},
            {"status": "b"},
        )

    def test_not_in(self):
        assert evaluate_condition(
            {"field": "status", "op": "not_in", "value": ["x", "y"]},
            {"status": "z"},
        )

    def test_contains(self):
        assert evaluate_condition(
            {"field": "tags", "op": "contains", "value": "urgent"},
            {"tags": ["urgent", "review"]},
        )


class TestLogicalCombinators:
    def test_and_all_true(self):
        cond = {"and": [
            {"field": "x", "op": "gt", "value": 0},
            {"field": "y", "op": "lt", "value": 10},
        ]}
        assert evaluate_condition(cond, {"x": 5, "y": 3})

    def test_and_one_false(self):
        cond = {"and": [
            {"field": "x", "op": "gt", "value": 0},
            {"field": "y", "op": "gt", "value": 100},
        ]}
        assert not evaluate_condition(cond, {"x": 5, "y": 3})

    def test_or_one_true(self):
        cond = {"or": [
            {"field": "x", "op": "eq", "value": 999},
            {"field": "y", "op": "eq", "value": 3},
        ]}
        assert evaluate_condition(cond, {"x": 5, "y": 3})

    def test_or_all_false(self):
        cond = {"or": [
            {"field": "x", "op": "eq", "value": 999},
            {"field": "y", "op": "eq", "value": 999},
        ]}
        assert not evaluate_condition(cond, {"x": 5, "y": 3})

    def test_not(self):
        cond = {"not": {"field": "x", "op": "eq", "value": 5}}
        assert evaluate_condition(cond, {"x": 3})
        assert not evaluate_condition(cond, {"x": 5})

    def test_nested_combinators(self):
        cond = {"and": [
            {"or": [
                {"field": "a", "op": "eq", "value": 1},
                {"field": "b", "op": "eq", "value": 2},
            ]},
            {"not": {"field": "c", "op": "eq", "value": 0}},
        ]}
        assert evaluate_condition(cond, {"a": 1, "b": 99, "c": 5})
        assert not evaluate_condition(cond, {"a": 1, "b": 99, "c": 0})


class TestEdgeCases:
    def test_null_condition(self):
        assert evaluate_condition(None, {"x": 1})

    def test_empty_condition(self):
        assert evaluate_condition({}, {"x": 1})

    def test_missing_field_returns_false(self):
        assert not evaluate_condition(
            {"field": "nonexistent", "op": "eq", "value": 5},
            {"x": 1},
        )

    def test_null_context_with_condition(self):
        assert not evaluate_condition(
            {"field": "x", "op": "eq", "value": 5},
            {},
        )

    def test_unknown_operator_raises(self):
        with pytest.raises(ValueError, match="Unknown condition operator"):
            evaluate_condition(
                {"field": "x", "op": "banana", "value": 5},
                {"x": 1},
            )

    def test_malformed_condition_no_field(self):
        """Condition without field or op fails-safe to False."""
        assert not evaluate_condition({"value": 5}, {"x": 1})

    def test_malformed_condition_no_op(self):
        """Condition with field but no op fails-safe to False."""
        assert not evaluate_condition({"field": "x", "value": 5}, {"x": 1})


class TestDottedFieldPaths:
    def test_nested_field(self):
        assert evaluate_condition(
            {"field": "request.amount", "op": "gt", "value": 1000},
            {"request": {"amount": 5000}},
        )

    def test_deeply_nested_field(self):
        assert evaluate_condition(
            {"field": "a.b.c", "op": "eq", "value": "deep"},
            {"a": {"b": {"c": "deep"}}},
        )

    def test_missing_nested_field(self):
        assert not evaluate_condition(
            {"field": "a.b.c", "op": "eq", "value": "x"},
            {"a": {"b": {}}},
        )

    def test_resolve_field_non_dict_intermediate(self):
        result = _resolve_field({"a": "string_not_dict"}, "a.b")
        assert result is None

    def test_resolve_field_empty_context(self):
        result = _resolve_field({}, "a.b.c")
        assert result is None


class TestTypeMismatchBehavior:
    def test_string_gt_comparison(self):
        """String comparison with gt should work via Python's natural ordering."""
        assert evaluate_condition(
            {"field": "name", "op": "gt", "value": "apple"},
            {"name": "banana"},
        )

    def test_none_field_value(self):
        """If the field resolves to None, condition returns False."""
        assert not evaluate_condition(
            {"field": "x", "op": "eq", "value": 5},
            {"x": None},
        )


class TestSchemaValidation:
    """Tests for validate_condition_schema — catches malformed conditions at definition time."""

    def test_null_is_valid(self):
        from app.services.condition_engine import validate_condition_schema
        assert validate_condition_schema(None) == []

    def test_empty_dict_is_valid(self):
        from app.services.condition_engine import validate_condition_schema
        assert validate_condition_schema({}) == []

    def test_valid_leaf(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"field": "x", "op": "eq", "value": 5})
        assert errors == []

    def test_missing_field_key(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"op": "eq", "value": 5})
        assert any("field" in e.lower() for e in errors)

    def test_missing_op_key(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"field": "x", "value": 5})
        assert any("op" in e.lower() for e in errors)

    def test_missing_value_key(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"field": "x", "op": "eq"})
        assert any("value" in e.lower() for e in errors)

    def test_unknown_operator(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"field": "x", "op": "banana", "value": 1})
        assert any("banana" in e for e in errors)

    def test_valid_and(self):
        from app.services.condition_engine import validate_condition_schema
        cond = {"and": [
            {"field": "a", "op": "eq", "value": 1},
            {"field": "b", "op": "gt", "value": 0},
        ]}
        assert validate_condition_schema(cond) == []

    def test_nested_error_in_and(self):
        from app.services.condition_engine import validate_condition_schema
        cond = {"and": [
            {"field": "a", "op": "eq", "value": 1},
            {"op": "gt", "value": 0},  # missing field
        ]}
        errors = validate_condition_schema(cond)
        assert len(errors) == 1
        assert "and[1]" in errors[0]

    def test_valid_not(self):
        from app.services.condition_engine import validate_condition_schema
        cond = {"not": {"field": "x", "op": "eq", "value": 0}}
        assert validate_condition_schema(cond) == []

    def test_invalid_not_type(self):
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"not": "bad"})
        assert any("not" in e.lower() for e in errors)

    def test_completely_empty_leaf(self):
        """A dict with no recognized keys should fail validation."""
        from app.services.condition_engine import validate_condition_schema
        errors = validate_condition_schema({"random_key": 42})
        assert len(errors) >= 2  # missing field, op, and value


class TestWorkflowRejectsInvalidCondition:
    """Integration: workflow definition creation rejects malformed conditions."""

    def test_create_definition_with_bad_condition(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/workflows/definitions", json={
            "name": "Bad Condition Workflow",
            "type": "resource_application",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "review", "type": "approval", "ordering": 1,
                 "config": {"strategy": "all"}},
                {"name": "end", "type": "end", "ordering": 2},
            ],
            "transitions": [
                {"from_node_name": "start", "to_node_name": "review",
                 "condition_expression": {"op": "eq", "value": 5}},  # missing "field"
                {"from_node_name": "review", "to_node_name": "end"},
            ],
        }, headers=oh)
        assert resp.status_code == 400
        assert "field" in resp.json()["detail"].lower()

    def test_create_definition_with_valid_condition(self, client, admin_org):
        _, oh = admin_org
        resp = client.post("/api/v1/workflows/definitions", json={
            "name": "Good Condition Workflow",
            "type": "resource_application",
            "nodes": [
                {"name": "start", "type": "start", "ordering": 0},
                {"name": "check", "type": "condition", "ordering": 1},
                {"name": "end", "type": "end", "ordering": 2},
            ],
            "transitions": [
                {"from_node_name": "start", "to_node_name": "check"},
                {"from_node_name": "check", "to_node_name": "end",
                 "condition_expression": {"field": "amount", "op": "gt", "value": 1000}},
            ],
        }, headers=oh)
        assert resp.status_code == 201
