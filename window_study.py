"""Which speech belongs to a line? Compare window rules against blind labels.

  sample  (local) pick groups of lines at random, write label inputs + each rule's window
  label   (CI)    strong models label every caption near each group: T (about these lines), O (other lines or
                  topics), F (filler); they never see timestamps, anchors or any rule's window
  score   (local) recall of T captions and share of off-topic speech for each rule
"""
import argparse, bisect, json, os, random, re, sys, time, urllib.request
from pathlib import Path

LECTURES = ['bayes', 'tensors', 'welcome']
EXCLUDE = 'bayes.py:572'        # the reported line: not used to choose the rule
BEFORE, AFTER, CAP = 45, 60, 150  # label window: anchor-45 s .. end of the line's discussion + 60 s, at most 150 s past the anchor
SLACKS = [0, 5, 10, 20]
THETAS = [0.5, 0.3, 0.2, 0.1, 0.05]


def groups_of(prepared, contexts):
    g = {}
    for k, c in contexts.items():
        if isinstance(c.get('anchor'), (int, float)):
            g.setdefault(c['anchor'], []).append(k)
    return {a: sorted(ks, key=lambda k: int(k.rsplit(':', 1)[1])) for a, ks in sorted(g.items())}


def sample(a):
    sys.path.insert(0, a.repo)
    from explanations.expert_evidence import target_context
    rng, items = random.Random(221), []
    for lec in LECTURES:
        prepared = json.load(open(a.runs / lec / 'speech-qa/inputs/prepared.json'))
        post = json.load(open(a.post / f'{lec}.post.json'))
        contexts = {k: target_context(prepared, k) for k, r in prepared['lines'].items() if not r['hidden']}
        keys_sorted = sorted(contexts, key=lambda k: int(k.rsplit(':', 1)[1]))
        caps = prepared['captions']
        order = sorted(caps, key=lambda c: caps[c]['start'])
        starts = [caps[c]['start'] for c in order]
        groups = groups_of(prepared, contexts)
        anchors = list(groups)
        pool = []
        for n, anc in enumerate(anchors):
            keys = groups[anc]
            if EXCLUDE in keys or not all(k in post for k in keys):
                continue
            nxt = anchors[n + 1] if n + 1 < len(anchors) else anc + 75
            lo, hi = anc - BEFORE, min(max(nxt, anc + 12) + AFTER, anc + CAP)
            ids = order[bisect.bisect_left(starts, lo):bisect.bisect_left(starts, hi)]
            if sum(len(caps[c]['text'].split()) for c in ids) < 30:
                continue
            pool.append((n, anc, keys, nxt, ids))
        for n, anc, keys, nxt, ids in rng.sample(pool, a.per_lecture):
            first, last = keys_sorted.index(keys[0]), keys_sorted.index(keys[-1])
            show = lambda k: (contexts[k].get('display') or contexts[k].get('code', '')).strip()
            windows = {}
            for s in SLACKS:
                end = max(min(nxt + s, anc + 75), anc + 12)
                windows[f'cut+{s}s'] = [c for c in ids if anc - 2 <= caps[c]['start'] < end]
            p = {c: sum(post[k].get(c, 0) for k in keys) for c in ids}
            for t in THETAS:
                windows[f'p>={t}'] = [c for c in ids if p[c] >= t]
                windows[f'cut+0s or p>={t}'] = [c for c in ids if c in windows['cut+0s'] or p[c] >= t]
            items.append({
                'id': f'{lec}:{anc}', 'lecture': lec, 'keys': keys,
                'line': [show(k) for k in keys][:6],
                'before': [show(k) for k in keys_sorted[max(0, first - 4):first]],
                'after': [show(k) for k in keys_sorted[last + 1:last + 5]],
                'captions': [{'id': c, 'text': caps[c]['text']} for c in ids],
                'words': {c: len(caps[c]['text'].split()) for c in ids},
                'windows': windows, 'p': p})
    a.out.mkdir(parents=True, exist_ok=True)
    json.dump(items, open(a.out / 'items.json', 'w'), ensure_ascii=False, indent=0)
    print(len(items), 'groups;', sum(len(i['captions']) for i in items), 'captions')


LABEL_TASK = '''You are labeling a lecture transcript. A student reading the lecture notes is on the TARGET line(s). The notes lines just before and just after are given for context. Below is the speech from around that moment, one caption per numbered item, in order.

For EACH caption, label what the lecturer is talking about:
  T = the TARGET line(s): saying, explaining, motivating, elaborating on, or giving an example of what the target line says
  O = something else: a previous or next line of the notes, or another topic
  F = filler with no content (e.g. "Okay.", "Um, so", logistics)
A caption that continues a point about the target line (e.g. "Well, those are just ...") is T even if it does not repeat its words. Judge by meaning, not by word overlap.

Return only JSON: {"labels": {"1": "T", "2": "O", ...}} with one entry per caption number.'''


def label(a):
    items = json.load(open(a.out / 'items.json'))
    if a.candidates:   # selection test: the model sees only the candidate window (1 caption before the line's time .. +30 s)
        keep = json.load(open(a.candidates))
        items = [{**it, 'captions': [c for c in it['captions'] if c['id'] in keep[it['id']]]} for it in items]
    models = [m.strip() for m in a.models.split(',')]
    path = a.out / a.labels_name
    labels = json.load(open(path)) if path.exists() else {}
    from concurrent.futures import ThreadPoolExecutor

    def one(m, it):
        payload = {'notes_before': it['before'], 'TARGET': it['line'], 'notes_after': it['after'],
                   'captions': {str(i + 1): c['text'] for i, c in enumerate(it['captions'])}}
        for attempt in range(4):
            try:
                lab = call(m, LABEL_TASK + '\n\n' + json.dumps(payload, ensure_ascii=False))['labels']
                out = {c['id']: str(lab[str(i + 1)]).strip().upper()[:1] for i, c in enumerate(it['captions'])}
                assert set(out.values()) <= {'T', 'O', 'F'}, set(out.values())
                return it['id'], out
            except Exception as exc:
                print(m, it['id'], 'attempt', attempt, 'failed:', str(exc)[:100], flush=True)
                time.sleep(5)
        return it['id'], None

    for m in models:
        with ThreadPoolExecutor(4) as pool:
            for gid, out in pool.map(lambda it: one(m, it), items):
                if out:
                    labels.setdefault(m, {})[gid] = out
        json.dump(labels, open(path, 'w'), indent=0)
        print(m, 'labeled', len(labels.get(m, {})), 'of', len(items), flush=True)


def call(model, prompt):
    body = {'model': model, 'temperature': 0, 'max_tokens': 12000, 'messages': [{'role': 'user', 'content': prompt}]}
    req = urllib.request.Request(os.environ['LLM_BASE_URL'].rstrip('/') + '/chat/completions', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + os.environ['LLM_API_KEY']})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.load(r)
    text = data['choices'][0]['message'].get('content') or ''
    return json.loads(re.search(r'\{.*\}', text, re.S).group(0))


def score(a):
    items = json.load(open(a.out / 'items.json'))
    labels = json.load(open(a.out / 'labels.json'))
    models = list(labels)
    refs = {m: labels[m] for m in models}
    if len(models) > 1:   # consensus: T only if every labeler says T, O only if every labeler says O
        refs['consensus'] = {}
        for it in items:
            if all(it['id'] in labels[m] for m in models):
                refs['consensus'][it['id']] = {c: (lambda v: v[0] if len(set(v)) == 1 else '?')([labels[m][it['id']][c] for m in models])
                                               for c in labels[models[0]][it['id']]}
        a2 = [m for m in models]
        agree = [labels[a2[0]][i][c] == labels[a2[1]][i][c] for i in labels[a2[0]] if i in labels[a2[1]] for c in labels[a2[0]][i]]
        print(f'labeler agreement {a2[0]} vs {a2[1]}: {sum(agree) / len(agree):.0%} of {len(agree)} captions')
    rules = list(items[0]['windows'])
    for name, ref in refs.items():
        print(f'\n== against {name} ({len(ref)} groups) ==')
        print(f'{"rule":24} {"recall T words":>15} {"all-T groups":>13} {"off-topic share":>16} {"window words":>13}')
        for r in rules:
            tw = got = off = inwin = whole = n = 0
            for it in items:
                lab = ref.get(it['id'])
                if not lab:
                    continue
                w, win = it['words'], set(it['windows'][r])
                T = {c for c, v in lab.items() if v == 'T'}
                O = {c for c, v in lab.items() if v == 'O'}
                n += 1
                tw += sum(w[c] for c in T); got += sum(w[c] for c in T & win)
                off += sum(w[c] for c in O & win); inwin += sum(w[c] for c in (T | O) & win)
                whole += bool(T) and T <= win
            nT = sum(1 for it in items if it['id'] in ref and 'T' in ref[it['id']].values())
            print(f'{r:24} {got / max(tw, 1):>15.0%} {whole / max(nT, 1):>13.0%} {off / max(inwin, 1):>16.0%} '
                  f'{sum(sum(it["words"][c] for c in it["windows"][r]) for it in items if it["id"] in ref) / n:>13.0f}')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('cmd', choices=['sample', 'label', 'score'])
    p.add_argument('--out', type=Path, default=Path('.'))
    p.add_argument('--runs', type=Path)
    p.add_argument('--post', type=Path)
    p.add_argument('--repo', default='.')
    p.add_argument('--candidates', type=Path)
    p.add_argument('--labels-name', default='labels.json')
    p.add_argument('--per-lecture', type=int, default=14)
    p.add_argument('--models', default='deepseek-ai/DeepSeek-V4-Pro-0813,moonshotai/Kimi-K3.1-Pro')
    a = p.parse_args()
    {'sample': sample, 'label': label, 'score': score}[a.cmd](a)
