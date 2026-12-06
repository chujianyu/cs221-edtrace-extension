"""Try the speech-note step (targeted_notes.speech_request: same payload, prompt and checks) with several endpoint
models on a few lines, and print what each writes.

    python -m explanations.tools.compare_speech_models --runs RUNS_DIR --models m1,m2 [--lines 8]

RUNS_DIR holds <lecture>/inputs/prepared.json for each lecture to sample from. The Bayes line "Handle heterogeneously
missing information" is always included (it is the reported failure); the rest are drawn at random (seed 221) from
segments with at least 20 words of speech. Needs LLM_BASE_URL and LLM_API_KEY.
"""
import argparse
import json
import os
import random
import re
import time
import urllib.request
from pathlib import Path

from explanations.expert_evidence import target_context
from explanations.local_teaching import checked_completion
from explanations.targeted_notes import SPEECH_TASK, speech_request, speech_segments


class Endpoint:
    """Minimal OpenAI-compatible chat runner for checked_completion. Generous max_tokens so reasoning models can think."""
    max_attempts = 3
    max_tokens = 4000

    def __init__(self, model):
        self.model, self.tokens = model, 0

    def complete(self, task, payload, limit):
        body = {'model': self.model, 'temperature': 0.3, 'max_tokens': self.max_tokens,
                'messages': [{'role': 'user', 'content': task + '\n\nInput:\n' + json.dumps(payload, ensure_ascii=False)}]}
        req = urllib.request.Request(os.environ['LLM_BASE_URL'].rstrip('/') + '/chat/completions', json.dumps(body).encode(),
                                     {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + os.environ['LLM_API_KEY']})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.load(r)
                break
            except Exception as exc:   # transient endpoint errors
                if attempt == 3:
                    raise ValueError(f'endpoint error: {exc}')
                time.sleep(5 * (attempt + 1))
        self.tokens += data.get('usage', {}).get('total_tokens', 0)
        text = data['choices'][0]['message'].get('content') or ''
        match = re.search(r'\{.*\}', text, re.S)
        if not match:
            raise ValueError('Return only the JSON object')
        return json.loads(match.group(0))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', type=Path, required=True)
    p.add_argument('--models', required=True)
    p.add_argument('--lines', type=int, default=8)
    a = p.parse_args()
    pool, fixed = [], None
    for prepared_path in sorted(a.runs.glob('*/inputs/prepared.json')):
        prepared = json.load(open(prepared_path))
        contexts = {k: target_context(prepared, k) for k, row in prepared['lines'].items() if not row['hidden']}
        keys_sorted = sorted(contexts, key=lambda k: int(k.rsplit(':', 1)[1]))
        position = {k: i for i, k in enumerate(keys_sorted)}
        for seg in speech_segments(prepared, contexts):
            words = sum(len(prepared['captions'][c]['text'].split()) for c in seg['caption_ids'])
            item = (prepared['lecture'], seg, contexts, keys_sorted, position, prepared['captions'])
            if any('heterogeneously' in contexts[k].get('display', '') for k in seg['keys']):
                fixed = item
            elif words >= 20:
                pool.append(item)
    chosen = ([fixed] if fixed else []) + random.Random(221).sample(pool, a.lines - (1 if fixed else 0))
    models = [m.strip() for m in a.models.split(',') if m.strip()]
    runners = {m: Endpoint(m) for m in models}
    for lecture, seg, contexts, keys_sorted, position, captions in chosen:
        ids, payload, check = speech_request(seg, contexts, keys_sorted, position, captions)
        print('=' * 100)
        print(f"{lecture} {seg['keys'][0]} at {int(seg['anchor']) // 60}:{int(seg['anchor']) % 60:02d}")
        print('LINE:', ' | '.join(payload['line']))
        print('SPEECH:', ' '.join(x['text'] for x in payload['speech'])[:700])
        for m in models:
            try:
                got = checked_completion(runners[m], SPEECH_TASK, payload, 220, check)
                out = '(empty: speech answers no question)' if got is None else f"{got['label']}: {got['text']}"
            except Exception as exc:
                out = f'(failed: {str(exc)[:120]})'
            print(f'  [{m}] {out}')
    print('=' * 100)
    for m, r in runners.items():
        print(f'tokens {m}: {r.tokens}')


if __name__ == '__main__':
    main()
