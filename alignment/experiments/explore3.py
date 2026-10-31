"""Round 5: new HMM options on top of the current best (see EXPERIMENTS.md), greedy forward selection.

Base: descriptions + 1-segment window + per-step normalisation + skip cost 0.5 + posterior (tau=1).
New options:
  theta        posterior threshold for "this step has started" (base 0.5)
  stay_all     duration prior: log-bonus for staying on the current step (all steps)
  stay_text    duration prior for text steps only
  idf_all      TF-IDF vocabulary/IDF fit on all three lectures' text (unsupervised) instead of one
  unigram      word unigrams only (base uses 1-2 grams)
  keep_stop    keep English stop words
  pos          position prior: -pos * |i/n - j/m| added to the emission (z units)
  code_scale   multiply code/figure steps' emission by this factor
Same leave-one-lecture-out tuning and acceptance rule as explore2.py.
"""
import os
import sys

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explore2 as E  # noqa: E402

X = E.X
X.BASE_WIN = (0, 0)
BASE = {"posterior": 1.0, "skip_all": 0.5, "norm": True}
_corpus_all = None
_cache = {}


def all_corpus(lectures):
    global _corpus_all
    if _corpus_all is None:
        _corpus_all = []
        for L in lectures:
            _corpus_all += L.windows(*X.BASE_WIN) + [s["doc"] for s in L.steps]
    return _corpus_all


def word_sim(L, cfg):
    # Keyed on the Lecture object, not its name: two Lecture objects for the same lecture can carry different
    # step text (with / without LLM descriptions). A name-keyed cache silently reused one for the other.
    key = (id(L), X.BASE_WIN, bool(cfg.get("idf_all")), bool(cfg.get("unigram")), bool(cfg.get("keep_stop")))
    _ = L._cache.setdefault("_owner_guard", L)  # keep L alive so id(L) can't be reused while cached
    if key not in _cache:
        if not (key[2] or key[3] or key[4]):
            _cache[key] = L.word()  # identical to the base
        else:
            win, docs = L.windows(*X.BASE_WIN), L.docs()
            corpus = all_corpus(LECTURES) if key[2] else win + [s["doc"] for s in L.steps]
            vec = TfidfVectorizer(ngram_range=(1, 1) if key[3] else (1, 2), sublinear_tf=True,
                                  stop_words=None if key[4] else "english").fit(corpus)
            _cache[key] = (vec.transform(win) @ vec.transform(docs).T).toarray()
    return _cache[key]


def emissions(L, cfg):
    S = X.z(word_sim(L, cfg))
    if cfg.get("norm"):
        S = (S - S.mean(0)) / (S.std(0) + 1e-9)
    S = X.z(S)
    if cfg.get("code_scale") is not None:
        S = np.where((L.kind == "code")[None, :], S * cfg["code_scale"], S)
    if cfg.get("pos") is not None:
        n, m = S.shape
        S = S - cfg["pos"] * np.abs(np.arange(n)[:, None] / n - np.arange(m)[None, :] / m)
    return S


def posterior_times(S, L, tau, skip, stay, theta):
    from scipy.special import logsumexp
    e, c, st = S / tau, skip / tau, stay / tau
    n, m = e.shape
    la = np.zeros((n, m))
    la[0] = e[0] - np.concatenate([[0.0], np.cumsum(c)[:-1]])
    for i in range(1, n):
        a = la[i - 1]
        g = np.full(m, -np.inf)
        for j in range(1, m):
            g[j] = np.logaddexp(a[j - 1], g[j - 1] - c[j - 1])
        la[i] = e[i] + np.logaddexp(a + st, g)
    lb = np.zeros((n, m))
    for i in range(n - 2, -1, -1):
        nb = e[i + 1] + lb[i + 1]
        h = np.full(m, -np.inf)
        for j in range(m - 2, -1, -1):
            h[j] = np.logaddexp(nb[j + 1], h[j + 1] - c[j + 1])
        lb[i] = np.logaddexp(nb + st, h)
    lg = la + lb
    lg -= logsumexp(lg, axis=1, keepdims=True)
    reached = np.cumsum(np.exp(lg)[:, ::-1], axis=1)[:, ::-1]
    t = np.full(m, L.starts[-1])
    for j in range(m):
        hit = np.nonzero(reached[:, j] >= theta)[0]
        if len(hit):
            t[j] = L.starts[hit[0]]
    return np.maximum.accumulate(t)


def predict(L, cfg, train=None):
    S = emissions(L, cfg)
    skip = np.full(len(L.keep), cfg.get("skip_all", 0.0) or 0.0)
    stay = np.zeros(len(L.keep))
    if cfg.get("stay_all") is not None:
        stay[:] = cfg["stay_all"]
    if cfg.get("stay_text") is not None:
        stay = np.where(L.kind == "text", cfg["stay_text"], 0.0)
    t = posterior_times(S, L, cfg.get("posterior", 1.0), skip, stay, cfg.get("theta", 0.5))
    return L.expand(t)


E.predict = predict  # explore2's tuning / evaluation helpers resolve `predict` at call time

OPTIONS = {
    "posterior threshold": ("theta", [0.3, 0.4, 0.6, 0.7]),
    "duration prior (all steps)": ("stay_all", [0.25, 0.5, 1.0]),
    "duration prior (text steps)": ("stay_text", [0.25, 0.5, 1.0]),
    "IDF from all lectures": ("idf_all", None),
    "unigrams only": ("unigram", None),
    "keep stop words": ("keep_stop", None),
    "position prior": ("pos", [0.5, 1.0, 2.0]),
    "code-step emission scale": ("code_scale", [0.5, 0.75, 1.5]),
}
EXCLUSIVE = [{"stay_all", "stay_text"}]
LECTURES = []

if __name__ == "__main__":
    LECTURES[:] = [X.Lecture(l) for l in X.LECTURES]
    lectures = LECTURES
    cfg = {L.name: dict(BASE) for L in lectures}
    base_res = E.evaluate_cfg(lectures, cfg)
    used = set()
    hdr = f"  {'option added':28s} {'RL':>6s}{'games':>6s}{'PG':>6s} |   ≤5s  ≤10s  ≤15s  ≤30s median   vs previous (≤10s)"
    for rnd in range(1, 6):
        base_per, base_e = E.summary(base_res, lectures)
        print(f"\nROUND 5.{rnd}: added so far {sorted(used) or ['(none)']}; pooled ≤10s {np.mean(base_e <= 10):.1%}; "
              + ", ".join(f"{k[:5]} {v:.0%}" for k, v in base_per.items()))
        print(hdr)
        cands = []
        for name, (key, grid) in OPTIONS.items():
            if key in used or any(key in g and used & g for g in EXCLUSIVE):
                continue
            new_cfg, chosen = E.tune_option(lectures, cfg, key, grid)
            res = E.evaluate_cfg(lectures, new_cfg)
            per, e = E.summary(res, lectures)
            ok = np.mean(e <= 10) > np.mean(base_e <= 10) and all(per[k] >= base_per[k] - 0.01 for k in per)
            print(E.fmt(name, res, base_res, lectures, ("PASS" if ok else "") + (f"  param {chosen}" if chosen else "")))
            if ok:
                cands.append((np.mean(e <= 10), name, key, new_cfg, res))
        if not cands:
            print("  -> nothing passes; stop.")
            break
        _, name, key, cfg, base_res = max(cands, key=lambda x: x[0])
        used.add(key)
        print(f"  -> add: {name}")
    per, e = E.summary(base_res, lectures)
    print("\nFINAL config per held-out lecture:", {L.name: cfg[L.name] for L in lectures})
    print("FINAL per lecture ≤10s:", {k: f"{v:.0%}" for k, v in per.items()}, "| pooled",
          " ".join(f"≤{x}s {np.mean(e <= x):.0%}" for x in [5, 10, 15, 30, 60]), f"median {np.median(e):.0f}s")
