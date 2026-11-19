"""Independent, resumable Qwen explanation generation and pilot evaluation inputs.

Full mode always supplies every original caption. Selection, source validation,
metrics, and installation use the existing expert-note protocol.
"""
import argparse
import copy
import json
from pathlib import Path

from .qwen_grounding import parse_generation_json as parse_json
from .atomic_evaluate import read_artifact, write_artifact
from .code_context import relevant_context
from .expert_evidence import target_context, select_external
from .expert_notes import METHODS, verified_experiment
from .import_outputs import verified_run, import_response, validate_response
from .qwen_backend import configured_generator
from .store import fingerprint, read_json, write_json

BINDING='''GENERATION FORMAT:
Return only {"notes":[{"text":"Mechanism: A useful explanation.","caption_ids":["an actual supplied caption ID"]}]}.
Usually write 1-3 useful, concise notes; boilerplate needs only one short note.
Every note must contain text and caption_ids. Do not fill a quota with generic
benefits, caveats or comparisons. Verify the precise return/estimate, chosen action, conditions and update timing
against the supplied code and speech; never merge different algorithms.

CITATIONS FOR EACH NOTE:
- Lecture support: caption_ids contains 1-8 adjacent IDs actually supplied below.
  Prefer the actual nearby_speech text beside the target for the current point;
  use earlier/later supplied captions only for supported definitions/comparisons.
- Code support: caption_ids is [] and external_id is omitted. Explain what the
  algorithm/code establishes; don't invent observed results or lecture claims.
- Textbook/external support: caption_ids is [] and external_id is the EXACT id
  of a supplied external passage. Never invent external IDs or use outside knowledge.
Do not combine lecture and external sources in one note. Split distinct sources.
Do not output what, lecture, external, evidence_map, URLs, quote, timestamps,
request_id or source kind fields. Python builds these from the note's supplied IDs.
For displayed text, math, diagrams and section introductions, explain the IDEA,
not that code displays text, renders something, or calls a function.
No Function:/Outcome: notes for those targets. JSON only. No Markdown fences.
'''


def instructions():
    template=(Path(__file__).parent/'prompts/expert.template.txt').read_text()
    return template.split('For each line return:',1)[0].replace('Usually 3-5 short bullets, 100-180 words for conceptual lines;', 'Usually 1-3 concise notes for conceptual lines;')+'\n\n'+BINDING


def _plan(prepared,targets,methods):
    visible={k for k,r in prepared['lines'].items() if not r['hidden']}
    return {'protocol':'expert_notes_v1','methods':list(methods),'target_ids':targets,
        'scope':'complete' if set(targets)==visible else 'pilot','full_target_count':len(visible),
        'same_generator_required':True,'same_external_evidence':True,
        'primary_time_policy':'frozen alignment; supplements never replace primary',
        'generation_transport':'qwen-source-bound-v1; one target per request; full transcript retained',
        'common_grounding':'source-only revision after the method-specific draft; no evaluator references'}


def _export_run(prepared,run,method,plan,common,selections):
    run=Path(run);frozen=copy.deepcopy(prepared)
    frozen['groups']=[{'id':f'q{n:04d}','target_ids':[key],'kind':'single_target'} for n,key in enumerate(plan['target_ids'])]
    frozen.pop('artifact_id',None);frozen['artifact_id']=fingerprint(frozen)
    manifest={'schema_version':2,'protocol':'expert_notes_v1','run_id':f'{run.parent.name}.{method}',
        'method':method,'lecture':prepared['lecture'],'recording_id':prepared['recording_id'],
        'prepared_hash':frozen['artifact_id'],'plan_hash':fingerprint(plan),'arms':['C'],
        'generation_transport':'qwen-source-bound-v1','requests':{}}
    write_json(run/'prepared.json',frozen);write_json(run/'plan.json',plan)
    captions=prepared['captions']
    full_transcript='\n'.join(f"[{cid} @ {c['start']}s] {c['text']}" for cid,c in captions.items())
    for group in frozen['groups']:
        key=group['target_ids'][0];item=common[key];supplements=selections.get(key,[]) if method=='qwen_selected' else []
        allowed=set(captions) if method=='full' else set(item['context']['nearby_caption_ids'])|{cid for s in supplements for cid in s['caption_ids']}
        entry={'context':item['context'],'external':item['external'],'supplements':supplements,
            'allowed_caption_ids':[cid for cid in captions if cid in allowed]}
        rid=f'{run.parent.name}.{method}.{group["id"]}.r0';packet={'method':method,'targets':{key:entry}}
        evidence_file=f'evidence/{group["id"]}.json';write_artifact(run/evidence_file,packet)
        context=relevant_context(prepared['source'],[prepared['lines'][key]['line_number']],prepared['file'])
        # Redundant caption text/ID catalogs are omitted only from presentation,
        # never from the sealed evidence or available transcript.
        shown=copy.deepcopy(entry);shown.pop('allowed_caption_ids')
        for s in shown['supplements']:s.pop('captions',None)
        transcript=full_transcript if method=='full' else '\n'.join(
            f"[{cid} @ {captions[cid]['start']}s] {captions[cid]['text']}" for cid in captions if cid in allowed)
        prompt=instructions()+'\nMETHOD-SPECIFIC TRANSCRIPT EVIDENCE\n'+transcript
        prompt+='\nRELEVANT SOURCE CONTEXT\n'+context['text']
        prompt+='\nONE TARGET, PRIMARY CONTEXT, AND BOUNDED EXTERNAL EVIDENCE\n'+json.dumps({key:shown},ensure_ascii=False,separators=(',',':'))
        prompt+='\nFor '+key+', return only {\"notes\":[{\"text\":\"...\",\"caption_ids\":[]}]} with actual useful notes and supplied citation IDs. Read nearby_speech above for the current occurrence.'
        prompt+='\nFINAL LENGTH RULE: Return one note of at most 25 words for boilerplate. Otherwise return at most two notes, at most 100 words total. Stop after the closing JSON. Do not add alternatives, generic benefits or repetition.'
        prompt_file=f'prompts/{group["id"]}.r0.txt';(run/prompt_file).parent.mkdir(parents=True,exist_ok=True);(run/prompt_file).write_text(prompt)
        request={'id':rid,'arm':'C','replicate':0,'group_id':group['id'],'target_ids':[key],
            'protocol':'expert_notes_v1','prompt_file':prompt_file,'request_hash':fingerprint(prompt),
            'evidence_file':evidence_file,'evidence_hash':read_artifact(run/evidence_file)['artifact_hash'],
            'allowed_caption_ids':entry['allowed_caption_ids'],'window_ids':item['context']['nearby_caption_ids'],
            'line_evidence':{key:entry},'context_line_numbers':context['line_numbers']}
        manifest['requests'][rid]=request
        write_json(run/f'response-templates/{group["id"]}.r0.json',{'request_id':rid,'lines':{key:{'what':['REPLACE_WITH_EXPERT_NOTES']}}})
    manifest['manifest_hash']=fingerprint(manifest);write_json(run/'manifest.json',manifest)
    (run/'returned').mkdir(exist_ok=True)
    return manifest


def export_pilot(source,directory):
    source=Path(source);directory=Path(directory)
    if directory.exists():raise ValueError('Use a new experiment directory')
    original=verified_experiment(source);shared=read_artifact(source/'shared_evidence.json')
    _,prepared=verified_run(source/'full');targets=original['plan']['target_ids']
    plan=_plan(prepared,targets,METHODS);directory.mkdir(parents=True)
    for name in ('book_section.json','web_sources.json'):
        if (source/name).exists():write_artifact(directory/name,read_artifact(source/name))
    write_artifact(directory/'shared_evidence.json',shared)
    for method in METHODS:_export_run(prepared,directory/method,method,plan,shared['targets'],shared['selections'])
    write_artifact(directory/'experiment.json',{'protocol':'expert_notes_v1','plan':plan,
        'template_hash':fingerprint(instructions()),'selector_identity':original['selector_identity'],
        'section_hash':original.get('section_hash'),'web_hash':original.get('web_hash'),
        'selection_usage':original['selection_usage'],
        'shared_evidence_hash':read_artifact(directory/'shared_evidence.json')['artifact_hash'],
        'selection_reused_from':str(source),'generation_transport':'qwen-source-bound-v1'})
    verified_experiment(directory)
    return plan


def export_full(prepared,run,section,web=None):
    run=Path(run)
    if run.exists():raise ValueError('Use a new generation directory')
    targets=[k for k,r in prepared['lines'].items() if not r['hidden']]
    common={key:{'context':target_context(prepared,key)} for key in targets}
    for item in common.values():item['external']=select_external(section,item['context'])+select_external(web,item['context'],max_words=180)
    plan=_plan(prepared,targets,['full'])
    _export_run(prepared,run,'full',plan,common,{})
    if section:write_artifact(run/'book_section.json',section)
    return plan


def bind_response(value,request,prepared,execution):
    key=request['target_ids'][0]
    if not isinstance(value,dict):raise ValueError('Expected one JSON entry')
    if 'notes' in value:
        notes=value['notes']
        if not isinstance(notes,list) or not notes:raise ValueError('notes must be a nonempty array')
        compiled={'what':[],'lecture':[],'external':[],'evidence_map':[]}
        nearby=set(request['line_evidence'][key]['context']['nearby_caption_ids'])
        sources={p['id']:p for p in request['line_evidence'][key]['external']}
        for n,note in enumerate(notes):
            if not isinstance(note,dict) or set(note)-{'text','caption_ids','external_id'}:
                raise ValueError('Each note uses only text, caption_ids, and optional external_id')
            text=note.get('text');ids=note.get('caption_ids');sid=note.get('external_id')
            if not isinstance(text,str) or not text.strip() or not isinstance(ids,list):
                raise ValueError('Each note needs nonempty text and a caption_ids array')
            if ids and sid is not None:raise ValueError('Split lecture and external support into separate notes')
            if ids:
                ref={'kind':'lecture','index':len(compiled['lecture'])}
                compiled['lecture'].append({'text':text,'caption_ids':ids,
                    'role':'primary' if all(isinstance(c,str) and c in nearby for c in ids) else 'background'})
            elif sid is not None:
                if not isinstance(sid,str) or sid not in sources:raise ValueError('Unknown external_id; use only the exact supplied IDs')
                if not text.lstrip().startswith(('[Textbook','[External')):
                    text=('[Textbook] ' if sources[sid].get('section') else '[External] ')+text
                ref={'kind':'external','index':len(compiled['external'])}
                compiled['external'].append({'text':text,'source_id':sid})
            else:ref={'kind':'code'}
            compiled['what'].append(text);compiled['evidence_map'].append({'note':n,'sources':[ref]})
        value=compiled
    if 'lines' in value:
        if set(value['lines'])!={key}:raise ValueError('Wrong target coverage')
        entry=copy.deepcopy(value['lines'][key])
    else:entry=copy.deepcopy(value)
    evidence=request['line_evidence'][key];captions=prepared['captions'];order=list(captions)
    for bullet in entry.get('lecture',[]):
        ids=bullet.get('caption_ids');allowed=set(evidence['allowed_caption_ids'])
        if not isinstance(ids,list) or not ids or any(not isinstance(c,str) or c not in captions or c not in allowed for c in ids):
            raise ValueError('Unknown or unavailable lecture caption IDs')
        pos=[order.index(c) for c in ids]
        if len(set(ids))!=len(ids) or pos!=sorted(pos):raise ValueError('Caption IDs must be unique and ordered')
        span=order[pos[0]:pos[-1]+1]
        if len(span)>8 or not set(span)<=allowed:raise ValueError('Cite a short contiguous supplied caption span')
        if bullet.get('role')=='primary' and not set(span)<=set(evidence['context']['nearby_caption_ids']):
            raise ValueError('Primary citation is outside aligned nearby speech')
        if span!=ids:bullet['extracted_caption_ids']=ids
        bullet['caption_ids']=span;bullet['t']=captions[span[0]]['start']
        bullet['quote']=' '.join(captions[c]['text'] for c in span)
    external={p['id']:p for p in evidence['external']}
    entry.setdefault('external',[])
    for bullet in entry['external']:
        sid=bullet.get('source_id')
        if not isinstance(sid,str) or sid not in external:raise ValueError('Unknown external source ID')
        bullet['quote']=external[sid]['text']
    entry['support_state']='lecture_supported' if entry.get('lecture') else 'code_only'
    return {'request_id':request['id'],'execution':execution,'lines':{key:entry}}


def reuse_references(source_refs,source_experiment,directory,output):
    old=verified_experiment(source_experiment);new=verified_experiment(directory)
    refs=read_artifact(Path(source_refs)/'references.json')
    if refs['experiment_hash']!=old['artifact_hash'] or refs['status']!='complete':raise ValueError('Original reference identity mismatch')
    _,prepared=verified_run(Path(directory)/'full')
    if any(refs[k]!=prepared[k] for k in ('source_hash','transcript_hash')):raise ValueError('Reference source changed')
    if refs['target_ids']!=new['plan']['target_ids']:raise ValueError('Reference targets changed')
    if any(old.get(k)!=new.get(k) for k in ('section_hash','web_hash')):raise ValueError('External reference source changed')
    reused={**refs,'experiment_hash':new['artifact_hash'],
        'identity':fingerprint([refs['identity'],new['artifact_hash'],'identical-source-reference-reuse-v1']),
        'reference_reuse':{'original_reference_hash':refs['artifact_hash'],'original_experiment_hash':old['artifact_hash'],
            'reason':'Identical original source, transcript, external section and targets; only generator and request transport changed. No generated answers used.'}}
    destination=Path(output)/'references.json'
    if destination.exists():
        existing=read_artifact(destination)
        if {k:v for k,v in existing.items() if k!='artifact_hash'}!={k:v for k,v in reused.items() if k!='artifact_hash'}:
            raise ValueError('Reference output exists with different inputs; use a new directory')
        return existing
    write_artifact(destination,reused)
    return read_artifact(Path(output)/'references.json')


def generate_run(run,backend,max_tokens=2000,rounds=4):
    from .qwen_grounding import evidence_catalog, grounding_prompt, compile_grounded
    run=Path(run);manifest,prepared=verified_run(run)
    identity={'manifest':manifest['manifest_hash'],'backend':backend.identity,'max_tokens':max_tokens,'draft_max_tokens':min(512,max_tokens),
        'implementation':fingerprint(Path(__file__).read_text()),
        'grounding_implementation':fingerprint((Path(__file__).parent/'qwen_grounding.py').read_text()),
        'stages':['method-specific draft','common source-grounded revision']}
    pin=run.parent/'generator.json' if (run.parent/'experiment.json').exists() else run/'generator.json'
    common={k:v for k,v in identity.items() if k!='manifest'}
    if pin.exists() and read_json(pin)!=common:raise ValueError('Experiment backend/common generation settings differ from their pin')
    write_json(pin,common)
    config=run/'generation.json'
    if config.exists() and read_json(config)!=identity:raise ValueError('Generation settings changed; use a new run')
    write_json(config,identity)
    pending=[];cursor={}
    for request in manifest['requests'].values():
        rid=request['id'];validated=run/'validated'/f'{rid}.json'
        returned=run/'returned'/f"{request['group_id']}.r0.json";receipt=run/'generation-receipts'/f'{rid}.json'
        if not validated.exists() and returned.exists() and receipt.exists():
            response=read_json(returned);verified_generation_usage(run,request,response)
            if validate_response(response,request,prepared):raise ValueError('Recovery response changed')
            import_response(run,response)
        if validated.exists():
            response=read_json(validated)
            if validate_response(response,request,prepared):raise ValueError('Saved validated response changed')
            verified_generation_usage(run,request,response);continue
        attempts=list((run/'attempts').glob(rid+'.*.json'))
        cursor[rid]=1+max((int(p.stem.rsplit('.',1)[1]) for p in attempts),default=-1)
        pending.append(request)
    if hasattr(backend,'request'):
        for request in pending:backend.request({'prompt':(run/request['prompt_file']).read_text(),'max_tokens':identity['draft_max_tokens'],'stage':'draft'})
    initial_count=len(manifest['requests'])-len(pending)
    for _ in range(rounds):
        if not pending:break
        jobs=[];previous_by_id={}
        for request in pending:
            attempt=cursor[request['id']];prompt=(run/request['prompt_file']).read_text();previous=None
            if attempt:previous=read_json(run/'attempts'/f"{request['id']}.{attempt-1}.json")
            previous_by_id[request['id']]=previous
            if previous and previous.get('failure_stage')=='draft':
                prompt+=f'\nRETRY ATTEMPT {attempt}: Return valid notes JSON. Errors: '+json.dumps(previous['errors'])
            jobs.append({'prompt':prompt,'max_tokens':identity['draft_max_tokens'],'stage':'draft'})
        remaining=[]
        for request,draft_call in zip(pending,backend.generate(jobs)):
            attempt=cursor[request['id']];errors=[];response=None;failure_stage='draft';calls=[draft_call];last_call=draft_call
            execution={k:backend.identity[k] for k in ('model','model_snapshot','temperature','top_p','seed') if k in backend.identity}
            execution.update(backend=backend.identity['backend'],backend_identity=fingerprint(backend.identity),pipeline_identity=fingerprint(common),
                             generation_stages='draft + source-grounded revision')
            try:
                _check_generation_call(draft_call,backend.identity,allow_partial=True)
                # A bounded private draft is not student-facing evidence or a final
                # response. The source-grounded revision must finish valid JSON.
                try:value=parse_json(draft_call['response'])
                except ValueError:value={}
                drafts=[n.get('text','') for n in value['notes'] if isinstance(n,dict)] if isinstance(value.get('notes'),list) else value.get('what')
                if not isinstance(drafts,list) or not drafts or any(not isinstance(t,str) or not t.strip() for t in drafts):
                    drafts=[draft_call['response']]
                failure_stage='ground';catalog=evidence_catalog(prepared,request,drafts)
                previous=previous_by_id[request['id']]
                prompt=grounding_prompt(prepared,request,catalog,drafts,previous['errors'] if previous else None,attempt)
                grounding_file=f"grounding-evidence/{request['id']}.{attempt}.json"
                write_artifact(run/grounding_file,{'request_id':request['id'],'attempt':attempt,
                    'draft_call_hash':fingerprint(draft_call),'catalog':catalog,'prompt_hash':fingerprint(prompt),
                    'source_hash':prepared['source_hash'],'transcript_hash':prepared['transcript_hash']})
                ground_call=next(iter(backend.generate([{'prompt':prompt,'max_tokens':max_tokens,'stage':'ground'}])))
                calls.append(ground_call);last_call=ground_call;_check_generation_call(ground_call,backend.identity)
                response=compile_grounded(parse_json(ground_call['response']),catalog,request,prepared,execution)
                errors=validate_response(response,request,prepared)
            except (ValueError,TypeError,KeyError,AttributeError) as error:errors=[str(error)]
            hashes=[]
            for call in calls:
                digest=fingerprint(call);write_json(run/'generation-calls'/f'{digest}.json',call);hashes.append(digest)
            write_json(run/'attempts'/f"{request['id']}.{attempt}.json",{'errors':errors,'failure_stage':failure_stage,
                'raw_response':last_call['response'],'call_hashes':hashes})
            cursor[request['id']]+=1
            if errors:
                if response is not None:import_response(run,response)
                remaining.append(request)
            else:
                attempts=sorted((run/'attempts').glob(request['id']+'.*.json'),key=lambda p:int(p.stem.rsplit('.',1)[1]))
                all_hashes=list(dict.fromkeys(h for p in attempts for h in read_json(p)['call_hashes']))
                all_calls=[read_json(run/'generation-calls'/f'{h}.json') for h in all_hashes]
                write_json(run/'returned'/f"{request['group_id']}.r0.json",response)
                write_artifact(run/'generation-receipts'/f"{request['id']}.json",{'request_id':request['id'],
                    'response_hash':fingerprint(response),'configuration_hash':fingerprint(identity),'call_hashes':all_hashes,
                    'input_tokens':sum(c['input_tokens'] for c in all_calls),'output_tokens':sum(c['output_tokens'] for c in all_calls),
                    'attempts':len(attempts),'stages':identity['stages'],
                    'grounding':{'path':grounding_file,'artifact_hash':read_artifact(run/grounding_file)['artifact_hash'],
                        'attempt':attempt,'accepted_call_hash':fingerprint(last_call)},
                    'token_basis':'verified draft + grounding calls and retries; cached prefixes count as logical input'})
                verified_generation_usage(run,request,response);import_response(run,response);initial_count+=1
            print(f"{manifest['method']}: {initial_count}/{len(manifest['requests'])} validated; attempt {attempt+1}; {request['target_ids'][0]}"+(' RETRY '+ '; '.join(errors)[:180] if errors else ''),flush=True)
        pending=remaining
    if pending:raise ValueError(f'{len(pending)} generation targets remain invalid; existing extension preserved; resume to advance bounded retries')
    return len(manifest['requests'])


def _check_generation_call(call,identity,allow_partial=False):
    if call.get('finish_reason') not in (('stop','length') if allow_partial else ('stop',)):raise ValueError('Generation did not finish normally; output may be truncated')
    if call.get('identity')!=identity:raise ValueError('Generation call backend differs from pinned identity')
    if any(type(call.get(f)) is not int or call[f]<0 for f in ('input_tokens','output_tokens')):
        raise ValueError('Generation call has missing/invalid usage')


def verified_generation_usage(run,request,response):
    run=Path(run)
    if not (run/'generation.json').exists():return None
    receipt=read_artifact(run/'generation-receipts'/f"{request['id']}.json")
    config=read_json(run/'generation.json')
    if receipt['response_hash']!=fingerprint(response) or receipt['configuration_hash']!=fingerprint(config):raise ValueError('Generation receipt identity mismatch')
    calls=[]
    for digest in receipt['call_hashes']:
        call=read_json(run/'generation-calls'/f'{digest}.json')
        if fingerprint(call)!=digest or call['identity']!=config['backend']:raise ValueError('Raw generation call changed')
        calls.append(call)
    for field in ('input_tokens','output_tokens'):
        if not calls or any(type(c[field]) is not int or c[field]<0 for c in calls) or sum(c[field] for c in calls)!=receipt[field]:raise ValueError('Actual generation usage mismatch')
    common={k:v for k,v in config.items() if k!='manifest'}
    pin=run.parent/'generator.json' if (run.parent/'experiment.json').exists() else run/'generator.json'
    if not pin.exists() or read_json(pin)!=common:raise ValueError('Pinned common generation settings changed')
    _verify_grounding(run,request,response,receipt,{fingerprint(c):c for c in calls})
    return {'request_id':request['id'],'input':receipt['input_tokens'],'output':receipt['output_tokens']}


def _verify_grounding(run,request,response,receipt,calls):
    info=receipt.get('grounding')
    if not isinstance(info,dict):raise ValueError('Accepted grounding catalog missing from generation receipt')
    path=run/info['path']
    if not path.resolve().is_relative_to(run.resolve()):raise ValueError('Grounding artifact path escapes run')
    evidence=read_artifact(path)
    if (evidence['artifact_hash']!=info['artifact_hash'] or evidence['request_id']!=request['id']
        or evidence['attempt']!=info['attempt']):raise ValueError('Accepted grounding artifact identity changed')
    prepared=read_json(run/'prepared.json');key=request['target_ids'][0]
    if any(evidence[k]!=prepared[k] for k in ('source_hash','transcript_hash')):raise ValueError('Grounding source identity changed')
    catalog=evidence['catalog'];supplied=request['line_evidence'][key]
    external={p['id']:p for p in supplied['external']}
    for n,source in enumerate(catalog):
        if source['kind']=='code':
            if n!=0:raise ValueError('Unexpected code source in catalog')
        elif source['kind']=='lecture':
            ids=source['caption_ids']
            if not ids or not set(ids)<=set(supplied['allowed_caption_ids']):raise ValueError('Grounding caption not supplied')
            if source['text']!=' '.join(prepared['captions'][cid]['text'] for cid in ids):raise ValueError('Grounding caption text changed')
        elif source['kind']=='external':
            if source['source_id'] not in external or source['text']!=external[source['source_id']]['text']:
                raise ValueError('Grounding external source changed')
        else:raise ValueError('Unknown grounding source kind')
    if evidence['draft_call_hash'] not in calls or info['accepted_call_hash'] not in calls:raise ValueError('Grounding calls missing from usage receipt')
    call=calls[info['accepted_call_hash']]
    if fingerprint(call['prompt'])!=evidence['prompt_hash']:raise ValueError('Accepted grounding prompt changed')
    payload,_=json.JSONDecoder().raw_decode(call['prompt'].split('\nINPUT\n',1)[1])
    if payload['SOURCES']!=[{'source_index':n,**source} for n,source in enumerate(catalog)]:raise ValueError('Model did not receive accepted grounding catalog')
    if payload['target']['line_id']!=key or payload['target']['primary_time']!=prepared['lines'][key]['anchor']:
        raise ValueError('Grounding target occurrence changed')
    from .qwen_grounding import compile_grounded
    compiled=compile_grounded(parse_json(call['response']),catalog,request,prepared,response['execution'])
    if fingerprint(compiled)!=receipt['response_hash']:raise ValueError('Final notes differ from accepted grounded revision')
    return catalog


def verified_grounding_catalog(run,request,response):
    run=Path(run)
    if verified_generation_usage(run,request,response) is None:return None
    receipt=read_artifact(run/'generation-receipts'/f"{request['id']}.json")
    return read_artifact(run/receipt['grounding']['path'])['catalog']


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    e=sub.add_parser('export-pilot');e.add_argument('--source',type=Path,required=True);e.add_argument('--directory',type=Path,required=True)
    e=sub.add_parser('export-full');e.add_argument('--source',type=Path,required=True);e.add_argument('--run',type=Path,required=True)
    g=sub.add_parser('generate');g.add_argument('--run',type=Path,required=True);g.add_argument('--cache',type=Path,default=Path('explanations/.cache/huggingface'));g.add_argument('--calls',type=Path,required=True);g.add_argument('--max-tokens',type=int,default=2000);g.add_argument('--batch-size',type=int,default=1);g.add_argument('--rounds',type=int,default=4)
    r=sub.add_parser('reuse-references');r.add_argument('--source-references',type=Path,required=True);r.add_argument('--source-experiment',type=Path,required=True);r.add_argument('--directory',type=Path,required=True);r.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='export-pilot':export_pilot(args.source,args.directory)
    elif args.command=='export-full':
        verified_experiment(args.source);_,p=verified_run(args.source/'full')
        section=read_artifact(args.source/'book_section.json') if (args.source/'book_section.json').exists() else None
        web=read_artifact(args.source/'web_sources.json') if (args.source/'web_sources.json').exists() else None
        export_full(p,args.run,section,web)
    elif args.command=='reuse-references':reuse_references(args.source_references,args.source_experiment,args.directory,args.out)
    else:
        backend=configured_generator(args.cache,args.calls,args.batch_size)
        try:generate_run(args.run,backend,args.max_tokens,args.rounds)
        finally:backend.close()


if __name__=='__main__':main()
