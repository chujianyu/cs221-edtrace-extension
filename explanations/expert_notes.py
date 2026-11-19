"""Expert-notes experiments: full transcript versus retrieve-then-Qwen selection."""
import argparse
import json
from pathlib import Path

from .atomic_evaluate import read_artifact, write_artifact
from .code_context import relevant_context
from .expert_evidence import SELECT, target_context, retrieve_candidates, select_after_retrieval, select_external, selection_payload
from .import_outputs import verified_run, import_response, validate_response
from .prepare import prepare
from .store import fingerprint, read_json, write_json

METHODS=('full','qwen_selected')
PILOT_LINES=(34,35,36,538,569,574,577,582,586,644,669,702)


def export_pair(prepared, directory, selector, section=None, target_ids=None, web_sources=None):
    directory=Path(directory)
    if directory.exists():raise ValueError('Use a new experiment directory')
    visible={k for k,r in prepared['lines'].items() if not r['hidden']}
    targets=sorted(target_ids or visible,key=lambda k:prepared['lines'][k]['line_number'])
    if not targets or len(set(targets))!=len(targets) or not set(targets)<=visible:raise ValueError('Invalid target set')
    if section and (section.get('status')!='complete' or section.get('kind')!='book_section'):
        raise ValueError('External input must be one verified, sealed book section')
    if web_sources and (web_sources.get('status')!='complete' or web_sources.get('kind')!='web_passages'):
        raise ValueError('Web evidence must be a sealed verified-passage package')
    common={};selections={};jobs=[]
    selector.__dict__['_expert_selection_paths']=set()
    for key in targets:
        context=target_context(prepared,key)
        candidates=retrieve_candidates(prepared,context)
        common[key]={'context':context,'external':select_external(section,context)+select_external(web_sources,context,max_words=180),'candidates':candidates}
        jobs.append((key,context,candidates))
    # All retrieval is complete before Qwen is applied. No full transcript is sent.
    if hasattr(selector,'request') and 'model' in selector.__dict__:
        selector.prefetch([(SELECT,selection_payload(c,spans),700) for _,c,spans in jobs if spans])
    for key,context,candidates in jobs:selections[key]=select_after_retrieval(selector,context,candidates)
    directory.mkdir(parents=True)
    if section:write_artifact(directory/'book_section.json',section)
    if web_sources:write_artifact(directory/'web_sources.json',web_sources)
    write_artifact(directory/'shared_evidence.json',{'targets':common,'selections':selections,
        'source_hash':prepared['source_hash'],'transcript_hash':prepared['transcript_hash'],
        'section_hash':section.get('artifact_hash') if section else None,
        'web_hash':web_sources.get('artifact_hash') if web_sources else None})
    plan={'protocol':'expert_notes_v1','methods':list(METHODS),'target_ids':targets,
          'scope':'complete' if set(targets)==visible else 'pilot','full_target_count':len(visible),
          'same_generator_required':True,'same_external_evidence':True,
          'primary_time_policy':'frozen alignment; supplements never replace primary'}
    template=(Path(__file__).parent/'prompts/expert.template.txt').read_text()
    frozen={**prepared};frozen.pop('artifact_id',None);frozen['artifact_id']=fingerprint(frozen)
    for method in METHODS:
        run=directory/method
        manifest={'schema_version':2,'protocol':'expert_notes_v1','run_id':f'{directory.name}.{method}',
                  'method':method,'lecture':prepared['lecture'],'recording_id':prepared['recording_id'],
                  'prepared_hash':frozen['artifact_id'],'plan_hash':fingerprint(plan),'arms':['C'],'requests':{}}
        write_json(run/'prepared.json',frozen);write_json(run/'plan.json',plan)
        for group in prepared['groups']:
            keys=[k for k in group['target_ids'] if k in targets]
            if not keys:continue
            gid=group['id'];rid=f'{directory.name}.{method}.{gid}.r0'
            context=relevant_context(prepared['source'],[prepared['lines'][k]['line_number'] for k in keys],prepared['file'])
            entries={}
            for key in keys:
                item=common[key];supplements=selections[key] if method=='qwen_selected' else []
                allowed=list(prepared['captions']) if method=='full' else [cid for cid in prepared['captions'] if cid in set(item['context']['nearby_caption_ids'])|{cid for s in supplements for cid in s['caption_ids']}]
                entries[key]={'context':item['context'],'external':item['external'],
                              'supplements':supplements,'allowed_caption_ids':allowed}
            packet={'method':method,'targets':entries}
            evidence_file=f'evidence/{gid}.json';write_artifact(run/evidence_file,packet)
            transcript='\n'.join(f"[{cid} @ {c['start']}s] {c['text']}" for cid,c in prepared['captions'].items()) if method=='full' else 'Use mandatory nearby speech and selected supplementary spans in the target packet. No full transcript is supplied.'
            if method=='qwen_selected':
                for entry in entries.values():
                    entry['supplements']=[{**s,'captions':{cid:prepared['captions'][cid] for cid in s['caption_ids']}} for s in entry['supplements']]
            prompt=template
            for marker,value in {'REQUEST_ID':rid,'CODE_CONTEXT':context['text'],'TRANSCRIPT':transcript,
                                 'PACKET':json.dumps(packet,ensure_ascii=False)}.items():
                prompt=prompt.replace('{{'+marker+'}}',value)
            # Seal the exact packet that was supplied, including original caption text.
            write_artifact(run/evidence_file,packet)
            prompt_file=f'prompts/{gid}.r0.txt';(run/prompt_file).parent.mkdir(parents=True,exist_ok=True)
            (run/prompt_file).write_text(prompt)
            request={'id':rid,'arm':'C','replicate':0,'group_id':gid,'target_ids':keys,
                'protocol':'expert_notes_v1','prompt_file':prompt_file,'request_hash':fingerprint(prompt),
                'evidence_file':evidence_file,'evidence_hash':read_artifact(run/evidence_file)['artifact_hash'],
                'allowed_caption_ids':[cid for cid in prepared['captions'] if any(cid in e['allowed_caption_ids'] for e in entries.values())],
                'window_ids':list(dict.fromkeys(cid for e in entries.values() for cid in e['context']['nearby_caption_ids'])),
                'line_evidence':entries,'context_line_numbers':context['line_numbers']}
            manifest['requests'][rid]=request
            write_json(run/f'response-templates/{gid}.r0.json',{'request_id':rid,'execution':{'model':None,'temperature':None},
                'lines':{key:{'what':['REPLACE_WITH_EXPERT_NOTES'],'lecture':[],'external':[],
                    'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}],'support_state':'code_only'} for key in keys}})
            (run/'returned').mkdir(exist_ok=True)
        manifest['manifest_hash']=fingerprint(manifest);write_json(run/'manifest.json',manifest)
    selector_identity=getattr(selector,'identity',{})
    if not isinstance(selector_identity,dict):selector_identity={'backend':'test/mock'}
    write_artifact(directory/'experiment.json',{'protocol':'expert_notes_v1','plan':plan,
        'template_hash':fingerprint(template),'selector_identity':selector_identity,
        'section_hash':section.get('artifact_hash') if section else None,
        'web_hash':web_sources.get('artifact_hash') if web_sources else None,
        'selection_usage':selection_usage(selector),
        'shared_evidence_hash':read_artifact(directory/'shared_evidence.json')['artifact_hash']})
    instructions=['Expert-notes pilot: full versus retrieve -> Qwen -> generate','',
        'Use the SAME generator/model/settings for both methods; a fresh conversation per prompt.',
        'Paste each entire prompts/*.txt file. Save returned JSON under the matching returned/ filename.',
        'Keep exact request IDs and every target key; evidence_map covers every what bullet.','']
    for method in METHODS:
        m=read_json(directory/method/'manifest.json')
        for r in m['requests'].values():
            instructions.append(f"{method}/{r['prompt_file']} -> {method}/returned/{Path(r['prompt_file']).with_suffix('.json').name} ({len(r['target_ids'])} targets)")
    instructions+=['','Import: python -m explanations.expert_notes import EXPERIMENT RETURN.json',
        'Status: python -m explanations.expert_notes status EXPERIMENT',
        '',f'PAIR={directory}',
        'REFS=explanations/output/expert-pilot-references-v1',
        'RESULTS=explanations/output/expert-pilot-metrics-v1',
        'PY=explanations/.cache/metrics-venv/bin/python',
        'After both methods are complete:',
        '"$PY" -m explanations.expert_evaluate freeze-references --directory "$PAIR" --out "$REFS"',
        '"$PY" -m explanations.expert_evaluate evaluate --directory "$PAIR" --references "$REFS" --out "$RESULTS"',
        '"$PY" -m explanations.expert_evaluate table --directory "$PAIR" --results "$RESULTS" --out "$RESULTS/table.tex"',
        '', 'Use fresh output directories if code or inputs change. Repeating unchanged commands resumes caches.',
        'Pilot scores are explicitly partial; they never replace the complete RL table or deployed extension.',
        'Only after an approved pilot: export a new experiment with --all, collect BOTH full return sets,',
        'then evaluate and use table --update-document to publish definitions and Section 4.',
        'The one maintained workflow guide is explanations/README.md.']
    (directory/'START.md').write_text('\n'.join(instructions)+'\n')
    return plan


def verified_experiment(directory):
    directory=Path(directory);spec=read_artifact(directory/'experiment.json')
    shared=read_artifact(directory/'shared_evidence.json')
    if shared['artifact_hash']!=spec['shared_evidence_hash']:raise ValueError('Shared evidence changed')
    if spec.get('section_hash') and read_artifact(directory/'book_section.json')['artifact_hash']!=spec['section_hash']:
        raise ValueError('External section changed')
    if spec.get('web_hash') and read_artifact(directory/'web_sources.json')['artifact_hash']!=spec['web_hash']:
        raise ValueError('Frozen web evidence changed')
    for method in METHODS:
        manifest,prepared=verified_run(directory/method)
        if manifest.get('protocol')!='expert_notes_v1' or manifest.get('method')!=method:raise ValueError('Wrong experiment protocol/method')
        if manifest['plan_hash']!=fingerprint(spec['plan']):raise ValueError('Experiment plan mismatch')
        for key in ('source_hash','transcript_hash'):
            if prepared[key]!=shared[key]:raise ValueError('Experiment source mismatch')
        seen=[]
        for r in manifest['requests'].values():
            seen.extend(r['target_ids'])
            if fingerprint((directory/method/r['prompt_file']).read_text())!=r['request_hash']:raise ValueError('Frozen prompt changed')
            packet=read_artifact(directory/method/r['evidence_file'])
            if packet['artifact_hash']!=r['evidence_hash'] or packet['targets']!=r['line_evidence']:raise ValueError('Evidence packet changed')
            for key,entry in packet['targets'].items():
                common=shared['targets'][key]
                if entry['context']!=common['context'] or entry['external']!=common['external']:
                    raise ValueError('Methods must share primary context and external evidence exactly')
                expected=set(prepared['captions']) if method=='full' else set(common['context']['nearby_caption_ids'])|{cid for s in shared['selections'][key] for cid in s['caption_ids']}
                if set(entry['allowed_caption_ids'])!=expected:raise ValueError('Transcript availability differs from the frozen method')
        if len(set(seen))!=len(seen) or set(seen)!=set(spec['plan']['target_ids']):raise ValueError('Experiment target coverage changed')
    return spec


def import_return(directory,response):
    verified_experiment(directory)
    if not isinstance(response,dict):
        write_json(Path(directory)/'unassigned-returns'/f'{fingerprint(response)}.json',response)
        raise ValueError('Response must be a JSON object; original value preserved')
    found=[]
    for method in METHODS:
        m=read_json(Path(directory)/method/'manifest.json')
        if response.get('request_id') in m['requests']:found.append(method)
    if len(found)!=1:
        write_json(Path(directory)/'unassigned-returns'/f'{fingerprint(response)}.json',response)
        raise ValueError('Unknown or ambiguous request ID; original response preserved')
    return import_response(Path(directory)/found[0],response)


def pair_status(directory):
    spec=verified_experiment(directory);result={}
    for method in METHODS:
        run=Path(directory)/method;m,p=verified_run(run);missing=[];count=0
        for r in m['requests'].values():
            path=run/'validated'/f"{r['id']}.json"
            if not path.exists():missing.append(r['id']);continue
            response=read_json(path);digest=fingerprint(response)
            receipt_path=run/'validation'/f'{digest}.json'
            if not receipt_path.exists():raise ValueError('Validated response changed or has no validation receipt')
            receipt=read_json(receipt_path)
            if not receipt['valid'] or receipt['response_hash']!=digest or receipt['request_id']!=r['id']:
                raise ValueError('Validation receipt mismatch')
            errors=validate_response(response,r,p)
            if errors:raise ValueError('; '.join(errors))
            count+=len(r['target_ids'])
        result[method]={'scope':spec['plan']['scope'],'expected_targets':len(spec['plan']['target_ids']),
                        'validated_targets':count,'missing_requests':missing,'complete':not missing}
    return result


def evaluation_preflight(directory):
    spec=verified_experiment(directory);status=pair_status(directory)
    if not all(s['complete'] for s in status.values()):raise ValueError('Both complete validated return sets are required before model evaluation')
    result={}
    for method in METHODS:
        run=Path(directory)/method;manifest,prepared=verified_run(run);outputs={};requests={};responses={}
        for request in manifest['requests'].values():
            response=read_json(run/'validated'/f"{request['id']}.json");responses[request['id']]=response
            for key,entry in response['lines'].items():
                if key in outputs:raise ValueError('Duplicate target')
                outputs[key]=entry;requests[key]=request
        if set(outputs)!=set(spec['plan']['target_ids']):raise ValueError('Incomplete target coverage')
        if manifest.get('generation_transport')=='qwen-source-bound-v1':
            from .qwen_pipeline import verified_generation_usage
            for request in manifest['requests'].values():
                if verified_generation_usage(run,request,responses[request['id']]) is None:
                    raise ValueError('Verified automatic generation receipts required')
        result[method]={'run':run,'manifest':manifest,'prepared':prepared,'outputs':outputs,
                        'request_by_line':requests,'responses':responses}
    for field in ('model','model_snapshot','temperature','top_p','seed','backend','backend_identity','pipeline_identity'):
        values=[(response.get('execution') or {}).get(field) for data in result.values() for response in data['responses'].values()]
        known={str(float(v)) if field in ('temperature','top_p','seed') else str(v) for v in values if v is not None}
        if len(known)>1:raise ValueError(f'Generator {field} differs across the controlled experiment')
    return result


def selection_usage(selector):
    path=selector.__dict__.get('output')
    if not isinstance(path,Path):return {'tracked':False,'input_tokens':None,'output_tokens':None}
    calls=[read_json(p) for p in sorted(selector.__dict__.get('_expert_selection_paths',set()))]
    return {'tracked':True,'input_tokens':sum(c['input_tokens'] for c in calls),
            'output_tokens':sum(c['output_tokens'] for c in calls),'calls':len(calls),
            'scope':'local post-retrieval selection including retries; cache hits count logical work once'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    e=sub.add_parser('export');e.add_argument('--directory',type=Path,required=True)
    e.add_argument('--section',type=Path,required=True);e.add_argument('--all',action='store_true')
    e.add_argument('--web-sources',type=Path,help='optional sealed short passages, frozen identically for both methods')
    e.add_argument('--cache',type=Path,default=Path('explanations/.cache/huggingface'))
    for name in ('import','status'):
        p=sub.add_parser(name);p.add_argument('directory',type=Path)
        if name=='import':p.add_argument('response',type=Path)
    args=parser.parse_args()
    if args.command=='export':
        if args.directory.exists():raise ValueError('Use a new experiment directory')
        from .atomic_backend import LocalModels
        data=prepare(Path(__file__).resolve().parents[1],'reinforcement_learning')
        selected=None if args.all else [f"{data['file']}:{n}" for n in PILOT_LINES]
        section=read_artifact(args.section)
        web=read_artifact(args.web_sources) if args.web_sources else None
        cache_path=Path('explanations/.cache/expert-selection')/args.directory.name
        configuration={'source':data['source_hash'],'transcript':data['transcript_hash'],
                       'targets':selected,'section':section['artifact_hash'],'selector':SELECT,
                       'web_hash':web['artifact_hash'] if web else None,
                       'evidence_code_hash':fingerprint((Path(__file__).parent/'expert_evidence.py').read_text())}
        if (cache_path/'configuration.json').exists() and read_json(cache_path/'configuration.json')!=configuration:
            raise ValueError('Selection cache belongs to different inputs; use a new experiment name')
        write_json(cache_path/'configuration.json',configuration)
        model=LocalModels(args.cache,cache_path)
        try:plan=export_pair(data,args.directory,model,section,selected,web)
        finally:model.close()
        print(f"Exported {plan['scope']} for {len(plan['target_ids'])} targets per method. Open {args.directory}/START.md")
    elif args.command=='import':
        try:response=read_json(args.response)
        except (ValueError,UnicodeError):
            raw=args.response.read_bytes();dest=args.directory/'invalid-returns'/f'{fingerprint(list(raw))}.txt'
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            raise ValueError(f'Malformed JSON preserved at {dest}')
        report=import_return(args.directory,response);print(json.dumps(report,indent=2))
        if not report['valid']:raise SystemExit(1)
    else:print(json.dumps(pair_status(args.directory),indent=2))


if __name__=='__main__':main()
