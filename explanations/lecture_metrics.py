"""Five complete-lecture diagnostics with source-only references and sentence NLI."""
import argparse
import ast
import json
import subprocess
import sys
import time
from pathlib import Path
from .store import read_json,write_json,fingerprint

REFERENCE='''Extract independent essential facts ONLY from original supplied evidence, not candidate explanations.
Return {"facts":[{"text":"One independently testable fact.","sources":[0]}]}.
Use at most six concise facts, each under45 words. Source indices are integers into
evidence. Cover mechanisms, definitions, meaningful relationships and important assumptions;
prefer explanatory facts over isolated names/dates already visible in a heading; no vague teaching
advice, rendering descriptions or claims not established by the original material.'''

def reference_code(prepared,keys,topic):
    lines=prepared['source'].splitlines();original={}
    if not topic.get('generic'):
        for node in ast.parse(prepared['source']).body:
            if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in topic['code']:
                original[f'C:{node.lineno}-{node.end_lineno}']={'kind':'code','name':node.name,
                    'line_start':node.lineno,'line_end':node.end_lineno,'text':'\n'.join(lines[node.lineno-1:node.end_lineno])}
    if not original:
        numbers=[prepared['lines'][k]['line_number'] for k in keys];lo,hi=min(numbers),max(numbers)
        original={f'C:{lo}-{hi}':{'kind':'code','text':'\n'.join(lines[lo-1:hi]),'line_start':lo,'line_end':hi}}
    return original


def freeze_references(prepared,contexts,catalog,runner,out):
    from .local_lecture_library import TOPICS,topic_for,retrieve_passages
    from .local_teaching import checked_completion,decode_sources,validate_facts
    from sklearn.feature_extraction.text import TfidfVectorizer
    refs={k:[] for k in contexts};facts=[]
    for topic_id,topic in TOPICS.items():
        keys=[k for k in contexts if topic_for(contexts[k])==topic_id]
        if not keys:continue
        numbers=[prepared['lines'][k]['line_number'] for k in keys];lo,hi=min(numbers),max(numbers)
        original=reference_code(prepared,keys,topic)
        original.update({p['id']:p for p in retrieve_passages(prepared,set(prepared['captions']),topic,count=5)})
        # Same applicable external evidence independently of writer choices.
        from .expert_evidence import select_external
        section={'passages':[dict(p,id=s.removeprefix('E:')) for s,p in catalog.items() if p['kind']=='external']}
        for p in select_external(section,{'display':topic['title'],'code':'','scope':topic['code'],'neighbors':[]},max_words=180):original['E:'+p['id']]=p
        payload={'topic':topic['title'],'questions':topic['questions'],'evidence':[{'kind':p['kind'],'text':p['text']} for p in original.values()]}
        # Explicit bounded evidence windows, rather than silent tokenizer truncation.
        if not runner.fits(REFERENCE,payload,650):
            first=next(iter(original));bounded=original.pop(first)
            begin=bounded['line_start'];end=min(bounded['line_end'],begin+100)
            bounded.update(text='\n'.join(prepared['source'].splitlines()[begin-1:end]),line_end=end)
            original={f'C:{begin}-{end}':bounded,**original}
            payload['evidence'][0]['text']=bounded['text']
        if not runner.fits(REFERENCE,payload,650):raise ValueError('Reference evidence packet too large')
        extracted=checked_completion(runner,REFERENCE,payload,650,
            lambda v:validate_facts(decode_sources(v,original,'facts'),original))
        # Reference source text must match the actual bounded packet exactly.
        original[next(iter(original))]['text']=payload['evidence'][0]['text']
        for n,f in enumerate(extracted):
            f={**f,'id':topic_id+f':r{n}','originals':{sid:original[sid] for sid in f['sources']}}
            facts.append(f)
        if not extracted:continue
        matrix=TfidfVectorizer(ngram_range=(1,2),stop_words='english').fit_transform(
            [contexts[k]['display']+' '+' '.join(contexts[k].get('scope',[])) for k in keys]+[f['text'] for f in extracted])
        scores=(matrix[:len(keys)]@matrix[len(keys):].T).toarray()
        for i,k in enumerate(keys):
            ranked=sorted(range(len(extracted)),key=lambda j:(-scores[i,j],j))[:3]
            refs[k]=[facts[-len(extracted)+j] for j in ranked if scores[i,j]>0]
    write_json(out/'references.json',{'source_only':True,'prepared_hash':fingerprint(prepared),'model':getattr(runner,'identity',{}),'instruction_hash':fingerprint(REFERENCE),'references':refs,'facts':facts})
    return refs

def evaluate(finals,groups,contexts,catalog,model_path,out,seconds,runner_factory):
    from .local_teaching import Deadline
    from .local_pipeline import release
    out=Path(out);out.mkdir(parents=True,exist_ok=True);start=time.monotonic()
    prepared=read_json(out.parent/'inputs/prepared.json')
    evaluator_files=[Path(__file__),Path(__file__).with_name('semantic_scoring.py'),Path(__file__).with_name('added_value.py')]
    evaluator_identity={p.name:fingerprint(p.read_text()) for p in evaluator_files}
    for p in evaluator_files:
        dest=out/'evaluation_implementation'/p.name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes())
    write_json(out/'evaluator-identity.json',evaluator_identity)
    identity=fingerprint([prepared,contexts,{k:v for k,v in catalog.items() if v['kind'] in ('lecture','external')}])
    write_json(out/'request.json',{'finals':{k:str(v) for k,v in finals.items()},'source_identity':identity})
    if seconds<30:return {'coverage':{'evaluation':{'judged':0,'total':len(contexts)}},'status':'unavailable_time_budget'}
    try:
        path=out/'references.json'
        if path.exists() and read_json(path)['prepared_hash']!=fingerprint(prepared):raise ValueError('Reference source identity differs')
        if not path.exists():
            runner=runner_factory(model_path,out/'reference-calls',Deadline(max(1,seconds*.45)))
            try:freeze_references(prepared,contexts,catalog,runner,out)
            finally:release(runner)
        py=Path(__file__).parent/'.cache/metrics-venv/bin/python'
        command=[str(py),'-m','explanations.lecture_metrics','--score',str(out)]
        subprocess.run(command,check=True,timeout=max(1,seconds-(time.monotonic()-start)))
        return {'coverage':{'evaluation':{'judged':len(contexts),'total':len(contexts)}},'status':'complete','results':str(out/'metrics.json')}
    except (TimeoutError,subprocess.TimeoutExpired,subprocess.CalledProcessError,ValueError) as error:
        write_json(out/'incomplete.json',{'error':str(error),'remaining_seconds':seconds-(time.monotonic()-start)})
        return {'coverage':{'evaluation':{'judged':0,'total':len(contexts)}},'status':'incomplete','error':str(error)}

def atoms(row):
    if row['kind']=='lecture':return {'L:'+c for c in row['caption_ids']}
    if row['kind']=='external':return {'E:'+row['id']}
    if 'line_start' in row:return {'C:'+str(n) for n in range(row['line_start'],row['line_end']+1)}
    return set()

def score(out):
    from .semantic_scoring import NLI,sentences,ratio
    from .added_value import register,aggregate
    request=read_json(out/'request.json');reference=read_json(out/'references.json')['references']
    prepared=read_json(out.parent/'inputs/prepared.json');nli=NLI(Path(__file__).parent/'.cache/huggingface',out)
    jobs={};recalls={};availability={}
    for arm,path in request['finals'].items():
        path=Path(path);data=read_json(path/'inputs.json');cards=read_json(path/'explanations.json')['lines']
        assert set(cards)==set(reference)==set(data['contexts'])
        rows=[];recalls[arm]=[];availability[arm]=[]
        for key,card in cards.items():
            notes=[{'text':text,'claims':[{'text':s,'support_score':0.0} for s in sentences(text)]} for text in card['what']]
            rows.append({'line_id':key,'notes':notes})
            available=set()
            for sid in data['contexts'][key]['writer_source_ids']:
                original=data['evidence'][sid]
                if original.get('source_type')=='verified_code_fact':continue
                original=dict(original,id=sid.removeprefix('E:'));available.update(atoms(original))
            for fact in reference[key]:
                recalls[arm].append({'line_id':key,'fact_id':fact['id'],'pairs':nli.direct(' '.join(card['what']),fact['text'])})
                required=set().union(*(atoms(dict(r,id=s.removeprefix('E:'))) for s,r in fact['originals'].items()))
                availability[arm].append(bool(required) and required<=available)
        register(rows,data['contexts'],prepared['source'],nli);jobs[arm]=rows
    nli.run();metrics={}
    for arm,rows in jobs.items():
        novelty=aggregate(rows,nli)
        novelty['source_supported_novelty']=None  # This five-metric evaluator does not judge source support.
        for row in rows:
            for note in row['notes']:
                for claim in note['claims']:
                    claim['support_score']=None;claim['added_value']['supported_value']=None
        metrics[arm]={'Added value':novelty,'Essential-fact recall':ratio([nli.score(r['pairs']) for r in recalls[arm]]),
            'Evidence availability':ratio(availability[arm]),
            'Restatement diagnostic':{'value':novelty['restatement_fraction'],'denominator':novelty['denominator']}}
    result={'protocol':'sentence_nli_v2','targets':len(reference),'methods':metrics,
            'limits':['Uncalibrated natural-language NLI; code interpretation can be unreliable.',
                      'Novelty does not establish correctness; references are frozen source-only model extractions.',
                      'Reference coverage is limited to positively bound fact/target associations; evidence availability requires full provenance.',
                      'Token totals are saved separately by explicit method/stage ownership; evaluation is excluded.']}
    write_json(out/'metrics.json',result);write_json(out/'per-line.json',jobs);write_json(out/'recall-audit.json',recalls)
    arms=list(metrics);lines=['# Complete-lecture comparison','', '| Metric | '+' | '.join(arms)+' |','|---|'+'---:|'*len(arms)]
    for name in metrics[arms[0]]:
        lines.append('| '+name+' | '+' | '.join('N/A' if metrics[a][name]['value'] is None else f'{metrics[a][name]["value"]:.3f}' for a in arms)+' |')
    (out/'table.md').write_text('\n'.join(lines)+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--score',type=Path,required=True);a=p.parse_args();score(a.score)
if __name__=='__main__':main()
