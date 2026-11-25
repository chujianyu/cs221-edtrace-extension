import unittest
import tempfile
from pathlib import Path

from explanations.local_teaching import (
    validate_facts, compile_cards, Deadline, validate_notes,
    decode_sources, usage_summary,
    LocalRunner,
    code_demo_targets, review_markdown,
)
from explanations.store import write_json, fingerprint


class LocalTeachingTests(unittest.TestCase):

    def test_facts_reject_unknown_evidence_and_empty_assertions(self):
        evidence = {'L:c1': {'kind': 'lecture', 'text': 'source'}}
        good = {'facts': [{'text': 'An assertion.', 'sources': ['L:c1']}]}
        self.assertEqual(len(validate_facts(good, evidence)), 1)
        for row in [{'text': '', 'sources': ['L:c1']},
                    {'text': 'invented', 'sources': ['L:missing']}]:
            with self.assertRaises(ValueError):
                validate_facts({'facts': [row]}, evidence)

    def test_compiler_preserves_primary_and_sources_without_model_quotes(self):
        evidence = {'L:c1': {'kind': 'lecture', 'text': 'Original speech.',
                             'caption_ids': ['c1'], 't': 100}}
        contexts = {'rl.py:3': {'display': 'summary', 'anchor': 200}}
        notes = {'units': [{'id': 'u1', 'label': 'Mechanism', 'text': 'Explains why.',
                            'sources': ['L:c1']}],
                 'lines': {'rl.py:3': {'unit_ids': ['u1']}}}
        cards = compile_cards(notes, contexts, evidence)
        self.assertEqual(cards['rl.py:3']['primary_time'], 200)
        self.assertEqual(cards['rl.py:3']['lecture'][0]['quote'], 'Original speech.')
        self.assertEqual(cards['rl.py:3']['what'], ['Mechanism: Explains why.'])
        self.assertEqual(cards['rl.py:3']['evidence_map'][0]['sources'][0]['kind'], 'lecture')

    def test_invalid_coverage_unused_units_and_display_function_are_rejected(self):
        contexts = {'rl.py:3': {'display': 'summary', 'anchor': 200}}
        evidence = {'L:c1': {'kind': 'lecture', 'text': 'source'}}
        unit = {'id': 'u1', 'label': 'Concept', 'text': 'Useful.', 'sources': ['L:c1']}
        unit2 = {**unit, 'id': 'u2', 'text': 'A second useful assertion.'}
        good = {'units': [unit, unit2], 'lines': {'rl.py:3': {'unit_ids': ['u1', 'u2']}}}
        validate_notes(good, contexts, evidence)
        for bad in [
            {**good, 'lines': {}},
            {**good, 'units': [unit, unit2, {**unit, 'id': 'unused'}]},
            {**good, 'units': [{**unit, 'label': 'Function'}]},
            {**good, 'lines': {'rl.py:3': {'unit_ids': ['u1', 'u1']}}},
        ]:
            with self.assertRaises(ValueError):
                validate_notes(bad, contexts, evidence)

    def test_deadline_fails_instead_of_silently_starting_more_generation(self):
        clock = iter([0, 1801])
        deadline = Deadline(1800, clock=lambda: next(clock))
        with self.assertRaises(TimeoutError):
            deadline.check()

    def test_integer_sources_are_resolved_only_from_the_supplied_catalog(self):
        evidence = {'L:c1': {'text': 'speech'}, 'C:1-2': {'text': 'code'}}
        result = decode_sources({'facts': [{'text': 'fact', 'sources': [1]}]}, evidence, 'facts')
        self.assertEqual(result['facts'][0]['sources'], ['C:1-2'])
        for bad in [-1, 2, True, 'L:c1']:
            with self.assertRaises(ValueError):
                decode_sources({'facts': [{'text': 'fact', 'sources': [bad]}]}, evidence, 'facts')


    def test_usage_counts_only_used_receipts_and_marks_reused_work(self):
        rows = [{'cached': False, 'receipt': {'input_tokens': 20, 'output_tokens': 10}},
                {'cached': True, 'receipt': {'input_tokens': 30, 'output_tokens': 15}}]
        result = usage_summary(rows)
        self.assertEqual(result['fresh_tokens']['output_tokens'], 10)
        self.assertEqual(result['reused_tokens']['output_tokens'], 15)
        self.assertFalse(result['fully_uncached'])




    def test_summary_length_limit_rejects_verbose_notes(self):
        evidence = {'L:c1': {'kind': 'lecture', 'text': 'source'}}
        contexts = {'a': {'display': 'summary', 'anchor': 100}}
        value = {'units': [
            {'id': 'u1', 'label': 'Concept', 'text': 'word ' * 90, 'sources': ['L:c1']},
            {'id': 'u2', 'label': 'Mechanism', 'text': 'Short insight.', 'sources': ['L:c1']}],
            'lines': {'a': {'unit_ids': ['u1', 'u2']}}}
        with self.assertRaises(ValueError):
            validate_notes(value, contexts, evidence)

    def test_task_instructions_follow_long_evidence_not_the_reverse(self):
        class Tokenizer:
            def apply_chat_template(self, messages, **kwargs):
                return messages[-1]['content']
        runner = LocalRunner.__new__(LocalRunner)
        runner.tokenizer = Tokenizer()
        text = runner.format_prompt('WRITE SHORT NOTES', {'evidence': 'LONG SOURCE DATA'})
        self.assertGreater(text.index('WRITE SHORT NOTES'), text.index('LONG SOURCE DATA'))
        selected = runner.format_prompt('SELECT PASSAGES', {'targets': {'a': 'topic'}, 'candidates': []})
        self.assertNotIn('Each note must', selected)

    def test_code_demo_finds_statements_after_line_numbers_shift(self):
        from explanations.local_teaching import CODE_DEMO
        import ast
        source = '\n\n'
        for name in dict.fromkeys(spec[0] for spec in CODE_DEMO):
            statements = [spec[1] for spec in CODE_DEMO if spec[0] == name]
            source += f'class {name}:\n    def method(self):\n' + ''.join('        ' + s + '\n' for s in statements)
        prepared = {'file': 'rl.py', 'source': source, 'lines': {
            f'rl.py:{n}': {'hidden': False} for n in range(1, len(source.splitlines()) + 1)}}
        targets = code_demo_targets(prepared)
        self.assertEqual(len(targets), 6)
        actual = [source.splitlines()[int(key.split(':')[-1]) - 1].strip() for key in targets]
        self.assertEqual(actual, [spec[1] for spec in CODE_DEMO])
        with self.assertRaises(ValueError):
            code_demo_targets({**prepared, 'source': source.replace('count / total_count', 'count')})

    def test_code_context_is_mandatory_and_function_label_is_code_only(self):
        class Runner:
            def fits(self, *args): return True
        evidence = {'C:1-5': {'kind': 'code', 'text': 'exact enclosing code'}}
        context = {'a': {'display': 'x += error', 'anchor': None, 'kind': 'computation',
                         'teaching_role': 'implementation', 'nearby_caption_ids': [],
                         'mandatory_source_ids': ['C:1-5'], 'questions': ['Why this correction?']}}
        notes = {'units': [
            {'id': 'u1', 'label': 'Function', 'text': 'Changes the estimate.', 'sources': ['C:1-5']},
            {'id': 'u2', 'label': 'Mechanism', 'text': 'Uses an error signal.', 'sources': ['C:1-5']}],
            'lines': {'a': {'unit_ids': ['u1', 'u2']}}}
        validate_notes(notes, context, evidence)
        with self.assertRaises(ValueError):
            validate_notes(notes, {'a': {**context['a'], 'kind': 'presentation_text'}}, evidence)

    def test_unaligned_code_keeps_null_timestamp_and_comparison_evidence(self):
        contexts = {'a': {'display': 'x = 1', 'anchor': None}}
        evidence = {'L:c1': {'kind': 'lecture', 'text': 'speech', 'caption_ids': ['c1'], 't': 100}}
        notes = {'units': [{'id': 'u1', 'label': 'Mechanism', 'text': 'An insight.', 'sources': ['L:c1']}],
                 'lines': {'a': {'unit_ids': ['u1']}}}
        cards = compile_cards(notes, contexts, evidence)
        self.assertIsNone(cards['a']['primary_time'])
        self.assertEqual(cards['a']['lecture'][0]['role'], 'comparison')
        self.assertIn('No aligned timestamp', review_markdown(cards, contexts))


if __name__ == '__main__':
    unittest.main()

class LosslessResponseFormattingTests(unittest.TestCase):
    def test_complete_arrays_and_row_sequences_only_add_requested_wrapper(self):
        from explanations.local_teaching import parse_local_response
        task='Return {"facts":[{"text":"assertion","sources":[0]}]}'
        row='{"text":"A fact.","sources":[0]}'
        expected={'text':'A fact.','sources':[0]}
        self.assertEqual(parse_local_response('```json\n['+row+']\n```',task),{'facts':[expected]})
        self.assertEqual(parse_local_response(row+',\n'+row,task),{'facts':[expected,expected]})
        for bad in ('['+row, row+',', row+',{"text":', row+' trailing narration'):
            with self.assertRaises(ValueError):parse_local_response(bad,task)
        with self.assertRaises(ValueError):parse_local_response('['+row+']','No explicit root schema')
