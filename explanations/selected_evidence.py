"""Question-diverse, non-overlapping retrieval and bounded source-context completion."""
import numpy as np

def diverse_indices(passages,scores,count):
    scores=np.asarray(scores);chosen=[];covered=np.zeros(scores.shape[0]);used=set()
    while len(chosen)<min(count,len(passages)):
        remaining=[i for i,p in enumerate(passages) if i not in chosen and not used.intersection(p['caption_ids'])]
        if not remaining:break
        # Gain across all teaching questions, plus a small strongest-question tie-break.
        def gain(i):return float(np.maximum(scores[:,i]-covered,0).sum()+.05*scores[:,i].max())
        index=max(remaining,key=lambda i:(gain(i),-i));chosen.append(index)
        covered=np.maximum(covered,scores[:,index]);used.update(passages[index]['caption_ids'])
    return chosen

def expand_selected(prepared,selected,max_words=180):
    ids=list(prepared['captions']);result=set(selected)
    for cid in selected:
        i=ids.index(cid)
        for j in (i-1,i+1):
            if not 0<=j<len(ids):continue
            neighbor=ids[j]
            if abs(prepared['captions'][neighbor]['start']-prepared['captions'][cid]['start'])>30:continue
            if len((prepared['captions'][cid]['text']+' '+prepared['captions'][neighbor]['text']).split())<=max_words:result.add(neighbor)
    return result
