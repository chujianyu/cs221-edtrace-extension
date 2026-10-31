"""Round 8: new root-cause ideas on top of the round-7 best (descriptions + hidden-node grouping).

  call_child  (A) A call into a lecture section (`face_off()`, `baseline_example()`) has no content of its own and
                  gets pulled into the tail of the previous section. Give it the time of the first content step
                  inside the call (structural, no parameters).
  section     (D) Section-opening slides reuse the previous section's words. Also score each caption against the
                  step's whole section (all steps under the same top-level lecture function) and add it to the
                  step's score with weight 0.5, so captions are matched in section context.
  selftrain   (C) The professor's own phrasing for a step is the best evidence for it. After a first alignment, add
                  the captions assigned to each step with posterior >= 0.7 to that step's text and align again.
  pic_prev    (H) Picture steps (`graph(...)`, `image(...)`) land late. Give them the time of the step before them.
  qa_lookback (F) Inside detected Q&A (a caption with a question cue and the 12 after it), let a step also explain
                  talk about the 5 steps before it at 0.8, so the model can have moved on while students ask about an
                  earlier slide. Outside Q&A nothing changes.
All settings fixed before seeing results.
"""
import json
import os
import re
import sys

import numpy as np
from scipy.special import logsumexp
from sklearn.feature_extraction.text import TfidfVectorizer

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore6 as E6  # noqa: E402

X, align = E6.X, E6.align
BASE = {"descriptions": True, "hide_group": True}


def forward_backward(S, skip, tau=1.0):
    """Left-to-right HMM posterior P[i, j] = P(step j on screen at caption i). Same model as explore3."""
    e, c = S / tau, skip / tau
    n, m = e.shape
    la = np.zeros((n, m))
    la[0] = e[0] - np.concatenate([[0.0], np.cumsum(c)[:-1]])
    for i in range(1, n):
        a = la[i - 1]
        g = np.full(m, -np.inf)
        for j in range(1, m):
            g[j] = np.logaddexp(a[j - 1], g[j - 1] - c[j - 1])
        la[i] = e[i] + np.logaddexp(a, g)
    lb = np.zeros((n, m))
    for i in range(n - 2, -1, -1):
        nb = e[i + 1] + lb[i + 1]
        h = np.full(m, -np.inf)
        for j in range(m - 2, -1, -1):
            h[j] = np.logaddexp(nb[j + 1], h[j + 1] - c[j + 1])
        lb[i] = np.logaddexp(nb, h)
    lg = la + lb
    lg -= logsumexp(lg, axis=1, keepdims=True)
    return np.exp(lg)


def starts_from_posterior(P, starts, theta=0.5):
    reached = np.cumsum(P[:, ::-1], axis=1)[:, ::-1]
    t = np.full(P.shape[1], starts[-1])
    for j in range(P.shape[1]):
        hit = np.nonzero(reached[:, j] >= theta)[0]
        if len(hit):
            t[j] = starts[hit[0]]
    return np.maximum.accumulate(t)


class Lec7(E6.Lec):
    def __init__(self, name):
        super().__init__(name)
        tr = json.load(open(f"data/{name}/trace.json"))["steps"]
        self.depth = [len(s["stack"]) for s in tr]
        self.section = [s["stack"][1]["function_name"] if len(s["stack"]) > 1 else "main" for s in tr]

    def docs(self, opts, extra=None):
        L = self.L
        docs_all = [E6.step_doc(s, self.desc, opts) for s in L.steps]
        if extra:
            for k, txt in extra.items():
                docs_all[k] += " " + txt
        return docs_all

    def emissions(self, opts, cols, extra=None):
        L = self.L
        win = L.windows(0, 0)
        docs_all = self.docs(opts, extra)
        corpus = win + docs_all
        sec_docs = None
        if opts.get("section"):
            secs = sorted({self.section[L.keep[c]] for c in cols})
            sec_docs = {s: " ".join(docs_all[L.keep[c]] for c in cols if self.section[L.keep[c]] == s) for s in secs}
            corpus += list(sec_docs.values())
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit(corpus)
        W = vec.transform(win)
        S = (W @ vec.transform([docs_all[L.keep[c]] for c in cols]).T).toarray()
        S = X.z(S)
        S = X.z((S - S.mean(0)) / (S.std(0) + 1e-9))
        if sec_docs:
            names = list(sec_docs)
            Q = (W @ vec.transform([sec_docs[s] for s in names]).T).toarray()
            Q = X.z(Q)
            Q = X.z((Q - Q.mean(0)) / (Q.std(0) + 1e-9))
            idx = [names.index(self.section[L.keep[c]]) for c in cols]
            S = X.z(S + 0.5 * Q[:, idx])
        if opts.get("qa_lookback"):
            rows = set()
            for i, seg in enumerate(L.segs):
                if E6.QA.search(seg["text"]):
                    rows.update(range(i, min(i + 13, len(L.segs))))
            rows = sorted(rows)
            P = np.maximum(S[rows], 0)
            Mx = np.zeros_like(P)
            for d in range(1, 6):
                Mx[:, d:] = np.maximum(Mx[:, d:], P[:, :-d])
            S[rows] = np.maximum(S[rows], 0.8 * Mx)
        return S

    def predict7(self, opts):
        L = self.L
        cols = np.arange(len(L.keep))
        if opts.get("hide_group"):
            cols = cols[~self.hidden]
        skip = np.full(len(cols), 0.5)
        S = self.emissions(opts, cols)
        P = forward_backward(S, skip)
        if opts.get("selftrain"):
            extra = {}
            for jj, c in enumerate(cols):
                rows = np.nonzero(P[:, jj] >= 0.7)[0]
                if len(rows):
                    extra[L.keep[c]] = " ".join(align.normalize_speech(L.segs[i]["text"]) for i in rows)
            S = self.emissions(opts, cols, extra)
            P = forward_backward(S, skip)
        t = starts_from_posterior(P, L.starts)
        col_t = np.full(len(L.keep), np.nan)
        col_t[cols] = t
        for j in range(len(col_t)):
            if np.isnan(col_t[j]):
                col_t[j] = col_t[j - 1] if j > 0 and not np.isnan(col_t[j - 1]) else t[0]
        keep = L.keep
        if opts.get("call_child"):
            for j in range(len(keep) - 1, -1, -1):
                k = keep[j]
                if k + 1 < len(self.depth) and self.depth[k + 1] > self.depth[k]:
                    for jj in range(j + 1, len(keep)):
                        code = L.steps[keep[jj]]["code"].lstrip()
                        is_call = keep[jj] + 1 < len(self.depth) and self.depth[keep[jj] + 1] > self.depth[keep[jj]]
                        if not code.startswith(("def ", "class ", "@")) and not is_call and not self.hidden[jj]:
                            col_t[j] = col_t[jj]
                            break
        if opts.get("pic_prev"):
            for j in range(1, len(keep)):
                if re.match(r"(graph|image)\(", L.steps[keep[j]]["code"].strip()):
                    col_t[j] = col_t[j - 1]
        return L.expand(col_t)


def run(variants):
    lecs = [Lec7(n) for n in E6.LECTURES]
    res = {}
    for name, opts in variants.items():
        res[name] = {}
        for lc in lecs:
            t = lc.predict7(opts)  # once per lecture
            res[name][lc.name] = {k: abs(t[k] - align.parse_time(v)) for k, v in lc.L.gold.items()}
    return lecs, res


def report(lecs, res, base, visible_only=True):
    from math import comb
    def errs(name, lc):
        return np.array([res[name][lc.name][k] for k in lc.L.gold
                         if not (visible_only and "@hide" in lc.L.steps[k]["code"])])
    b = np.concatenate([errs(base, lc) for lc in lecs]) <= 10
    bper = [np.mean(errs(base, lc) <= 10) for lc in lecs]
    print(f"{'variant':28s}{'RL':>6s}{'games':>7s}{'PG':>6s}{'DL':>6s} |  ≤10s  ≤30s | vs base ≤10s")
    for name in res:
        per = [np.mean(errs(name, lc) <= 10) for lc in lecs]
        e = np.concatenate([errs(name, lc) for lc in lecs])
        a = e <= 10
        w, lo = int((~b & a).sum()), int((b & ~a).sum())
        n = w + lo
        p = min(1, 2 * sum(comb(n, i) for i in range(max(w, lo), n + 1)) / 2 ** n) if n else 1.0
        ok = a.mean() > b.mean() and all(x >= y - 0.01 for x, y in zip(per, bper))
        print(f"{name:28s}" + "".join(f"{x:6.0%}" for x in per) + f" | {a.mean():5.1%} {np.mean(e <= 30):5.1%} | "
              + ("" if name == base else f"+{w}/-{lo} p={p:.3f} {'PASS' if ok else ''}"))


if __name__ == "__main__":
    V = {"base (desc+hide)": dict(BASE)}
    for f in ["call_child", "section", "selftrain", "pic_prev", "qa_lookback"]:
        V[f] = {**BASE, f: True}
    lecs, res = run(V)
    print("clickable lines (not @hide), n=421")
    report(lecs, res, "base (desc+hide)")
