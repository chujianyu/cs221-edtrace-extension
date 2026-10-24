"""Ablations on the corrected labels. Each config's two DP costs are tuned on the dev half only."""
import itertools, numpy as np, align
from gold import GOLD
segs=align.load_transcript("data/reinforcement_learning/transcript.txt"); steps=align.load_steps("data/reinforcement_learning/trace.json")
keys=sorted(GOLD); dev={k:GOLD[k] for k in keys[:len(keys)//2]}; test={k:GOLD[k] for k in keys[len(keys)//2:]}

def times_for(S, dedupe, jump, skip):
    if not dedupe:
        return align.step_times_from_path(align.align_monotone(S,jump,skip),segs,len(steps))
    keep=align.first_occurrence_steps(steps)
    t=align.step_times_from_path(align.align_monotone(S[:,keep],jump,skip),segs,len(keep))
    times=np.full(len(steps),np.nan); times[keep]=t; first={}
    for s in steps:
        k=(s["path"],s["line"]); first.setdefault(k,s["index"]); times[s["index"]]=times[first[k]]
    return times

def run(before=1, after=2, normalize=False, dedupe=False, retrieval=False):
    S=align.similarity_matrix(segs,steps,before,after,normalize)
    if retrieval: return align.step_times_retrieval(S,segs), None
    best=None
    for jump,skip in itertools.product([0.0,0.01,0.02,0.05,0.1],[0.0,0.0005,0.001,0.003,0.01]):
        m=align.evaluate(times_for(S,dedupe,jump,skip),dev)
        sc=(m["within_30s"],-m["median_err_s"])
        if best is None or sc>best[0]: best=(sc,jump,skip)
    return times_for(S,dedupe,best[1],best[2]), best[1:]

def fmt(m): return f"{m['within_15s']:4.0%} {m['within_30s']:4.0%} {m['within_60s']:4.0%} {m['median_err_s']:3.0f}s"
configs={
 "A retrieval (argmax)":dict(retrieval=True),
 "B DP (original)":{},
 "C B + dedupe loop repeats":dict(dedupe=True),
 "D C + window -1/+1":dict(dedupe=True,after=1),
 "E D + column-normalize":dict(dedupe=True,after=1,normalize=True),
}
if __name__=="__main__":
    print(f"{'config':28s} {'dev ≤15 ≤30 ≤60 med':21s} | {'TEST ≤15 ≤30 ≤60 med':21s} | costs")
    for name,cfg in configs.items():
        t,c=run(**cfg)
        print(f"{name:28s} {fmt(align.evaluate(t,dev))} | {fmt(align.evaluate(t,test))} | {c}")
