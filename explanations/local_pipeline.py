"""Local lecture explanations: prepare -> both evidence methods -> repair -> evaluate -> full extension."""
import argparse
import ast
import copy
import gc
import json
import math
import os
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .store import read_json, write_json, fingerprint, source_hash
from .expert_evidence import target_context, retrieve_candidates, select_external
from .local_teaching import (Deadline, LocalRunner, endpoint_identity, evidence_catalog, source_blocks,
    checked_completion, decode_sources, validate_facts, validate_notes, compile_cards,
    review_markdown, usage_summary, LABELS)

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(__file__).parent
MODEL_ROOT = HOME / '.cache/huggingface'
EXTRACTOR = MODEL_ROOT / 'models--mlx-community--Qwen3.5-4B-4bit/snapshots/0e7ffd5c629ef7719d4cbc04069232580bfa9d9c'
WRITER = MODEL_ROOT / 'models--mlx-community--Qwen3.5-9B-4bit/snapshots/8b2b98c00a6b4d291155e4890773ca8f769aee53'
METHODS = ('full', 'qwen_selected')


def validate_prepared(prepared):
    checked=dict(prepared)
    if checked.pop('artifact_id',None)!=fingerprint(checked):raise ValueError('Frozen prepared artifact hash mismatch')
    if source_hash(prepared['source'])!=prepared['source_hash'] or fingerprint(prepared['captions'])!=prepared['transcript_hash']:
        raise ValueError('Frozen source/transcript identity mismatch')
    expected={f'{prepared["file"]}:{i}':(i,text) for i,text in enumerate(prepared['source'].splitlines(),1) if text.strip()}
    if set(expected)!=set(prepared['lines']):raise ValueError('Prepared line inventory does not cover source')
    for key,(number,text) in expected.items():
        row=prepared['lines'][key]
        if row['line_number']!=number or row['code']!=text or type(row['hidden'])is not bool:
            raise ValueError('Prepared line inventory differs from source')
    mapping=ROOT/'extension/data/panopto'/f'{prepared["lecture"]}.json'
    if prepared.get('mapping_hash') and mapping.exists() and fingerprint(read_json(mapping))!=prepared['mapping_hash']:
        raise ValueError('Frozen mapping/recording identity differs')
    trace=ROOT/'alignment/data'/prepared['lecture']/'trace.json'
    origin=prepared.get('trace_origin',{})
    if origin.get('kind')=='live_trace':
        trace=(ROOT/origin['cache_file']).resolve()
        if not trace.is_relative_to((ROOT/'explanations/.cache/live-traces/objects').resolve()):raise ValueError('Untrusted live trace cache path')
        if not trace.exists():raise ValueError('Frozen live trace is missing')
    if prepared.get('trace_hash') and trace.exists():
        original=read_json(trace)
        if fingerprint(original)!=prepared['trace_hash']:raise ValueError('Frozen trace identity differs')
        if original['files'][prepared['file']]!=prepared['source']:raise ValueError('Trace/source differs')
        hidden=set(original.get('hidden_line_numbers',{}).get(prepared['file'],[]))
        if any(row['hidden']!=(row['line_number'] in hidden) for row in prepared['lines'].values()):
            raise ValueError('Hidden-line inventory differs from original trace')


def validate_repaired(source,destination):
    from .local_repair import load_review_input
    before=load_review_input(source);after=load_review_input(destination);report=read_json(Path(destination)/'review.json')
    if (after['inputs']!=before['inputs'] or report['source_artifact_hash']!=before['artifact_hash']
            or report.get('result_units_hash')!=fingerprint(after['units'])
            or set(after['units']['lines'])!=set(before['units']['lines'])):
        raise ValueError('Repair does not belong to this exact draft/method')
    by={u['id']:u for u in after['units']['units']}
    for unit in before['units']['units']:
        if unit.get('locked_core'):
            if by.get(unit['id'])!=unit:raise ValueError('Protected core changed')
            for key,row in before['units']['lines'].items():
                if unit['id'] in row['unit_ids'] and unit['id'] not in after['units']['lines'][key]['unit_ids']:
                    raise ValueError('Protected core binding changed')
    check_scope(after['units'],before['inputs']['contexts'])
    return after


def make_plan(prepared, max_targets=64):
    """All visible lines, partitioned by top-level AST owner, in source order."""
    tree = ast.parse(prepared['source'])
    owners = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    contexts, buckets = {}, {}
    module_start=None;last_was_module=False
    for key, row in sorted(prepared['lines'].items(), key=lambda kv:kv[1]['line_number']):
        if row['hidden']:
            continue
        ctx = target_context(prepared, key)
        ctx['statement_span']=[row.get('statement_start',row['line_number']),row.get('statement_end',row['line_number'])]
        ctx['minimum_notes'] = 1
        ctx['maximum_notes'] = 3
        contexts[key] = ctx
        owner = next((n for n in owners if n.lineno <= row['line_number'] <= n.end_lineno), None)
        if owner is None:
            if not last_was_module:module_start=row['line_number']
            label=f'module:{module_start}'
        else:label=f'{owner.name}:{owner.lineno}'
        last_was_module=owner is None
        buckets.setdefault(label, []).append(key)
    groups = []
    for owner, keys in buckets.items():
        for start in range(0,len(keys),max_targets):
            groups.append({'id':f'g{len(groups):03d}', 'owner':owner, 'target_ids':keys[start:start+max_targets]})
    if not contexts:
        raise ValueError('No visible targets')
    if prepared['lecture']!='reinforcement_learning':
        from .lecture_catalog import assign_topics
        from .local_lecture_library import TOPICS
        if os.environ.get('EDTRACE_TARGETED_NOTES'):   # opt-in (--targeted-notes): smaller sections, same topic format
            from .targeted_notes import section_topics as assign_topics
        TOPICS.update(assign_topics(prepared,contexts))
    return groups, contexts


def expanded_targets(value, count):
    if not isinstance(value,list) or not value:
        raise ValueError('Each teaching unit needs explicit target indices/ranges')
    result=[]
    for v in value:
        if isinstance(v,str) and re.fullmatch(r'T\d+',v):v=int(v[1:])
        if isinstance(v,list):v=[int(x[1:]) if isinstance(x,str) and re.fullmatch(r'T\d+',x) else x for x in v]
        if type(v) is int:
            indices=[v]
        elif isinstance(v,list) and len(v)==1 and type(v[0]) is int:
            indices=v
        elif isinstance(v,list) and len(v)==2 and all(type(i) is int for i in v) and v[0]<=v[1]:
            indices=range(v[0],v[1]+1)
        else:
            raise ValueError('Invalid target indices/ranges')
        for i in indices:
            if not 0<=i<count or i in result:
                raise ValueError('Target outside group or repeated')
            result.append(i)
    return result


def check_scope(notes, contexts):
    by={u['id']:u for u in notes['units']}
    for k,r in notes['lines'].items():
        allowed=set(contexts[k]['allowed_source_ids'])
        if any(not set(by[uid]['sources'])<=allowed for uid in r['unit_ids']):
            raise ValueError('Citation crossed evidence boundary: '+k)


def install_full(method,prepared,cards,extension_data,output,generator):
    if method!='full':raise ValueError('Only full transcript can use install_full')
    return install_explanations(method,prepared,cards,extension_data,output,generator)


def install_explanations(method, prepared, cards, extension_data, output, generator, note_targeting=None):
    """Install complete source-matched notes with citation-only textbook metadata.

    note_targeting (opt-in, targeted_notes.py): every visible line is still present, but a line that no note is
    about has an empty list of notes."""
    if method not in METHODS:raise ValueError('Unknown generation method')
    validate_prepared(prepared)
    expected={k for k,r in prepared['lines'].items() if not r['hidden']}
    if set(cards)!=expected or (not note_targeting and any(not c.get('what') for c in cards.values())):
        raise ValueError('Complete visible-line coverage required before installation')
    extension_data,output=Path(extension_data),Path(output)
    lecture=prepared['lecture'];legacy=extension_data/f'{lecture}.json'
    data=read_json(legacy) if legacy.exists() else {'source':prepared['source'],'file':prepared['file'],
         'transcript':[[int(c['start']),c['text']] for c in prepared['captions'].values()]}
    if source_hash(data['source'])!=prepared['source_hash'] or data['file']!=prepared['file']:
        raise ValueError('Extension and explanation source differ')
    if data.get('transcript')!=[[int(c['start']),c['text']] for c in prepared['captions'].values()]:
        raise ValueError('Extension and explanation recording/transcript differ')
    destination=extension_data/'explanations'/f'{lecture}.json'
    if destination.exists():
        old=read_json(destination);checked=dict(old);digest=checked.pop('artifact_id',None)
        if digest!=fingerprint(checked):raise ValueError('Existing sidecar hash invalid')
        write_json(output/'backups'/f'{lecture}-{digest}.json',old)
    else:old={}
    auth={'scope':'local unreviewed explanation preview','method':method,'lecture':lecture,
          'authorization':'User requested local explanation generation and extension installation.'}
    write_json(output/'preview-authorization.json',auth)
    lines={str(prepared['lines'][k]['line_number']):{**v,'hidden':False,'review_status':'unreviewed',
            'line_state':'visited' if prepared['lines'][k].get('step_indices') else 'unvisited',
            'anchor':prepared['lines'][k]['anchor'],'search_basis':'full_transcript' if method=='full' else 'selected_lecture_facts',
            'support_state':'lecture_supported' if v.get('lecture') else 'code_only'} for k,v in cards.items()}
    citation_fields={'id','kind','url','title','section','pdf_page','pdf_pages',
                     'extraction','span_sha256','pdf_sha256','source_type','scope','book_id'}
    for row in lines.values():
        row['external']=[{k:v for k,v in ref.items() if k in citation_fields} for ref in row.get('external',[])]
    artifact={'schema_version':1,'lecture':lecture,'file':prepared['file'],
        'source_hash':prepared['source_hash'],'transcript_hash':prepared['transcript_hash'],
        'private_demo':True,'publication_mode':'unreviewed_private_preview',
        'quality_review':'not_completed','preview_authorization_hash':fingerprint(auth),
        'generation_method':'full_transcript' if method=='full' else 'qwen_selected','generation_pipeline':'local_topic_library_v2',
        'generator':generator,'lines':lines,'external_material_policy':'citation_metadata_only',
        **({'note_targeting':note_targeting} if note_targeting else {}),
        'compiler_identity':fingerprint(Path(__file__).read_text())}
    for name in ('compatible_source_hashes','source_compatibility_review_hash'):
        if old.get('source_hash')==prepared['source_hash'] and name in old:artifact[name]=old[name]
        elif name in data:artifact[name]=data[name]
    if prepared.get('recording'):artifact['recording']=prepared['recording']
    artifact['artifact_id']=fingerprint(artifact)
    write_json(output/'bundle'/f'{lecture}.json',artifact)
    from .install import check_installable
    check_installable(artifact,allow_unreviewed_preview=True)
    write_json(destination,artifact)
    return artifact


def run_stages(generate, repair, evaluate, install):
    generate();repair();evaluation=evaluate();installation=install()
    return {'status':'complete','evaluation':evaluation,'installation':installation}


def release(runner):
    if hasattr(runner,'model'):runner.model=None;runner.tokenizer=None
    gc.collect()
    if getattr(runner,'mx',None) is not None:runner.mx.clear_cache()   # None with --backend endpoint (no MLX)


def instruction(name):return (HOME/'prompts'/name).read_text()


def select_indices(value,count):
    v=value.get('selected')
    if not isinstance(v,list) or len(v)>6 or any(type(i)is not int or not 0<=i<count for i in v) or len(set(v))!=len(v):
        raise ValueError('Select up to six distinct supplied integer candidate indices')
    return v


def enrich_plan(prepared,book,groups,contexts):
    catalog=evidence_catalog(prepared,book)
    # Presentation-source code is evidence too; do not omit the body being explained.
    source=prepared['source'].splitlines();nodes=ast.parse(prepared['source']).body
    for node in nodes:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            sid=f'C:{node.lineno}-{node.end_lineno}'
            catalog.setdefault(sid,{'kind':'code','name':node.name,'text':'\n'.join(source[node.lineno-1:node.end_lineno]),
                         'line_start':node.lineno,'line_end':node.end_lineno})
    cores={}
    if prepared.get('lecture')=='reinforcement_learning':
        from .local_code_facts import build_verified_code_facts
        verified=build_verified_code_facts(prepared);cores=verified['facts']
        catalog.update({f['id']:f for f in cores.values()})
    for group in groups:
        local=[contexts[k] for k in group['target_ids']]
        combined={'display':' '.join(c['display'] for c in local),
            'code':' '.join(c['code'] for c in local),'scope':list({s for c in local for s in c['scope']}),
            'neighbors':[r for c in local for r in c['neighbors']]}
        if any('MonteCarlo' in s or 'monte_carlo' in s for s in combined['scope']):
            combined['display']+=' Compare Sarsa bootstrapping with complete observed returns.'
        externals=['E:'+p['id'] for p in select_external(book,combined)] if book else []
        owner=group['owner'].split(':')[0]
        wanted={owner}
        if owner in ('SARSA','QLearning'):wanted.update(['SARSA','Agent','generate_rollout_rl'])
        if owner=='ModelFreeMonteCarlo':wanted.update(['Agent','generate_rollout_rl'])
        mandatory=[s for s,r in catalog.items() if r.get('name') in wanted]
        mandatory+=externals
        if owner=='module':
            sid='C:'+group['id']+':module';catalog[sid]={'kind':'code','text':'\n'.join(prepared['lines'][k]['code'] for k in group['target_ids'])};mandatory.append(sid)
            line_numbers={prepared['lines'][k]['line_number'] for k in group['target_ids']}
            aliases={alias.asname or alias.name.split('.')[0] for n in nodes
                     if isinstance(n,(ast.Import,ast.ImportFrom)) and n.lineno in line_numbers for alias in n.names}
            usages=[]
            for n in ast.walk(ast.parse(prepared['source'])):
                if isinstance(n,ast.Call) and any(isinstance(v,ast.Name) and v.id in aliases for v in ast.walk(n)):
                    snippet=ast.get_source_segment(prepared['source'],n)
                    if snippet and len(snippet.splitlines())<=6:usages.append(f'{n.lineno}: '+snippet)
            if usages:
                sid='C:'+group['id']+':dependency-uses'
                catalog[sid]={'kind':'code','text':'\n'.join(dict.fromkeys(usages)),'path':prepared['file']}
                mandatory.append(sid)
        for key,core in cores.items():
            if key in group['target_ids']:mandatory.append(core['id'])
        # A continuation statement may be a top-level entry point with no owner body.
        if not mandatory:
            sid='C:'+group['id'];catalog[sid]={'kind':'code','text':combined['code']};mandatory.append(sid)
        group['external_ids']=externals;group['mandatory_source_ids']=list(dict.fromkeys(mandatory))
        for k in group['target_ids']:contexts[k]['mandatory_source_ids']=group['mandatory_source_ids']
    return catalog,cores


def fit_plan(prepared,book,budget):
    """Fit independent source-reference groups on CPU before any model calls."""
    from .local_pipeline_metrics import REFERENCE,reference_packet
    from .lecture_catalog import CONCEPTS
    groups,contexts=make_plan(prepared)
    while True:
        for i,g in enumerate(groups):g['id']=f'g{i:03d}'
        catalog,cores=enrich_plan(prepared,book,groups,contexts)
        if prepared['lecture'] in CONCEPTS:return groups,contexts,catalog,cores
        revised=[];changed=False
        for group in groups:
            payload,_=reference_packet(group,contexts,catalog)
            if budget.fits(REFERENCE,payload,550):revised.append(group);continue
            keys=group['target_ids']
            if len(keys)<2:raise ValueError('Single source-reference target exceeds model context: '+keys[0])
            middle=len(keys)//2
            revised.extend([{**group,'target_ids':keys[:middle]},{**group,'target_ids':keys[middle:]}]);changed=True
        if not changed:return groups,contexts,catalog,cores
        groups=revised


def write_arm(method,prepared,groups,contexts,catalog,cores,full_facts,selections,runner,out):
    from .local_lecture_library import write_lecture
    return write_lecture(method,prepared,groups,contexts,catalog,cores,full_facts,selections,runner,out)


def package_extension(out,extension):
    path=out/'extension.zip'
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(extension.rglob('*')):
            relative=p.relative_to(extension)
            if p.is_file() and not any(x in ('tests','tools','__pycache__','.DS_Store') or x.startswith('.') for x in relative.parts):
                z.write(p,relative)
    return str(path)


def implementation_identity():
    files=sorted(HOME.glob('*.py'))
    files+=list((HOME/'prompts').glob('local_*.template.txt'))
    return {str(p.relative_to(ROOT)):source_hash(p.read_text()) for p in files}


def execute(args, runner_factory=LocalRunner):
    start=time.monotonic();out=args.out.resolve();prepared=read_json(args.prepared)
    os.environ['EDTRACE_TOKEN_LEDGER']=str(out/'accounting/calls')
    from .token_accounting import call_scope,collect_calls
    book=read_json(args.book) if args.book else {'passages':[]}
    if 'artifact_hash' in book:
        checked=dict(book)
        if checked.pop('artifact_hash')!=fingerprint(checked):raise ValueError('Book package checksum mismatch')
    validate_prepared(prepared)
    identity={'protocol':'local_topic_library_v1','prepared':fingerprint(prepared),'book':fingerprint(book),
        'methods':list(METHODS) if args.method=='both' else [args.method],
        'extractor':str(args.extractor_path.resolve()),'writer':str(args.writer_path.resolve()),
        'implementation':implementation_identity(),'generation_minutes':args.generation_minutes,
        'repair_seconds':args.repair_seconds,'evaluation_seconds':args.evaluation_seconds,
        'install_full':not args.no_install,'install_method':getattr(args,'install_method','full'),'extension_data':str(args.extension_data.resolve())}
    if endpoint_identity():identity['backend']=endpoint_identity()   # local runs keep their original identity
    if getattr(args,'targeted_notes',False):
        from .targeted_notes import VERSION as targeting,SECTION_LINES
        identity['note_targeting']=targeting   # opt-in; runs without the flag keep their original identity
        identity['note_targeting_section_lines']=SECTION_LINES
        os.environ['EDTRACE_TARGETED_NOTES']='1'   # make_plan: smaller generation sections (targeted_notes.py)
    if (out/'identity.json').exists():
        if not args.resume:raise ValueError('Existing output: use --resume with identical inputs/settings or a fresh --out')
        if read_json(out/'identity.json')!=identity:raise ValueError('Resume identity differs; use a new --out')
        if (out/'run.json').exists():
            write_json(out/'attempts'/f'{time.time_ns()}.json',read_json(out/'run.json'))
    elif out.exists() and any(p.name!='clock.json' for p in out.iterdir()):raise ValueError('Output directory is not empty')
    if not (out/'identity.json').exists():write_json(out/'identity.json',identity)
    write_json(out/'inputs/prepared.json',prepared);write_json(out/'inputs/book_section.json',book)
    for relative in identity['implementation']:
        p=ROOT/relative;dest=out/'implementation'/relative;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes())
    if runner_factory is LocalRunner:
        from transformers import AutoTokenizer
        budget=LocalRunner.__new__(LocalRunner)
        budget.tokenizer=AutoTokenizer.from_pretrained(str(args.writer_path),local_files_only=True)
    else:budget=runner_factory(args.writer_path,out/'preflight',Deadline(60))
    groups,contexts,catalog,cores=fit_plan(prepared,book,budget)
    del budget
    write_json(out/'plan.json',{'groups':groups,'target_ids':list(contexts),'methods':identity['methods'],
               'scope':'all visible lines','core_note_origin':'deterministic AST checks and controlled probes'})
    print(f'Plan: {len(contexts)} visible lines, {len(groups)} teaching blocks, methods {identity["methods"]}',flush=True)
    if args.dry_run:
        write_json(out/'run.json',{'status':'planned','targets':len(contexts),'groups':len(groups),'models_called':False})
        return
    for model in (args.extractor_path,args.writer_path):
        if not (model/'config.json').exists():raise ValueError('Missing pinned model snapshot: '+str(model))
    overall_end=args.wall_end or (time.time()+args.max_minutes*60-15)
    generation=Deadline(min(args.generation_minutes*60,max(1,overall_end-time.time())))
    usage={};runner=None;finals={}
    def generate():
        nonlocal runner
        runner=runner_factory(args.extractor_path,out/'preparation',generation)
        full_facts=[]
        if 'full' in identity['methods']:
            runner.accounting_method='full';runner.accounting_stage='fact_extraction'
            blocks=source_blocks({s:r for s,r in catalog.items() if r['kind']=='lecture'},1100)
            for i,block in enumerate(blocks):
                print(f'Full transcript fact scan {i+1}/{len(blocks)}',flush=True)
                answer=checked_completion(runner,instruction('local_facts.template.txt'),
                       {'evidence':[{'index':n,'text':r['text']} for n,r in enumerate(block.values())]},650,
                       lambda v:validate_facts(decode_sources(v,block,'facts'),block))
                offset=len(full_facts)
                full_facts.extend({**f,'id':f'f{offset+j:04d}'} for j,f in enumerate(answer))
            write_json(out/'full/facts.json',{'facts':full_facts})
        selections={}
        if 'qwen_selected' in identity['methods']:
            runner.accounting_method='qwen_selected';runner.accounting_stage='selection'
            from .local_lecture_library import TOPICS,topic_for,retrieve_passages
            for topic_id,topic in TOPICS.items():
                keys=[k for k in contexts if topic_for(contexts[k])==topic_id]
                if not keys:continue
                nearby={cid for k in keys for cid in contexts[k]['nearby_caption_ids']}
                local=retrieve_passages(prepared,nearby,topic,count=6)
                local_ids={p['id'] for p in local}
                candidates=[p for p in retrieve_passages(prepared,set(prepared['captions']),topic,count=24) if p['id'] not in local_ids][:18]
                payload={'topic':topic['title'],'questions':topic['questions'],
                         'target_examples':[contexts[k]['display'][:240] for k in keys[:4]],
                         'nearby_speech':[{'text':p['text'],'t':p['t']} for p in local],
                         'candidates':[{'index':i,'text':p['text'],'t':p['t']} for i,p in enumerate(candidates)]}
                print('Retrieve then Qwen-select topic '+topic_id,flush=True)
                v=checked_completion(runner,instruction('local_select.template.txt'),payload,180,
                                     lambda value:select_indices(value,len(candidates)))
                from .selected_evidence import expand_selected
                selected_cids=expand_selected(prepared,{cid for i in v for cid in candidates[i]['caption_ids']})
                local_cids={cid for p in local for cid in p['caption_ids']}
                selections[topic_id]={'caption_ids':sorted(local_cids|selected_cids),
                    'mandatory_local_caption_ids':sorted(local_cids),'selected_caption_ids':sorted(selected_cids),
                    'scope':'topic_library_v1','nearby_retrieval_pool':sorted(nearby)}
                write_json(out/'qwen_selected/selections'/f'{topic_id}.json',
                           {**selections[topic_id],'candidates':candidates,'selected_indices':v})
        usage['preparation']=usage_summary(runner.calls);release(runner)
        runner=runner_factory(args.writer_path,out/'generation',generation)
        for method in identity['methods']:
            runner.accounting_method=method;runner.accounting_stage='generation'
            usage[method+'_generation']=write_arm(method,prepared,groups,contexts,catalog,cores,
                                                   full_facts,selections,runner,out)
        release(runner);runner=None
    def repair():
        from .local_repair_budget import supervised_repair
        remaining=max(0,overall_end-time.time()-20)
        budget=min(args.repair_seconds,remaining/len(identity['methods']))
        for method in identity['methods']:
            source=out/method/'draft';dest=out/method/'repaired'
            if dest.exists():
                try:validate_repaired(source,dest)
                except (ValueError,KeyError,OSError):
                    dest.replace(dest.parent/f'interrupted-repair-{time.time_ns()}')
                else:
                    finals[method]=dest
                    usage[method+'_repair']={**read_json(dest/'review.json'),'reused':True}
                    continue
            if budget>=1:
                print(f'Repair {method}: {budget:.0f}s maximum',flush=True)
                with call_scope(method,'repair'):
                    usage[method+'_repair']=supervised_repair(source,dest,args.writer_path,budget)
                validate_repaired(source,dest)
                data=read_json(dest/'units.json');before=read_json(source/'units.json')
                by={u['id']:u for u in data['units']}
                if any(by.get(u['id'])!=u for u in before['units'] if u.get('locked_core')):
                    raise ValueError('Repair changed protected core')
                check_scope(data,read_json(source/'inputs.json')['contexts'])
                finals[method]=dest
            else:finals[method]=source
        if getattr(args,'targeted_notes',False):   # opt-in: re-bind each line to the notes about it (targeted_notes.py)
            from .targeted_notes import build,speech_notes
            for method in list(identity['methods']):
                # One short note per discussed line from what was said at its moment (targeted_notes.py).
                # At most 20 minutes, leaving 10 for evaluation and install; lines past the deadline get no speech note.
                speech_deadline=Deadline(max(1,min(1200,overall_end-time.time()-600)))
                speech_runner=runner_factory(args.writer_path,out/method/'speech',speech_deadline)
                speech_runner.max_attempts=3
                with call_scope(method,'speech'):
                    speech=speech_notes(speech_runner,prepared,read_json(finals[method]/'inputs.json')['contexts'],
                                        out/method/'speech',deadline=speech_deadline)
                release(speech_runner)
                print(f'Speech notes {method}: {speech["report"]}',flush=True)
                path,report=build(finals[method],out/method/'targeted',speech=speech)
                finals[method+'+targeted']=path
                print(f'Targeted notes {method}: {report["summary"]}',flush=True)
    def evaluate():
        if runner_factory is LocalRunner:
            from .lecture_metrics import evaluate as evaluate_methods
        else:
            from .local_pipeline_metrics import evaluate_methods
        seconds=min(args.evaluation_seconds,max(0,overall_end-time.time()-75))
        print(f'Evaluation: {seconds:.0f}s remaining, generation/repair already finished',flush=True)
        with call_scope('shared','evaluation'):
            return evaluate_methods(finals,groups,contexts,catalog,args.extractor_path,out/'metrics',seconds,runner_factory)
    def install():
        method=getattr(args,'install_method','full')
        if args.no_install or method not in finals:return {'status':'not_requested'}
        targeted=getattr(args,'targeted_notes',False)
        from .local_repair import load_review_input
        verified=load_review_input(finals[method+'+targeted' if targeted else method])
        if verified['inputs']['method']!=method or verified['inputs']['prepared_hash']!=fingerprint(prepared):
            raise ValueError('Installation input is not this full-transcript run')
        data=read_json(finals[method+'+targeted' if targeted else method]/'explanations.json')
        generator=({'backend':'endpoint','model':identity['backend']['writer_model'],'identity':fingerprint(identity)}
                   if 'backend' in identity else {'backend':'local_mlx','model':str(args.writer_path.resolve()),'identity':fingerprint(identity)})
        artifact=install_explanations(method,prepared,data['lines'],args.extension_data,out,generator,
                                      note_targeting=identity.get('note_targeting'))
        receipt={'status':'installed_unreviewed','artifact_id':artifact['artifact_id'],'lines':len(artifact['lines'])}
        write_json(out/'installation.json',receipt)
        zip_path=package_extension(out,args.extension_data.parent)
        return {**receipt,'zip':zip_path}
    try:
        result=run_stages(generate,repair,evaluate,install)
        result.update(wall_seconds=time.monotonic()-start,api_cost_usd=0,usage=usage,
                      targets=len(contexts),methods=identity['methods'],full_lecture=True,
                      resumed=args.resume,timing_scope='this invocation; cached work is not a fresh benchmark',
                      quality_status='unreviewed_automatic_proxies_only')
        result['evaluation_complete']=all(v['judged']==v['total'] for v in result['evaluation']['coverage'].values())
        if not result['evaluation_complete']:result['status']='complete_artifacts_partial_evaluation'
        write_json(out/'run.json',result)
        print('Finished: '+str(out/'run.json'),flush=True)
    except Exception as error:
        write_json(out/'run.json',{'status':'incomplete','error':str(error),'wall_seconds':time.monotonic()-start,
                    'usage':usage,'installation':read_json(out/'installation.json') if (out/'installation.json').exists() else 'not_completed',
                    'resume':'Use identical options plus --resume'})
        raise
    finally:
        from .token_accounting import finalize_accounting
        finalize_accounting(out,identity['methods'],len(contexts))
        if runner is not None:release(runner)


def evaluate_existing(args):
    """Continue only complete frozen outputs; retain the original 45-minute clock."""
    from .local_pipeline_metrics import evaluate_methods
    out=args.out.resolve();identity=read_json(out/'identity.json')
    prepared=read_json(out/'inputs/prepared.json');book=read_json(out/'inputs/book_section.json')
    validate_prepared(prepared)
    if identity['prepared']!=fingerprint(prepared) or identity['book']!=fingerprint(book):
        raise ValueError('Existing frozen sources differ from generation identity')
    _,contexts=make_plan(prepared);groups=read_json(out/'plan.json')['groups']
    catalog,cores=enrich_plan(prepared,book,groups,contexts)
    finals={}
    for method in identity['methods']:
        source=out/method/'draft';dest=out/method/'repaired';validate_repaired(source,dest)
        inputs=read_json(dest/'inputs.json')
        if inputs['method']!=method or inputs['prepared_hash']!=fingerprint(prepared):raise ValueError('Existing arm/source mismatch')
        for sid,row in inputs['evidence'].items():
            if row['kind']=='lecture':
                ids=row['caption_ids']
                if any(cid not in prepared['captions'] for cid in ids):raise ValueError('Unknown original caption')
                if row['text']!=' '.join(prepared['captions'][cid]['text'] for cid in ids):raise ValueError('Original speech changed')
            canonical=lambda r:{k:v for k,v in r.items() if k!='id'} if r['kind']=='lecture' else r
            if row['kind']=='lecture' and row.get('id',sid)!=sid:raise ValueError('Original caption ID changed')
            if sid in catalog and canonical(catalog[sid])!=canonical(row):raise ValueError('Original evidence changed')
            catalog[sid]=row
        finals[method]=dest
    prior=read_json(out/'run.json') if (out/'run.json').exists() else {}
    write_json(out/'attempts/evaluation-before-typed-ids.json',prior)
    frozen=implementation_identity()
    for relative in frozen:
        dest=out/'evaluation_implementation'/relative;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((ROOT/relative).read_bytes())
    installation={'status':'not_requested'}
    if not args.no_install and 'full' in finals:
        cards=read_json(finals['full']/'explanations.json')['lines']
        artifact=install_full('full',prepared,cards,args.extension_data,out,
                             {'backend':'endpoint','model':identity['backend']['writer_model'],'identity':fingerprint(identity)}
                             if 'backend' in identity else {'backend':'local_mlx','model':identity['writer'],'identity':fingerprint(identity)})
        installation={'method':'full','artifact_id':artifact['artifact_id'],'lines':len(cards),'status':'installed_unreviewed'}
        write_json(out/'installation.json',installation)
        installation['zip']=package_extension(out,args.extension_data.parent)
    seconds=min(args.evaluation_seconds,max(0,args.wall_end-time.time()-75))
    print(f'Corrected topic evaluation: {seconds:.0f}s, original wall clock retained',flush=True)
    evaluation=evaluate_methods(finals,groups,contexts,catalog,Path(identity['extractor']),out/'metrics',seconds,LocalRunner)
    elapsed=time.time()-(out/'identity.json').stat().st_mtime
    report={'status':'complete','targets':len(contexts),'methods':identity['methods'],
            'wall_seconds':elapsed,'api_cost_usd':0,'evaluation':evaluation,'installation':installation,
            'evaluation_restarted':True,'evaluation_implementation':frozen,
            'generation_identity':fingerprint(identity),'timing_scope':'Original invocation plus evaluation continuation; exact cached calls reused, not a cold benchmark',
            'quality_status':'unreviewed_automatic_proxies_only'}
    report['evaluation_complete']=all(v['judged']==v['total'] for v in evaluation['coverage'].values())
    if not report['evaluation_complete']:report['status']='complete_artifacts_partial_evaluation'
    write_json(out/'run.json',report);print('Finished: '+str(out/'run.json'),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--method',choices=('both',)+METHODS,default='both')
    p.add_argument('--prepared',type=Path,required=True)
    p.add_argument('--book',type=Path,required=True)
    p.add_argument('--extractor-path',type=Path,default=EXTRACTOR);p.add_argument('--writer-path',type=Path,default=WRITER)
    p.add_argument('--out',type=Path);p.add_argument('--resume',action='store_true')
    p.add_argument('--no-install',action='store_true');p.add_argument('--dry-run',action='store_true')
    p.add_argument('--install-method',choices=METHODS,default='full')
    p.add_argument('--targeted-notes',action='store_true',help='keep a note only on the lines it is about (targeted_notes.py); off by default')
    p.add_argument('--extension-data',type=Path,default=ROOT/'extension/data')
    p.add_argument('--max-minutes',type=float,default=45);p.add_argument('--generation-minutes',type=float,default=30)
    p.add_argument('--repair-seconds',type=float,default=300);p.add_argument('--evaluation-seconds',type=float,default=2700)
    p.add_argument('--evaluate-existing',action='store_true',help='Finish evaluation/installation from complete saved drafts without regenerating')
    p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--wall-end',type=float,help=argparse.SUPPRESS)
    args=p.parse_args()
    if not 0<args.max_minutes<=45 or not 0<args.generation_minutes<=30 or not 0<=args.repair_seconds<=300 or not 0<=args.evaluation_seconds<=2700:
        p.error('Limits: total45min, generation30min, repair300s/arm, evaluation uses remaining wall budget')
    if args.resume and args.out is None:p.error('--resume requires the original --out')
    args.out=args.out or HOME/'output/local-pipeline'/datetime.now().strftime('%Y%m%d-%H%M%S')
    if args.evaluate_existing:
        if not (args.out/'identity.json').exists():p.error('--evaluate-existing requires --out pointing to a complete saved run')
        args.wall_end=min(args.wall_end or float('inf'),(args.out/'identity.json').stat().st_mtime+args.max_minutes*60-15)
    if args.worker or args.dry_run:
        if args.worker:os.environ['EDTRACE_PIPELINE_WORKER']='1'
        (evaluate_existing(args) if args.evaluate_existing else execute(args));return
    args.out.mkdir(parents=True,exist_ok=True)
    from .token_accounting import original_deadline
    deadline=original_deadline(args.out,args.max_minutes,args.resume or args.evaluate_existing)
    args.wall_end=min(args.wall_end or deadline,deadline-15)
    if args.wall_end<=time.time():p.error('Original wall budget exhausted; use a fresh --out to start an explicitly cached new run')
    command=[sys.executable,'-m','explanations.local_pipeline',*sys.argv[1:],'--out',str(args.out),
             '--worker','--wall-end',str(args.wall_end or time.time()+args.max_minutes*60-15)]
    env={**os.environ,'HF_HUB_OFFLINE':'1','TOKENIZERS_PARALLELISM':'false'}
    child=subprocess.Popen(command,cwd=ROOT,env=env,start_new_session=True)
    try:
        code=child.wait(timeout=max(1,min(args.max_minutes*60-3,(args.wall_end or time.time()+args.max_minutes*60)-time.time()+10)))
    except (subprocess.TimeoutExpired,KeyboardInterrupt) as error:
        import signal
        try:os.killpg(child.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:child.wait(timeout=1)
        except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=1)
        write_json(args.out/'run.json',{'status':'incomplete','error':'Cancelled' if isinstance(error,KeyboardInterrupt) else 'Wall budget reached; inspect checkpoints before resuming',
            'installation':read_json(args.out/'installation.json') if (args.out/'installation.json').exists() else 'not_completed'})
        from .token_accounting import finalize_persisted
        finalize_persisted(args.out)
        code=130 if isinstance(error,KeyboardInterrupt) else 124
    raise SystemExit(code)


if __name__=='__main__':main()
