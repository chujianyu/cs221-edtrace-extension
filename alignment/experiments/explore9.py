"""Round 10: match numbers the professor reads aloud against the values EdTrace computed.

Root cause (found on RL line 595, value = -7.94): numbers carry no signal today. The step text holds only the code,
not the inspected values, and the TF-IDF tokenizer drops one-character tokens, so the spoken "-7.9" becomes nothing.

  num_match   For each step, collect the scalar values it inspects (env). A caption that contains a number equal to
              one of them (after rounding to the precision spoken, sign ignored) gets a bonus of w on that step.
              Small integers (< 10) are ignored: "one", "two" and digits are everywhere in speech.
"""
import json
import os
import re
import sys

import numpy as np

EXP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP)
import explore8 as E8  # noqa: E402

E7, X, align = E8.E7, E8.X, E8.align
NUM = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def step_values(step):
    vals = []
    for v in (step.get("env") or {}).values():
        c = v.get("contents") if isinstance(v, dict) else None
        if isinstance(c, (int, float)) and not isinstance(c, bool):
            vals.append(float(c))
    return vals


def spoken_matches(text, vals):
    for tok in NUM.findall(text):
        x = abs(float(tok))
        dec = len(tok.split(".")[1]) if "." in tok else 0
        if dec == 0 and x < 10:
            continue
        for v in vals:
            if round(abs(v), dec) == x:
                return True
    return False


class Lec9(E8.Lec8):
    def num_matrix(self, cols):
        L = self.L
        trace = json.load(open(f"data/{self.name}/trace.json"))["steps"]
        A = np.zeros((len(L.segs), len(cols)))
        for jj, c in enumerate(cols):
            vals = step_values(trace[L.keep[c]])
            if not vals:
                continue
            for i, s in enumerate(L.segs):
                if spoken_matches(s["text"], vals):
                    A[i, jj] = 1.0
        return A

    def predict9(self, opts, w=2.0):
        if not opts.get("num_match"):
            return self.predict8(opts)
        orig = self.emissions

        def patched(base, cols, *a, **k):
            return orig(base, cols, *a, **k) + w * self.num_matrix(cols)
        self.emissions = patched
        try:
            return self.predict8(opts)
        finally:
            self.emissions = orig


if __name__ == "__main__":
    lecs = [Lec9(n) for n in E7.E6.LECTURES]
    # how often does the feature fire, and how often on the labeled caption?
    for lc in lecs:
        L = lc.L
        cols = np.arange(len(L.keep))[~lc.hidden]
        A = lc.num_matrix(cols)
        print(f"{lc.name}: {int((A.sum(0) > 0).sum())} steps with a spoken value match, {int(A.sum())} matching captions")
    res = {}
    V = {"base (desc+hide)": {}, "num_match w=1": ("num", 1.0), "num_match w=2": ("num", 2.0), "num_match w=4": ("num", 4.0)}
    for name, o in V.items():
        res[name] = {}
        for lc in lecs:
            t = lc.predict9({"num_match": True}, w=o[1]) if o else lc.predict9({})
            res[name][lc.name] = {k: abs(t[k] - align.parse_time(v)) for k, v in lc.L.gold.items()}
    E7.report(lecs, res, "base (desc+hide)")
    for lc in lecs:
        if lc.name == "reinforcement_learning":
            for o in (None, 2.0):
                t = lc.predict9({"num_match": True}, w=o) if o else lc.predict9({})
                print("RL line 595 ->", align.fmt_time(t[481]), "(base)" if o is None else f"(num_match w={o})")
