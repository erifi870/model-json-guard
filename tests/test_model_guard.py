import json
import tempfile
import unittest
from pathlib import Path

import model_guard


class ValidateTest(unittest.TestCase):
    def test_accepts_nested_object(self):
        schema = {
            'type': 'object',
            'required': ['id', 'score'],
            'properties': {
                'id': {'type': 'integer', 'minimum': 1},
                'score': {'type': 'number', 'minimum': 0, 'maximum': 1},
            },
        }
        self.assertEqual(model_guard.validate({'id': 7, 'score': 0.5}, schema), [])

    def test_reports_missing_required(self):
        errors = model_guard.validate({'id': 7}, {'type': 'object', 'required': ['id', 'score']})
        self.assertIn('missing required property', errors[0])
        self.assertIn('score', errors[0])

    def test_rejects_boolean_as_integer(self):
        schema = {'type': 'object', 'properties': {'id': {'type': 'integer'}}}
        errors = model_guard.validate({'id': True}, schema)
        self.assertIn('expected integer, got boolean', errors[0])

    def test_checks_string_bounds_and_pattern(self):
        schema = {'type': 'string', 'minLength': 3, 'maxLength': 5, 'pattern': '^[a-z]+$'}
        self.assertEqual(model_guard.validate('abc', schema), [])
        self.assertTrue(model_guard.validate('A', schema))

    def test_checks_array_items(self):
        schema = {'type': 'array', 'minItems': 2, 'items': {'type': 'string'}}
        errors = model_guard.validate(['ok', 3], schema)
        self.assertEqual(errors, ['$[1]: expected string, got integer'])

    def test_checks_enum(self):
        schema = {'type': 'string', 'enum': ['pass', 'fail']}
        self.assertEqual(model_guard.validate('pass', schema), [])
        self.assertEqual(model_guard.validate('skip', schema), ['$: value is not in enum'])

    def test_rejects_additional_properties(self):
        schema = {'type': 'object', 'properties': {'id': {'type': 'string'}}, 'additionalProperties': False}
        errors = model_guard.validate({'id': 'a', 'extra': 1}, schema)
        self.assertIn('unexpected property', errors[0])
        self.assertIn('extra', errors[0])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_run_quarantines_bad_rows(self):
        schema = self.write('schema.json', json.dumps({'type': 'object', 'required': ['id'], 'properties': {'id': {'type': 'integer'}}}))
        lines = [json.dumps({'id': 1}), json.dumps({'id': 'x'})]
        responses = self.write('responses.jsonl', chr(10).join(lines) + chr(10))
        output = self.root / 'valid.jsonl'
        bad = self.root / 'bad.jsonl'
        code = model_guard.run(responses, schema, output, bad)
        self.assertEqual(code, 1)
        self.assertEqual(output.read_text(encoding='utf-8').strip(), json.dumps({'id': 1}))
        records = [json.loads(line) for line in bad.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(records[0]['line'], 2)
        self.assertIn('expected integer', records[0]['errors'][0])

    def test_run_returns_zero_when_all_valid(self):
        schema = self.write('schema.json', json.dumps({'type': 'object', 'required': ['id']}))
        lines = [json.dumps({'id': 1}), json.dumps({'id': 2})]
        responses = self.write('responses.jsonl', chr(10).join(lines) + chr(10))
        output = self.root / 'valid.jsonl'
        bad = self.root / 'bad.jsonl'
        code = model_guard.run(responses, schema, output, bad)
        self.assertEqual(code, 0)
        self.assertEqual(len(output.read_text(encoding='utf-8').splitlines()), 2)
        self.assertFalse(bad.exists())

    def test_main_reports_schema_errors(self):
        responses = self.write('responses.jsonl', '{}' + chr(10))
        code = model_guard.main([str(responses), '--schema', str(self.root / 'missing.json')])
        self.assertEqual(code, 2)
