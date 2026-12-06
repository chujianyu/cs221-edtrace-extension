"""Benchmark the speech-note windows (targeted_notes.SPEECH_WINDOW): same writer, same prompt, only the window differs.

    gen    --runs DIR --lecture L --model M --out OUT     notes for every segment, one folder per window
    judge  --runs DIR --out OUT --judge M                 a blind judge rates the windows' notes on sampled segments
    score  --runs DIR --out OUT                           tables

DIR holds <lecture>/inputs/prepared.json. The judge sees the line, its neighbours and the speech from around it (the
union of every window), and the notes shuffled as X/Y/Z; it never learns which window wrote which. Needs LLM_BASE_URL
and LLM_API_KEY for gen and judge.
"""
import argparse
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from explanations.expert_evidence import target_context
from explanations.targeted_notes import speech_notes, speech_segments
from explanations.tools.compare_speech_models import Endpoint

ARMS = ['cut', 'slack', 'pick']
LECTURES = ['bayes', 'tensors', 'welcome', 'ucs_astar']


def load(runs, lecture):
    prepared = json.load(open(runs / lecture / 'inputs/prepared.json'))
    contexts = {k: target_context(prepared, k) for k, r in prepared['lines'].items() if not r['hidden']}
    return prepared, contexts


def gen(a):
    prepared, contexts = load(a.runs, a.lecture)

    def arm(w):
        t = time.time()
        r = Endpoint(a.model)
        got = speech_notes(r, prepared, contexts, a.out / a.lecture / w, window=w)
        print(a.lecture, w, got['report'], f'{r.tokens} tokens, {time.time() - t:.0f} s', flush=True)
        json.dump({'tokens': r.tokens}, open(a.out / a.lecture / w / 'usage.json', 'w'))
    with ThreadPoolExecutor(len(ARMS)) as pool:
        list(pool.map(arm, ARMS))


JUDGE_TASK = '''You are reviewing short study notes written for one line of a lecture's notes. A student reading the TARGET line can open a note that answers a question about it, based on what the lecturer said. The notes lines just before and after the target are given for context, with the speech from around that moment (automatic captions).

First decide: worth_note = "yes" if the speech contains something that helps a student understand the TARGET line beyond just reading it (a mechanism, reason, example or clarification of it), otherwise "no".

Then, for each note (X, Y, Z; "(no note)" means none was written), rate:
  about_line: "yes" if the note is about the TARGET line, "no" if it is mainly about a neighbouring line or another topic
  supported: "yes" if everything it states is said or clearly meant in the speech, "no" if it adds or distorts facts
  useful: 0 = adds nothing beyond the target line, 1 = somewhat helpful, 2 = clearly helps a student understand the target line
Skip ratings for "(no note)".

Finally, best: the letter of the note that would help the student most with the TARGET line, or "none" if no note helps (an empty slot can be best only if every written note is misleading).

Return only JSON: {"worth_note": "yes|no", "notes": {"X": {"about_line": "...", "supported": "...", "useful": 0}, ...}, "best": "X|Y|Z|none"}'''


def note_text(saved, tag):
    got = saved.get(tag)
    if not got or got.get('nothing_picked'):
        return None
    if got.get('failed'):
        return 'FAILED'
    return got['text']


def sample(a):
    out = []
    rng = random.Random(221)
    for lec in LECTURES:
        prepared, contexts = load(a.runs, lec)
        segs = speech_segments(prepared, contexts, 'pick')
        out += [(lec, s) for s in rng.sample(segs, min(a.per_lecture, len(segs)))]
    return out


def judge(a):
    from explanations.targeted_notes import speech_segments as segs_of
    path = a.out / f'judge-{a.judge.replace("/", "_")}.json'
    done = json.load(open(path)) if path.exists() else {}
    jobs = []
    cache = {}
    for lec, seg in sample(a):
        if lec not in cache:
            prepared, contexts = load(a.runs, lec)
            keys_sorted = sorted(contexts, key=lambda k: int(k.rsplit(':', 1)[1]))
            slack = {s['anchor']: s['caption_ids'] for s in segs_of(prepared, contexts, 'slack')}
            notes = {w: json.load(open(a.out / lec / w / 'notes.json')) for w in ARMS}
            cache[lec] = prepared, contexts, keys_sorted, slack, notes
        prepared, contexts, keys_sorted, slack, notes = cache[lec]
        tag = f"{seg['anchor']:.0f}"
        gid = f'{lec}:{tag}'
        if gid in done:
            continue
        caps = prepared['captions']
        ids = sorted(set(seg['caption_ids']) | set(slack.get(seg['anchor'], [])), key=lambda c: caps[c]['start'])
        show = lambda k: (contexts[k].get('display') or contexts[k].get('code', '')).strip()
        first, last = keys_sorted.index(seg['keys'][0]), keys_sorted.index(seg['keys'][-1])
        texts = {w: note_text(notes[w], tag) for w in ARMS}
        order = ARMS[:]
        random.Random(gid).shuffle(order)
        letters = dict(zip('XYZ', order))
        payload = {'notes_before': [show(k) for k in keys_sorted[max(0, first - 3):first]],
                   'TARGET': [show(k) for k in seg['keys']][:6],
                   'notes_after': [show(k) for k in keys_sorted[last + 1:last + 4]],
                   'speech': ' '.join(caps[c]['text'] for c in ids),
                   'notes': {x: (texts[w] if texts[w] not in (None, 'FAILED') else '(no note)') for x, w in letters.items()}}
        jobs.append((gid, letters, payload, texts))
    r = Endpoint(a.judge)
    r.max_tokens = 8000

    def one(job):
        gid, letters, payload, texts = job
        for attempt in range(4):
            try:
                v = r.complete(JUDGE_TASK, payload, 0)
                rated = {letters[x]: v['notes'][x] for x in letters if payload['notes'][x] != '(no note)'}
                best = v['best'] if v['best'] in letters else 'none'
                return gid, {'worth_note': v['worth_note'], 'rated': rated,
                             'best': letters.get(best, 'none'), 'texts': texts}
            except Exception as exc:
                print(gid, 'attempt', attempt, 'failed:', str(exc)[:100], flush=True)
                time.sleep(5)
        return gid, None
    with ThreadPoolExecutor(4) as pool:
        for gid, v in pool.map(one, jobs):
            if v:
                done[gid] = v
                json.dump(done, open(path, 'w'), indent=0)
    print(a.judge, 'judged', len(done), 'segments;', r.tokens, 'tokens', flush=True)


def score(a):
    print('## Generation (all segments)\n')
    print('| lecture | window | segments | notes | empty | nothing picked | failed | tokens |')
    print('|---|---|---|---|---|---|---|---|')
    for lec in LECTURES:
        for w in ARMS:
            d = a.out / lec / w
            if not (d / 'speech.json').exists():
                continue
            rep = json.load(open(d / 'speech.json'))['report']
            tok = json.load(open(d / 'usage.json'))['tokens'] if (d / 'usage.json').exists() else 0
            print(f"| {lec} | {w} | {rep['segments']} | {rep['notes']} | {rep['empty']} | {rep.get('nothing_picked', '')} | "
                  f"{rep['failed']} | {tok} |")
    for path in sorted(a.out.glob('judge-*.json')):
        J = json.load(open(path))
        for scope, keep in (('all lectures', lambda g: True), ('ucs_astar only (no lines from it were in the window study)',
                                                                lambda g: g.startswith('ucs_astar:'))):
            rows = {g: v for g, v in J.items() if keep(g)}
            if not rows:
                continue
            worth = [g for g, v in rows.items() if v['worth_note'] == 'yes']
            print(f'\n## Judge {path.stem[6:]}: {scope}, {len(rows)} segments ({len(worth)} with speech worth a note)\n')
            print('| window | note written | about the line | supported | useful (0-2) | good note* | missed** | best |')
            print('|---|---|---|---|---|---|---|---|')
            for w in ARMS:
                rated = [v['rated'][w] for v in rows.values() if w in v['rated']]
                n = len(rows)
                yes = lambda key: sum(str(x.get(key, '')).lower() == 'yes' for x in rated)
                good = sum(1 for v in rows.values() if w in v['rated'] and str(v['rated'][w].get('about_line')).lower() == 'yes'
                           and str(v['rated'][w].get('supported')).lower() == 'yes' and int(v['rated'][w].get('useful', 0)) >= 1)
                missed = sum(1 for g in worth if w not in rows[g]['rated'])
                best = sum(1 for v in rows.values() if v['best'] == w)
                useful = sum(int(x.get('useful', 0)) for x in rated) / max(len(rated), 1)
                print(f'| {w} | {len(rated) / n:.0%} | {yes("about_line") / max(len(rated), 1):.0%} | '
                      f'{yes("supported") / max(len(rated), 1):.0%} | {useful:.2f} | {good / n:.0%} | '
                      f'{missed / max(len(worth), 1):.0%} | {best / n:.0%} |')
            print('\n*about the line, supported and useful >= 1, as a share of all sampled segments. '
                  '**no note where the judge found speech worth one.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('cmd', choices=['gen', 'judge', 'score'])
    p.add_argument('--runs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--lecture')
    p.add_argument('--model', default='deepseek-ai/DeepSeek-V4.1-Flash')
    p.add_argument('--judge', default='moonshotai/Kimi-K3.1-Pro')
    p.add_argument('--per-lecture', type=int, default=50)
    a = p.parse_args()
    {'gen': gen, 'judge': judge, 'score': score}[a.cmd](a)
