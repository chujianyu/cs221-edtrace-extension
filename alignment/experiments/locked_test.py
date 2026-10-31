"""Locked test on the deep_learning lecture: run each method frozen in locked_test_plan.json once.

Needs labels/deep_learning_verified.json, descriptions/deep_learning.json, proposals/deep_learning.json,
and BGE_MODEL_DIR for the bge row. Nothing here is tuned; parameters are copied from the plan.
"""
import json
import os
import sys

import numpy as np

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore4 as B  # noqa: E402  (bge emission; wraps explore3's text emission)
import explore5 as P  # noqa: E402  (LLM-anchor emission; wraps the bge emission)
import explore3 as R  # noqa: E402

X = R.X
align = X.align
PLAN = json.load(open(f"{EXP}/locked_test_plan.json"))
LEC = PLAN["lecture"]
X.VERIFIED[LEC] = {int(k): t for k, t in json.load(open(f"{EXP}/labels/{LEC}_verified.json")).items() if t}
X.BASE_WIN = (0, 0)
TH = [5, 10, 15, 30, 60]


def lecture(with_desc=True):
    L = X.Lecture(LEC)
    if not with_desc:
        L.steps = align.load_steps(f"data/{LEC}/trace.json")
        L._cache = {}
    return L


def main():
    L = lecture()
    R.LECTURES[:] = [L]
    P.load_proposals([L])
    best = {"posterior": 1.0, "skip_all": 0.5, "norm": True}
    rows = {
        "Committed aligner": align.align_steps(L.segs, align.load_steps(f"data/{LEC}/trace.json")),
        "Current best": R.predict(L, best),
        "No-LLM version": R.predict(lecture(False), best),
        "Simple version": R.predict(L, {"posterior": 1.0}),
        "Current best + bge (w=0.25)": R.predict(L, {**best, "bge": 0.25}),
        "Current best + LLM anchors (w=2, fair)": R.predict(L, {**best, "llm": 2.0, "mode": "anchors"}),
        "LLM's own times (circular)": P.llm_alone(L),
    }
    print(f"locked test: {LEC}, n={len(L.gold)} labeled steps\n")
    print(f"{'method':42s}" + "".join(f"{'≤%ds' % t:>7s}" for t in TH) + "  median")
    out = {}
    for name, t in rows.items():
        e = L.errors(t)
        out[name] = e.tolist()
        print(f"{name:42s}" + "".join(f"{np.mean(e <= x):7.0%}" for x in TH) + f"  {np.median(e):5.0f}s")
    json.dump(out, open(f"{EXP}/results_locked_test.json", "w"))


if __name__ == "__main__":
    main()
