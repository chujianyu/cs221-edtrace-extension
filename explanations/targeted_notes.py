"""Targeted notes (opt-in with --targeted-notes): keep a note on a line only when the note is about that line.

Alisha's generator writes a small library of notes per section and binds every line in the section to up to three of
them, even when none matches the line (`local_lecture_library.bind_library`). This step runs after her repair stage
and changes only the binding: it never writes, edits or drops a note's text, and it chooses only among the notes her
generator already wrote for the line's section. A line keeps at most as many notes as she allowed it, ranked by how
well each note matches; a line that no note matches keeps none (the extension then shows no explanation there, as for
any unexplained line). Her protected code facts (RL lecture) always stay on their line.

A note matches a line when
  - its words match the line's displayed text and code (TF-IDF cosine over the lecture's lines and notes) at least
    LEXICAL, or
  - it cites what was said while the line was on screen (a caption in the line's window, anchor -45 s to +60 s) or a
    small code range around the line, and its words match at least NEAR.

    python -m explanations.targeted_notes --run RUN_DIR [--method qwen_selected]      # write RUN_DIR/<method>/targeted
    python -m explanations.targeted_notes --run RUN_DIR --compare                      # her five metrics, both bindings

--compare needs her evaluation environment (explanations/.cache/metrics-venv) and the run's frozen references.
"""
import argparse
import copy
import re
import shutil
from pathlib import Path

from .store import read_json, write_json, fingerprint

VERSION = 'targeted_v1'
LEXICAL = 0.20          # matches the line's own words
NEAR = 0.05             # cited from the line's moment in the lecture, and shares some words with it
SMALL_CODE_RANGE = 40   # a cited code range this short (lines) counts as "near" a line inside it


def _words(text):
    text = re.sub(r'^(?:Concept|Mechanism|Connection|Contrast|Trade-off|Example|Function):\s*', '', text)
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text).replace('_', ' ')
    return text


def line_text(ctx):
    """What the student sees on the line: the slide text for text(...) lines, otherwise the code."""
    return _words(ctx.get('display') or ctx.get('code', ''))


def lexical_scores(keys, contexts, units):
    """Cosine of TF-IDF vectors fitted on this lecture's lines and notes (rare shared words count most)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    lines = [line_text(contexts[k]) for k in keys]
    notes = [_words(u['text']) for u in units]
    matrix = TfidfVectorizer(stop_words='english', sublinear_tf=True).fit_transform(lines + notes)
    return (matrix[:len(lines)] @ matrix[len(lines):].T).toarray()


def near(unit, ctx, evidence, line_number):
    """The note cites the line's moment in the lecture, or a small code range containing the line."""
    window = set(ctx.get('nearby_caption_ids') or [])
    for sid in unit.get('sources', []):
        row = evidence.get(sid, {})
        if row.get('kind') == 'lecture' and window & set(row.get('caption_ids', [])):
            return True
        if (row.get('kind') == 'code' and 'line_start' in row and row['line_end'] - row['line_start'] <= SMALL_CODE_RANGE
                and row['line_start'] <= line_number <= row['line_end']):
            return True
    return False


def target(notes, contexts, evidence, lexical=LEXICAL, near_floor=NEAR):
    """Re-bind lines to the notes that are about them. Returns (notes, contexts, report); inputs are not modified."""
    notes, contexts = copy.deepcopy(notes), copy.deepcopy(contexts)
    units = notes['units']
    by = {u['id']: u for u in units}
    keys = list(notes['lines'])
    scores = lexical_scores(keys, contexts, units)
    column = {u['id']: j for j, u in enumerate(units)}
    pool = {}   # the notes her generator wrote for each section (topic), in first-bound order
    for key in keys:
        topic = notes['lines'][key].get('teaching_topic', '')
        for uid in notes['lines'][key]['unit_ids']:
            pool.setdefault(topic, {})[uid] = None
    report = {'version': VERSION, 'lexical': lexical, 'near': near_floor, 'lines': {}}
    for i, key in enumerate(keys):
        row, ctx = notes['lines'][key], contexts[key]
        number = int(key.rsplit(':', 1)[1])
        locked = [uid for uid in row['unit_ids'] if by[uid].get('locked_core')]
        ranked = []
        for uid in pool.get(row.get('teaching_topic', ''), {}):
            if uid in locked:
                continue
            s = float(scores[i, column[uid]])
            is_near = near(by[uid], ctx, evidence, number)
            if s >= lexical or (is_near and s >= near_floor):
                ranked.append((s + (0.1 if is_near else 0), uid))
        ranked.sort(key=lambda x: (-x[0], x[1]))
        maximum = ctx.get('maximum_notes', 3)
        chosen = locked + [uid for _, uid in ranked][:max(0, maximum - len(locked))]
        while len(chosen) > len(locked) and sum(len(by[u]['text'].split()) for u in chosen) > 190:
            chosen.pop()   # her 190-word cap per line
        report['lines'][key] = {'before': row['unit_ids'], 'after': chosen,
                                'kept': [u for u in chosen if u in row['unit_ids']],
                                'added': [u for u in chosen if u not in row['unit_ids']]}
        row['unit_ids'] = chosen
        row['binding_origin'] = VERSION
        ctx['minimum_notes'] = 0
    used = {uid for r in notes['lines'].values() for uid in r['unit_ids']}
    notes['units'] = [u for u in units if u['id'] in used]
    before = sum(len(r['before']) for r in report['lines'].values())
    after = sum(len(r['after']) for r in report['lines'].values())
    report['summary'] = {'lines': len(keys), 'lines_with_notes_before': sum(bool(r['before']) for r in report['lines'].values()),
                         'lines_with_notes_after': sum(bool(r['after']) for r in report['lines'].values()),
                         'note_placements_before': before, 'note_placements_after': after,
                         'placements_kept': sum(len(r['kept']) for r in report['lines'].values()),
                         'placements_added': sum(len(r['added']) for r in report['lines'].values()),
                         'distinct_notes_before': len(units), 'distinct_notes_after': len(notes['units'])}
    return notes, contexts, report


def build(source, destination, **thresholds):
    """Targeted copy of a repaired (or draft) stage directory, in the same format, so her loaders accept it."""
    from .local_teaching import validate_notes, compile_cards, review_markdown
    source, destination = Path(source), Path(destination)
    inputs, units = read_json(source / 'inputs.json'), read_json(source / 'units.json')
    notes, contexts, report = target(units, inputs['contexts'], inputs['evidence'], **thresholds)
    if notes['units']:
        validate_notes(notes, contexts, inputs['evidence'])
    cards = compile_cards(notes, contexts, inputs['evidence'])
    inputs = {**inputs, 'contexts': contexts, 'note_targeting': {'version': VERSION, 'source': str(source),
              'source_hash': fingerprint({'inputs': read_json(source / 'inputs.json'), 'units': units}), **thresholds}}
    if destination.exists():
        shutil.rmtree(destination)
    write_json(destination / 'inputs.json', inputs)
    write_json(destination / 'units.json', notes)
    artifact = read_json(source / 'explanations.json')
    write_json(destination / 'explanations.json', {**artifact, 'lines': cards, 'note_targeting': VERSION})
    write_json(destination / 'targeting.json', report)
    (destination / 'review.md').write_text(review_markdown(cards, contexts, artifact.get('method', '') + ' — targeted'))
    return destination, report


def compare(run, method='qwen_selected', sweep=()):
    """Her five metrics for her binding and ours, on the same notes and the same frozen references."""
    from .lecture_metrics import score
    run = Path(run)
    base = run / method / 'repaired'
    if not (base / 'units.json').exists():
        base = run / method / 'draft'
    out = run / 'metrics-targeted'
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(run / 'metrics' / 'references.json', out / 'references.json')
    if (run / 'metrics' / 'nli-pairs.json').exists() and not (out / 'nli-pairs.json').exists():
        shutil.copy(run / 'metrics' / 'nli-pairs.json', out / 'nli-pairs.json')   # reuse her scored pairs
    finals = {method: str(base)}
    for name, thresholds in [('targeted', {})] + [(f'targeted@{a}/{b}', {'lexical': a, 'near': b}) for a, b in sweep]:
        path, report = build(base, out / 'arms' / name.replace('/', '_'), **({'lexical': thresholds['lexical'], 'near_floor': thresholds['near']} if thresholds else {}))
        finals[name] = str(path)
        write_json(out / 'arms' / name.replace('/', '_') / 'summary.json', report['summary'])
    request = read_json(run / 'metrics' / 'request.json')
    write_json(out / 'request.json', {**request, 'finals': finals})
    score(out)   # writes metrics.json and table.md in out (her scorer, unchanged)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--run', type=Path, required=True, help='one lecture run directory from run_lectures')
    p.add_argument('--method', default='qwen_selected')
    p.add_argument('--compare', action='store_true', help='score her binding and the targeted one with her metrics')
    p.add_argument('--sweep', default='', help='extra thresholds to score, e.g. "0.15/0.05,0.25/0.05"')
    a = p.parse_args()
    if a.compare:
        sweep = [tuple(float(x) for x in pair.split('/')) for pair in a.sweep.split(',') if pair]
        out = compare(a.run, a.method, sweep)
        print((out / 'table.md').read_text())
    else:
        base = a.run / a.method / 'repaired'
        _, report = build(base if (base / 'units.json').exists() else a.run / a.method / 'draft', a.run / a.method / 'targeted')
        print(report['summary'])


if __name__ == '__main__':
    main()
