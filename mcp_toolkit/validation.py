"""A small JSON-schema-style validator, implemented from scratch.

Supported keywords (a deliberate subset of JSON Schema):

- ``type``: one of ``string``, ``integer``, ``number``, ``boolean``,
  ``object``, ``array``, ``null`` (or a list of those)
- ``enum`` and ``const``
- strings: ``minLength``, ``maxLength``, ``pattern`` (regular expression)
- numbers: ``minimum``, ``maximum``, ``exclusiveMinimum``,
  ``exclusiveMaximum``, ``multipleOf``
- arrays: ``items`` (a schema applied to every element), ``minItems``,
  ``maxItems``, ``uniqueItems``
- objects: ``properties``, ``required``, ``additionalProperties``
  (``False`` to forbid extras, or a schema extras must satisfy),
  ``minProperties``, ``maxProperties``
- composition: ``allOf``, ``anyOf``, ``oneOf``, ``not``

Validation collects *all* problems instead of stopping at the first one,
and each message is prefixed with a JSON-path-like location such as
``$.address.zip`` or ``$.tags[2]`` so callers can pinpoint the failure.
"""

from __future__ import annotations

import math
import re
from typing import Any

from .errors import SchemaValidationError

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    # bool is a subclass of int in Python, so exclude it explicitly.
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: (
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    ),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "null": lambda v: v is None,
}


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return type(value).__name__


def validate(value: Any, schema: dict[str, Any] | None, path: str = "$") -> list[str]:
    """Return a list of validation error messages (empty means valid)."""
    if not schema:
        return []

    errors: list[str] = []

    # --- composition -----------------------------------------------------
    for sub in schema.get("allOf", []):
        errors.extend(validate(value, sub, path))
    if "anyOf" in schema:
        if not any(not validate(value, sub, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: does not match any of the allowed schemas (anyOf)")
    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not validate(value, sub, path))
        if matches != 1:
            errors.append(
                f"{path}: must match exactly one schema (oneOf), matched {matches}"
            )
    if "not" in schema and not validate(value, schema["not"], path):
        errors.append(f"{path}: must not match the forbidden schema (not)")

    # --- enum / const ------------------------------------------------------
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(repr(item) for item in schema["enum"])
        errors.append(f"{path}: {value!r} is not one of [{allowed}]")

    # --- type --------------------------------------------------------------
    expected = schema.get("type")
    if expected is not None:
        expected_types = [expected] if isinstance(expected, str) else list(expected)
        unknown = [t for t in expected_types if t not in _TYPE_CHECKS]
        if unknown:
            errors.append(f"{path}: schema declares unknown type(s) {unknown}")
            return errors
        if not any(_TYPE_CHECKS[t](value) for t in expected_types):
            errors.append(
                f"{path}: expected {' or '.join(expected_types)}, "
                f"got {_type_name(value)}"
            )
            # Further keyword checks assume the declared type; bail out so
            # the caller gets one clear message instead of a cascade.
            return errors

    # --- strings -----------------------------------------------------------
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(
                f"{path}: string length {len(value)} is below "
                f"minLength {schema['minLength']}"
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(
                f"{path}: string length {len(value)} exceeds "
                f"maxLength {schema['maxLength']}"
            )
        if "pattern" in schema:
            try:
                matched = re.search(schema["pattern"], value) is not None
            except re.error:
                errors.append(f"{path}: schema pattern is not a valid regex")
            else:
                if not matched:
                    errors.append(
                        f"{path}: {value!r} does not match pattern "
                        f"{schema['pattern']!r}"
                    )

    # --- numbers -----------------------------------------------------------
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} is below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} exceeds maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(
                f"{path}: {value} must be greater than {schema['exclusiveMinimum']}"
            )
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            errors.append(
                f"{path}: {value} must be less than {schema['exclusiveMaximum']}"
            )
        if "multipleOf" in schema:
            divisor = schema["multipleOf"]
            quotient = value / divisor if divisor else float("nan")
            if not divisor or abs(quotient - round(quotient)) > 1e-9:
                errors.append(f"{path}: {value} is not a multiple of {divisor}")

    # --- arrays ------------------------------------------------------------
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(
                f"{path}: array has {len(value)} items, below "
                f"minItems {schema['minItems']}"
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(
                f"{path}: array has {len(value)} items, above "
                f"maxItems {schema['maxItems']}"
            )
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in value:
                if item in seen:
                    errors.append(f"{path}: array items must be unique")
                    break
                seen.append(item)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                errors.extend(validate(item, item_schema, f"{path}[{index}]"))

    # --- objects -----------------------------------------------------------
    if isinstance(value, dict):
        for field in schema.get("required", []):
            if field not in value:
                errors.append(f"{path}: missing required property {field!r}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errors.append(
                f"{path}: object has {len(value)} properties, below "
                f"minProperties {schema['minProperties']}"
            )
        if "maxProperties" in schema and len(value) > schema["maxProperties"]:
            errors.append(
                f"{path}: object has {len(value)} properties, above "
                f"maxProperties {schema['maxProperties']}"
            )
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            child_path = f"{path}.{key}"
            if key in properties:
                errors.extend(validate(item, properties[key], child_path))
            elif additional is False:
                errors.append(f"{child_path}: additional property is not allowed")
            elif isinstance(additional, dict):
                errors.extend(validate(item, additional, child_path))

    return errors


def validate_or_raise(value: Any, schema: dict[str, Any] | None) -> None:
    """Raise :class:`SchemaValidationError` if ``value`` violates ``schema``."""
    errors = validate(value, schema)
    if errors:
        raise SchemaValidationError(errors)
