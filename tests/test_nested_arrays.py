import unittest

import model_guard


class NestedArraysTest(unittest.TestCase):
    def test_validates_items_inside_nested_arrays(self):
        schema = {
            'type': 'array',
            'items': {
                'type': 'array',
                'items': {'type': 'integer', 'minimum': 0},
            },
        }
        self.assertEqual(model_guard.validate([[1, 2], [3]], schema), [])
        errors = model_guard.validate([[1, -1]], schema)
        self.assertEqual(errors, ['$[0][1]: below minimum 0'])
