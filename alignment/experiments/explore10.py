"""Round 10b: observe sentences, not captions.

Root cause (RL line 595): one 9-second caption, "Okay. So let's try it out. So generate sarsa. Um, and now I'm getting a
value of -7.9.", covers three lines (594, 595, 596). The HMM gives each observation to one step, so the three lines
compete for it, belief splits 31/19/13%, and line 595 only passes 50% two captions later.

  sentences   Split each caption at sentence ends (., ?, !) into separate observations, merging pieces shorter than
              `min_words` into the next one. Every piece keeps its caption's start time, so predictions are still
              caption starts (what the extension links to); only the granularity of evidence changes.
"""
import os
import re
import sys

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore8 as E8  # noqa: E402

E7, X, align = E8.E7, E8.X, E8.align
_orig_load = align.load_transcript
SPLIT = re.compile(r"(?<=[.?!])\s+")


def split_loader(min_words):
    def load(path):
        out = []
        for seg in _orig_load(path):
            pieces, buf = [], ""
            for p in SPLIT.split(seg["text"]):
                buf = (buf + " " + p).strip()
                if len(buf.split()) >= min_words:
                    pieces.append(buf)
                    buf = ""
            if buf:
                if pieces:
                    pieces[-1] += " " + buf
                else:
                    pieces.append(buf)
            out += [{"start": seg["start"], "text": p} for p in pieces]
        return out
    return load


def run(min_words):
    align.load_transcript = split_loader(min_words) if min_words else _orig_load
    X.align.load_transcript = align.load_transcript
    try:
        lecs = [E8.Lec8(n) for n in E7.E6.LECTURES]
        out = {}
        for lc in lecs:
            t = lc.predict8({})
            out[lc.name] = {k: abs(t[k] - align.parse_time(v)) for k, v in lc.L.gold.items()}
            if lc.name == "reinforcement_learning":
                print(f"  min_words={min_words}: {len(lc.L.segs)} RL observations; line 595 -> {align.fmt_time(t[481])}")
        return lecs, out
    finally:
        align.load_transcript = _orig_load


if __name__ == "__main__":
    res = {}
    lecs = None
    for name, mw in [("base (desc+hide)", 0), ("sentences, min 3 words", 3), ("sentences, min 6 words", 6)]:
        lecs_i, res[name] = run(mw)
        lecs = lecs or lecs_i
    E7.report(lecs, res, "base (desc+hide)")
