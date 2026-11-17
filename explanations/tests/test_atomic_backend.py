import unittest
from explanations import atomic_backend as backend


class BackendContractTests(unittest.TestCase):
    def test_json_fences_accepted_but_trailing_prose_rejected(self):
        self.assertEqual(backend.parse_json('```json\n{"facts": []}\n```'), {'facts': []})
        self.assertEqual(backend.parse_json('```json\n{"facts": []}\n```<|im_end|>\n'), {'facts': []})
        with self.assertRaises(ValueError):
            backend.parse_json('{"facts": []} fabricated trailing answer')

    def test_caption_provenance_must_be_contiguous_and_supplied(self):
        caps = {'c1': {'text': 'First.'}, 'c2': {'text': 'Second.'}, 'c3': {'text': 'Third.'}}
        self.assertTrue(backend.valid_span(['c1', 'c2'], caps))
        self.assertFalse(backend.valid_span(['c1', 'c3'], caps))
        self.assertFalse(backend.valid_span(['c4'], caps))

    def test_reference_does_not_accept_unknown_or_missing_targets(self):
        with self.assertRaises(ValueError):
            backend.validate_references({'lines': {}}, ['x:1'], {})
        with self.assertRaises(ValueError):
            backend.validate_references({'lines': {'x:1': {'code_facts': [],
                'lecture_facts': [{'fact_id': 'invented'}]}}}, ['x:1'], {})

    def test_empty_code_reference_is_failed_not_no_facts(self):
        with self.assertRaises(ValueError):
            backend.validate_references({'lines': {'x:1': {'code_facts': [],
                'lecture_fact_ids': []}}}, ['x:1'], {})

    def test_duplicate_reference_text_is_deduplicated(self):
        result = backend.validate_references({'lines': {'x:1': {
            'code_facts': ['Assigns x.', 'Assigns x.'], 'lecture_fact_ids': []}}}, ['x:1'], {})
        self.assertEqual(result['x:1']['code_facts'], ['Assigns x.'])

    def test_null_reference_row_rejected_cleanly(self):
        with self.assertRaises(ValueError):
            backend.validate_references({'lines': {'x:1': None}}, ['x:1'], {})

    def test_unambiguous_shortened_line_id_is_normalized(self):
        result = backend.validate_references({'lines': {'1': {'code_facts': ['Assigns x.'], 'lecture_fact_ids': []}}}, ['x.py:1'], {})
        self.assertIn('x.py:1', result)


if __name__ == '__main__':
    unittest.main()
