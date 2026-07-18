import json
import tempfile
import unittest
from pathlib import Path

import model_guard


class MalformedRowsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_malformed_json_is_quarantined_with_raw_line(self):
        schema = self.root / 'schema.json'
        schema.write_text(json.dumps({'type': 'object'}), encoding='utf-8')
        responses = self.root / 'responses.jsonl'
        responses.write_text(json.dumps({'ok': True}) + chr(10) + 'not-json' + chr(10), encoding='utf-8')
        bad = self.root / 'bad.jsonl'
        code = model_guard.run(responses, schema, None, bad)
        self.assertEqual(code, 1)
        record = json.loads(bad.read_text(encoding='utf-8').strip())
        self.assertEqual(record['line'], 2)
        self.assertEqual(record['raw'], 'not-json')
        self.assertIn('invalid JSON', record['errors'][0])

    def test_blank_lines_are_skipped(self):
        schema = self.root / 'schema.json'
        schema.write_text(json.dumps({'type': 'object'}), encoding='utf-8')
        responses = self.root / 'responses.jsonl'
        responses.write_text(chr(10) + json.dumps({'ok': True}) + chr(10) + chr(10), encoding='utf-8')
        bad = self.root / 'bad.jsonl'
        code = model_guard.run(responses, schema, None, bad)
        self.assertEqual(code, 0)
        self.assertFalse(bad.exists())
