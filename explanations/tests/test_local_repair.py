import copy
import tempfile
import unittest
import sys
import time
from pathlib import Path

from explanations.local_repair import (
    load_review_input, validate_audit, validate_repairs, apply_repairs, run_repair,
    _packet, _relative_edits,
)
from explanations.local_teaching import compile_cards
from explanations.store import write_json, read_json, fingerprint


def fixture(directory):
    contexts = {'rl.py:1': {'display': 'x += error', 'kind': 'computation', 'anchor': None,
                             'mandatory_source_ids': ['C:1-3']}}
    evidence = {'C:1-3': {'kind': 'code', 'text': 'for item in observed:\n    count += 1\n    x = count / total'}}
    units = {'units': [
        {'id': 'u0', 'label': 'Mechanism', 'text': 'Old incorrect assertion.', 'sources': ['C:1-3']},
        {'id': 'u1', 'label': 'Concept', 'text': 'A useful second insight.', 'sources': ['C:1-3']},
        {'id': 'u2', 'label': 'Connection', 'text': 'A useful second insight.', 'sources': ['C:1-3']}],
        'lines': {'rl.py:1': {'unit_ids': ['u0', 'u1', 'u2']}}}
    inputs = {'contexts': contexts, 'evidence': evidence, 'method': 'full'}
    write_json(directory / 'inputs.json', inputs)
    write_json(directory / 'units.json', units)
    write_json(directory / 'explanations.json', {'profile': 'code_demo', 'method': 'full',
                                                'lines': compile_cards(units, contexts, evidence)})
    return inputs, units


class RepairTests(unittest.TestCase):
    def test_repair_cannot_regress_valid_rl_update_target(self):
        units={'units':[{'id':'q_learning:u','focus':'target','label':'Mechanism',
            'text':'The target is r + gamma max_a Q(s_next,a), a greedy continuation.', 'sources':['C:1']}],
            'lines':{'x':{'unit_ids':['q_learning:u']}}}
        evidence={'C:1':{'kind':'code','text':'target = reward + discount * max(q.values())'}}
        edit={'unit':0,'action':'replace','label':'Mechanism',
            'text':'The target is r + gamma Q(s_next,a_next), from the behavior policy, not the greedy policy.','sources':[0]}
        with self.assertRaisesRegex(ValueError,'greedy'):
            apply_repairs(units,[edit],list(evidence),{'x':{'display':'Q-learning','minimum_notes':1}},evidence)

    def test_repair_cannot_remove_nash_existence_conditions(self):
        units={'units':[{'id':'simultaneous_games_t01:u','focus':'meaning','label':'Concept',
            'text':'Finite games have an equilibrium in mixed strategies.','sources':['C:1']}],
            'lines':{'x':{'unit_ids':['simultaneous_games_t01:u']}}}
        evidence={'C:1':{'kind':'code','text':'Finite matrix game.'}}
        edit={'unit':0,'action':'replace','label':'Concept','text':'Nash guarantees existence without uniqueness.','sources':[0]}
        with self.assertRaisesRegex(ValueError,'finite'):
            apply_repairs(units,[edit],list(evidence),{'x':{'display':'Nash','minimum_notes':1}},evidence)

    def test_model_repair_cannot_replace_textbook_insight_with_code_commentary(self):
        units={'units':[{'id':'u','label':'Concept','text':'A compact factorization reduces representation size.','sources':['E:1']}],
               'lines':{'x':{'unit_ids':['u']}}}
        evidence={'E:1':{'kind':'external','text':'A compact factorization.'},'C:1':{'kind':'code','text':'recurse(assignment)'}}
        contexts={'x':{'display':'Bayesian networks','minimum_notes':1}}
        edit={'unit':0,'action':'replace','label':'Mechanism','text':'The function recursively enumerates assignments.','sources':[1]}
        with self.assertRaisesRegex(ValueError,'textbook'):
            apply_repairs(units,[edit],list(evidence),contexts,evidence)

    def test_audit_retries_invalid_indices_with_explicit_feedback(self):
        class Runner:
            calls=[]
            packets=[]
            def complete(self, instruction, payload, limit):
                if payload['phase']=='audit':
                    self.packets.append(copy.deepcopy(payload))
                    checked=[u['index'] for u in payload['units']]
                    if len(self.packets)==1:
                        return {'checked':checked,'findings':[{'unit':0,'category':'correctness','severity':'high','reason':'Check.','sources':[999]}]}
                    return {'checked':checked,'findings':[]}
                return {'edits':[]}
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source';fixture(source)
            runner=Runner()
            report=run_repair(source,Path(temp)/'out',lambda deadline:runner,300)
            self.assertIn('validation_error',runner.packets[1])
            self.assertTrue(report['model_reviewed_unit_ids'])

    def test_audit_packet_distinguishes_unit_ids_from_evidence_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture(Path(temp))
            data = load_review_input(Path(temp))
            packet, _ = _packet(data, [0, 2], 'audit')
            self.assertEqual(packet['required_checked_indices'], [0, 1])
            self.assertEqual([u['index'] for u in packet['units']], [0, 1])
            self.assertEqual(len(packet['original_evidence']), 1)

    def test_repair_cannot_rewrite_or_delete_locked_core(self):
        with tempfile.TemporaryDirectory() as temp:
            inputs, units = fixture(Path(temp))
            units['units'][0]['locked_core'] = True
            for edit in [{'unit': 0, 'action': 'delete'},
                         {'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                          'text': 'Changed core.', 'sources': [0]}]:
                with self.assertRaisesRegex(ValueError, 'Verified core'):
                    apply_repairs(units, [edit], ['C:1-3'],
                                  inputs['contexts'], inputs['evidence'])

    def test_packet_rejects_evidence_outside_selected_unit(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture(Path(temp))
            data = load_review_input(Path(temp))
            data['inputs']['contexts']['rl.py:1']['allowed_source_ids'] = ['C:1-3']
            with self.assertRaisesRegex(ValueError, 'evidence boundary'):
                _packet(data, [0], 'audit', extra_sources=['L:forbidden'])

    def test_provided_edit_cannot_cite_another_units_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            inputs, units = fixture(Path(temp))
            inputs['contexts']['rl.py:1']['allowed_source_ids'] = ['C:1-3']
            inputs['evidence']['L:other'] = {'kind': 'lecture', 'text': 'Elsewhere.'}
            edit = {'unit': 0, 'action': 'replace', 'label': 'Concept',
                    'text': 'A replacement from elsewhere.', 'sources': [0]}
            with self.assertRaisesRegex(ValueError, 'evidence boundary'):
                apply_repairs(units, [edit], ['L:other'],
                              inputs['contexts'], inputs['evidence'])

    def test_load_rejects_mismatched_rendered_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)
            fixture(source)
            data = load_review_input(source)
            self.assertEqual(len(data['units']['units']), 3)
            artifact = read_json(source / 'explanations.json')
            artifact['lines']['rl.py:1']['what'][0] = 'Modified independently'
            write_json(source / 'explanations.json', artifact)
            with self.assertRaises(ValueError): load_review_input(source)

    def test_audit_requires_exact_review_coverage_and_real_sources(self):
        valid = {'checked': [0, 1], 'findings': [{'unit': 0, 'category': 'correctness',
                 'severity': 'high', 'reason': 'Check loop.', 'sources': [0]}]}
        self.assertEqual(len(validate_audit(valid, [0, 1], 1)['findings']), 1)
        for bad in [{**valid, 'checked': [0]},
                    {**valid, 'findings': [{**valid['findings'][0], 'unit': 2}]},
                    {**valid, 'findings': [{**valid['findings'][0], 'sources': [99]}]}]:
            with self.assertRaises(ValueError): validate_audit(bad, [0, 1], 1)

    def test_only_flagged_units_can_change_and_evidence_must_be_real(self):
        edit = {'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                'text': 'A corrected assertion.', 'sources': [0]}
        self.assertEqual(len(validate_repairs({'edits': [edit]}, {0}, 1)), 1)
        for bad in [{**edit, 'unit': 1}, {**edit, 'sources': [4]}]:
            with self.assertRaises(ValueError): validate_repairs({'edits': [bad]}, {0}, 1)

    def test_apply_preserves_unflagged_text_and_does_not_drop_below_two_notes(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)
            inputs, units = fixture(source)
            edit = {'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                    'text': 'Corrected assertion.', 'sources': [0]}
            result = apply_repairs(units, [edit], list(inputs['evidence']), inputs['contexts'], inputs['evidence'])
            self.assertEqual(result['units'][1:], units['units'][1:])
            self.assertEqual(units['units'][0]['text'], 'Old incorrect assertion.')
            self.assertEqual(result['units'][0]['text'], 'Corrected assertion.')
            with self.assertRaises(ValueError):
                apply_repairs(units, [{'unit': 1, 'action': 'delete'}, {'unit': 2, 'action': 'delete'}],
                              list(inputs['evidence']), inputs['contexts'], inputs['evidence'])

    def test_end_to_end_repairs_and_verifies_without_mutating_source(self):
        class Runner:
            identity = {'backend': 'fake'}
            calls = []
            def complete(self, instruction, payload, limit):
                self.deadline.check()
                if payload['phase'] == 'audit':
                    return {'checked': [n['index'] for n in payload['units']], 'findings': []}
                if payload['phase'] == 'repair':
                    return {'edits': [{'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                                      'text': 'A corrected assertion.', 'sources': [0]}]}
                return {'verdicts': [{'unit': 0, 'supported': True, 'resolved': True, 'reason': 'Source supports the correction.'}]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            inputs, units = fixture(source)
            original = (source / 'units.json').read_bytes()
            seeds = root / 'findings.json'
            write_json(seeds, {'artifact_hash': fingerprint({'inputs': inputs, 'units': units}),
                'findings': [{'unit_id': 'u0', 'category': 'correctness', 'severity': 'high',
                              'reason': 'The original assertion is wrong.', 'source_ids': ['C:1-3']}]})
            report = run_repair(source, output, lambda deadline: Runner(), 300, seeds)
            self.assertEqual((source / 'units.json').read_bytes(), original)
            self.assertEqual(report['applied_unit_ids'], ['u0'])
            self.assertIn('A corrected assertion.', read_json(output / 'explanations.json')['lines']['rl.py:1']['what'][0])
            self.assertIsNone(read_json(output / 'explanations.json')['lines']['rl.py:1']['primary_time'])

    def test_timeout_reports_unresolved_and_keeps_original(self):
        class Runner:
            identity = {'backend': 'fake'}
            calls = []
            def complete(self, *args): raise TimeoutError('budget exhausted')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            fixture(source)
            report = run_repair(source, output, lambda deadline: Runner(), 300)
            self.assertTrue(report['timed_out'])
            self.assertTrue(report['unreviewed_unit_ids'])
            self.assertEqual(read_json(output / 'units.json'), read_json(source / 'units.json'))

    def test_rejected_verification_cannot_apply_edit(self):
        class Runner:
            identity = {'backend': 'fake'}
            calls = []
            def complete(self, instruction, payload, limit):
                if payload['phase'] == 'audit':
                    return {'checked': [n['index'] for n in payload['units']], 'findings': [
                        {'unit': 0, 'category': 'correctness', 'severity': 'high', 'reason': 'Wrong.', 'sources': [0]}]}
                if payload['phase'] == 'repair':
                    return {'edits': [{'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                                      'text': 'Another unsupported assertion.', 'sources': [0]}]}
                return {'verdicts': [{'unit': 0, 'supported': False, 'resolved': False, 'reason': 'Not supported.'}]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            fixture(source)
            report = run_repair(source, output, lambda deadline: Runner())
            self.assertEqual(report['applied_unit_ids'], [])
            self.assertTrue(report['open_findings'])
            self.assertEqual(read_json(output / 'units.json'), read_json(source / 'units.json'))

    def test_wrong_source_findings_and_budget_over_five_minutes_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'
            fixture(source)
            seeds = root / 'findings.json'
            write_json(seeds, {'artifact_hash': 'another lecture', 'findings': []})
            with self.assertRaises(ValueError):
                run_repair(source, root / 'repair', lambda d: None, 300, seeds)
            with self.assertRaises(ValueError):
                run_repair(source, root / 'repair', lambda d: None, 301)

    def test_malformed_model_rows_are_rejected_cleanly(self):
        for row in [None, 'bad', []]:
            with self.assertRaises(ValueError):
                validate_audit({'checked': [0], 'findings': [row]}, [0], 1)
            with self.assertRaises(ValueError):
                validate_repairs({'edits': [row]}, {0}, 1)

    def test_packet_has_local_indices_and_unaffected_sibling_context(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture(Path(temp))
            data = load_review_input(Path(temp))
            packet, _ = _packet(data, [2], 'repair')
            self.assertEqual([n['index'] for n in packet['units']], [0])
            self.assertEqual(len(packet['context_notes']), 2)
            self.assertTrue(any(n['text'] == 'Old incorrect assertion.' for n in packet['context_notes']))

    def test_no_op_replacement_is_not_a_repair(self):
        with tempfile.TemporaryDirectory() as temp:
            inputs, units = fixture(Path(temp))
            edit = {'unit': 0, 'action': 'replace', 'label': units['units'][0]['label'],
                    'text': units['units'][0]['text'], 'sources': [0]}
            with self.assertRaises(ValueError):
                apply_repairs(units, [edit], list(inputs['evidence']), inputs['contexts'], inputs['evidence'])

    def test_later_edits_use_stable_ids_after_an_earlier_deletion(self):
        with tempfile.TemporaryDirectory() as temp:
            inputs, units = fixture(Path(temp))
            current = apply_repairs(units, [{'unit': 0, 'action': 'delete'}], list(inputs['evidence']),
                                    inputs['contexts'], inputs['evidence'])
            mapped = _relative_edits(units, current, [{'unit': 2, 'action': 'replace'}])
            self.assertEqual(mapped[0]['unit'], 1)

    def test_supervisor_stops_a_stuck_worker_and_exports_unresolved_candidate(self):
        from explanations.local_repair_budget import supervised_repair
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            fixture(source)
            start = time.monotonic()
            report = supervised_repair(source, output, '/unused', 0.8,
                worker_command=[sys.executable, '-c', 'import time; time.sleep(30)'])
            self.assertLess(time.monotonic() - start, 2)
            self.assertTrue(report['hard_timeout'])
            self.assertTrue(report['unreviewed_unit_ids'])
            self.assertEqual(read_json(output / 'units.json'), read_json(source / 'units.json'))

    def test_supervisor_reports_worker_failure_without_erasing_source(self):
        from explanations.local_repair_budget import supervised_repair
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            fixture(source)
            report = supervised_repair(source, output, '/unused', 2,
                worker_command=[sys.executable, '-c', 'raise SystemExit(7)'])
            self.assertEqual(report['worker_exit_code'], 7)
            self.assertEqual(report['applied_unit_ids'], [])

    def test_source_checked_correction_is_applied_exactly_not_rewritten(self):
        class Runner:
            identity = {'backend': 'fake'}
            calls = []
            def complete(self, instruction, payload, limit):
                if payload['phase'] == 'audit':
                    return {'checked': [n['index'] for n in payload['units']], 'findings': []}
                self.asserted_repair_units = payload['units']
                return {'edits': []}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'source'; output = root / 'repair'
            inputs, units = fixture(source)
            text = 'Exact source-checked corrected statement.'
            seeds = root / 'findings.json'
            write_json(seeds, {'artifact_hash': fingerprint({'inputs': inputs, 'units': units}),
                'review_status': 'source_checked', 'findings': [{'unit_id': 'u0',
                    'category': 'correctness', 'severity': 'high', 'reason': 'Source correction.',
                    'source_ids': ['C:1-3'], 'approved_edit': {'action': 'replace',
                        'label': 'Mechanism', 'text': text, 'source_ids': ['C:1-3']}}]})
            report = run_repair(source, output, lambda deadline: Runner(), 300, seeds)
            repaired = read_json(output / 'units.json')
            self.assertEqual(repaired['units'][0]['text'], text)
            self.assertEqual(report['changes'][0]['origin'], 'provided_source_checked_edit')
            self.assertEqual(read_json(source / 'units.json'), units)

    def test_malformed_or_unresolved_verdicts_cannot_apply_changes(self):
        for verdict in [None,
                        {'unit': 0, 'supported': True, 'resolved': False, 'reason': 'Issue remains.'},
                        {'unit': 0, 'supported': True, 'reason': 'Missing resolution.'}]:
            class Runner:
                identity = {'backend': 'fake'}
                calls = []
                def complete(self, instruction, payload, limit):
                    if payload['phase'] == 'audit':
                        return {'checked': [n['index'] for n in payload['units']], 'findings': [
                            {'unit': 0, 'category': 'correctness', 'severity': 'high', 'reason': 'Wrong.', 'sources': [0]}]}
                    if payload['phase'] == 'repair':
                        return {'edits': [{'unit': 0, 'action': 'replace', 'label': 'Mechanism',
                                          'text': 'New claim.', 'sources': [0]}]}
                    return {'verdicts': [verdict]}
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp); source = root / 'source'; output = root / 'repair'
                fixture(source)
                report = run_repair(source, output, lambda d: Runner())
                self.assertEqual(report['applied_unit_ids'], [])
                self.assertTrue((output / 'review.json').exists())


if __name__ == '__main__': unittest.main()
