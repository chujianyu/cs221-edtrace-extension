"""Metric denominators, provenance, and missing-data regression tests."""
import copy
import importlib
import unittest


class AtomicMetricTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module('explanations.atomic_metrics')
        self.record = {
            'line_id': 'rl.py:1', 'status': 'complete',
            'code_facts': [{'text': 'changes x', 'score': .8}],
            'lecture_facts': [{'text': 'learning update', 'score': .6, 'available': True}],
            'code_claims': [{'text': 'changes x', 'label': 'supported'},
                            {'text': 'always converges', 'label': 'unknown'}],
            'lecture_claims': [{'text': 'learning update', 'score': .9, 'citation_valid': True}],
        }

    def test_fact_micro_and_unknown_denominators(self):
        result = self.mod.aggregate([self.record], [], ['rl.py:1'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['metrics']['code_fact_recall']['micro'], .8)
        self.assertEqual(result['metrics']['lecture_fact_recall']['micro'], .6)
        self.assertEqual(result['metrics']['unsupported_code_claim_rate']['micro'], .5)
        self.assertEqual(result['code_claim_labels']['unknown'], 1)

    def test_invalid_citation_contributes_zero(self):
        self.record['lecture_claims'][0]['citation_valid'] = False
        result = self.mod.aggregate([self.record], [], ['rl.py:1'])
        self.assertEqual(result['metrics']['lecture_attribution_precision']['micro'], 0)

    def test_empty_lecture_is_na_precision_but_zero_eligible_recall(self):
        self.record['lecture_claims'] = []
        self.record['lecture_facts'][0]['score'] = 0
        result = self.mod.aggregate([self.record], [], ['rl.py:1'])
        self.assertIsNone(result['metrics']['lecture_attribution_precision']['micro'])
        self.assertEqual(result['metrics']['lecture_fact_recall']['micro'], 0)

    def test_missing_record_marks_incomplete(self):
        result = self.mod.aggregate([self.record], [], ['rl.py:1', 'rl.py:2'])
        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['missing_lines'], ['rl.py:2'])

    def test_failed_extraction_is_not_successfully_empty(self):
        self.record['status'] = 'failed'
        result = self.mod.aggregate([self.record], [], ['rl.py:1'])
        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['failed_lines'], ['rl.py:1'])

    def test_group_tokens_count_once(self):
        second = copy.deepcopy(self.record); second['line_id'] = 'rl.py:2'
        counts = [{'request_id': 'r1', 'input': 100, 'output': 20,
                   'targets': ['rl.py:1', 'rl.py:2']}]
        result = self.mod.aggregate([self.record, second], counts, ['rl.py:1', 'rl.py:2'])
        self.assertEqual(result['token_efficiency']['total_tokens'], 120)
        self.assertEqual(result['token_efficiency']['tokens_per_requested_line'], 60)
        self.assertAlmostEqual(result['token_efficiency']['covered_reference_facts_per_1000_tokens'], 2800/120)

    def test_duplicate_token_request_rejected(self):
        item = {'request_id': 'r1', 'input': 100, 'output': 20, 'targets': ['rl.py:1']}
        with self.assertRaises(ValueError):
            self.mod.aggregate([self.record], [item, item], ['rl.py:1'])

    def test_citation_checks_quote_time_and_adjacency(self):
        captions = {'c1': {'start': 10, 'text': 'Move toward the return.'},
                    'c2': {'start': 20, 'text': 'Use the learning rate.'},
                    'c3': {'start': 30, 'text': 'Next topic.'}}
        item = {'caption_ids': ['c1', 'c2'], 't': 10,
                'quote': 'Move toward the return. Use the learning rate.'}
        self.assertTrue(self.mod.citation_valid(item, captions))
        item['caption_ids'] = ['c1', 'c3']
        self.assertFalse(self.mod.citation_valid(item, captions))
        item['caption_ids'] = ['c1', 'c2']; item['t'] = 11
        self.assertFalse(self.mod.citation_valid(item, captions))

    def test_scores_outside_probability_range_rejected(self):
        self.record['code_facts'][0]['score'] = 1.2
        with self.assertRaises(ValueError):
            self.mod.aggregate([self.record], [], ['rl.py:1'])


if __name__ == '__main__':
    unittest.main()
