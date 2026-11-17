"""Archived batch-atomization evaluator; retained for historical reproducibility."""
import argparse
import json
from pathlib import Path
from ..atomic_backend import LocalModels, normalize_target_rows
from ..atomic_metrics import aggregate, citation_valid
from ..atomic_evaluate import (load_run, read_artifact, write_artifact, model_context,
                               build_inventory, build_references)
from ..store import fingerprint, read_json, write_json

CLAIM_INSTRUCTION = '''Split the supplied explanation bullets into atomic factual claims. Do not evaluate correctness. Preserve every factual assertion, negation and condition. Use a separate short complete sentence for each independently testable assertion. Example: "Updates Q; the comment has no execution effect" becomes TWO claims: "The line updates Q." and "The comment has no execution effect." Example: "The target is a sampled return, not a maximized Q value" becomes TWO claims with the same source_bullet. Remove Function/Concept/Outcome labels. Remove attribution framing such as "the professor says", retaining the claimed content. Each claim retains its original zero-based source_bullet. Return {"lines":{"exact line ID":{"code_claims":[{"source_bullet":0,"text":"..."}],"lecture_claims":[{"source_bullet":0,"text":"..."}]}}}. Include every original bullet and every assertion; do not copy multi-sentence or semicolon-separated bullets as one claim.'''

VERIFICATION_INSTRUCTION = '''For each claim ID, verify the claim about its specified source line using SOURCE and surrounding initialization/dependencies. Return only {"labels":{"v0":"supported","v1":"unknown"}}. Supported means the source establishes the entire claim under its stated conditions. Contradicted means source establishes the opposite. Unknown means support cannot be established, including missing helper implementations and invented observed values. Comments do not execute; definitions do not execute their bodies; display calls do not execute displayed formulas. Use only supported, contradicted, or unknown. Include every supplied ID exactly once. Do not rewrite claims.'''

def report_markdown(report):
    def fmt(x):
        return 'N/A' if x is None else f'{x:.4f}'
    rows = ['# Automatic atomic-fact evaluation', '',
            f"Status: **{report['status']}**. Evaluated {report['evaluated_lines']} / {report['requested_lines']} requested lines.", '',
            '| Metric | Fact-micro | Line-macro | Facts / claims |', '|---|---:|---:|---:|']
    for key, value in report['metrics'].items():
        rows.append(f"| {key.replace('_', ' ')} | {fmt(value['micro'])} | {fmt(value['macro'])} | {value['denominator']} |")
    rows.extend(['', f"Tokens per requested line: **{fmt(report['token_efficiency']['tokens_per_requested_line'])}**.",
                 '', 'Code claim labels: ' + json.dumps(report['code_claim_labels']), '',
                 'Scores are automatic evaluator estimates. Unknown code claims are counted as unsupported, not proven false.',
                 'Text-token counts use the frozen Qwen tokenizer; historical billed usage and hidden reasoning are unknown.',
                 'Full-transcript provenance recall measures evidence availability, not selective retrieval performance.'])
    if 'provenance' in report:
        rows += ['', '## Provenance', '', '```json', json.dumps(report['provenance'], indent=2), '```']
    return '\n'.join(rows) + '\n'

def validate_claims(answer, batch, outputs):
    rows = normalize_target_rows(answer.get('lines'),batch)
    for key,row in rows.items():
        if not isinstance(row,dict):
            raise ValueError('Claim row must be an object')
        for field,source in [('code_claims','what'),('lecture_claims','lecture')]:
            claims=row.get(field)
            if not isinstance(claims,list):
                raise ValueError('Missing claims list')
            indices=set()
            for claim in claims:
                if not isinstance(claim,dict):
                    raise ValueError('Claim must be an object')
                index=claim.get('source_bullet')
                if type(index) is not int or not 0<=index<len(outputs[key][source]):
                    raise ValueError('Invalid original bullet index')
                if not isinstance(claim.get('text'),str) or not claim['text'].strip():
                    raise ValueError('Empty claim')
                indices.add(index)
            if indices!=set(range(len(outputs[key][source]))):
                raise ValueError('At least one original bullet omitted')
    return rows

def evaluate_lines(models,prepared,targets,outputs,request_by_line,refs,inventory,output,batch_size):
    identity=fingerprint([fingerprint(refs),fingerprint(inventory),models.identity,CLAIM_INSTRUCTION,VERIFICATION_INSTRUCTION,
                          {k:outputs[k] for k in targets}])
    records={}
    directory=output/'lines'
    for key in targets:
        path=directory/(key.replace(':','_')+'.json')
        if path.exists():
            record=read_artifact(path)
            if record['evaluation_identity']!=identity:
                raise ValueError('Scored response/reference identity changed')
            if record['status']=='complete':records[key]=record

    def score(batch):
        try:
            if any(k not in refs['lines'] for k in batch):
                raise ValueError('Missing source-only reference')
            payload={'explanations':{k:{'what':outputs[k]['what'],
                         'lecture':[{'text':b['text']} for b in outputs[k]['lecture']]} for k in batch}}
            claims=validate_claims(models.json(CLAIM_INSTRUCTION,payload,max_tokens=max(1500,len(batch)*520)),batch,outputs)
            verify={};locations={}
            for key in batch:
                for index,claim in enumerate(claims[key]['code_claims']):
                    name='v'+str(len(verify))
                    verify[name]={'line_id':key,'line_code':prepared['lines'][key]['code'],'text':claim['text']}
                    locations[name]=(key,index)
            verified=models.json(VERIFICATION_INSTRUCTION,{'source_context':model_context(prepared,batch),'claims':verify},max_tokens=max(500,len(verify)*20)).get('labels')
            if not isinstance(verified,dict) or set(verified)!=set(verify) or any(v not in ('supported','contradicted','unknown') for v in verified.values()):
                raise ValueError('Source-verification labels mismatch')
            for name,label in verified.items():
                key,index=locations[name];claims[key]['code_claims'][index]['label']=label
            for key in batch:
                row=refs['lines'][key]; answer=outputs[key]
                code_premise=' '.join(answer['what'])
                lecture_premise=' '.join(b['text'] for b in answer['lecture'])
                code_scores=models.entail([(code_premise,f) for f in row['code_facts']])
                lecture_facts=[inventory['facts'][fid] for fid in row['lecture_fact_ids']]
                lecture_scores=models.entail([(lecture_premise,f['text']) for f in lecture_facts])
                h=claims[key]['lecture_claims']
                attribution_scores=models.entail([(answer['lecture'][c['source_bullet']]['quote'],c['text']) for c in h])
                record={'line_id':key,'status':'complete','evaluation_identity':identity,
                        'code_facts':[{'text':f,'score':s} for f,s in zip(row['code_facts'],code_scores)],
                        'lecture_facts':[{**f,'score':s,'available':set(f['caption_ids'])<=set(request_by_line[key]['allowed_caption_ids'])}
                                         for f,s in zip(lecture_facts,lecture_scores)],
                        'code_claims':claims[key]['code_claims'],
                        'lecture_claims':[{**c,'score':s,'citation_valid':citation_valid(answer['lecture'][c['source_bullet']],prepared['captions'])}
                                          for c,s in zip(h,attribution_scores)]}
                records[key]=record
                write_artifact(directory/(key.replace(':','_')+'.json'),record)
        except (ValueError,KeyError,TypeError) as exc:
            if len(batch)>1:
                half=len(batch)//2;score(batch[:half]);score(batch[half:])
            else:
                record={'line_id':batch[0],'status':'failed','evaluation_identity':identity,'error':str(exc)}
                records[batch[0]]=record;write_artifact(directory/(batch[0].replace(':','_')+'.json'),record)

    pending=[k for k in targets if k not in records]
    if hasattr(models,'prefetch'):
        atom_jobs=[];verify_jobs=[]
        for start in range(0,len(pending),batch_size):
            batch=pending[start:start+batch_size]
            payload={'explanations':{k:{'what':outputs[k]['what'],
                         'lecture':[{'text':b['text']} for b in outputs[k]['lecture']]} for k in batch}}
            atom_jobs.append((CLAIM_INSTRUCTION,payload,max(1500,len(batch)*520)))
        models.prefetch(atom_jobs)
        for start in range(0,len(pending),batch_size):
            batch=pending[start:start+batch_size]
            try:
                claims=validate_claims(models.json(*atom_jobs[start//batch_size][:2],max_tokens=atom_jobs[start//batch_size][2]),batch,outputs)
                verify={}
                for key in batch:
                    for claim in claims[key]['code_claims']:
                        verify['v'+str(len(verify))]={'line_id':key,'line_code':prepared['lines'][key]['code'],'text':claim['text']}
                job=(VERIFICATION_INSTRUCTION,{'source_context':model_context(prepared,batch),'claims':verify},max(500,len(verify)*20))
                models.request(*job);verify_jobs.append(job)
            except (ValueError,KeyError,TypeError):pass
        models.prefetch(verify_jobs)
    for start in range(0,len(pending),batch_size):
        score(pending[start:start+batch_size])
        print(f'Scored explanations: {len(records)}/{len(targets)} lines',flush=True)
    return [records[k] for k in targets]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--arm',default='C',choices=['A_adapted','B','C'])
    parser.add_argument('--cache',type=Path,default=Path('explanations/.cache/huggingface'))
    parser.add_argument('--batch-size',type=int,default=8)
    parser.add_argument('--limit',type=int);parser.add_argument('--start-line',type=int,default=0)
    parser.add_argument('--inventory-caption-limit',type=int,help='Smoke only; marks report incomplete')
    args=parser.parse_args()
    if args.batch_size<1 or (args.limit is not None and args.limit<1):parser.error('Counts must be positive')
    manifest,prepared,requests,outputs,request_by_line,responses=load_run(args.run,args.arm)
    targets=sorted([k for k in outputs if prepared['lines'][k]['line_number']>=args.start_line],key=lambda k:prepared['lines'][k]['line_number'])[:args.limit]
    if not targets:parser.error('No selected targets')
    models=LocalModels(args.cache,args.out)
    provenance={'run':str(args.run.resolve()),'manifest_hash':manifest['manifest_hash'],
                'source_hash':prepared['source_hash'],'transcript_hash':prepared['transcript_hash'],
                'response_hashes':{k:fingerprint(v) for k,v in responses.items()},
                'model_identity':models.identity,'arm':args.arm,'replicate':0,'target_ids':targets}
    configuration_path=args.out/'configuration.json'
    if configuration_path.exists() and read_json(configuration_path)!=provenance:
        raise ValueError('Output directory already bound to different inputs')
    write_json(configuration_path,provenance)
    control_pairs=[('The estimate moves toward the sampled return.','The estimate moves toward the sampled return.'),
                   ('The estimate moves toward the sampled return.','The estimate never changes.')]
    write_json(args.out/'nli_controls.json',{'pairs':control_pairs,'scores':models.entail(control_pairs)})
    inventory=build_inventory(models,prepared,args.out,args.inventory_caption_limit)
    refs=build_references(models,prepared,targets,inventory,args.out,args.batch_size)
    records=evaluate_lines(models,prepared,targets,outputs,request_by_line,refs,inventory,args.out,max(1,args.batch_size//2))
    token_counts=[]
    selected=set(targets)
    for request in requests:
        if not selected.intersection(request['target_ids']):continue
        token_counts.append({'request_id':request['id'],'targets':request['target_ids'],
                             'input':models.token_count((args.run/request['prompt_file']).read_text(encoding='utf-8')),
                             'output':models.token_count(json.dumps(responses[request['id']],ensure_ascii=False,separators=(',',':')))})
    report=aggregate(records,token_counts,targets)
    report['selection']={'full_run_target_count':len(outputs),'selected_target_count':len(targets),
                         'complete':set(targets)==set(outputs)}
    if inventory['status']!='complete' or refs['status']!='complete' or not report['selection']['complete']:report['status']='incomplete'
    report.update({'provenance':provenance,'inventory':{k:v for k,v in inventory.items() if k not in ('facts','rejected')},
                   'reference_fact_inventory_size':len(inventory['facts']),
                   'rejected_inventory_facts':len(inventory['rejected']),
                   'reference_identity':refs['identity'],
                   'token_count_scope':'whole selected group requests; partial smoke selections include context/output for other lines',
                   'tokenizer':models.identity['extractor']+'@'+models.identity['extractor_revision'],
                   'token_counts':token_counts})
    calls=[read_json(p) for p in (args.out/'model_calls').glob('*.json')]
    report['evaluation_usage']={'model_call_count':len(calls),'input_tokens':sum(c['input_tokens'] for c in calls),
                                'output_tokens':sum(c['output_tokens'] for c in calls),
                                'recorded_generation_seconds':sum(c['latency_seconds'] for c in calls)}
    write_json(args.out/'report.json',report)
    (args.out/'report.txt').write_text(report_markdown(report),encoding='utf-8')
    print(report_markdown(report).split('## Provenance')[0],flush=True)

if __name__ == "__main__":
    main()
