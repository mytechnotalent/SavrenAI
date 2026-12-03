"""Validate tool-call arguments against advertised JSON schemas."""

from __future__ import annotations

from typing import Any

_TYPES = {
    "object": dict,
    "dict": dict,
    "array": list,
    "list": list,
    "string": str,
    "str": str,
    "integer": int,
    "int": int,
    "number": (int, float),
    "boolean": bool,
    "bool": bool,
}


def validate_arguments(schema: Any, arguments: Any) -> list[str]:
    """Return human-readable issues for one tool call.

    Parameters
    ----------
    schema : Any
        Parameter schema advertised for the tool.
    arguments : Any
        Parsed tool-call arguments.

    Returns
    -------
    list[str]
        Problems found, empty when the call is valid.
    """
    if not isinstance(schema, dict) or not schema:
        return []
    if not isinstance(arguments, dict):
        return ["arguments must be an object"]
    issues = _required_issues(schema, arguments)
    issues.extend(_unknown_issues(schema, arguments))
    issues.extend(_value_issues(schema, arguments))
    return issues


def _required_issues(schema: dict, arguments: dict) -> list[str]:
    """Return missing required parameters.

    Parameters
    ----------
    schema : dict
        Parameter schema.
    arguments : dict
        Parsed arguments.

    Returns
    -------
    list[str]
        Missing-parameter issues.
    """
    names = schema.get("required") or []
    return [
        f"missing required parameter: {name!r}"
        for name in names
        if name not in arguments
    ]


def _unknown_issues(schema: dict, arguments: dict) -> list[str]:
    """Return parameters the schema does not declare.

    Parameters
    ----------
    schema : dict
        Parameter schema.
    arguments : dict
        Parsed arguments.

    Returns
    -------
    list[str]
        Unexpected-parameter issues.
    """
    properties = schema.get("properties") or {}
    if not properties or schema.get("additionalProperties"):
        return []
    return [
        f"unexpected parameter: {name!r}"
        for name in arguments
        if name not in properties
    ]


def _value_issues(schema: dict, arguments: dict) -> list[str]:
    """Return type and value issues for supplied parameters.

    Parameters
    ----------
    schema : dict
        Parameter schema.
    arguments : dict
        Parsed arguments.

    Returns
    -------
    list[str]
        Field issues.
    """
    properties = schema.get("properties") or {}
    issues: list[str] = []
    for name, value in arguments.items():
        prop = properties.get(name)
        if prop:
            issues.extend(_field_issues(name, value, prop))
    return issues


def _field_issues(name: str, value: Any, prop: dict) -> list[str]:
    """Return issues for one field value.

    Parameters
    ----------
    name : str
        Field name.
    value : Any
        Field value.
    prop : dict
        Field schema.

    Returns
    -------
    list[str]
        Type or constraint issues.
    """
    issues = _type_issues(name, value, prop)
    if issues:
        return issues
    return _constraint_issues(name, value, prop)


def _type_issues(name: str, value: Any, prop: dict) -> list[str]:
    """Return type and nested issues for one field.

    Parameters
    ----------
    name : str
        Field name.
    value : Any
        Field value.
    prop : dict
        Field schema.

    Returns
    -------
    list[str]
        Type or nested issues.
    """
    expected = prop.get("type")
    if not expected:
        return []
    if not _matches(value, expected):
        kind = _kind(value)
        return [f"parameter {name!r}: expected {expected}, got {kind}"]
    return _nested_issues(name, value, prop)


def _matches(value: Any, expected: Any) -> bool:
    """Report whether a value matches a JSON Schema type.

    Parameters
    ----------
    value : Any
        Candidate value.
    expected : Any
        Declared type or list of types.

    Returns
    -------
    bool
        Whether the value matches.
    """
    if isinstance(expected, list):
        return _union_matches(value, expected)
    special = _special_match(value, expected)
    if special is not None:
        return special
    return _regular_match(value, expected)


def _union_matches(value: Any, expected: list) -> bool:
    """Report whether a value matches any type in a union.

    Parameters
    ----------
    value : Any
        Candidate value.
    expected : list
        Declared types.

    Returns
    -------
    bool
        Whether any type matches.
    """
    return any(_matches(value, item) for item in expected)


def _regular_match(value: Any, expected: Any) -> bool:
    """Report whether a value matches a non-union type.

    Parameters
    ----------
    value : Any
        Candidate value.
    expected : Any
        Declared type.

    Returns
    -------
    bool
        Whether the value matches.
    """
    if expected in ("integer", "int", "number"):
        return _number_matches(value, expected)
    check = _TYPES.get(expected)
    if check is None:
        return True
    return isinstance(value, check)


def _special_match(value: Any, expected: Any):
    """Return a union, any, or null match, or None.

    Parameters
    ----------
    value : Any
        Candidate value.
    expected : Any
        Declared type.

    Returns
    -------
    bool or None
        The special match, or None for a regular type.
    """
    if expected == "any":
        return True
    if expected == "null":
        return value is None
    return None


def _number_matches(value: Any, expected: str) -> bool:
    """Report whether a value matches a numeric JSON Schema type.

    Parameters
    ----------
    value : Any
        Candidate value.
    expected : str
        Declared numeric type.

    Returns
    -------
    bool
        Whether the value matches.
    """
    if isinstance(value, bool):
        return False
    if expected == "number":
        return isinstance(value, (int, float))
    return isinstance(value, int)


def _nested_issues(name: str, value: Any, prop: dict) -> list[str]:
    """Return issues inside an object or array value.

    Parameters
    ----------
    name : str
        Field name.
    value : Any
        Field value.
    prop : dict
        Field schema.

    Returns
    -------
    list[str]
        Nested issues.
    """
    expected = prop.get("type")
    if expected in ("object", "dict") and isinstance(value, dict):
        return [f"{name}.{item}" for item in validate_arguments(prop, value)]
    if expected in ("array", "list") and isinstance(value, list):
        return _array_issues(name, value, prop.get("items") or {})
    return []


def _array_issues(name: str, values: list, item_schema: dict) -> list[str]:
    """Return issues for array elements.

    Parameters
    ----------
    name : str
        Field name.
    values : list
        Array values.
    item_schema : dict
        Item schema.

    Returns
    -------
    list[str]
        Element issues.
    """
    issues: list[str] = []
    for index, value in enumerate(values):
        issues.extend(_field_issues(f"{name}[{index}]", value, item_schema))
    return issues


def _constraint_issues(name: str, value: Any, prop: dict) -> list[str]:
    """Return value-constraint issues.

    Parameters
    ----------
    name : str
        Field name.
    value : Any
        Field value.
    prop : dict
        Field schema.

    Returns
    -------
    list[str]
        Constraint issues.
    """
    allowed = prop.get("enum")
    if allowed and value not in allowed:
        return [f"parameter {name!r}: expected one of {allowed}"]
    return []


def _kind(value: Any) -> str:
    """Return a human-readable JSON type name.

    Parameters
    ----------
    value : Any
        Candidate value.

    Returns
    -------
    str
        Type name.
    """
    for name, check in _KIND_CHECKS:
        if check(value):
            return name
    return type(value).__name__


_KIND_CHECKS = (
    ("null", lambda value: value is None),
    ("boolean", lambda value: isinstance(value, bool)),
    (
        "integer",
        lambda value: isinstance(value, int) and not isinstance(value, bool),
    ),
    ("number", lambda value: isinstance(value, float)),
    ("string", lambda value: isinstance(value, str)),
    ("array", lambda value: isinstance(value, list)),
    ("object", lambda value: isinstance(value, dict)),
)
