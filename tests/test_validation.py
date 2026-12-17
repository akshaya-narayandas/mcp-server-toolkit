import unittest

from mcp_toolkit.errors import SchemaValidationError
from mcp_toolkit.validation import validate, validate_or_raise


class TypeValidationTests(unittest.TestCase):
    def test_valid_primitives_pass(self):
        self.assertEqual(validate("hi", {"type": "string"}), [])
        self.assertEqual(validate(3, {"type": "integer"}), [])
        self.assertEqual(validate(3.5, {"type": "number"}), [])
        self.assertEqual(validate(3, {"type": "number"}), [])
        self.assertEqual(validate(True, {"type": "boolean"}), [])
        self.assertEqual(validate(None, {"type": "null"}), [])

    def test_wrong_type_reports_expected_and_actual(self):
        errors = validate("3", {"type": "integer"})
        self.assertEqual(len(errors), 1)
        self.assertIn("expected integer, got string", errors[0])

    def test_bool_float_and_nan_type_edge_cases(self):
        # bool subclasses int in Python but is neither integer nor number here.
        self.assertTrue(validate(True, {"type": "integer"}))
        self.assertTrue(validate(False, {"type": "number"}))
        self.assertTrue(validate(3.0, {"type": "integer"}))
        self.assertTrue(validate(float("nan"), {"type": "number"}))

    def test_type_union(self):
        schema = {"type": ["string", "null"]}
        self.assertEqual(validate("x", schema), [])
        self.assertEqual(validate(None, schema), [])
        self.assertTrue(validate(1, schema))

    def test_empty_schema_allows_anything(self):
        self.assertEqual(validate({"anything": [1, 2]}, {}), [])
        self.assertEqual(validate(42, None), [])


class StringAndNumberTests(unittest.TestCase):
    def test_string_length_bounds_and_pattern(self):
        schema = {"type": "string", "minLength": 2, "maxLength": 4}
        self.assertEqual(validate("abc", schema), [])
        self.assertTrue(validate("a", schema))
        self.assertTrue(validate("abcde", schema))
        pattern = {"type": "string", "pattern": r"^[a-z]+@[a-z]+\.com$"}
        self.assertEqual(validate("a@b.com", pattern), [])
        self.assertIn("does not match pattern", validate("nope", pattern)[0])

    def test_numeric_bounds_exclusive_bounds_and_multiple_of(self):
        schema = {"type": "number", "minimum": 1, "maximum": 10}
        self.assertEqual(validate(1, schema), [])
        self.assertEqual(validate(10, schema), [])
        self.assertTrue(validate(0.5, schema))
        self.assertTrue(validate(10.5, schema))
        exclusive = {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 1}
        self.assertEqual(validate(0.5, exclusive), [])
        self.assertTrue(validate(0, exclusive))
        self.assertTrue(validate(1, exclusive))
        self.assertEqual(validate(9, {"multipleOf": 3}), [])
        self.assertTrue(validate(10, {"multipleOf": 3}))

    def test_enum_and_const(self):
        self.assertEqual(validate("b", {"enum": ["a", "b"]}), [])
        self.assertTrue(validate("c", {"enum": ["a", "b"]}))
        self.assertEqual(validate(7, {"const": 7}), [])
        self.assertTrue(validate(8, {"const": 7}))


class ObjectAndArrayTests(unittest.TestCase):
    SCHEMA = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "age": {"type": "integer", "minimum": 0},
            "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "address": {
                "type": "object",
                "properties": {"zip": {"type": "string", "pattern": r"^\d{6}$"}},
                "required": ["zip"],
                "additionalProperties": False,
            },
        },
        "required": ["name"],
        "additionalProperties": False,
    }

    def test_valid_nested_object(self):
        value = {
            "name": "Asha",
            "age": 21,
            "tags": ["ml", "backend"],
            "address": {"zip": "500001"},
        }
        self.assertEqual(validate(value, self.SCHEMA), [])

    def test_missing_required_property(self):
        errors = validate({}, self.SCHEMA)
        self.assertIn("missing required property 'name'", errors[0])

    def test_additional_property_rejected(self):
        errors = validate({"name": "Asha", "surprise": 1}, self.SCHEMA)
        self.assertTrue(any("additional property" in e for e in errors))

    def test_nested_error_path_is_reported(self):
        value = {"name": "Asha", "address": {"zip": "abc"}}
        errors = validate(value, self.SCHEMA)
        self.assertTrue(any(e.startswith("$.address.zip") for e in errors))

    def test_array_item_errors_have_index_path(self):
        value = {"name": "Asha", "tags": ["ok", 42]}
        errors = validate(value, self.SCHEMA)
        self.assertTrue(any(e.startswith("$.tags[1]") for e in errors))

    def test_array_size_and_uniqueness(self):
        schema = {"type": "array", "minItems": 1, "maxItems": 2, "uniqueItems": True}
        self.assertTrue(validate([], schema))
        self.assertTrue(validate([1, 2, 3], schema))
        self.assertTrue(validate([1, 1], schema))
        self.assertEqual(validate([1, 2], schema), [])

    def test_additional_properties_as_schema(self):
        schema = {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "additionalProperties": {"type": "string"},
        }
        self.assertEqual(validate({"id": 1, "note": "hi"}, schema), [])
        self.assertTrue(validate({"id": 1, "note": 5}, schema))

    def test_multiple_errors_are_collected(self):
        errors = validate({"age": -1, "extra": True}, self.SCHEMA)
        self.assertGreaterEqual(len(errors), 3)  # missing name, age bound, extra

    def test_validate_or_raise(self):
        validate_or_raise("ok", {"type": "string"})
        with self.assertRaises(SchemaValidationError) as ctx:
            validate_or_raise(1, {"type": "string"})
        self.assertEqual(len(ctx.exception.errors), 1)


class CompositionTests(unittest.TestCase):
    def test_any_of_one_of_not_and_all_of(self):
        schema = {"anyOf": [{"type": "string"}, {"type": "integer", "minimum": 10}]}
        self.assertEqual(validate("x", schema), [])
        self.assertEqual(validate(10, schema), [])
        self.assertTrue(validate(5, schema))
        one = {"oneOf": [{"type": "number"}, {"minimum": 0}]}
        self.assertTrue(validate(5, one))  # matches both
        self.assertEqual(validate(-5, one), [])
        self.assertTrue(validate("x", {"not": {"type": "string"}}))
        both = {"allOf": [{"type": "string"}, {"minLength": 3}]}
        self.assertEqual(validate("abcd", both), [])
        self.assertTrue(validate("ab", both))


if __name__ == "__main__":
    unittest.main()
