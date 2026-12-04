"""Targeted notes (opt-in with --targeted-notes): specific notes, each shown on the few lines it is about.

Alisha's generator splits a lecture into at most six sections (about 150 lines each), writes a small library of notes
per section, and binds every line in a section to up to three of its notes. So a note is about a whole section, and
the same note appears on dozens of lines. With the flag, two things change; her prompts, checks, repair, evaluation
and every default stay as they are:

1. Smaller sections (`section_topics`): about SECTION_LINES (20) visible lines each, split at top-level function
   boundaries, so her generator writes its notes for a smaller part of the lecture. Same topic format and questions
   as her `lecture_catalog.assign_topics`; only the split differs. (The RL lecture keeps its hand-written topics.)
2. Binding (`target`, after her repair): every (line, note) pair from the line's section gets a match score: TF-IDF
   cosine of the note against the line's displayed text, plus a smaller weight on the enclosing function's name,
   plus a bonus when the note cites what was said while the line was on screen; a note must share a word with the
   line itself to be considered (anchor -45 s to +60 s) or a small
   code range around the line. Every line that some note matches first gets its best note; then the remaining
   places are filled best-first, at most her per-line maximum per line and PER_NOTE lines per note. A note that
   mostly repeats its line's own words, overall or in its first sentence, is not shown there. A line that no note matches at all (an import, a
   closing bracket) keeps none. Note text is never changed; her protected code facts (RL lecture) stay on their line.

`repetition` adds measures of our own next to her five: lines with notes, distinct notes, placements per note (how
many lines show each note) and the adjacent repeat share (lines with notes that repeat a note shown on the previous
line with notes). Whether notes are about their line is judged blind separately (it needs a reader).

    python -m explanations.targeted_notes --run RUN_DIR                       # write RUN_DIR/<method>/targeted
    python -m explanations.targeted_notes --run RUN_DIR --compare [--baseline BASE_RUN_DIR]
        # her five metrics + ours, scored against one set of frozen references (the baseline run's, if given)

--compare needs her evaluation environment (explanations/.cache/metrics-venv).
"""
import argparse
import copy
import math
import os
import re
import shutil
from pathlib import Path

from .store import read_json, write_json, fingerprint

VERSION = 'targeted_v3'
SECTION_LINES = int(os.environ.get('EDTRACE_SECTION_LINES', 20))   # visible lines per generation section (hers: ~150)
PER_NOTE = 10           # most lines one note is shown on (after every matched line has its best note)
SCOPE_WEIGHT = 0.5      # the enclosing function's name counts half as much as the line's own text
NEAR_BONUS = 0.1        # the note cites the line's moment in the lecture or a small code range around it
RESTATES = 0.5          # fresh=True: skip a note on a line when this share of its words is already on the line
SMALL_CODE_RANGE = 15     # (a whole generation section is longer, so citing it is not "near")


# ---- 1. smaller sections for generation ----

def section_topics(prepared, contexts, size=SECTION_LINES):
    """Her topic format and questions (lecture_catalog.assign_topics), on sections of about `size` visible lines."""
    from .lecture_catalog import assign_topics
    keys = sorted(contexts, key=lambda k: prepared['lines'][k]['line_number'])
    blocks = []   # consecutive lines with the same top-level owner
    for k in keys:
        owner = (contexts[k].get('scope') or ['module'])[0]
        if blocks and blocks[-1][0] == owner:
            blocks[-1][1].append(k)
        else:
            blocks.append((owner, [k]))
    chunks, current = [], []
    for _, block in blocks:
        if len(block) > size * 1.5:   # one long function: split it evenly
            if current:
                chunks.append(current)
                current = []
            parts = math.ceil(len(block) / size)
            step = math.ceil(len(block) / parts)
            chunks.extend(block[i:i + step] for i in range(0, len(block), step))
            continue
        if current and len(current) + len(block) > size * 1.25:
            chunks.append(current)
            current = []
        current = current + block
    if current:
        if chunks and len(current) < size / 3:
            chunks[-1] = chunks[-1] + current   # a short tail joins the previous section
        else:
            chunks.append(current)
    topics = {}
    for chunk in chunks:
        (_, topic), = assign_topics(prepared, {k: contexts[k] for k in chunk}).items()   # one section of hers
        tid = prepared['lecture'] + f'_s{len(topics):02d}'
        topics[tid] = topic
        for k in chunk:
            contexts[k]['teaching_topic'] = tid
    return topics


# ---- 2. binding ----

def _words(text):
    text = re.sub(r'^(?:Concept|Mechanism|Connection|Contrast|Trade-off|Example|Function):\s*', '', text)
    return re.sub(r'([a-z])([A-Z])', r'\1 \2', text).replace('_', ' ')


def line_text(ctx):
    """What the student sees on the line: the slide text for text(...) lines, otherwise the code."""
    return _words(ctx.get('display') or ctx.get('code', ''))


def scope_text(ctx):
    return _words(' '.join(ctx.get('scope', [])))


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


def match_scores(keys, contexts, units, evidence):
    """For each line in keys, {note id: score} over the notes that share at least one word with the line itself
    (sharing only the enclosing function's name is not enough: those placements were mostly off-topic)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    lines = [line_text(contexts[k]) for k in keys]
    scopes = [scope_text(contexts[k]) for k in keys]
    notes = [_words(u['text']) for u in units]
    vectorizer = TfidfVectorizer(stop_words='english', sublinear_tf=True).fit(lines + scopes + notes)
    n = vectorizer.transform(notes)
    own = (vectorizer.transform(lines) @ n.T).toarray()
    scope = (vectorizer.transform(scopes) @ n.T).toarray()
    result = []
    for i, key in enumerate(keys):
        number = int(key.rsplit(':', 1)[1])
        row = {}
        for j, u in enumerate(units):
            if own[i, j] > 0:
                row[u['id']] = (own[i, j] + SCOPE_WEIGHT * scope[i, j]
                                + (NEAR_BONUS if near(u, contexts[key], evidence, number) else 0))
        result.append(row)
    return result


def restates(display, text):
    """How much of the note is already on the line (her containment measure): the larger of the whole note's share
    (sentences weighted by content words, as she weights them) and its first sentence's share, so a note that opens
    by rephrasing the slide counts even when a later sentence adds something."""
    from .added_value import containment, content_tokens
    from .semantic_scoring import sentences
    parts = sentences(text)
    if not parts:
        return 0.0
    weights = [max(1, len(content_tokens(x))) for x in parts]
    whole = sum(w * containment(display, x) for w, x in zip(weights, parts)) / sum(weights)
    return max(whole, containment(display, parts[0]))


def target(notes, contexts, evidence, per_note=PER_NOTE, cover=True, fresh=True):
    """Assign each line the notes from its section that fit it best, each note on at most `per_note` lines.
    cover=True first gives every line that some note matches its single best note, whatever the cap (so no matched
    line goes unexplained), then fills the remaining places under the cap. fresh=True never shows a note on a line
    that already says most of it (RESTATES).
    Returns (notes, contexts, report); the inputs are not modified."""
    notes, contexts = copy.deepcopy(notes), copy.deepcopy(contexts)
    units = notes['units']
    by = {u['id']: u for u in units}
    keys = sorted(notes['lines'], key=lambda k: int(k.rsplit(':', 1)[1]))
    section = {}   # the notes her generator wrote for each section, as she bound them
    for key in keys:
        for uid in notes['lines'][key]['unit_ids']:
            section.setdefault(notes['lines'][key].get('teaching_topic', ''), set()).add(uid)
    scores = match_scores(keys, contexts, units, evidence)
    chosen = {k: [u for u in notes['lines'][k]['unit_ids'] if by[u].get('locked_core')] for k in keys}
    shown = {}
    pairs = []
    for i, key in enumerate(keys):
        candidates = section.get(notes['lines'][key].get('teaching_topic', ''), set())
        pairs += [(s, i, uid) for uid, s in scores[i].items() if uid in candidates and not by[uid].get('locked_core')
                  and not (fresh and restates(contexts[key].get('display', ''), by[uid]['text']) >= RESTATES)]
    if cover:
        for i, key in enumerate(keys):
            best = sorted((p for p in pairs if p[1] == i), key=lambda p: (-p[0], p[2]))
            if best and not chosen[key]:
                chosen[key].append(best[0][2])
                shown[best[0][2]] = shown.get(best[0][2], 0) + 1
    for s, i, uid in sorted(pairs, key=lambda p: (-p[0], p[1], p[2])):   # best fits first
        key = keys[i]
        if uid in chosen[key]:
            continue
        if len(chosen[key]) >= contexts[key].get('maximum_notes', 3) or shown.get(uid, 0) >= per_note:
            continue
        if sum(len(by[u]['text'].split()) for u in chosen[key]) + len(by[uid]['text'].split()) > 190:
            continue   # her 190-word cap per line
        chosen[key].append(uid)
        shown[uid] = shown.get(uid, 0) + 1
    report = {'version': VERSION, 'per_note': per_note, 'cover': cover, 'fresh': fresh, 'section_lines': SECTION_LINES,
              'lines': {}}
    for i, key in enumerate(keys):
        locked = [u for u in chosen[key] if by[u].get('locked_core')]
        ordered = locked + sorted((u for u in chosen[key] if u not in locked), key=lambda u: (-scores[i][u], u))
        report['lines'][key] = {'before': notes['lines'][key]['unit_ids'], 'after': ordered}
        notes['lines'][key]['unit_ids'] = ordered
        notes['lines'][key]['binding_origin'] = VERSION
        contexts[key]['minimum_notes'] = 0
    used = {uid for r in notes['lines'].values() for uid in r['unit_ids']}
    notes['units'] = [u for u in units if u['id'] in used]
    report['summary'] = {'before': repetition({k: r['before'] for k, r in report['lines'].items()}),
                         'after': repetition({k: r['after'] for k, r in report['lines'].items()})}
    return notes, contexts, report


# ---- our metrics ----

def repetition(bindings):
    """Coverage and repetition of a binding {line key: [note ids]}."""
    keys = sorted(bindings, key=lambda k: int(k.rsplit(':', 1)[1]))
    placements = sum(len(bindings[k]) for k in keys)
    distinct = len({u for k in keys for u in bindings[k]})
    explained = [k for k in keys if bindings[k]]
    repeats = sum(bool(set(bindings[a]) & set(bindings[b])) for a, b in zip(explained, explained[1:]))
    return {'lines': len(keys), 'lines_with_notes': len(explained), 'distinct_notes': distinct,
            'placements': placements, 'placements_per_note': round(placements / distinct, 2) if distinct else 0,
            'adjacent_repeat_share': round(repeats / max(1, len(explained) - 1), 3)}


def stage_bindings(stage):
    return {k: r['unit_ids'] for k, r in read_json(Path(stage) / 'units.json')['lines'].items()}


# ---- build and compare ----

def build(source, destination, **options):
    """Targeted copy of a repaired (or draft) stage directory, in the same format, so her loaders accept it."""
    from .local_teaching import validate_notes, compile_cards, review_markdown
    source, destination = Path(source), Path(destination)
    inputs, units = read_json(source / 'inputs.json'), read_json(source / 'units.json')
    notes, contexts, report = target(units, inputs['contexts'], inputs['evidence'], **options)
    if notes['units']:
        validate_notes(notes, contexts, inputs['evidence'])
    cards = compile_cards(notes, contexts, inputs['evidence'])
    inputs = {**inputs, 'contexts': contexts, 'note_targeting': {'version': VERSION, 'source': str(source),
              'source_hash': fingerprint({'inputs': read_json(source / 'inputs.json'), 'units': units}), **options}}
    if destination.exists():
        shutil.rmtree(destination)
    write_json(destination / 'inputs.json', inputs)
    write_json(destination / 'units.json', notes)
    artifact = read_json(source / 'explanations.json')
    write_json(destination / 'explanations.json', {**artifact, 'lines': cards, 'note_targeting': VERSION})
    write_json(destination / 'targeting.json', report)
    (destination / 'review.md').write_text(review_markdown(cards, contexts, artifact.get('method', '') + ' — targeted'))
    return destination, report


def _stage(run, method):
    base = Path(run) / method / 'repaired'
    return base if (base / 'units.json').exists() else Path(run) / method / 'draft'


def compare(run, method='qwen_selected', baseline=None, sweep=(), extra=None):
    """Her five metrics plus ours for: her pipeline (the baseline run, if given), this run with her binding, and
    this run targeted; all scored against the same frozen references: the baseline run's, and again this run's.

    Evidence availability is only meaningful against the run's own references: it asks whether each reference
    fact's exact source spans were in the writer's packet, and the two runs split the lecture differently."""
    out = _compare(Path(run), method, baseline, sweep, Path(baseline) if baseline else Path(run), 'metrics-targeted', extra)
    if baseline:
        own = _compare(Path(run), method, baseline, sweep, Path(run), 'metrics-targeted-own-references', extra)
        (out / 'table.md').write_text((out / 'table.md').read_text() + '\n## Against this run\'s own references\n\n'
                                      + (own / 'table.md').read_text().replace('# Complete-lecture comparison', ''))
    return out


def _compare(run, method, baseline, sweep, refs_run, name, extra=None):
    from .lecture_metrics import score
    out = run / name
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(refs_run / 'metrics' / 'references.json', out / 'references.json')
    for r in {refs_run, run, *map(Path, (extra or {}).values())}:   # reuse NLI pairs already scored
        if (r / 'metrics' / 'nli-pairs.json').exists():
            cache = read_json(out / 'nli-pairs.json') if (out / 'nli-pairs.json').exists() else {}
            write_json(out / 'nli-pairs.json', {**read_json(r / 'metrics' / 'nli-pairs.json'), **cache})
    finals = {}
    if baseline:
        finals['her pipeline'] = str(_stage(baseline, method))
    for label, other in (extra or {}).items():   # e.g. her pipeline run again, to see run-to-run noise
        finals[label] = str(_stage(other, method))
    finals['smaller sections, her binding' if baseline else 'her binding'] = str(_stage(run, method))
    targeted = run / method / 'targeted'
    if not (targeted / 'units.json').exists():
        build(_stage(run, method), targeted)
    finals['targeted'] = str(targeted)
    for spec in sweep:   # '10': at most 10 lines per note; c: every matched line gets its best note first; f: fresh
        per_note, cover, fresh = int(spec.rstrip('cf')), 'c' in spec, 'f' in spec
        path, _ = build(_stage(run, method), out / 'arms' / f'per_note_{spec}', per_note=per_note, cover=cover,
                        fresh=fresh)
        finals[f'targeted {spec}'] = str(path)
    request = read_json(run / 'metrics' / 'request.json')
    write_json(out / 'request.json', {**request, 'finals': finals})
    score(out)   # her scorer, unchanged: writes metrics.json and table.md
    ours = {name: repetition(stage_bindings(path)) for name, path in finals.items()}
    write_json(out / 'repetition.json', ours)
    rows = [('Lines with notes', 'lines_with_notes'), ('Distinct notes', 'distinct_notes'),
            ('Placements per note (lower: less repetition)', 'placements_per_note'),
            ('Adjacent repeat share (lower: less repetition)', 'adjacent_repeat_share')]
    names = list(finals)
    table = (out / 'table.md').read_text().rstrip('\n') + '\n' + '\n'.join(
        '| ' + label + ' | ' + ' | '.join(str(ours[n][field]) for n in names) + ' |' for label, field in rows) + '\n'
    table += f'\nReferences: frozen in the {"baseline" if refs_run != run else "targeted"} run ({refs_run}).\n'
    (out / 'table.md').write_text(table)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--run', type=Path, required=True, help='one lecture run directory from run_lectures')
    p.add_argument('--method', default='qwen_selected')
    p.add_argument('--compare', action='store_true', help='score with her metrics and ours')
    p.add_argument('--baseline', type=Path, help='a run of her pipeline (without the flag) on the same lecture')
    p.add_argument('--extra', action='append', default=[], metavar='LABEL=RUN_DIR', help='another run to score too')
    p.add_argument('--sweep', default='', help='extra bindings to score, e.g. "10,6c,6cf" (number: lines per note; c: cover first; f: fresh)')
    a = p.parse_args()
    if a.compare:
        out = compare(a.run, a.method, a.baseline, [x for x in a.sweep.split(',') if x],
                      dict(x.split('=', 1) for x in a.extra))
        print((out / 'table.md').read_text())
    else:
        _, report = build(_stage(a.run, a.method), a.run / a.method / 'targeted')
        print(report['summary'])


if __name__ == '__main__':
    main()
