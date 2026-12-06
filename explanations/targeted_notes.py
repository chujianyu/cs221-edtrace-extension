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
   plus a bonus when the note cites what was said while the line was on screen (anchor -45 s to +60 s) or a small
   code range around the line. Every line that some note matches first gets its best note; then the remaining
   places are filled best-first, at most her per-line maximum per line and PER_NOTE lines per note. A note that
   mostly repeats its line's own words is not shown there. A line that no note matches at all (an import, a
   closing bracket) keeps none. Note text is never changed; her protected code facts (RL lecture) stay on their line.

3. Speech notes (`speech_notes`, needs the model): for each line the professor discussed, the captions from its
   timestamp up to the next line's timestamp (SEGMENT_MIN to SEGMENT_MAX seconds) are what was said while that line
   was current. The writer gets the line, its neighbours and that speech, anticipates the one question a student
   would have about the line, and answers it from that speech only, citing the captions it used. The note is the
   question followed by the answer. An answer that mostly repeats the line is rejected and retried; an empty answer
   is allowed (the speech answers no question about the line). The speech note goes first on its line, then the
   section notes fill the remaining places.

`speech_coverage` measures whether a line's notes carry what was said at its moment: the share of the five most
distinctive words of its speech segment (TF-IDF over the lecture's captions, not already on the slide) that its
notes contain.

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
SMALL_CODE_RANGE = 15
SEGMENT_MIN, SEGMENT_MAX = 12, 75   # speech that belongs to a line: its timestamp to the next line's (min 12 s if that is under 6 s, max 75 s)
SEGMENT_SLACK = 10                  # window 'slack': ...plus this much past the next line's timestamp
SPEECH_WINDOW = 'pick'              # 'cut' (timestamp to next timestamp), 'slack' (+SEGMENT_SLACK) or 'pick' (below)
PICK_AFTER = 30                     # 'pick': candidates run from one caption before the line's speech to 30 s after it,
                                    # and the model first picks the captions that are about the line (window study, 42 groups)
SPEECH_WORDS = 40                   # a speech note's answer length limit (plus a question of at most 15 words)     # (a whole generation section is longer, so citing it is not "near")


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


# ---- 3. speech notes: what was said while the line was current ----

SPEECH_TASK = (
    'A student is reading THIS line of the lecture notes. First write the one question they are most likely to have '
    'about it (usually how or why it works, or what it means), at most 15 words, ending with "?". Then answer that '
    'question using only the supplied speech: what the lecturer said while this line was on screen (automatic '
    'captions, so ignore obvious mis-transcriptions and never quote a misheard word). The answer gives the mechanism, '
    'reason or example the lecturer gives, keeps the lecturer\'s technical terms for the key idea, and is stated '
    'directly (never "The lecturer explains..."). At most ' + str(SPEECH_WORDS) + ' words. Add no facts that are not '
    'in the speech. If the speech does not answer a question a student would have about this line (the lecturer only '
    'reads the line or narrates the screen), return empty strings. label is one of Concept, Mechanism, Connection, '
    'Contrast, Trade-off, Example. '
    'Return JSON {"label": "...", "question": "...", "answer": "...", "sources": ["L:..."]} citing the speech ids used.')
SPEECH_LABELS = {'Concept', 'Mechanism', 'Connection', 'Contrast', 'Trade-off', 'Example'}


def speech_segments(prepared, contexts, window=None):
    """[{anchor, keys, caption_ids}]: the speech from each discussed timestamp up to the next one (window 'cut'),
    10 s further ('slack'), or the candidates a model picks from ('pick': one caption earlier, 30 s further). Lines
    that share a timestamp (shown together) share a segment; one with under 8 words of speech in its cut has none."""
    window = window or SPEECH_WINDOW
    import bisect
    captions = prepared['captions']
    order = sorted(captions, key=lambda c: captions[c]['start'])
    starts = [captions[c]['start'] for c in order]
    groups = {}
    for k, c in contexts.items():
        if isinstance(c.get('anchor'), (int, float)):
            groups.setdefault(c['anchor'], []).append(k)
    anchors = sorted(groups)
    segments = []
    for n, a in enumerate(anchors):
        nxt = anchors[n + 1] if n + 1 < len(anchors) else a + SEGMENT_MAX
        lo, hi = bisect.bisect_left(starts, a - 2), bisect.bisect_left(starts, max(min(nxt, a + SEGMENT_MAX), a + SEGMENT_MIN))
        if sum(len(captions[c]['text'].split()) for c in order[lo:hi]) < 8:
            continue
        if window == 'slack':
            hi = bisect.bisect_left(starts, max(min(nxt + SEGMENT_SLACK, a + SEGMENT_MAX), a + SEGMENT_MIN))
        if window == 'pick':
            last = starts[hi - 1] if hi > lo else a
            lo = lo - 1 if lo and starts[lo - 1] >= a - 15 else lo
            hi = bisect.bisect_right(starts, last + PICK_AFTER)
        keys = sorted(groups[a], key=lambda k: int(k.rsplit(':', 1)[1]))
        segments.append({'anchor': a, 'keys': keys, 'caption_ids': order[lo:hi]})
    return segments


def _clock(t):
    return f'{int(t) // 60}:{int(t) % 60:02d}'


def speech_request(seg, contexts, keys_sorted, position, captions):
    """(ids, payload, check) for one speech segment: what the writer is given and how its answer is checked."""
    ids = ['L:' + c for c in seg['caption_ids']]
    displays = [contexts[k].get('display') or contexts[k].get('code', '') for k in seg['keys']]
    first, last = position[seg['keys'][0]], position[seg['keys'][-1]]
    payload = {'line': displays[:4],
               'previous_line': contexts[keys_sorted[first - 1]].get('display', '') if first else '',
               'next_line': contexts[keys_sorted[last + 1]].get('display', '') if last + 1 < len(keys_sorted) else '',
               'speech': [{'id': 'L:' + c, 't': _clock(captions[c]['start']), 'text': captions[c]['text']}
                          for c in seg['caption_ids']]}

    def check(value, ids=ids, displays=displays):
        question, answer = value.get('question'), value.get('answer')
        if not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError('Return {"label": ..., "question": ..., "answer": ..., "sources": [...]}')
        question, answer = question.strip(), answer.strip()
        if not answer:
            return None
        if not question.endswith('?') or len(question.split()) > 18:
            raise ValueError('question: one student question, at most 15 words, ending with "?"')
        if len(answer.split()) > SPEECH_WORDS:
            raise ValueError(f'answer: at most {SPEECH_WORDS} words')
        if value.get('label') not in SPEECH_LABELS:
            raise ValueError('label must be one of ' + ', '.join(sorted(SPEECH_LABELS)))
        sources = value.get('sources')
        if not isinstance(sources, list) or not sources or any(x not in ids for x in sources):
            raise ValueError('Cite one or more of the supplied speech ids')
        if re.match(r'(?i)\s*(the )?(lecturer|lecture|professor|instructor|speaker)\b', answer):
            raise ValueError('State the answer directly, without "The lecturer..."')
        if restates(' '.join(displays), answer) >= RESTATES:
            raise ValueError('The answer repeats the line; give what the lecturer adds')
        return {'label': value['label'], 'text': question + ' ' + answer,
                'sources': list(dict.fromkeys(sources))[:8]}
    return ids, payload, check


PICK_TASK = (
    'You are labeling a lecture transcript. A student reading the lecture notes is on the TARGET line(s). The notes '
    'lines just before and just after are given for context. Below is the speech from around that moment, one caption '
    'per numbered item, in order.\n\nFor EACH caption, label what the lecturer is talking about:\n'
    '  T = the TARGET line(s): saying, explaining, motivating, elaborating on, or giving an example of what the target '
    'line says\n  O = something else: a previous or next line of the notes, or another topic\n'
    '  F = filler with no content (e.g. "Okay.", "Um, so", logistics)\n'
    'A caption that continues a point about the target line (e.g. "Well, those are just ...") is T even if it does not '
    'repeat its words. Judge by meaning, not by word overlap.\n\n'
    'Return only JSON: {"labels": {"1": "T", "2": "O", ...}} with one entry per caption number.')


def pick_request(seg, contexts, keys_sorted, position, captions):
    """(payload, check) asking which candidate captions are about the segment's lines; check returns the picked ids."""
    show = lambda k: (contexts[k].get('display') or contexts[k].get('code', '')).strip()
    first, last = position[seg['keys'][0]], position[seg['keys'][-1]]
    ids = seg['caption_ids']
    payload = {'notes_before': [show(k) for k in keys_sorted[max(0, first - 4):first]],
               'TARGET': [show(k) for k in seg['keys']][:6],
               'notes_after': [show(k) for k in keys_sorted[last + 1:last + 5]],
               'captions': {str(i + 1): captions[c]['text'] for i, c in enumerate(ids)}}

    def check(value):
        labels = value.get('labels')
        if not isinstance(labels, dict) or any(str(i + 1) not in labels for i in range(len(ids))):
            raise ValueError('Return {"labels": {...}} with one entry per caption number')
        got = {str(i + 1): str(labels[str(i + 1)]).strip().upper()[:1] for i in range(len(ids))}
        if not set(got.values()) <= {'T', 'O', 'F'}:
            raise ValueError('Each label is T, O or F')
        return [c for i, c in enumerate(ids) if got[str(i + 1)] == 'T']
    return payload, check


def speech_notes(runner, prepared, contexts, out, deadline=None, window=None, picker=None):
    """One note per discussed timestamp from what was said then. Returns {units, evidence, bindings, report}.
    With window 'pick', `picker` (default: the writer's runner) first picks the captions about the line.
    Answers are saved in out/notes.json, so an interrupted run resumes; past the deadline, the rest are skipped."""
    from .local_teaching import checked_completion
    out = Path(out)
    saved = read_json(out / 'notes.json') if (out / 'notes.json').exists() else {}
    captions = prepared['captions']
    keys_sorted = sorted(contexts, key=lambda k: int(k.rsplit(':', 1)[1]))
    position = {k: i for i, k in enumerate(keys_sorted)}
    units, evidence, bindings = [], {}, {}
    window = window or SPEECH_WINDOW
    report = {'segments': 0, 'notes': 0, 'empty': 0, 'failed': 0, 'skipped_deadline': 0}
    if window == 'pick':
        report['nothing_picked'] = 0
    for seg in speech_segments(prepared, contexts, window):
        report['segments'] += 1
        tag = f"{seg['anchor']:.0f}"
        if tag not in saved:
            if deadline is not None:
                try:
                    deadline.check()
                except TimeoutError:
                    report['skipped_deadline'] += 1
                    continue
            try:
                if window == 'pick':
                    pick_payload, pick_check = pick_request(seg, contexts, keys_sorted, position, captions)
                    picked = checked_completion(picker or runner, PICK_TASK, pick_payload, 400, pick_check)
                    seg = {**seg, 'caption_ids': picked}
                    if not picked:
                        saved[tag] = {'nothing_picked': True}
                if seg['caption_ids']:
                    ids, payload, check = speech_request(seg, contexts, keys_sorted, position, captions)
                    saved[tag] = checked_completion(runner, SPEECH_TASK, payload, 220, check)
                    if saved[tag] and window == 'pick':
                        saved[tag]['picked'] = seg['caption_ids']
            except ValueError:
                saved[tag] = {'failed': True}
            except TimeoutError:
                report['skipped_deadline'] += 1
                continue
            write_json(out / 'notes.json', saved)
        got = saved[tag]
        if got and got.get('nothing_picked'):
            report['nothing_picked'] += 1
            got = None
        if not got:
            report['empty'] += 1
            continue
        if got.get('failed'):
            report['failed'] += 1
            continue
        uid = 'speech:' + tag
        units.append({'id': uid, 'label': got['label'], 'text': got['text'], 'sources': got['sources'], 'speech_note': True})
        for sid in got['sources']:
            c = captions[sid[2:]]
            evidence[sid] = {'kind': 'lecture', 'caption_ids': [sid[2:]], 't': c['start'], 'text': c['text']}
        for k in seg['keys']:
            bindings[k] = uid
        report['notes'] += 1
    write_json(out / 'speech.json', {'units': units, 'evidence': evidence, 'bindings': bindings, 'report': report})
    return {'units': units, 'evidence': evidence, 'bindings': bindings, 'report': report}


FILLER = set('kind sort going gonna wanna think know like yeah okay right just really actually basically thing things '
             'want mean said says look lets gets sure maybe pretty little bunch stuff something well good great also '
             'example question questions point talk talking today'.split())


def speech_coverage(bindings, units, contexts, prepared):
    """Mean, over lines with a speech segment, of the share of the segment's five most distinctive words (not on the
    slide) that the line's notes contain. bindings: {line key: [note ids]}; units: {note id: text}."""
    import math
    import re as _re
    from collections import Counter
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    stem = lambda w: w[:6]
    toks = lambda t: [stem(w) for w in _re.findall(r'[a-z]{4,}', t.lower()) if w not in ENGLISH_STOP_WORDS and w not in FILLER]
    captions = prepared['captions']
    df = Counter(w for c in captions.values() for w in set(toks(c['text'])))
    total = len(captions)
    scores = []
    for seg in speech_segments(prepared, contexts, 'cut'):
        tf = Counter(w for c in seg['caption_ids'] for w in toks(captions[c]['text']))
        for k in seg['keys']:
            on_slide = set(toks(contexts[k].get('display', '') + ' ' + contexts[k].get('code', '')))
            ranked = sorted((w for w in tf if w not in on_slide), key=lambda w: (-tf[w] * math.log(total / df[w]), w))[:5]
            if len(ranked) < 3:
                continue
            said = set(toks(' '.join(units[u] for u in bindings.get(k, []) if u in units)))
            scores.append(sum(w in said for w in ranked) / len(ranked))
    return {'lines': len(scores), 'coverage': round(sum(scores) / len(scores), 3) if scores else 0.0}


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
    """For each line in keys, {note id: score} over notes sharing at least one word with the line or its function."""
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
            s = own[i, j] + SCOPE_WEIGHT * scope[i, j]
            if s > 0:
                row[u['id']] = s + (NEAR_BONUS if near(u, contexts[key], evidence, number) else 0)
        result.append(row)
    return result


def restates(display, text):
    """Share of the note's content words already on the line (her containment measure, words weighted as she does)."""
    from .added_value import containment, content_tokens
    from .semantic_scoring import sentences
    parts = sentences(text)
    weights = [max(1, len(content_tokens(x))) for x in parts]
    return sum(w * containment(display, x) for w, x in zip(weights, parts)) / sum(weights) if parts else 0.0


def target(notes, contexts, evidence, per_note=PER_NOTE, cover=True, fresh=True, speech=None):
    """Assign each line the notes from its section that fit it best, each note on at most `per_note` lines.
    cover=True first gives every line that some note matches its single best note, whatever the cap (so no matched
    line goes unexplained), then fills the remaining places under the cap. fresh=True never shows a note on a line
    that already says most of it (RESTATES).
    speech (from speech_notes): each line's own speech note goes first on that line and nowhere else.
    Returns (notes, contexts, report); the inputs are not modified."""
    notes, contexts = copy.deepcopy(notes), copy.deepcopy(contexts)
    units = notes['units']
    if speech:
        units = notes['units'] = units + [dict(u) for u in speech['units']]
    by = {u['id']: u for u in units}
    keys = sorted(notes['lines'], key=lambda k: int(k.rsplit(':', 1)[1]))
    section = {}   # the notes her generator wrote for each section, as she bound them
    for key in keys:
        for uid in notes['lines'][key]['unit_ids']:
            section.setdefault(notes['lines'][key].get('teaching_topic', ''), set()).add(uid)
    scores = match_scores(keys, contexts, units, evidence)
    chosen = {k: [u for u in notes['lines'][k]['unit_ids'] if by[u].get('locked_core')]
              + ([speech['bindings'][k]] if speech and k in speech['bindings'] else []) for k in keys}
    shown = {}
    pairs = []
    for i, key in enumerate(keys):
        candidates = section.get(notes['lines'][key].get('teaching_topic', ''), set())
        pairs += [(s, i, uid) for uid, s in scores[i].items() if uid in candidates and not by[uid].get('locked_core')
                  and not by[uid].get('speech_note')
                  and not (fresh and restates(contexts[key].get('display', ''), by[uid]['text']) >= RESTATES)]
    if cover:
        for i, key in enumerate(keys):
            best = sorted((p for p in pairs if p[1] == i), key=lambda p: (-p[0], p[2]))
            if best and not [u for u in chosen[key] if not by[u].get('speech_note')]:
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
        locked = [u for u in chosen[key] if by[u].get('locked_core') or by[u].get('speech_note')]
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

def build(source, destination, speech=None, **options):
    """Targeted copy of a repaired (or draft) stage directory, in the same format, so her loaders accept it.
    speech: the result of speech_notes (or the path of its speech.json), or None for none."""
    from .local_teaching import validate_notes, compile_cards, review_markdown
    source, destination = Path(source), Path(destination)
    if isinstance(speech, (str, Path)):
        speech = read_json(speech)
    inputs, units = read_json(source / 'inputs.json'), read_json(source / 'units.json')
    if speech:
        inputs = {**inputs, 'evidence': {**inputs['evidence'], **speech['evidence']}}
    notes, contexts, report = target(units, inputs['contexts'], inputs['evidence'], speech=speech, **options)
    report['speech'] = speech['report'] if speech else None
    if notes['units']:
        validate_notes(notes, contexts, inputs['evidence'])
    cards = compile_cards(notes, contexts, inputs['evidence'])
    inputs = {**inputs, 'contexts': contexts, 'note_targeting': {'version': VERSION, 'source': str(source),
              'speech_notes': len(speech['units']) if speech else 0,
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
    if baseline and not (Path(run) / 'metrics' / 'references.json').exists():
        (out / 'table.md').write_text((out / 'table.md').read_text() + '\n(No table against this run\'s own references: '
                                      'its evaluation did not finish.)\n')
    elif baseline:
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
    speech_file = run / method / 'speech' / 'speech.json'
    if not (targeted / 'units.json').exists():
        build(_stage(run, method), targeted, speech=speech_file if speech_file.exists() else None)
    if speech_file.exists():   # the same binding without the speech notes, to see what they add
        path, _ = build(_stage(run, method), out / 'arms' / 'no_speech')
        finals['targeted, no speech notes'] = str(path)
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
    prepared = read_json(run / 'inputs' / 'prepared.json')
    for name, path in finals.items():
        unit_text = {u['id']: u['text'] for u in read_json(Path(path) / 'units.json')['units']}
        contexts = read_json(Path(path) / 'inputs.json')['contexts']
        ours[name]['speech_coverage'] = speech_coverage(stage_bindings(path), unit_text, contexts, prepared)['coverage']
    write_json(out / 'repetition.json', ours)
    rows = [('Lines with notes', 'lines_with_notes'), ('Distinct notes', 'distinct_notes'),
            ('Placements per note (lower: less repetition)', 'placements_per_note'),
            ('Adjacent repeat share (lower: less repetition)', 'adjacent_repeat_share'),
            ('Speech coverage (higher: notes carry what was said at the line)', 'speech_coverage')]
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
