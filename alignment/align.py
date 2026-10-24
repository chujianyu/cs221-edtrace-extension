"""
Align EdTrace lecture steps to a timestamped Panopto transcript.

Idea: the professor steps through the trace in order, so step index and video time both
increase together. Instead of matching each step independently (retrieval), we find the
single best monotone path through a (transcript segment x trace step) similarity matrix
with dynamic programming (a Viterbi / DTW-style alignment).

Usage:
    python align.py --trace trace.json --transcript transcript.txt --out alignment.json
"""
import argparse
import json
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

# ---------------------------------------------------------------- transcript

TIME_RE = re.compile(r"^\d{1,2}(:\d{2}){1,2}$")


def parse_time(s: str) -> int:
    secs = 0
    for part in s.strip().split(":"):
        secs = secs * 60 + int(part)
    return secs


def fmt_time(t: float) -> str:
    t = int(round(t))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def load_transcript(path: str) -> list[dict]:
    """Panopto export: a line of speech followed by the timestamp at which it starts."""
    lines = [l.strip() for l in open(path, encoding="utf-8") if l.strip()]
    segments, buffer = [], []
    for line in lines:
        if TIME_RE.match(line):
            if buffer:
                segments.append({"start": parse_time(line), "text": " ".join(buffer)})
            buffer = []
        elif "wrote:" in line and "@" in line:
            continue  # email header from copy/paste
        else:
            buffer.append(line)
    return segments


# Speech-recognition errors that hit course vocabulary. Small hand list; a learned version
# (match ASR tokens to code identifiers by phonetic/edit distance) is a natural extension.
ASR_FIXES = [
    (r"\b(salsa|sasa|sarasa)\b", "sarsa"),
    (r"\bmodel three\b", "model free"),
    (r"\bmulti-model\b", "model free"),
    (r"\b(mvp|mpp)\b", "mdp"),
    (r"\bcupy\b", "q pi"),
    (r"\bvpi\b", "v pi"),
    (r"\b(utt|ubt|uht|utz)\b", "u t"),
    (r"\bq-learning\b", "q learning"),
    (r"\bstar state\b", "start state"),
    (r"\bis and is\b", "is end"),
    (r"\bis n\b", "is end"),
    (r"\bvaluation\b", "value iteration"),
]


def normalize_speech(text: str) -> str:
    text = text.lower()
    for pattern, repl in ASR_FIXES:
        text = re.sub(pattern, repl, text)
    return text


# ---------------------------------------------------------------- trace

def clean_markdown(md: str) -> str:
    md = re.sub(r"\\text\{([^}]*)\}", r" \1 ", md)
    md = md.replace(r"\hat", " hat ").replace(r"\epsilon", " epsilon ").replace(r"\gamma", " gamma ")
    md = md.replace(r"\pi", " pi ").replace(r"\eta", " eta ").replace(r"\max", " max ").replace(r"\arg", " arg")
    md = re.sub(r"\\[a-zA-Z]+", " ", md)
    md = re.sub(r"[_^{}$*`#\\]", " ", md)
    return md.lower()


def split_identifiers(code: str) -> str:
    code = re.sub(r"#\s*@\S+.*$", "", code)  # drop edtrace directives (@inspect, @stepover)
    code = re.sub(r"([a-z])([A-Z])", r"\1 \2", code)  # camelCase -> camel Case
    code = re.sub(r"[_\W]+", " ", code)
    return code.lower()


def load_steps(path: str) -> list[dict]:
    trace = json.load(open(path))
    steps = []
    for i, step in enumerate(trace["steps"]):
        frame = step["stack"][-1]
        md = " ".join(r["data"] for r in step["renderings"] if r["type"] == "markdown")
        steps.append({
            "index": i,
            "path": frame["path"],
            "line": frame["line_number"],
            "function": frame["function_name"],
            "code": frame["code"],
            "markdown": md,
            # Rendered prose counts double: it is what the professor paraphrases out loud.
            "doc": " ".join([clean_markdown(md)] * 2 + [split_identifiers(frame["code"]),
                                                        split_identifiers(frame["function_name"])]),
        })
    return steps


# ---------------------------------------------------------------- similarity

def similarity_matrix(segments, steps, before: int = 1, after: int = 2, normalize: bool = False) -> np.ndarray:
    """S[i, j] = TF-IDF cosine between a window of speech around segment i and step j."""
    speech = [normalize_speech(s["text"]) for s in segments]
    windows = [" ".join(speech[max(0, i - before): i + after + 1]) for i in range(len(speech))]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english", min_df=1)
    vec.fit(windows + [s["doc"] for s in steps])
    A = vec.transform(windows)
    B = vec.transform([s["doc"] for s in steps])
    S = (A @ B.T).toarray()
    if normalize:
        # z-score each step's column so wordy steps that match everything don't act as attractors
        S = (S - S.mean(axis=0)) / (S.std(axis=0) + 1e-6)
        S = S * 0.05  # keep the scale comparable to raw cosine so the DP costs still mean the same thing
    return S


def first_occurrence_steps(steps: list[dict]) -> list[int]:
    """Indices of steps that are the first visit to their source line. Loops and repeated calls
    produce identical later copies; the DP can otherwise latch onto a later copy."""
    seen, keep = set(), []
    for s in steps:
        key = (s["path"], s["line"])
        if key not in seen:
            seen.add(key)
            keep.append(s["index"])
    return keep


# ---------------------------------------------------------------- alignment

def align_monotone(S: np.ndarray, jump_cost: float, skip_cost: float) -> np.ndarray:
    """
    Assign each transcript segment i a step j_i with j_0 <= j_1 <= ... (monotone).
    Score = sum_i S[i, j_i] - jump_cost * (#advances) - skip_cost * (#steps passed over silently).
    Viterbi with a running max so each row is O(num_steps).
    """
    n, m = S.shape
    best = np.full((n, m), -np.inf)
    back = np.zeros((n, m), dtype=np.int64)
    best[0] = S[0] - skip_cost * np.arange(m)  # may start partway in (preamble steps)
    back[0] = -1
    idx = np.arange(m)
    for i in range(1, n):
        prev = best[i - 1]
        # advance from j' < j: prev[j'] - jump - skip*(j - j' - 1) = (prev[j'] + skip*j') - skip*(j-1) - jump
        shifted = prev + skip_cost * idx
        run_max = np.maximum.accumulate(shifted)
        run_arg = np.zeros(m, dtype=np.int64)
        arg = 0
        for j in range(m):
            if shifted[j] >= shifted[arg]:
                arg = j
            run_arg[j] = arg
        adv = np.full(m, -np.inf)
        adv[1:] = run_max[:-1] - skip_cost * (idx[1:] - 1) - jump_cost
        adv_arg = np.zeros(m, dtype=np.int64)
        adv_arg[1:] = run_arg[:-1]
        stay = prev
        use_stay = stay >= adv
        best[i] = S[i] + np.where(use_stay, stay, adv)
        back[i] = np.where(use_stay, idx, adv_arg)
    path = np.zeros(n, dtype=np.int64)
    path[-1] = int(np.argmax(best[-1]))
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return path


def step_times_from_path(path, segments, num_steps) -> np.ndarray:
    """A step's time = start of the first segment at which the path reaches or passes it."""
    times = np.full(num_steps, np.nan)
    for i, j in enumerate(path):
        lo = 0 if i == 0 else path[i - 1] + 1
        for k in range(lo, j + 1):
            if np.isnan(times[k]):
                times[k] = segments[i]["start"]
    # steps after the path ends -> last segment
    times[np.isnan(times)] = segments[-1]["start"]
    return times


def step_times_retrieval(S, segments) -> np.ndarray:
    """Baseline: each step independently takes its best-matching segment."""
    return np.array([segments[i]["start"] for i in S.argmax(axis=0)], dtype=float)


# ---------------------------------------------------------------- evaluation

def evaluate(times: np.ndarray, gold: dict[int, str]) -> dict:
    errs = np.array([abs(times[k] - parse_time(v)) for k, v in gold.items()])
    return {
        "n": len(errs),
        "within_5s": float(np.mean(errs <= 5)),
        "within_10s": float(np.mean(errs <= 10)),
        "within_15s": float(np.mean(errs <= 15)),
        "within_30s": float(np.mean(errs <= 30)),
        "within_60s": float(np.mean(errs <= 60)),
        "median_err_s": float(np.median(errs)),
        "mean_err_s": float(np.mean(errs)),
    }


# ---------------------------------------------------------------- output

def line_index(steps, times) -> dict:
    """Clicked source line -> first trace step on that line and its timestamp."""
    out = {}
    for s in steps:
        key = f'{s["path"]}:{s["line"]}'
        if key not in out:
            out[key] = {"step": s["index"], "seconds": int(times[s["index"]]),
                        "time": fmt_time(times[s["index"]]), "code": s["code"].strip()}
    return out


def align_steps(segments, steps, jump_cost=0.0, skip_cost=0.0, before=1, after=1, dedupe=True) -> np.ndarray:
    """Full pipeline: similarity -> monotone DP -> one start time per trace step."""
    S = similarity_matrix(segments, steps, before, after)
    if not dedupe:
        return step_times_from_path(align_monotone(S, jump_cost, skip_cost), segments, len(steps))
    keep = first_occurrence_steps(steps)
    t = step_times_from_path(align_monotone(S[:, keep], jump_cost, skip_cost), segments, len(keep))
    times = np.full(len(steps), np.nan)
    times[keep] = t
    first = {}
    for s in steps:  # a repeated visit to a line inherits the time of the first visit
        key = (s["path"], s["line"])
        first.setdefault(key, s["index"])
        times[s["index"]] = times[first[key]]
    return times


def build_output(trace_path: str, transcript_path: str, jump_cost: float = 0.0, skip_cost: float = 0.0,
                 lead_in: int = 0) -> dict:
    """What `alignment.json` contains: a time per trace step, and a time per clicked source line."""
    segments = load_transcript(transcript_path)
    steps = load_steps(trace_path)
    times = np.maximum(align_steps(segments, steps, jump_cost, skip_cost) - lead_in, 0)
    return {"steps": [{"step": i, "seconds": int(t), "time": fmt_time(t)} for i, t in enumerate(times)],
            "lines": line_index(steps, times)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/reinforcement_learning/trace.json")
    ap.add_argument("--transcript", default="data/reinforcement_learning/transcript.txt")
    ap.add_argument("--out", default="data/reinforcement_learning/alignment.json")
    ap.add_argument("--jump-cost", type=float, default=0.0)
    ap.add_argument("--skip-cost", type=float, default=0.0)
    ap.add_argument("--lead-in", type=int, default=0, help="seconds to back off from the predicted start")
    args = ap.parse_args()

    output = build_output(args.trace, args.transcript, args.jump_cost, args.skip_cost, args.lead_in)
    with open(args.out, "w") as f:
        json.dump(output, f, indent=1)
    print(f'{len(output["steps"])} trace steps, {len(output["lines"])} lines -> {args.out}')


if __name__ == "__main__":
    main()
