"""Scratch experiment (not committed): a suite of HMM variants, compared on the three labeled lectures.

Everything keeps the same HMM backbone (hidden state = trace step, monotone left-to-right
transitions, observation = transcript segment window) and changes one piece at a time:

  emissions    window size, character n-grams, neighbour context, per-step normalisation,
               a "filler" floor (Q&A / digressions), and a learned (logistic-regression) emission
  transitions  advance / skip costs, and a skip cost that depends on the step type
  decoding     posterior (forward-backward) decoding instead of Viterbi
  post-proc    snapping a step's start to a nearby discourse cue ("Okay, so ...")

The base for every variant is the current aligner + LLM step descriptions (the best so far).
Any variant with a free parameter has it chosen leave-one-lecture-out: tuned on two lectures,
scored on the third. Scored against the adjudicated (verified) labels.
"""
import json
import os
import re
import sys
from math import comb

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

EXP = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(EXP)
SP = EXP  # outputs of a run go here
sys.path.insert(0, REPO)
os.chdir(REPO)
import align  # noqa: E402

VERIFIED = {l: {int(k): t for k, t in v.items()} for l, v in json.load(open(f"{EXP}/labels/verified.json")).items()}
LECTURES = list(VERIFIED)
TH = [5, 10, 15, 30]
BASE_WIN = (1, 1)  # transcript window (segments before, after) used by every variant except "window size"
CUE = re.compile(r"^(okay|ok|so|now|alright|all right|let's|let me|here|next|um,? so)\b", re.I)


def z(S):
    return (S - S.mean()) / (S.std() + 1e-9)


# ---------------------------------------------------------------- data

class Lecture:
    def __init__(self, name):
        self.name = name
        self.segs = align.load_transcript(f"data/{name}/transcript.txt")
        self.steps = align.load_steps(f"data/{name}/trace.json")
        trace = json.load(open(f"data/{name}/trace.json"))["steps"]
        desc = json.load(open(f"{EXP}/descriptions/{name}.json"))
        for k, d in desc.items():
            self.steps[int(k)]["doc"] += " " + d.lower()
        self.keep = align.first_occurrence_steps(self.steps)
        self.kind = np.array(["text" if any(r["type"] == "markdown" for r in trace[k]["renderings"]) else "code"
                              for k in self.keep])
        self.starts = np.array([s["start"] for s in self.segs], dtype=float)
        self.speech = [align.normalize_speech(s["text"]) for s in self.segs]
        first = {}
        for s in self.steps:
            first.setdefault((s["path"], s["line"]), s["index"])
        pos = {k: i for i, k in enumerate(self.keep)}
        self.col_of_step = np.array([pos[first[(s["path"], s["line"])]] for s in self.steps])
        self.gold = VERIFIED[name]
        self._cache = {}

    def windows(self, before, after):
        return [" ".join(self.speech[max(0, i - before): i + after + 1]) for i in range(len(self.speech))]

    def docs(self, context=False):
        docs = [self.steps[k]["doc"] for k in self.keep]
        if not context:
            return docs
        # code/figure steps also get the nearest slide text before and after them (what he is likely saying)
        md_idx = [i for i, k in enumerate(self.keep) if self.kind[i] == "text"]
        out = []
        for i, d in enumerate(docs):
            if self.kind[i] == "code":
                prev = [j for j in md_idx if j < i][-1:]
                nxt = [j for j in md_idx if j > i][:1]
                d = d + " " + " ".join(align.clean_markdown(self.steps[self.keep[j]]["markdown"]) for j in prev + nxt)
            out.append(d)
        return out

    def word(self, before=None, after=None, context=False):
        before, after = (BASE_WIN if before is None else (before, after))
        key = ("w", before, after, context)
        if key not in self._cache:
            win, docs = self.windows(before, after), self.docs(context)
            corpus = win + [s["doc"] for s in self.steps] + (docs if context else [])  # same fit as committed code
            vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit(corpus)
            self._cache[key] = (vec.transform(win) @ vec.transform(docs).T).toarray()
        return self._cache[key]

    def char(self):
        if ("c", BASE_WIN) not in self._cache:
            win, docs = self.windows(*BASE_WIN), self.docs()
            vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2).fit(win + docs)
            self._cache[("c", BASE_WIN)] = (vec.transform(win) @ vec.transform(docs).T).toarray()
        return self._cache[("c", BASE_WIN)]

    def emb(self):
        if ("e", BASE_WIN) not in self._cache:
            from wordllama import WordLlama
            wl = WordLlama.load(cache_dir="/usr/local/lib/python3.13/dist-packages/wordllama", disable_download=True)
            A = wl.embed(self.windows(*BASE_WIN), norm=True)
            B = wl.embed(self.docs(), norm=True)
            self._cache[("e", BASE_WIN)] = A @ B.T
        return self._cache[("e", BASE_WIN)]

    # ------------------------------------------------------------ scoring

    def expand(self, col_times):
        return col_times[self.col_of_step]

    def errors(self, step_times):
        return np.array([abs(step_times[k] - align.parse_time(v)) for k, v in self.gold.items()])


# ---------------------------------------------------------------- decoders

def viterbi(S, jump=0.0, skip=None):
    """Monotone Viterbi. skip: per-step cost of passing a step without giving it a segment (vector) or None."""
    n, m = S.shape
    skip = np.zeros(m) if skip is None else np.asarray(skip, float)
    C = np.concatenate([[0.0], np.cumsum(skip)])  # C[j] = cost of skipping steps 0..j-1
    best = np.full((n, m), -np.inf)
    back = np.zeros((n, m), dtype=np.int64)
    best[0] = S[0] - C[:m]
    idx = np.arange(m)
    for i in range(1, n):
        prev = best[i - 1]
        # advance j' -> j skips j'+1..j-1: cost C[j] - C[j'+1]
        shifted = prev + C[1:m + 1]
        run_max = np.maximum.accumulate(shifted)
        run_arg = np.zeros(m, dtype=np.int64)
        arg = 0
        for j in range(m):
            if shifted[j] >= shifted[arg]:
                arg = j
            run_arg[j] = arg
        adv = np.full(m, -np.inf)
        adv[1:] = run_max[:-1] - C[1:m] - jump
        adv_arg = np.zeros(m, dtype=np.int64)
        adv_arg[1:] = run_arg[:-1]
        stay = prev >= adv
        best[i] = S[i] + np.where(stay, prev, adv)
        back[i] = np.where(stay, idx, adv_arg)
    path = np.zeros(n, dtype=np.int64)
    path[-1] = int(np.argmax(best[-1]))
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return path


def path_times(path, L):
    return align.step_times_from_path(path, L.segs, len(L.keep))


def posterior_times(S, L, tau):
    """Forward-backward on the same left-to-right HMM (free skips); a step starts at the first segment
    where P(current step >= this step) passes 1/2."""
    from scipy.special import logsumexp
    e = z(S) / tau
    n, m = e.shape
    la = np.zeros((n, m))
    la[0] = e[0]
    for i in range(1, n):
        a = la[i - 1]
        g = np.concatenate([[-np.inf], np.logaddexp.accumulate(a)[:-1]])  # logsumexp over j' < j
        la[i] = e[i] + np.logaddexp(a, g)
    lb = np.zeros((n, m))
    for i in range(n - 2, -1, -1):
        nb = e[i + 1] + lb[i + 1]
        g = np.concatenate([np.logaddexp.accumulate(nb[::-1])[::-1][1:], [-np.inf]])  # over j' > j
        lb[i] = np.logaddexp(nb, g)
    lg = la + lb
    lg -= logsumexp(lg, axis=1, keepdims=True)
    P = np.exp(lg)
    reached = np.cumsum(P[:, ::-1], axis=1)[:, ::-1]  # P(z_i >= j)
    t = np.full(m, L.starts[-1])
    for j in range(m):
        hit = np.nonzero(reached[:, j] >= 0.5)[0]
        if len(hit):
            t[j] = L.starts[hit[0]]
    return np.maximum.accumulate(t)


def snap_to_cues(col_times, L):
    seg_of = {s: i for i, s in enumerate(L.starts)}
    out = col_times.copy()
    for j, t in enumerate(col_times):
        i = seg_of.get(t)
        if i is None or CUE.match(L.segs[i]["text"].strip()):
            continue
        for c in (i - 1, i + 1):
            if 0 <= c < len(L.segs) and CUE.match(L.segs[c]["text"].strip()):
                out[j] = L.starts[c]
                break
    return np.maximum.accumulate(out)


# ---------------------------------------------------------------- learned emission

def features(L):
    W, C, E, X = z(L.word()), z(L.char()), z(L.emb()), z(L.word(context=True))
    code = (L.kind == "code")[None, :].astype(float)
    return np.stack([W, C, E, X, code * W, code * E, code * X], axis=-1)


def train_emission(train_lectures):
    Xs, ys = [], []
    rng = np.random.default_rng(0)
    for L in train_lectures:
        F = features(L)
        n, m, _ = F.shape
        for k, v in L.gold.items():
            j = L.col_of_step[k]
            i = int(np.searchsorted(L.starts, align.parse_time(v)))
            i = min(i, n - 1)
            Xs.append(F[i, j]); ys.append(1)
            neg_i = [x for x in range(max(0, i - 30), min(n, i + 31)) if abs(x - i) > 1]
            neg_j = [x for x in range(max(0, j - 15), min(m, j + 16)) if x != j]
            for x in rng.choice(neg_i, size=min(10, len(neg_i)), replace=False):
                Xs.append(F[x, j]); ys.append(0)
            for x in rng.choice(neg_j, size=min(10, len(neg_j)), replace=False):
                Xs.append(F[i, x]); ys.append(0)
    clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000).fit(np.array(Xs), np.array(ys))
    return clf


def learned_S(L, clf):
    F = features(L)
    n, m, d = F.shape
    return clf.decision_function(F.reshape(-1, d)).reshape(n, m)


# ---------------------------------------------------------------- variants

def base_S(L):
    return L.word()


def run_variant(name, L, param=None, train=None):
    if name == "current (no descriptions)":
        # rebuild without descriptions for reference
        segs = L.segs
        steps = align.load_steps(f"data/{L.name}/trace.json")
        return align.align_steps(segs, steps)
    if name == "base: + descriptions":
        return L.expand(path_times(viterbi(base_S(L)), L))
    if name == "window size":
        b, a = param
        return L.expand(path_times(viterbi(L.word(b, a)), L))
    if name == "char n-grams added":
        return L.expand(path_times(viterbi(z(L.word()) + z(L.char())), L))
    if name == "neighbour context for code steps":
        return L.expand(path_times(viterbi(L.word(context=True)), L))
    if name == "per-step normalisation":
        S = L.word()
        return L.expand(path_times(viterbi((S - S.mean(0)) / (S.std(0) + 1e-9)), L))
    if name == "filler floor (Q&A state)":
        S = z(L.word())
        return L.expand(path_times(viterbi(np.maximum(S, np.quantile(S, param))), L))
    if name == "advance cost":
        return L.expand(path_times(viterbi(z(L.word()), jump=param), L))
    if name == "skip cost (all steps)":
        return L.expand(path_times(viterbi(z(L.word()), skip=np.full(len(L.keep), param)), L))
    if name == "skip cost (text steps only)":
        return L.expand(path_times(viterbi(z(L.word()), skip=np.where(L.kind == "text", param, 0.0)), L))
    if name == "posterior decoding":
        return L.expand(posterior_times(L.word(), L, param))
    if name == "snap to discourse cues":
        return L.expand(snap_to_cues(path_times(viterbi(base_S(L)), L), L))
    if name == "learned emission (logistic regression)":
        return L.expand(path_times(viterbi(learned_S(L, train)), L))
    raise KeyError(name)


GRIDS = {
    "window size": [(1, 1), (0, 1), (1, 0), (0, 0), (2, 2), (1, 2)],
    "filler floor (Q&A state)": [0.5, 0.7, 0.9],
    "advance cost": [0.1, 0.3, 1.0],
    "skip cost (all steps)": [0.05, 0.2, 0.5],
    "skip cost (text steps only)": [0.1, 0.3, 1.0],
    "posterior decoding": [0.5, 1.0, 2.0],
}
ORDER = ["current (no descriptions)", "base: + descriptions",
         "window size", "char n-grams added", "neighbour context for code steps", "per-step normalisation",
         "filler floor (Q&A state)", "learned emission (logistic regression)",
         "advance cost", "skip cost (all steps)", "skip cost (text steps only)",
         "posterior decoding", "snap to discourse cues"]


def acc10(L, t):
    return float(np.mean(L.errors(t) <= 10))


def evaluate(lectures, names=ORDER):
    results, chosen = {}, {}
    for name in names:
        for L in lectures:
            others = [o for o in lectures if o is not L]
            if name in GRIDS:  # leave-one-lecture-out choice of the parameter
                grid = GRIDS[name]
                scores = [np.mean([acc10(o, run_variant(name, o, p)) for o in others]) for p in grid]
                p = grid[int(np.argmax(scores))]
                chosen[(name, L.name)] = p
                t = run_variant(name, L, p)
            elif name.startswith("learned"):
                t = run_variant(name, L, train=train_emission(others))
            else:
                t = run_variant(name, L)
            results[(name, L.name)] = L.errors(t)
    return results, chosen


def report(results, chosen, names, lectures):
    hdr = "".join(f"{'≤%ds' % x:>6s}" for x in TH)
    print(f"{'variant':42s} {'RL ≤10':>7s} {'games':>6s} {'PG':>6s} | pooled{hdr}  median   vs base (≤10s)")
    base = np.concatenate([results[("base: + descriptions", L.name)] for L in lectures]) <= 10
    for name in names:
        per = [np.mean(results[(name, L.name)] <= 10) for L in lectures]
        e = np.concatenate([results[(name, L.name)] for L in lectures])
        b = e <= 10
        w, lo = int((~base & b).sum()), int((base & ~b).sum())
        m = w + lo
        p = min(1, 2 * sum(comb(m, i) for i in range(max(w, lo), m + 1)) / 2 ** m) if m else 1.0
        cmp = "" if name.startswith(("current", "base")) else f"+{w}/-{lo} p={p:.2f}"
        print(f"{name:42s} " + "".join(f"{x:7.0%}" for x in per[:1]) + "".join(f"{x:6.0%}" for x in per[1:])
              + " | " + "      " + "".join(f"{np.mean(e <= x):6.0%}" for x in TH) + f"  {np.median(e):5.0f}s   {cmp}")
    if chosen:
        print("\nleave-one-lecture-out parameter choices (held-out lecture -> value):")
        for name in names:
            c = {l: chosen[(name, l)] for (n, l) in chosen if n == name}
            if c:
                print(f"  {name}: {c}")


if __name__ == "__main__":
    lectures = [Lecture(l) for l in LECTURES]
    results, chosen = evaluate(lectures)
    report(results, chosen, ORDER, lectures)
    json.dump({f"{n}|{l}": e.tolist() for (n, l), e in results.items()}, open(f"{SP}/results_round1.json", "w"))
