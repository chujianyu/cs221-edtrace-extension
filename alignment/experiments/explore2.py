"""Greedy forward selection over composable HMM options (scratch, not committed).

Base: current aligner + LLM step descriptions + single-segment transcript windows (round-1 winner).
Each round, every remaining option is added to the current configuration; its parameter (if any) is
chosen leave-one-lecture-out with earlier options' parameters fixed. An option is accepted only if it
raises pooled <=10s accuracy and lowers no lecture's <=10s accuracy by more than 1 point (rule fixed
before results). The best accepted option is added; repeat until nothing passes.
"""
import sys
from math import comb

import numpy as np

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import explore as X  # noqa: E402

X.BASE_WIN = (0, 0)

OPTIONS = {
    # name: (config key, parameter grid or None)
    "char n-grams": ("char", None),
    "per-step normalisation": ("norm", None),
    "learned emission": ("learned", None),
    "neighbour context": ("context", None),
    "filler floor": ("floor", [0.5, 0.7, 0.9]),
    "advance cost": ("jump", [0.1, 0.3, 1.0]),
    "skip cost (all steps)": ("skip_all", [0.2, 0.5, 1.0, 2.0]),
    "skip cost (text only)": ("skip_text", [0.3, 1.0, 3.0]),
    "posterior decoding": ("posterior", [0.5, 1.0, 2.0]),
    "snap to cues": ("snap", None),
}
EXCLUSIVE = [{"skip_all", "skip_text"}]


def emissions(L, cfg, train):
    if cfg.get("learned"):
        S = X.learned_S(L, train)
    else:
        S = X.z(L.word(context=bool(cfg.get("context"))))
        if cfg.get("char"):
            S = S + X.z(L.char())
    if cfg.get("norm"):
        S = (S - S.mean(0)) / (S.std(0) + 1e-9)
    S = X.z(S)
    if cfg.get("floor") is not None:
        S = np.maximum(S, np.quantile(S, cfg["floor"]))
    return S


def skip_vector(L, cfg):
    if cfg.get("skip_all") is not None:
        return np.full(len(L.keep), cfg["skip_all"])
    if cfg.get("skip_text") is not None:
        return np.where(L.kind == "text", cfg["skip_text"], 0.0)
    return np.zeros(len(L.keep))


def posterior_times(S, L, tau, skip):
    """Forward-backward on the left-to-right HMM; skipping step l costs skip[l] (same units as S)."""
    from scipy.special import logsumexp
    e, c = S / tau, skip / tau
    n, m = e.shape
    la = np.zeros((n, m))
    la[0] = e[0] - np.concatenate([[0.0], np.cumsum(c)[:-1]])
    for i in range(1, n):
        a = la[i - 1]
        g = np.full(m, -np.inf)  # g[j] = logsumexp_{j'<j} a[j'] - sum_{l=j'+1}^{j-1} c[l]
        for j in range(1, m):
            g[j] = np.logaddexp(a[j - 1], g[j - 1] - c[j - 1])
        la[i] = e[i] + np.logaddexp(a, g)
    lb = np.zeros((n, m))
    for i in range(n - 2, -1, -1):
        nb = e[i + 1] + lb[i + 1]
        h = np.full(m, -np.inf)  # h[j] = logsumexp_{j'>j} nb[j'] - sum_{l=j+1}^{j'-1} c[l]
        for j in range(m - 2, -1, -1):
            h[j] = np.logaddexp(nb[j + 1], h[j + 1] - c[j + 1])
        lb[i] = np.logaddexp(nb, h)
    lg = la + lb
    lg -= logsumexp(lg, axis=1, keepdims=True)
    reached = np.cumsum(np.exp(lg)[:, ::-1], axis=1)[:, ::-1]
    t = np.full(m, L.starts[-1])
    for j in range(m):
        hit = np.nonzero(reached[:, j] >= 0.5)[0]
        if len(hit):
            t[j] = L.starts[hit[0]]
    return np.maximum.accumulate(t)


def predict(L, cfg, train=None):
    S = emissions(L, cfg, train)
    skip = skip_vector(L, cfg)
    if cfg.get("posterior") is not None:
        t = posterior_times(S, L, cfg["posterior"], skip)
    else:
        t = X.path_times(X.viterbi(S, jump=cfg.get("jump") or 0.0, skip=skip), L)
    if cfg.get("snap"):
        t = X.snap_to_cues(t, L)
    return L.expand(t)


def run_fold(L, others, cfg):
    train = X.train_emission(others) if cfg.get("learned") else None
    return L.errors(predict(L, cfg, train))


def evaluate_cfg(lectures, cfg_by_fold):
    """cfg_by_fold: held-out lecture name -> config. Returns per-lecture error arrays."""
    return {L.name: run_fold(L, [o for o in lectures if o is not L], cfg_by_fold[L.name]) for L in lectures}


def tune_option(lectures, base_by_fold, key, grid):
    """Leave-one-lecture-out: for each held-out lecture pick the grid value best on the other two."""
    if grid is None:
        return {L.name: {**base_by_fold[L.name], key: True} for L in lectures}, None
    out, chosen = {}, {}
    for L in lectures:
        others = [o for o in lectures if o is not L]
        best, best_score = None, -1
        for p in grid:
            sc = []
            for o in others:
                inner = [x for x in lectures if x is not o and x is not L] or others
                cfg = {**base_by_fold[L.name], key: p}
                tr = X.train_emission(inner) if cfg.get("learned") else None
                sc.append(np.mean(o.errors(predict(o, cfg, tr)) <= 10))
            if np.mean(sc) > best_score:
                best, best_score = p, np.mean(sc)
        out[L.name] = {**base_by_fold[L.name], key: best}
        chosen[L.name] = best
    return out, chosen


def summary(res, lectures):
    per = {L.name: float(np.mean(res[L.name] <= 10)) for L in lectures}
    e = np.concatenate([res[L.name] for L in lectures])
    return per, e


def fmt(name, res, base_res, lectures, extra=""):
    per, e = summary(res, lectures)
    b = np.concatenate([base_res[L.name] for L in lectures]) <= 10
    a = e <= 10
    w, lo = int((~b & a).sum()), int((b & ~a).sum())
    m = w + lo
    p = min(1, 2 * sum(comb(m, i) for i in range(max(w, lo), m + 1)) / 2 ** m) if m else 1.0
    return (f"  {name:28s} " + "".join(f"{per[L.name]:6.0%}" for L in lectures) + " | "
            + "".join(f"{np.mean(e <= x):6.0%}" for x in [5, 10, 15, 30]) + f" {np.median(e):5.0f}s"
            + f"   +{w}/-{lo} p={p:.2f} {extra}")


if __name__ == "__main__":
    lectures = [X.Lecture(l) for l in X.LECTURES]
    cfg = {L.name: {} for L in lectures}
    base_res = evaluate_cfg(lectures, cfg)
    used = set()
    hdr = f"  {'option added':28s} {'RL':>6s}{'games':>6s}{'PG':>6s} |   ≤5s  ≤10s  ≤15s  ≤30s median   vs previous (≤10s)"
    for rnd in range(1, 8):
        base_per, base_e = summary(base_res, lectures)
        print(f"\nROUND {rnd}: current config = {sorted(used) or ['(base)']}; pooled ≤10s {np.mean(base_e <= 10):.1%}; "
              f"per lecture " + ", ".join(f"{k[:5]} {v:.0%}" for k, v in base_per.items()))
        print(hdr)
        candidates = []
        for name, (key, grid) in OPTIONS.items():
            if key in used or any(key in g and used & g for g in EXCLUSIVE):
                continue
            new_cfg, chosen = tune_option(lectures, cfg, key, grid)
            res = evaluate_cfg(lectures, new_cfg)
            per, e = summary(res, lectures)
            ok = (np.mean(e <= 10) > np.mean(base_e <= 10)) and all(per[k] >= base_per[k] - 0.01 for k in per)
            print(fmt(name, res, base_res, lectures, ("PASS" if ok else "") + (f"  param {chosen}" if chosen else "")))
            if ok:
                candidates.append((np.mean(e <= 10), name, key, new_cfg, res))
        if not candidates:
            print("  -> nothing passes; stop.")
            break
        _, name, key, cfg, base_res = max(candidates, key=lambda x: x[0])
        used.add(key)
        print(f"  -> add: {name}")
    print("\nFINAL configuration per held-out lecture:")
    for L in lectures:
        print(f"  {L.name}: {cfg[L.name]}")
    per, e = summary(base_res, lectures)
    print("FINAL per lecture ≤10s:", {k: f"{v:.0%}" for k, v in per.items()},
          "| pooled " + " ".join(f"≤{x}s {np.mean(e <= x):.0%}" for x in [5, 10, 15, 30, 60]) + f" median {np.median(e):.0f}s")
    import json
    json.dump({L.name: base_res[L.name].tolist() for L in lectures}, open(f"{X.SP}/results_greedy_errors.json", "w"))
    json.dump(cfg, open(f"{X.SP}/results_greedy_config.json", "w"), indent=1)
