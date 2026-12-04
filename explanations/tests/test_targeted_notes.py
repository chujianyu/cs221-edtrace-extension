"""Targeted notes (--targeted-notes): each note stays only on the lines it is about; her notes are never changed."""
import tempfile
import unittest
from pathlib import Path

from explanations.local_teaching import compile_cards
from explanations.store import fingerprint, read_json, write_json
from explanations.targeted_notes import build, target
from explanations.tests.test_local_pipeline import prepared

COPYRIGHT = 'Concept'
UNITS = [
    {'id': 't0:copy', 'label': 'Concept', 'text': 'Copyright protects original expression for decades; fair use weighs '
     'whether a use is transformative.', 'sources': ['P:c2']},
    {'id': 't0:reward', 'label': 'Mechanism', 'text': 'Reward hacking: an agent maximizes a proxy reward that misses '
     'the designer intent.', 'sources': ['P:c1']},
    {'id': 't0:gov', 'label': 'Contrast', 'text': 'Governance asks who decides model behavior and how decisions are '
     'audited.', 'sources': ['P:c3']},
]
EVIDENCE = {'P:c1': {'kind': 'lecture', 'caption_ids': ['c1'], 't': 100, 'text': 'reward hacking'},
            'P:c2': {'kind': 'lecture', 'caption_ids': ['c2'], 't': 900, 'text': 'copyright'},
            'P:c3': {'kind': 'lecture', 'caption_ids': ['c3'], 't': 1500, 'text': 'governance'}}


def ctx(display, captions=(), maximum=3):
    return {'display': display, 'code': f'text("{display}")', 'kind': 'presentation_text', 'anchor': 0,
            'nearby_caption_ids': list(captions), 'minimum_notes': 1, 'maximum_notes': maximum,
            'allowed_source_ids': list(EVIDENCE)}


def lecture():
    contexts = {'s.py:10': ctx('- Copyright lasts 70 years after the author dies', ['c2']),
                's.py:11': ctx('- Reward hacking in a boat racing game', ['c1']),
                's.py:12': ctx('import os'),
                's.py:13': ctx('- Who decides: governance of model behavior', ['c3'])}
    # Her binding: every line in the section gets the same three notes.
    lines = {k: {'unit_ids': [u['id'] for u in UNITS], 'teaching_topic': 't0'} for k in contexts}
    return {'units': [dict(u) for u in UNITS], 'lines': lines}, contexts


class TargetedNotesTests(unittest.TestCase):
    def test_each_line_keeps_only_the_notes_about_it(self):
        notes, contexts = lecture()
        out, _, report = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:10']['unit_ids'], ['t0:copy'])
        self.assertEqual(out['lines']['s.py:11']['unit_ids'], ['t0:reward'])
        self.assertEqual(out['lines']['s.py:13']['unit_ids'], ['t0:gov'])
        self.assertEqual(out['lines']['s.py:12']['unit_ids'], [])   # no note is about an import
        self.assertEqual(report['summary']['lines_with_notes_after'], 3)

    def test_note_text_and_sources_are_never_changed_and_inputs_are_untouched(self):
        notes, contexts = lecture()
        before = fingerprint([notes, contexts])
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(fingerprint([notes, contexts]), before)
        self.assertEqual({u['id']: u for u in out['units']}, {u['id']: u for u in UNITS})

    def test_only_notes_written_for_the_lines_section_are_candidates(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 't1:other', 'label': 'Concept', 'sources': ['P:c2'],
                               'text': 'Copyright lasts 70 years after the author dies.'})
        notes['lines']['s.py:99'] = {'unit_ids': ['t1:other'], 'teaching_topic': 't1'}
        contexts['s.py:99'] = ctx('- something else in another section')
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertNotIn('t1:other', out['lines']['s.py:10']['unit_ids'])

    def test_cited_from_the_lines_moment_needs_only_a_little_word_overlap(self):
        notes, contexts = lecture()
        contexts['s.py:11']['display'] = '- An agent in a boat game'   # same moment (c1), few shared words
        contexts['s.py:11']['code'] = 'text("- An agent in a boat game")'
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:11']['unit_ids'], ['t0:reward'])
        contexts['s.py:11']['nearby_caption_ids'] = []   # same words, said at another moment
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:11']['unit_ids'], [])

    def test_protected_code_facts_stay_on_their_line(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 'core:1', 'label': 'Mechanism', 'text': 'A verified fact.', 'sources': ['P:c1'],
                               'locked_core': True})
        notes['lines']['s.py:12']['unit_ids'].insert(0, 'core:1')
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:12']['unit_ids'], ['core:1'])

    def test_targeted_stage_loads_like_hers_and_installs_with_unexplained_lines(self):
        from explanations.local_repair import load_review_input
        from explanations.local_pipeline import install_explanations
        from explanations.install import check_installable
        p = prepared()
        keys = list(p['lines'])
        evidence = {'C:1': {'kind': 'code', 'text': p['source']}}
        contexts = {k: {'display': p['lines'][k]['code'], 'code': p['lines'][k]['code'], 'kind': 'computation',
                        'anchor': p['lines'][k]['anchor'], 'minimum_notes': 1, 'maximum_notes': 3,
                        'allowed_source_ids': ['C:1']} for k in keys}
        words = p['lines'][keys[0]]['code'].strip()
        units = {'units': [{'id': 'u', 'label': 'Concept', 'text': f'Explains {words} in depth.', 'sources': ['C:1']}],
                 'lines': {k: {'unit_ids': ['u'], 'teaching_topic': 't'} for k in keys}}
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            stage = root / 'qwen_selected' / 'repaired'
            write_json(stage / 'inputs.json', {'method': 'qwen_selected', 'prepared_hash': fingerprint(p),
                                               'contexts': contexts, 'evidence': evidence})
            write_json(stage / 'units.json', units)
            write_json(stage / 'explanations.json', {'method': 'qwen_selected',
                                                     'lines': compile_cards(units, contexts, evidence)})
            path, report = build(stage, root / 'qwen_selected' / 'targeted')
            verified = load_review_input(path)   # her loader: notes, bindings and cards agree
            self.assertEqual(verified['inputs']['method'], 'qwen_selected')
            cards = read_json(path / 'explanations.json')['lines']
            self.assertEqual(set(cards), set(keys))
            self.assertTrue(cards[keys[0]]['what'])
            self.assertTrue(any(not c['what'] for c in cards.values()))
            with self.assertRaises(ValueError):   # her install still requires every line explained by default
                install_explanations('qwen_selected', p, cards, root / 'data', root / 'out', {'model': 'm'})
            artifact = install_explanations('qwen_selected', p, cards, root / 'data', root / 'out2', {'model': 'm'},
                                            note_targeting='targeted_v1')
            check_installable(artifact, allow_unreviewed_preview=True)
            self.assertEqual(artifact['note_targeting'], 'targeted_v1')
            self.assertEqual(set(artifact['lines']), {str(p['lines'][k]['line_number']) for k in keys})


if __name__ == '__main__':
    unittest.main()
