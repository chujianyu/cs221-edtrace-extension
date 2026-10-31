"""Round 7: one small fix per failure-mode root cause, each tested alone on top of the current best (no-LLM).

Base: 1-segment window, TF-IDF, z-score + per-step normalisation, skip cost 0.5, forward-backward (tau=1).
Fixes (fixed settings chosen before seeing results, no tuning):
  hide_group   1. Figures: `# @hide` tree-node lines are not shown in the viewer and carry almost no text.
                  Drop them from the HMM; each takes the time of the nearest earlier visible step.
  math_words   1. Formulas: LaTeX is read aloud as words. Map common LaTeX to spoken words before matching.
  contrast     2. Boundaries: neighbouring steps share words, so the start lands on a sentence about the previous
                  step. Score each step relative to its neighbours: S[:, j] - 0.5 * max(S[:, j-1], S[:, j+1]).
  neutral_dup  3. Near-duplicates: identical text gives identical scores, so a copy's own score only attracts it
                  to the other copy's moment. Give duplicate steps a neutral score; neighbours place them.
  qa_damp      4. Q&A: student questions reuse lecture words and drag the path. Halve the scores of the caption
                  containing a question cue and the 6 captions after it, so "stay" wins there.
  spoken_nums  5. Quiet code: numbers are spoken as words ("minus six") but written as digits ("-6.").
                  Map both sides to the same number tokens.
  std_floor    5. Quiet code: per-step z-scoring divides by the column's spread; quiet steps have a tiny spread,
                  so normalisation blows up their noise. Floor each column's std at the median std.
  descriptions 5. Quiet code: add the transcript-blind LLM step descriptions (experiment 3) to code steps.
  lookback     4. Q&A (revised root cause): students ask about an earlier slide after he has clicked on, and the model
                  assumes speech is always about the step on screen. Let step j also explain talk about the 10 steps
                  before it, at a 0.8 discount.
"""
import json
import os
import re
import sys
from math import comb

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore3 as R  # noqa: E402

X = R.X
align = X.align
X.BASE_WIN = (0, 0)
X.VERIFIED["deep_learning"] = {int(k): t for k, t in json.load(open(f"{EXP}/labels/deep_learning_verified.json")).items() if t}
LECTURES = ["reinforcement_learning", "games", "improved_policy_gradient", "deep_learning"]
QA = re.compile(r"\bquestions?\b|good (catch|question)", re.I)

MATH = [(r"\\nabla", " gradient "), (r"\\theta", " theta "), (r"\\sigma", " sigma "), (r"\\sum", " sum "),
        (r"\\log", " log "), (r"\\mathbb ?E", " expected expectation "), (r"\\frac", " over "),
        (r"\^2", " squared "), (r"\\le\b", " less "), (r"\\ge\b", " greater "), (r"\\min", " min "),
        (r"\\exp", " exp "), (r"\\mu", " mu "), (r"\\tau", " tau "), (r"\\alpha", " alpha "), (r"\\beta", " beta "),
        (r"\\phi", " phi "), (r"\\lambda", " lambda "), (r"\\infty", " infinity "), (r"\\sqrt", " square root ")]
NUMWORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                         "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMWORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "hundred": 100})


def spoken_to_tokens(s):
    s = re.sub(r"\b(" + "|".join(NUMWORDS) + r")\b", lambda m: f" num{NUMWORDS[m.group(1).lower()]} ", s, flags=re.I)
    return re.sub(r"(?<![\w.])(\d+)(?:\.\d*)?\b", lambda m: f" num{int(m.group(1))} ", s)


def step_doc(s, desc, opts):
    md = s["markdown"]
    if opts.get("math_words") and md:
        for pat, rep in MATH:
            md = re.sub(pat, rep, md)
    code = s["code"]
    parts = [align.clean_markdown(md)] * 2 + [align.split_identifiers(code), align.split_identifiers(s["function"])]
    if opts.get("spoken_nums"):
        parts.append(spoken_to_tokens(re.sub(r"#\s*@\S+.*$", "", code)) + " " + spoken_to_tokens(s["markdown"]))
    if opts.get("descriptions") and str(s["index"]) in desc:
        parts.append(desc[str(s["index"])].lower())
    return " ".join(parts)


class Lec:
    def __init__(self, name):
        self.name = name
        self.L = X.Lecture(name)
        self.L.steps = align.load_steps(f"data/{name}/trace.json")
        self.desc = json.load(open(f"{EXP}/descriptions/{name}.json"))
        self.hidden = np.array(["@hide" in self.L.steps[k]["code"] for k in self.L.keep])

    def sim(self, opts):
        L = self.L
        win = L.windows(0, 0)
        if opts.get("spoken_nums"):
            win = [w + " " + spoken_to_tokens(w) for w in win]
        docs_all = [step_doc(s, self.desc, opts) for s in L.steps]
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit(win + docs_all)
        return (vec.transform(win) @ vec.transform([docs_all[k] for k in L.keep]).T).toarray()

    def predict(self, opts):
        L = self.L
        S = self.sim(opts)
        cols = np.arange(len(L.keep))
        if opts.get("hide_group"):
            cols = cols[~self.hidden]
        S = X.z(S[:, cols])
        sd = S.std(0)
        if opts.get("std_floor"):
            sd = np.maximum(sd, np.median(sd))
        S = X.z((S - S.mean(0)) / (sd + 1e-9))
        if opts.get("contrast"):
            left = np.concatenate([np.full((S.shape[0], 1), -np.inf), S[:, :-1]], axis=1)
            right = np.concatenate([S[:, 1:], np.full((S.shape[0], 1), -np.inf)], axis=1)
            S = X.z(S - 0.5 * np.maximum(np.maximum(left, right), 0))
        if opts.get("lookback"):
            # being on step j also explains talk about the 10 steps before it (students asking about an earlier
            # slide after he has clicked on), at a 0.8 discount, so on-screen and discussed can differ briefly
            P = np.maximum(S, 0)
            M = np.full_like(S, 0.0)
            for d in range(1, 11):
                M[:, d:] = np.maximum(M[:, d:], P[:, :-d])
            S = X.z(np.maximum(S, 0.8 * M))
        if opts.get("neutral_dup"):
            docs = [L.steps[L.keep[c]]["doc"] for c in cols]
            V = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit(docs)
            D = (V.transform(docs) @ V.transform(docs).T).toarray()
            np.fill_diagonal(D, 0)
            S[:, D.max(1) >= 0.9] = 0.0
        if opts.get("qa_damp"):
            rows = set()
            for i, seg in enumerate(L.segs):
                if QA.search(seg["text"]):
                    rows.update(range(i, min(i + 7, len(L.segs))))
            S[sorted(rows)] *= 0.5
        t = R.posterior_times(S, L, 1.0, np.full(len(cols), 0.5), np.zeros(len(cols)), 0.5)
        col_t = np.full(len(L.keep), np.nan)
        col_t[cols] = t
        for j in range(len(col_t)):  # hidden steps: time of the nearest earlier visible step
            if np.isnan(col_t[j]):
                col_t[j] = col_t[j - 1] if j > 0 and not np.isnan(col_t[j - 1]) else t[0]
        return L.expand(col_t)


def run_all(variants):
    lecs = [Lec(n) for n in LECTURES]
    cats = json.load(open(os.environ.get("MISS_CATEGORIES", f"{EXP}/miss_categories.json")))
    keyof = {}
    for c, items in cats.items():
        for it in items:
            keyof[it] = c
    res = {}
    for name, opts in variants.items():
        res[name] = {}
        for lc in lecs:
            t = lc.predict(opts)
            res[name][lc.name] = {k: abs(t[k] - align.parse_time(v)) for k, v in lc.L.gold.items()}
    return lecs, res, keyof


def report(lecs, res, keyof, base="base (current best)"):
    def flat(name):
        return np.array([res[name][lc.name][k] for lc in lecs for k in lc.L.gold])
    b = flat(base) <= 10
    line_of = {(lc.name, k): f"{lc.name}:{lc.L.steps[k]['line']}" for lc in lecs for k in lc.L.gold}
    order = [(lc.name, k) for lc in lecs for k in lc.L.gold]
    hdr = "".join(f"{x:>7s}" for x in ["RL", "games", "PG", "DL"])
    print(f"{'variant':16s}{hdr} | ≤10s  ≤30s | vs base ≤10s       | target misses fixed")
    target = {"hide_group": "Figures", "math_words": "Figures", "contrast": "Boundary", "neutral_dup": "Near-dup",
              "qa_damp": "Q&A", "lookback": "Q&A", "spoken_nums": "Quiet", "std_floor": "Quiet", "descriptions": "Quiet"}
    for name in res:
        per = [np.mean([res[name][lc.name][k] <= 10 for k in lc.L.gold]) for lc in lecs]
        e = flat(name)
        a = e <= 10
        w, lo = int((~b & a).sum()), int((b & ~a).sum())
        n = w + lo
        p = min(1, 2 * sum(comb(n, i) for i in range(max(w, lo), n + 1)) / 2 ** n) if n else 1.0
        base_per = [np.mean([res[base][lc.name][k] <= 10 for k in lc.L.gold]) for lc in lecs]
        ok = a.mean() > b.mean() and all(x >= y - 0.01 for x, y in zip(per, base_per))
        tgt = target.get(name.split()[0], "")
        fixed = ""
        if tgt:
            idx = [i for i, ok_ in enumerate(order) if keyof.get(line_of[ok_], "").startswith(tgt)]
            fixed = f"{sum(a[i] for i in idx)}/{len(idx)} {tgt}"
        print(f"{name:16s}" + "".join(f"{x:7.0%}" for x in per) + f" | {a.mean():4.0%}  {np.mean(e <= 30):4.0%} | "
              + ("" if name == base else f"+{w:<2d}/-{lo:<2d} p={p:.2f} {'PASS' if ok else '    '}") + f" | {fixed}")


if __name__ == "__main__":
    V = {"base (current best)": {}}
    for f in ["hide_group", "math_words", "contrast", "neutral_dup", "qa_damp", "spoken_nums", "std_floor", "descriptions"]:
        V[f] = {f: True}
    lecs, res, keyof = run_all(V)
    report(lecs, res, keyof)
    json.dump({n: {l: {str(k): float(v) for k, v in d.items()} for l, d in r.items()} for n, r in res.items()},
              open(f"{EXP}/.results_round7.json", "w"))
