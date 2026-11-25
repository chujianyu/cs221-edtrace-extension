"""Shared sentence normalization and pinned CPU NLI scoring for lecture metrics."""
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from .store import read_json, write_json, fingerprint

LABEL=r'^(?:Concept|Mechanism|Connection|Contrast|Trade-off|Example|Function|Outcome|Key idea|Benefit):\s*'

def note_text(text):return re.sub(LABEL,'',text,flags=re.I).strip()


def sentences(text):return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z])',note_text(text)) if s.strip()]


def ratio(values):return {'sum':float(sum(values)),'denominator':len(values),'value':float(np.mean(values)) if values else None}


def provenance(sid,evidence):
    row=evidence[sid]
    if row['kind']=='lecture':return {'L:'+cid for cid in row['caption_ids']}
    if row['kind']=='external':return {'E:'+sid.removeprefix('E:')}
    sid=row.get('code_source_id',sid)
    m=re.fullmatch(r'C:(\d+)-(\d+)',sid)
    return {'C:'+str(n) for n in range(int(m[1]),int(m[2])+1)} if m else set()


class NLI:
    def __init__(self,cache,out):
        import torch
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        self.torch=torch;torch.set_num_threads(4)
        paths=list((cache/'models--cross-encoder--nli-deberta-v3-small/snapshots').iterdir())
        self.path=next(p for p in paths if p.name=='fa2804872c3b4bd748f38c0185cc85775361e735')
        self.tokenizer=AutoTokenizer.from_pretrained(str(self.path),local_files_only=True)
        self.model=AutoModelForSequenceClassification.from_pretrained(str(self.path),local_files_only=True).eval()
        assert {i:v.lower() for i,v in self.model.config.id2label.items()}=={0:'contradiction',1:'entailment',2:'neutral'}
        self.device='cpu';self.model.to(self.device)
        self.out=out;self.cache=read_json(out/'nli-pairs.json') if (out/'nli-pairs.json').exists() else {}
        self.pairs={};self.window_cache={}
    def windows(self,text):
        if not text.strip():return []
        if text not in self.window_cache:
            tokens=self.tokenizer.encode(text,add_special_tokens=False)
            self.window_cache[text]=[self.tokenizer.decode(tokens[i:i+240],skip_special_tokens=True) for i in range(0,len(tokens),200)]
        return self.window_cache[text]
    def register(self,premise,hyp):
        if not premise.strip():return None
        if len(self.tokenizer.encode(hyp,add_special_tokens=False))>180:raise ValueError('Sentence exceeds explicit 180-token hypothesis limit')
        key=fingerprint([self.path.name,premise,hyp]);self.pairs[key]=(premise,hyp);return key
    def support(self,texts,hyp):
        chunks=list(dict.fromkeys(c for text in texts for c in self.windows(text)))
        if not chunks:return []
        # Same fixed lexical retrieval policy for all methods.
        mat=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True).fit_transform(chunks+[hyp])
        scores=(mat[-1]@mat[:-1].T).toarray()[0]
        indices=sorted(range(len(chunks)),key=lambda i:(-scores[i],i))[:3]
        return [self.register(chunks[i],hyp) for i in indices]
    def direct(self,premise,hyp):return [self.register(p,hyp) for p in self.windows(premise)]
    def run(self):
        pending=[(k,p) for k,p in self.pairs.items() if k not in self.cache]
        self.pair_counts={'total_unique_pairs':len(self.pairs),'inferred_this_invocation':len(pending),
                          'reused_pairs':len(self.pairs)-len(pending)}
        print(f'NLI: {len(self.pairs)} unique pairs; {len(pending)} uncached; device={self.device}',flush=True)
        for start in range(0,len(pending),16):
            batch=pending[start:start+16];pairs=[p for _,p in batch]
            encoded=self.tokenizer([p for p,h in pairs],[h for p,h in pairs],padding=True,truncation=False,return_tensors='pt')
            if encoded['input_ids'].shape[1]>512:raise ValueError('NLI window exceeds 512 tokens')
            try:
                with self.torch.inference_mode():scores=self.model(**{k:v.to(self.device) for k,v in encoded.items()}).logits.softmax(-1).cpu().tolist()
            except RuntimeError:
                if self.device=='cpu':raise
                self.device='cpu';self.model.to('cpu')
                with self.torch.inference_mode():scores=self.model(**encoded).logits.softmax(-1).tolist()
            for (key,(premise,hyp)),score in zip(batch,scores):self.cache[key]={'premise':premise,'hypothesis':hyp,'contradiction':score[0],'entailment':score[1],'neutral':score[2]}
            if start%256==0:
                print(f'NLI {min(start+16,len(pending))}/{len(pending)}',flush=True);write_json(self.out/'nli-pairs.json',self.cache)
        write_json(self.out/'nli-pairs.json',self.cache)
    def score(self,keys):return max((self.cache[k]['entailment'] for k in keys if k),default=0.0)
