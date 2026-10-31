"""Round 9: ideas on top of the round-7 best (descriptions + hidden-node grouping), each alone first.

  sec_call    Round 8's call fix, restricted to calls that open a lecture section (made from `main`). Ordinary calls
              like `agent.incorporate_feedback(...)` are talked about at the call itself, so they keep their time.
  cue_prior   Starts are more common at captions opening with a transition phrase (61% of labeled starts vs 45% of
              all captions). Add a bonus of 0.5 (z units) to advancing into such a caption.
  bge         bge-small-en-v1.5 embedding similarity added with weight 0.25 (round 6's setting) on the new best.
  ensemble    Average the posteriors of three emission models (word TF-IDF, character 3-5-gram TF-IDF, bge) and read
              starts off the average. No weights to tune.
  llm_anchor  LLM-proposed times on the OTHER steps as an emission bonus (w=2, anchors-only as in experiment 12).
"""
import json
import os
import re
import sys

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore7 as E7  # noqa: E402

X, align, E6 = E7.X, E7.align, E7.E6
CUE = re.compile(r"^\s*(okay|ok|all right|alright|so|now|next|let's|let me|here|um,? (okay|so)|and now|and then|then)\b", re.I)
EMB_CACHE = os.environ.get("EMB_CACHE_DIR", os.path.join(EXP, ".emb_cache"))


def forward_backward_adv(S, skip, adv):
    """As explore7.forward_backward, plus adv[i] added to every change of step that lands on caption i."""
    from scipy.special import logsumexp
    e, c = S, skip
    n, m = e.shape
    la = np.zeros((n, m))
    la[0] = e[0] - np.concatenate([[0.0], np.cumsum(c)[:-1]])
    for i in range(1, n):
        a = la[i - 1]
        g = np.full(m, -np.inf)
        for j in range(1, m):
            g[j] = np.logaddexp(a[j - 1], g[j - 1] - c[j - 1])
        la[i] = e[i] + np.logaddexp(a, g + adv[i])
    lb = np.zeros((n, m))
    for i in range(n - 2, -1, -1):
        nb = e[i + 1] + lb[i + 1]
        h = np.full(m, -np.inf)
        for j in range(m - 2, -1, -1):
            h[j] = np.logaddexp(nb[j + 1], h[j + 1] - c[j + 1])
        lb[i] = np.logaddexp(nb, h + adv[i + 1])
    lg = la + lb
    lg -= logsumexp(lg, axis=1, keepdims=True)
    return np.exp(lg)


def colnorm(S):
    S = X.z(S)
    return X.z((S - S.mean(0)) / (S.std(0) + 1e-9))


class Lec8(E7.Lec7):
    def char_sim(self, cols):
        L = self.L
        win = L.windows(0, 0)
        docs = [E6.step_doc(L.steps[L.keep[c]], self.desc, {"descriptions": True}) for c in cols]
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2).fit(win + docs)
        return (vec.transform(win) @ vec.transform(docs).T).toarray()

    def bge_sim(self, cols):
        path = os.path.join(EMB_CACHE, f"bge_{self.name}.npy")
        return np.load(path)[:, cols]   # built in explore4 over all first-visit steps, with descriptions

    def anchors(self, cols):
        props = {int(k): v["time"] for k, v in json.load(open(f"{EXP}/proposals/{self.name}.json")).items()}
        L = self.L
        for k in L.gold:
            props.pop(int(L.keep[L.col_of_step[k]]), None)
        A = np.zeros((len(L.segs), len(cols)))
        for jj, c in enumerate(cols):
            t = props.get(int(L.keep[c]))
            if not t:
                continue
            i = min(int(np.searchsorted(L.starts, align.parse_time(t))), len(L.segs) - 1)
            A[i, jj] = 1.0
            for d in (-1, 1):
                if 0 <= i + d < len(L.segs):
                    A[i + d, jj] = max(A[i + d, jj], 0.5)
        return A

    def predict8(self, opts):
        L = self.L
        base = dict(E7.BASE)
        cols = np.arange(len(L.keep))
        cols = cols[~self.hidden]
        skip = np.full(len(cols), 0.5)
        S = self.emissions(base, cols)
        if opts.get("bge"):
            S = X.z(S + 0.25 * colnorm(self.bge_sim(cols)))
        if opts.get("llm_anchor"):
            S = S + 2.0 * self.anchors(cols)
        adv = np.zeros(len(L.segs))
        if opts.get("cue_prior"):
            adv = np.array([0.5 if CUE.search(s["text"]) else 0.0 for s in L.segs])
        P = forward_backward_adv(S, skip, adv)
        if opts.get("ensemble"):
            Ps = [P, forward_backward_adv(colnorm(self.char_sim(cols)), skip, adv),
                  forward_backward_adv(colnorm(self.bge_sim(cols)), skip, adv)]
            P = np.mean(Ps, axis=0)
        t = E7.starts_from_posterior(P, L.starts)
        col_t = np.full(len(L.keep), np.nan)
        col_t[cols] = t
        for j in range(len(col_t)):
            if np.isnan(col_t[j]):
                col_t[j] = col_t[j - 1] if j > 0 and not np.isnan(col_t[j - 1]) else t[0]
        if opts.get("sec_call"):
            keep = L.keep
            for j in range(len(keep) - 1, -1, -1):
                k = keep[j]
                if self.depth[k] == 1 and k + 1 < len(self.depth) and self.depth[k + 1] > 1:
                    for jj in range(j + 1, len(keep)):
                        code = L.steps[keep[jj]]["code"].lstrip()
                        if not code.startswith(("def ", "class ", "@")) and not self.hidden[jj]:
                            col_t[j] = col_t[jj]
                            break
        return L.expand(col_t)


def run(variants):
    lecs = [Lec8(n) for n in E6.LECTURES]
    res = {}
    for name, opts in variants.items():
        res[name] = {}
        for lc in lecs:
            t = lc.predict8(opts)
            res[name][lc.name] = {k: abs(t[k] - align.parse_time(v)) for k, v in lc.L.gold.items()}
    return lecs, res


if __name__ == "__main__":
    V = {"base (desc+hide)": {}}
    for f in ["sec_call", "cue_prior", "bge", "ensemble", "llm_anchor"]:
        V[f] = {f: True}
    lecs, res = run(V)
    print("clickable lines (not @hide), n=421")
    E7.report(lecs, res, "base (desc+hide)")
