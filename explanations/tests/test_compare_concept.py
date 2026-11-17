"""Deferred comparison contract tests; no real model inference."""
import unittest
from unittest.mock import Mock, patch

from explanations.compare_concept import atomize, evaluate_pair, claim_bullets, line_identity, select_lecture_rows


class ConceptComparisonTests(unittest.TestCase):
    def test_snapshot_identity_survives_later_source_cleanup(self):
        model = Mock(identity={'model': 'test'})
        args = ({}, {'artifact_hash': 'r'}, {'artifact_hash': 'i'}, model,
                {'source_hash': 's', 'transcript_hash': 't'},
                {'request_hash': 'p', 'allowed_caption_ids': []})
        a = line_identity(*args, implementation_source='frozen evaluator')
        with patch('explanations.compare_concept.Path.read_text', return_value='later source cleanup'):
            self.assertEqual(a,line_identity(*args,implementation_source='frozen evaluator'))
            self.assertNotEqual(a,line_identity(*args))
    def test_reference_repairs_only_invalid_target(self):
        model = Mock()
        wrong = {'lines': {'a:1': ['f1'], 'a:2': ['f1']}}
        model.json.side_effect = [wrong, {'lines': {'a:2': ['f2']}}]
        payload = {'source_context': '1: source', 'targets': {
            'a:1': {'candidate_ids': ['f1']}, 'a:2': {'candidate_ids': ['f2']}},
            'lecture_facts': {'f1': {}, 'f2': {}}}
        rows = select_lecture_rows(model, ['a:1', 'a:2'], payload)
        self.assertEqual(rows, {'a:1': ['f1'], 'a:2': ['f2']})
        self.assertEqual(set(model.json.call_args.args[1]['targets']), {'a:2'})

    def test_concept_does_not_hide_additional_lecture_assertions(self):
        entry = {'what': ['Concept: Estimate an MDP.', 'Function: Creates a class.'],
                 'lecture': [{'text': 'Exploration stops after a fixed number of trials.'}]}
        self.assertEqual([kind for kind, _, _ in claim_bullets(entry)], ['concept', 'code', 'lecture'])

    def test_cache_identity_binds_evidence_set(self):
        model = Mock(identity={'model': 'test'})
        args = ({}, {'artifact_hash': 'r'}, {'artifact_hash': 'i'}, model,
                {'source_hash': 's', 'transcript_hash': 't'})
        a = line_identity(*args, {'request_hash': 'same', 'allowed_caption_ids': ['c1']})
        b = line_identity(*args, {'request_hash': 'same', 'allowed_caption_ids': ['c2']})
        self.assertNotEqual(a, b)

    def test_missing_returns_prevent_model_load(self):
        with patch('explanations.compare_concept.preflight', side_effect=ValueError('missing returns')):
            with patch('explanations.compare_concept.LocalModels') as model:
                with self.assertRaisesRegex(ValueError, 'missing returns'):
                    evaluate_pair('pending', 'references', 'output', 'cache')
                model.assert_not_called()

    def test_single_bullet_indices_are_not_generated(self):
        model = Mock()
        model.json.return_value = {'claims': ['The line renders a definition.', 'The line does not sample a transition.']}
        result = atomize(model, 'Outcome: Renders a definition, not a sampled transition.')
        self.assertEqual(len(result), 2)
        self.assertEqual(set(model.json.call_args.args[1]), {'bullet'})

    def test_invalid_extraction_does_not_silently_fallback(self):
        model = Mock()
        model.json.return_value = {'claims': []}
        with self.assertRaises(ValueError):
            atomize(model, 'Function: Updates Q.')
