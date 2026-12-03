"""Offline tests for tool-call argument validation."""

from __future__ import annotations

import unittest

from meta_harness.tool_schema import validate_arguments

_SCHEMA = {
    "type": "object",
    "properties": {
        "base": {"type": "integer"},
        "unit": {"type": "string", "enum": ["cm", "m"]},
        "tags": {"type": "array", "items": {"type": "string"}},
        "meta": {
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "required": ["ok"],
        },
    },
    "required": ["base"],
}


class ToolSchemaTests(unittest.TestCase):
    """Verify the deterministic argument checker."""

    def test_valid_call(self) -> None:
        """A fully valid call has no issues.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The issue list is empty.
        """
        arguments = {
            "base": 3,
            "unit": "cm",
            "tags": ["a"],
            "meta": {"ok": True},
        }
        self.assertEqual(validate_arguments(_SCHEMA, arguments), [])

    def test_missing_required(self) -> None:
        """A missing required parameter is reported.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The issue names the parameter.
        """
        issues = validate_arguments(_SCHEMA, {})
        self.assertIn("missing required parameter: 'base'", issues)

    def test_wrong_scalar_type(self) -> None:
        """A string where an integer is required is reported.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The issue names expected and actual types.
        """
        issues = validate_arguments(_SCHEMA, {"base": "3"})
        self.assertIn("expected integer, got string", issues[0])

    def test_boolean_is_not_integer(self) -> None:
        """A boolean does not satisfy an integer parameter.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The boolean is rejected.
        """
        issues = validate_arguments(_SCHEMA, {"base": True})
        self.assertTrue(issues)

    def test_enum_is_enforced(self) -> None:
        """A value outside the declared enum is rejected.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The allowed values are named.
        """
        issues = validate_arguments(_SCHEMA, {"base": 1, "unit": "ft"})
        self.assertIn("expected one of", issues[0])

    def test_array_items_are_checked(self) -> None:
        """An invalid array element is rejected with its index.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The issue names the element path.
        """
        issues = validate_arguments(_SCHEMA, {"base": 1, "tags": ["a", 2]})
        self.assertIn("tags[1]", issues[0])

    def test_nested_object_is_checked(self) -> None:
        """A nested object is validated recursively.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The nested required field is reported.
        """
        issues = validate_arguments(_SCHEMA, {"base": 1, "meta": {}})
        self.assertIn("meta.missing required parameter: 'ok'", issues[0])

    def test_unexpected_parameter(self) -> None:
        """An undeclared parameter is rejected.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The extra parameter is named.
        """
        issues = validate_arguments(_SCHEMA, {"base": 1, "extra": 2})
        self.assertIn("unexpected parameter: 'extra'", issues)

    def test_empty_schema_is_permissive(self) -> None:
        """A missing schema cannot reject a call.

        Parameters
        ----------
        None

        Returns
        -------
        None
            No issues are produced.
        """
        self.assertEqual(validate_arguments({}, {"anything": 1}), [])

    def test_non_object_arguments_are_rejected(self) -> None:
        """A non-object argument payload is rejected.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The error says arguments must be an object.
        """
        issues = validate_arguments(_SCHEMA, ["base", 1])
        self.assertIn("arguments must be an object", issues)
