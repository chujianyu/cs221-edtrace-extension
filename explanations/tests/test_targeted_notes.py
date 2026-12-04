"""Targeted notes (--targeted-notes): smaller generation sections, and each note on the few lines it is about."""
import tempfile
import unittest
from pathlib import Path

from explanations.local_teaching import compile_cards
from explanations.store import fingerprint, read_json, write_json
from explanations.targeted_notes import build, repetition, section_topics, target
from explanations.tests.test_local_pipeline import prepared

UNITS = [
    {'id': 't0:copy', 'label': 'Concept', 'text': 'Copyright protects original expression for decades; fair use weighs '
     'whether a use is transformative.', 'sources': ['P:c2']},
    {'id': 't0:reward', 'label': 'Mechanism', 'text': 'Reward hacking: an agent maximizes a proxy reward that misses '
     'the designer intent.', 'sources': ['P:c1']},
    {'id': 't0:gov', 'label': 'Contrast', 'text': 'Governance asks who decides model behavior, through which '
     'institutions, and how those decisions are audited and enforced.', 'sources': ['P:c3']},
]
EVIDENCE = {'P:c1': {'kind': 'lecture', 'caption_ids': ['c1'], 't': 100, 'text': 'reward hacking'},
            'P:c2': {'kind': 'lecture', 'caption_ids': ['c2'], 't': 900, 'text': 'copyright'},
            'P:c3': {'kind': 'lecture', 'caption_ids': ['c3'], 't': 1500, 'text': 'governance'}}


def ctx(display, captions=(), maximum=3, scope=('society',)):
    return {'display': display, 'code': f'text("{display}")', 'kind': 'presentation_text', 'anchor': 0,
            'scope': list(scope), 'nearby_caption_ids': list(captions), 'minimum_notes': 1,
            'maximum_notes': maximum, 'allowed_source_ids': list(EVIDENCE)}


def lecture():
    contexts = {'s.py:10': ctx('- Copyright lasts 70 years after the author dies', ['c2']),
                's.py:11': ctx('- Reward hacking in a boat racing game', ['c1']),
                's.py:12': ctx('import os'),
                's.py:13': ctx('- Who decides: governance of model behavior', ['c3'])}
    # Her binding: every line in the section gets the same three notes.
    lines = {k: {'unit_ids': [u['id'] for u in UNITS], 'teaching_topic': 't0'} for k in contexts}
    return {'units': [dict(u) for u in UNITS], 'lines': lines}, contexts


class BindingTests(unittest.TestCase):
    def test_each_line_gets_the_notes_about_it_and_an_unmatched_line_none(self):
        notes, contexts = lecture()
        out, _, report = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:10']['unit_ids'][0], 't0:copy')
        self.assertEqual(out['lines']['s.py:11']['unit_ids'][0], 't0:reward')
        self.assertEqual(out['lines']['s.py:13']['unit_ids'][0], 't0:gov')
        self.assertNotIn('t0:reward', out['lines']['s.py:10']['unit_ids'])
        self.assertEqual(out['lines']['s.py:12']['unit_ids'], [])   # no note shares a word with an import
        self.assertEqual(report['summary']['before']['placements_per_note'], 4.0)

    def test_a_note_is_shown_on_at_most_per_note_lines_where_it_fits_best(self):
        notes, contexts = lecture()
        for n in range(20, 30):   # ten more lines about reward hacking, the closest ones first
            contexts[f's.py:{n}'] = ctx('- Reward hacking: a proxy misses intent' if n < 23 else '- Reward hacking quiz trivia lecture slide', ['c1'])
            notes['lines'][f's.py:{n}'] = {'unit_ids': ['t0:reward'], 'teaching_topic': 't0'}
        out, _, _ = target(notes, contexts, EVIDENCE, per_note=4, cover=False, fresh=False)
        shown = [k for k, r in out['lines'].items() if 't0:reward' in r['unit_ids']]
        self.assertEqual(len(shown), 4)
        self.assertTrue({'s.py:20', 's.py:21', 's.py:22'} <= set(shown))   # the three closest matches

    def test_cover_first_explains_every_matched_line_before_the_cap(self):
        notes, contexts = lecture()
        for n in range(20, 30):
            contexts[f's.py:{n}'] = ctx('- Reward hacking: a proxy misses intent', ['c1'])
            notes['lines'][f's.py:{n}'] = {'unit_ids': ['t0:reward'], 'teaching_topic': 't0'}
        capped, _, _ = target(notes, contexts, EVIDENCE, per_note=2, cover=False, fresh=False)
        covered, _, _ = target(notes, contexts, EVIDENCE, per_note=2, cover=True, fresh=False)
        self.assertEqual(sum(bool(r['unit_ids']) for r in capped['lines'].values()), 4)   # copy, gov, 2 x reward
        self.assertEqual(sum(bool(r['unit_ids']) for r in covered['lines'].values()), 13)   # all but the import
        self.assertEqual(covered['lines']['s.py:12']['unit_ids'], [])

    def test_fresh_skips_a_note_that_mostly_repeats_its_line(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 't0:echo', 'label': 'Concept', 'sources': ['P:c2'],
                               'text': 'Copyright lasts 70 years after the author dies.'})
        notes['lines']['s.py:10']['unit_ids'].append('t0:echo')
        plain, _, _ = target(notes, contexts, EVIDENCE, fresh=False)
        fresh, _, _ = target(notes, contexts, EVIDENCE)   # the default
        self.assertIn('t0:echo', plain['lines']['s.py:10']['unit_ids'])
        self.assertNotIn('t0:echo', fresh['lines']['s.py:10']['unit_ids'])
        self.assertIn('t0:copy', fresh['lines']['s.py:10']['unit_ids'])

    def test_sharing_only_the_function_name_is_not_a_match(self):
        notes, contexts = lecture()
        contexts['s.py:12'] = ctx('total = 0', scope=('copyright',))   # inside def copyright(), no shared word
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:12']['unit_ids'], [])

    def test_a_note_that_opens_by_rephrasing_its_line_is_skipped_there(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 't0:opener', 'label': 'Concept', 'sources': ['P:c2'],
                               'text': 'Copyright lasts 70 years after the author dies. After that, works enter the '
                                       'public domain, where anyone may copy, adapt, perform and sell them freely, '
                                       'which is why old texts are widely reprinted.'})
        notes['lines']['s.py:10']['unit_ids'].append('t0:opener')
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertNotIn('t0:opener', out['lines']['s.py:10']['unit_ids'])

    def test_note_text_and_sources_are_never_changed_and_inputs_are_untouched(self):
        notes, contexts = lecture()
        before = fingerprint([notes, contexts])
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(fingerprint([notes, contexts]), before)
        original = {u['id']: u for u in UNITS}
        self.assertTrue(out['units'] and all(u == original[u['id']] for u in out['units']))

    def test_only_notes_written_for_the_lines_section_are_candidates(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 't1:other', 'label': 'Concept', 'sources': ['P:c2'],
                               'text': 'Copyright lasts 70 years after the author dies.'})
        notes['lines']['s.py:99'] = {'unit_ids': ['t1:other'], 'teaching_topic': 't1'}
        contexts['s.py:99'] = ctx('- something else in another section')
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertNotIn('t1:other', out['lines']['s.py:10']['unit_ids'])

    def test_citing_the_lines_moment_breaks_ties_between_equally_worded_notes(self):
        notes, contexts = lecture()
        notes['units'] = [{'id': 'a', 'label': 'Concept', 'text': 'Agents game the reward.', 'sources': ['P:c3']},
                          {'id': 'b', 'label': 'Concept', 'text': 'Agents game the reward.', 'sources': ['P:c1']}]
        for row in notes['lines'].values():
            row['unit_ids'] = ['a', 'b']
        contexts['s.py:11']['maximum_notes'] = 1
        out, _, _ = target(notes, contexts, EVIDENCE, fresh=False)
        self.assertEqual(out['lines']['s.py:11']['unit_ids'], ['b'])

    def test_protected_code_facts_stay_on_their_line(self):
        notes, contexts = lecture()
        notes['units'].append({'id': 'core:1', 'label': 'Mechanism', 'text': 'A verified fact.', 'sources': ['P:c1'],
                               'locked_core': True})
        notes['lines']['s.py:12']['unit_ids'].insert(0, 'core:1')
        out, _, _ = target(notes, contexts, EVIDENCE)
        self.assertEqual(out['lines']['s.py:12']['unit_ids'], ['core:1'])


class RepetitionMetricTests(unittest.TestCase):
    def test_counts_placements_per_note_and_adjacent_repeats(self):
        m = repetition({'f.py:1': ['a', 'b'], 'f.py:2': ['a'], 'f.py:3': [], 'f.py:4': ['c'], 'f.py:10': ['c']})
        self.assertEqual((m['lines_with_notes'], m['distinct_notes'], m['placements']), (4, 3, 5))
        self.assertEqual(m['placements_per_note'], round(5 / 3, 2))
        self.assertEqual(m['adjacent_repeat_share'], round(2 / 3, 3))   # 1→2 repeats a, 2→4 no, 4→10 repeats c


class SectionTests(unittest.TestCase):
    def test_sections_follow_function_boundaries_and_use_her_topic_format(self):
        functions = [('intro', 10), ('logic', 30), ('syntax', 25), ('long_one', 130), ('end', 5)]
        lines, contexts, n = {}, {}, 0
        for name, count in functions:
            for _ in range(count):
                n += 1
                lines[f'f.py:{n}'] = {'line_number': n, 'code': f'text("{name} {n}")'}
                contexts[f'f.py:{n}'] = {'display': f'{name} {n}', 'scope': [name], 'kind': 'presentation_text'}
        p = {'lecture': 'first_order_logic', 'lines': lines}
        topics = section_topics(p, contexts, size=40)
        sections = {}
        for k, c in contexts.items():
            sections.setdefault(c['teaching_topic'], []).append(int(k.split(':')[1]))
        sizes = [len(v) for v in sections.values()]
        self.assertEqual(sum(sizes), 200)
        self.assertTrue(all(s <= 50 for s in sizes), sizes)
        self.assertGreaterEqual(len(topics), 5)
        firsts = sorted(min(v) for v in sections.values())
        self.assertEqual(firsts, [1, 41, 66, 99, 132, 165])   # function starts; long_one split evenly; 'end' joins
        for t in topics.values():   # her questions and topic fields, unchanged
            self.assertTrue(t['generic'])
            self.assertEqual(set(t['questions']), {'meaning', 'mechanism', 'motivation', 'comparison',
                                                   'implementation', 'tradeoff', 'example'})


class StageTests(unittest.TestCase):
    def test_targeted_stage_loads_like_hers_and_installs_with_unexplained_lines(self):
        from explanations.local_repair import load_review_input
        from explanations.local_pipeline import install_explanations
        from explanations.install import check_installable
        p = prepared()
        keys = list(p['lines'])
        evidence = {'C:1': {'kind': 'code', 'text': p['source']}}
        contexts = {k: {'display': p['lines'][k]['code'], 'code': p['lines'][k]['code'], 'kind': 'computation',
                        'anchor': p['lines'][k]['anchor'], 'minimum_notes': 1, 'maximum_notes': 3, 'scope': [],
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
            path, _ = build(stage, root / 'qwen_selected' / 'targeted')
            verified = load_review_input(path)   # her loader: notes, bindings and cards agree
            self.assertEqual(verified['inputs']['method'], 'qwen_selected')
            cards = read_json(path / 'explanations.json')['lines']
            self.assertEqual(set(cards), set(keys))
            self.assertTrue(cards[keys[0]]['what'])
            self.assertTrue(any(not c['what'] for c in cards.values()))
            with self.assertRaises(ValueError):   # her install still requires every line explained by default
                install_explanations('qwen_selected', p, cards, root / 'data', root / 'out', {'model': 'm'})
            artifact = install_explanations('qwen_selected', p, cards, root / 'data', root / 'out2', {'model': 'm'},
                                            note_targeting='targeted_v2')
            check_installable(artifact, allow_unreviewed_preview=True)
            self.assertEqual(artifact['note_targeting'], 'targeted_v2')
            self.assertEqual(set(artifact['lines']), {str(p['lines'][k]['line_number']) for k in keys})


if __name__ == '__main__':
    unittest.main()
