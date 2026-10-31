"""Held-out test 2: the Sep 24 recording that spans the backpropagation and linear_regression notes.

Runs options A-F (frozen in test2_plan.json) once, in two ways:
  split     each set of notes aligned against its own part of the transcript (split at 1:03:30)
  combined  both traces concatenated in lecture order, aligned against the whole recording (no split given)

Needs labels/<lec>_verified.json, descriptions/<lec>.json and proposals/<lec>.json for both lectures,
BGE_MODEL_DIR (to build the bge cache once) and EMB_CACHE_DIR.
"""
import json
import os
import sys
from math import comb

import numpy as np

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
os.chdir(os.path.dirname(EXP))
import explore9 as E9  # noqa: E402
import explore3 as R  # noqa: E402
import explore4 as B  # noqa: E402

E8, E7, X, align = E9.E8, E9.E7, E9.X, E9.align
PLAN = json.load(open(f"{EXP}/test2_plan.json"))
PARTS = PLAN["lectures"]
COMBINED = "backprop_linreg"
OFFSET = {"backpropagation": 0, "linear_regression": len(json.load(open("data/backpropagation/trace.json"))["steps"])}
TH = [5, 10, 20, 30, 60]


def load_json(path):
    return json.load(open(path))


def build_combined_inputs():
    """Descriptions, proposals and labels for the concatenated trace, re-indexed by the step offset."""
    desc, prop, gold = {}, {}, {}
    for n in PARTS:
        o = OFFSET[n]
        desc.update({str(int(k) + o): v for k, v in load_json(f"{EXP}/descriptions/{n}.json").items()})
        prop.update({str(int(k) + o): v for k, v in load_json(f"{EXP}/proposals/{n}.json").items()})
        gold.update({str(int(k) + o): v for k, v in load_json(f"{EXP}/labels/{n}_verified.json").items()})
    json.dump(desc, open(f"{EXP}/descriptions/{COMBINED}.json", "w"), indent=1)
    json.dump(prop, open(f"{EXP}/proposals/{COMBINED}.json", "w"), indent=1)
    json.dump(gold, open(f"{EXP}/labels/{COMBINED}_verified.json", "w"), indent=1)


def register(name):
    X.VERIFIED[name] = {int(k): t for k, t in load_json(f"{EXP}/labels/{name}_verified.json").items() if t}


def ensure_bge(name):
    path = os.path.join(B.CACHE, f"bge_{name}.npy")
    if not os.path.exists(path):
        X.BASE_WIN = (0, 0)
        B.bge_sim(X.Lecture(name), B._model())


def nollm(name):
    X.BASE_WIN = (0, 0)
    L = X.Lecture(name)
    L.steps = align.load_steps(f"data/{name}/trace.json")
    L._cache = {}
    R._cache.clear()
    t = R.predict(L, {"posterior": 1.0, "skip_all": 0.5, "norm": True})
    R._cache.clear()
    return t


METHODS = {
    "A original": lambda n, lc: align.align_steps(align.load_transcript(f"data/{n}/transcript.txt"),
                                                  align.load_steps(f"data/{n}/trace.json")),
    "B improved, no LLM": lambda n, lc: nollm(n),
    "C + descriptions": lambda n, lc: lc.predict7({"descriptions": True}),
    "D + skip hidden (rec.)": lambda n, lc: lc.predict8({}),
    "E + section calls + bge": lambda n, lc: lc.predict8({"sec_call": True, "bge": True}),
    "F + LLM time hints": lambda n, lc: lc.predict8({"llm_anchor": True}),
}


def run(name):
    register(name)
    ensure_bge(name)
    lc = E9.Lec9(name)
    gold = lc.L.gold
    out = {}
    for m, fn in METHODS.items():
        t = fn(name, lc)
        out[m] = {k: abs(t[k] - align.parse_time(v)) for k, v in gold.items()}
    return out


def sign(a, b):
    w, lo = int((a & ~b).sum()), int((~a & b).sum())
    n = w + lo
    return w, lo, (min(1, 2 * sum(comb(n, i) for i in range(max(w, lo), n + 1)) / 2 ** n) if n else 1.0)


def table(title, errs_by_method, groups):
    print(f"\n{title}")
    print(f"{'option':26s} " + " ".join(f"{'<=' + str(s) + 's':>6s}" for s in TH) + " | "
          + " ".join(f"{g[:10]:>10s}" for g in groups) + " | vs D at 10s")
    d = None
    for m, by in errs_by_method.items():
        e = np.concatenate([by[g] for g in groups])
        if m.startswith("D"):
            d = e <= 10
    for m, by in errs_by_method.items():
        e = np.concatenate([by[g] for g in groups])
        w, lo, p = sign(e <= 10, d)
        print(f"{m:26s} " + " ".join(f"{np.mean(e <= s):6.1%}" for s in TH) + " | "
              + " ".join(f"{np.mean(by[g] <= 10):10.0%}" for g in groups)
              + ("" if m.startswith("D") else f" | +{w}/-{lo} p={p:.3f}"))


if __name__ == "__main__":
    build_combined_inputs()
    results = {}
    split = {m: {} for m in METHODS}
    for n in PARTS:
        r = run(n)
        for m in METHODS:
            split[m][n] = np.array([r[m][k] for k in sorted(r[m])])
    comb_r = run(COMBINED)
    combined = {m: {} for m in METHODS}
    for n in PARTS:
        lo, hi = OFFSET[n], OFFSET[n] + len(json.load(open(f"data/{n}/trace.json"))["steps"])
        for m in METHODS:
            combined[m][n] = np.array([comb_r[m][k] for k in sorted(comb_r[m]) if lo <= k < hi])
    n_lab = {n: len(split["A original"][n]) for n in PARTS}
    print("labeled steps:", n_lab)
    table("SPLIT: each set of notes aligned to its own part of the recording (within 10s per lecture on the right)", split, PARTS)
    table("COMBINED: both notes concatenated, aligned to the whole recording, no split given", combined, PARTS)
    json.dump({"split": {m: {n: v.tolist() for n, v in by.items()} for m, by in split.items()},
               "combined": {m: {n: v.tolist() for n, v in by.items()} for m, by in combined.items()}},
              open(f"{EXP}/results_test2.json", "w"))
