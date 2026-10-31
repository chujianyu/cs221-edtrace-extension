"""Round 6b: LLM-proposed times as an extra HMM emission signal ("LLM proposes, HMM checks").

Proposals: Claude agents timed every first-visit step of each lecture from the trace and transcript
only (prompt in EXPERIMENTS.md), without knowing which steps are labeled. Files: proposals/<lecture>.json.

Emission bonus: A[i, j] = 1 if segment i is the proposed start segment of step j, 0.5 for the segments
either side, else 0 (fixed before results). Emission = current-best emission + w * A, w chosen
leave-one-lecture-out. Decoding as in the current best (posterior, skip cost 0.5, per-step norm).

Two evaluations, because the labels were also made by Claude agents:
  anchors-only  proposals for the labeled steps are DELETED before decoding; the HMM must place each
                labeled step from text evidence plus the LLM's anchors on the other steps. Less circular.
  all           every proposal is used, including the labeled steps' own; circular, an upper bound.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explore2 as E  # noqa: E402
import explore3 as R  # noqa: E402

X = R.X
align = X.align
_text_emissions = R.emissions
PROPOSALS = {}


def load_proposals(lectures):
    for L in lectures:
        raw = json.load(open(f"{X.EXP}/proposals/{L.name}.json"))
        PROPOSALS[L.name] = {int(k): v["time"] for k, v in raw.items()}


def anchor_matrix(L, mode):
    props = dict(PROPOSALS[L.name])
    if mode == "anchors":
        for k in L.gold:
            props.pop(int(L.keep[L.col_of_step[k]]), None)
    n, m = len(L.segs), len(L.keep)
    A = np.zeros((n, m))
    col = {k: j for j, k in enumerate(L.keep)}
    for k, t in props.items():
        if t is None or k not in col:
            continue
        i = int(np.searchsorted(L.starts, align.parse_time(t)))
        i = min(i, n - 1)
        A[i, col[k]] = 1.0
        for d in (-1, 1):
            if 0 <= i + d < n:
                A[i + d, col[k]] = max(A[i + d, col[k]], 0.5)
    return A


def emissions(L, cfg):
    S = _text_emissions(L, cfg)
    if cfg.get("llm") is None:
        return S
    return S + cfg["llm"] * anchor_matrix(L, cfg.get("mode", "anchors"))


R.emissions = emissions


def interpolate_only(L):
    """No HMM: a labeled step's time is linearly interpolated (in step order) between the nearest
    proposed times on other steps; uses anchors-only proposals."""
    props = dict(PROPOSALS[L.name])
    for k in L.gold:
        props.pop(int(L.keep[L.col_of_step[k]]), None)
    js, ts = [], []
    for j, k in enumerate(L.keep):
        if props.get(k):
            js.append(j); ts.append(align.parse_time(props[k]))
    ts = np.maximum.accumulate(np.array(ts, float))
    col_t = np.interp(np.arange(len(L.keep)), js, ts)
    return L.expand(col_t)


def llm_alone(L):
    """Circular reference: the proposal itself; null/missing -> current-best time."""
    fallback = R.predict(L, R.BASE)
    t = fallback.copy()
    for s in L.steps:
        k = int(L.keep[L.col_of_step[s["index"]]])
        p = PROPOSALS[L.name].get(k)
        if p:
            t[s["index"]] = align.parse_time(p)
    return t


if __name__ == "__main__":
    lectures = [X.Lecture(l) for l in X.LECTURES]
    R.LECTURES[:] = lectures
    load_proposals(lectures)
    base = {L.name: dict(R.BASE) for L in lectures}
    base_res = E.evaluate_cfg(lectures, base)
    grid = [1.0, 2.0, 4.0, 8.0]
    print(f"  {'variant':34s} {'RL':>6s}{'games':>6s}{'PG':>6s} |   ≤5s  ≤10s  ≤15s  ≤30s median   vs current best (≤10s)")
    print(E.fmt("current best (no LLM times)", base_res, base_res, lectures))
    for mode, title in [("anchors", "ANCHORS-ONLY (labeled steps' proposals removed)"), ("all", "ALL PROPOSALS (circular, upper bound)")]:
        print(f"\n{title}")
        if mode == "anchors":
            res = {L.name: L.errors(interpolate_only(L)) for L in lectures}
            print(E.fmt("anchors + interpolation, no HMM", res, base_res, lectures))
        else:
            res = {L.name: L.errors(llm_alone(L)) for L in lectures}
            print(E.fmt("LLM times alone (no HMM)", res, base_res, lectures))
        for w in grid:
            cfg = {L.name: {**R.BASE, "llm": w, "mode": mode} for L in lectures}
            print(E.fmt(f"  (grid) HMM + LLM, w={w}", E.evaluate_cfg(lectures, cfg), base_res, lectures))
        start = {L.name: {**R.BASE, "mode": mode} for L in lectures}
        cfg, chosen = E.tune_option(lectures, start, "llm", grid)
        res = E.evaluate_cfg(lectures, cfg)
        per, e = E.summary(res, lectures)
        bper, be = E.summary(base_res, lectures)
        ok = np.mean(e <= 10) > np.mean(be <= 10) and all(per[k] >= bper[k] - 0.01 for k in per)
        print(E.fmt("HMM + LLM, w chosen LOO", res, base_res, lectures, ("PASS" if ok else "FAIL") + f"  param {chosen}"))
