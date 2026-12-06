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


# ---- speech notes: what was said while the line was current ----
from explanations.targeted_notes import speech_coverage, speech_notes, speech_segments


def speech_lecture():
    captions = {'c1': {'start': 100, 'text': 'Bayesian networks have some advantages over classifiers.'},
                'c2': {'start': 104, 'text': 'They handle heterogeneous missing information at training and test time.'},
                'c3': {'start': 109, 'text': 'Variables you did not observe are just marginalized out, naturally.'},
                'c4': {'start': 114, 'text': 'You can also incorporate prior knowledge, like how inheritance works in genes.'},
                'c5': {'start': 300, 'text': 'Okay.'}}
    contexts = {'b.py:10': ctx('- Handle heterogeneously missing information, both at training and test time'),
                'b.py:11': ctx('- Incorporate prior knowledge'),
                'b.py:12': ctx('- Something said with no speech')}
    for k, a in (('b.py:10', 104), ('b.py:11', 114), ('b.py:12', 300)):
        contexts[k]['anchor'] = a
    return {'lecture': 'bayes', 'captions': captions}, contexts


class FakeRunner:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def complete(self, task, payload, limit):
        self.calls.append(payload)
        return self.answers.pop(0)


class SpeechTests(unittest.TestCase):
    def test_a_lines_speech_runs_from_its_timestamp_to_the_next_lines(self):
        prepared, contexts = speech_lecture()
        segs = lambda w: {s['keys'][0]: s['caption_ids'] for s in speech_segments(prepared, contexts, w)}
        self.assertEqual(segs('cut')['b.py:10'], ['c2', 'c3', 'c4'])    # 104 s up to line 11's 114 s, but at least 12 s
        self.assertEqual(segs('cut')['b.py:11'], ['c4'])
        self.assertEqual(segs('slack')['b.py:10'], ['c2', 'c3', 'c4'])  # ...plus 10 s of slack
        self.assertEqual(segs('slack')['b.py:11'], ['c4'])           # at least 12 s, not into the next line's 300 s
        self.assertNotIn('b.py:12', segs('slack'))                   # "Okay." is not speech worth a note
        # pick: candidates from one caption earlier to 30 s past the last caption of the cut
        self.assertEqual(segs('pick')['b.py:10'], ['c1', 'c2', 'c3', 'c4'])
        self.assertEqual(segs('pick')['b.py:11'], ['c3', 'c4'])

    def test_pick_writes_only_from_the_picked_captions(self):
        prepared, contexts = speech_lecture()
        picks = [{'labels': {'1': 'O', '2': 'T', '3': 'T', '4': 'O'}},        # line 10: c2, c3
                 {'labels': {'1': 'O', '2': 'O'}}]                            # line 11: nothing about it
        note = {'label': 'Mechanism', 'question': 'How?', 'answer': 'Unobserved variables are marginalized out.',
                'sources': ['L:c3']}
        picker, writer = FakeRunner(picks), FakeRunner([note])
        with tempfile.TemporaryDirectory() as t:
            got = speech_notes(writer, prepared, contexts, t, window='pick', picker=picker)
        self.assertEqual(picker.calls[0]['TARGET'], ['- Handle heterogeneously missing information, both at training and test time'])
        self.assertEqual(picker.calls[0]['notes_after'], ['- Incorporate prior knowledge', '- Something said with no speech'])
        self.assertEqual([s['id'] for s in writer.calls[0]['speech']], ['L:c2', 'L:c3'])
        self.assertEqual(len(writer.calls), 1)                        # nothing picked for line 11: no writer call
        self.assertEqual(got['report'], {'segments': 2, 'notes': 1, 'empty': 1, 'failed': 0, 'skipped_deadline': 0,
                                         'nothing_picked': 1})
        self.assertEqual(got['bindings'], {'b.py:10': 'speech:104'})

    def test_speech_note_is_checked_and_bound_first_to_its_line(self):
        prepared, contexts = speech_lecture()
        good = {'label': 'Mechanism', 'question': 'How can it cope with missing values?',
                'answer': 'Unobserved variables are simply marginalized out, so missing values need no special handling.',
                'sources': ['L:c3']}
        echo = {'label': 'Concept', 'question': 'What does this mean?',
                'answer': 'Handles heterogeneously missing information at training and test time.', 'sources': ['L:c2']}
        framed = {'label': 'Mechanism', 'question': 'Why?', 'answer': 'The lecturer explains that missing values are handled.',
                  'sources': ['L:c3']}
        empty = {'question': '', 'answer': ''}
        runner = FakeRunner([echo, good, framed, empty])   # line 10: echo rejected, retried; line 11: framed, then empty
        with tempfile.TemporaryDirectory() as t:
            got = speech_notes(runner, prepared, contexts, t, window='slack')
        self.assertEqual(got['report'], {'segments': 2, 'notes': 1, 'empty': 1, 'failed': 0, 'skipped_deadline': 0})
        self.assertEqual(got['bindings'], {'b.py:10': 'speech:104'})
        self.assertEqual(got['units'][0]['text'], 'How can it cope with missing values? Unobserved variables are simply '
                         'marginalized out, so missing values need no special handling.')
        self.assertEqual(got['evidence']['L:c3']['caption_ids'], ['c3'])
        self.assertEqual([s['id'] for s in runner.calls[0]['speech']], ['L:c2', 'L:c3', 'L:c4'])
        # binding: the speech note goes first on its line, and only there
        notes = {'units': [dict(UNITS[0])], 'lines': {k: {'unit_ids': ['t0:copy'], 'teaching_topic': 't0'} for k in contexts}}
        evidence = {**EVIDENCE, **got['evidence']}
        out, _, _ = target(notes, contexts, evidence, speech=got)
        self.assertEqual(out['lines']['b.py:10']['unit_ids'][0], 'speech:104')
        self.assertNotIn('speech:104', out['lines']['b.py:11']['unit_ids'])

    def test_answers_are_saved_so_a_rerun_makes_no_new_calls(self):
        prepared, contexts = speech_lecture()
        good = {'label': 'Mechanism', 'question': 'How?', 'answer': 'Unobserved variables are marginalized out.',
                'sources': ['L:c3']}
        with tempfile.TemporaryDirectory() as t:
            speech_notes(FakeRunner([good, {'question': '', 'answer': ''}]), prepared, contexts, t, window='slack')
            again = FakeRunner([])
            got = speech_notes(again, prepared, contexts, t, window='slack')
        self.assertEqual(again.calls, [])
        self.assertEqual(got['report']['notes'], 1)

    def test_coverage_counts_distinctive_words_said_at_the_line(self):
        prepared, contexts = speech_lecture()
        prepared['captions'].update({f'x{i}': {'start': 1000 + i, 'text': 'training test time information'} for i in range(20)})
        bindings = {'b.py:10': ['a'], 'b.py:11': ['a']}
        miss = speech_coverage(bindings, {'a': 'Rejection sampling counts samples.'}, contexts, prepared)
        hit = speech_coverage(bindings, {'a': 'Unobserved variables are marginalized out; prior knowledge of genes '
                                              'and inheritance can be built in.'}, contexts, prepared)
        self.assertEqual(miss['lines'], 2)
        self.assertGreater(hit['coverage'], miss['coverage'])
