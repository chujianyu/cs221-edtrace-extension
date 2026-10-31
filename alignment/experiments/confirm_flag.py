"""Score the production aligners (alignment/align.py) on every labeled lecture, clickable lines only.

  desc+hide          align.py default (--desc-hide)
  previous HMM       --no-desc-hide in the extension build (no descriptions, nothing skipped)
  previous Viterbi   --no-desc-hide in align.py (the original committed aligner)
"""
import json
import os
import sys
from math import comb

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import align  # noqa: E402

LECS = ["reinforcement_learning", "games", "improved_policy_gradient", "deep_learning", "backpropagation", "linear_regression"]
TH = [5, 10, 20, 30, 60]
METHODS = {
    "desc+hide (default)": lambda seg, st, d: align.align_steps_hmm(seg, st, align.load_descriptions(f"{d}/descriptions.json"), True),
    "previous HMM (ext. off)": lambda seg, st, d: align.align_steps_hmm(seg, st, None, False),
    "previous Viterbi (align off)": lambda seg, st, d: align.align_steps(seg, st),
}
err = {m: {} for m in METHODS}
for n in LECS:
    d = f"data/{n}"
    seg, st = align.load_transcript(f"{d}/transcript.txt"), align.load_steps(f"{d}/trace.json")
    lab = {int(k): v for k, v in json.load(open(f"{d}/labels.json")).items() if "@hide" not in st[int(k)]["code"]}
    for m, fn in METHODS.items():
        t = fn(seg, st, d)
        err[m][n] = np.array([abs(t[k] - align.parse_time(v)) for k, v in sorted(lab.items())])
print("labeled clickable lines:", {n: len(err["desc+hide (default)"][n]) for n in LECS},
      "total", sum(len(v) for v in err["desc+hide (default)"].values()))
short = {"reinforcement_learning": "RL", "games": "games", "improved_policy_gradient": "PG", "deep_learning": "DL",
         "backpropagation": "BP", "linear_regression": "LR"}
for s in (10, 20, 30):
    print(f"\nwithin {s}s")
    print(f"{'aligner':30s}" + "".join(f"{short[n]:>7s}" for n in LECS) + f"{'all 6':>8s}{'first 4':>9s}{'new 2':>7s}")
    for m in METHODS:
        per = [np.mean(err[m][n] <= s) for n in LECS]
        pool = lambda ns: np.mean(np.concatenate([err[m][n] for n in ns]) <= s)
        print(f"{m:30s}" + "".join(f"{x:7.0%}" for x in per) + f"{pool(LECS):8.1%}{pool(LECS[:4]):9.1%}{pool(LECS[4:]):7.1%}")
d = np.concatenate([err["desc+hide (default)"][n] for n in LECS])
for m in list(METHODS)[1:]:
    b = np.concatenate([err[m][n] for n in LECS])
    for s in (10, 30):
        w, lo = int(((d <= s) & (b > s)).sum()), int(((d > s) & (b <= s)).sum())
        p = min(1, 2 * sum(comb(w + lo, i) for i in range(max(w, lo), w + lo + 1)) / 2 ** (w + lo))
        print(f"default vs {m} at {s}s: +{w}/-{lo}, p={p:.1g}")
