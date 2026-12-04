"""One command per lecture or a resumable batch; install only complete, source-matched sidecars."""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from .store import read_json,write_json,fingerprint
from .lecture_catalog import discover_lectures,prepare_lecture
from .textbook_sources import select_package

ROOT=Path(__file__).resolve().parents[1]

def verify_bundle(root,lectures,source_version='main',expected=None):
    from .install import check_installable
    results={}
    for lecture in lectures:
        artifact=read_json(root/'extension/data/explanations'/f'{lecture}.json')
        check_installable(artifact,allow_unreviewed_preview=True)
        if expected and artifact['artifact_id']!=expected[lecture]:raise ValueError('Installed artifact differs from the frozen run: '+lecture)
        trace=read_json(root/('explanations/.cache/live-traces' if source_version=='live' else 'alignment/data/'+lecture)/(lecture+'.json' if source_version=='live' else 'trace.json'))
        hidden=set(trace.get('hidden_line_numbers',{}).get(lecture+'.py',[]))
        source=trace['files'][lecture+'.py'];expected_lines={str(i) for i,s in enumerate(source.splitlines(),1) if s.strip() and i not in hidden}
        from .store import source_hash
        if artifact['source_hash']!=source_hash(source) or set(artifact['lines'])!=expected_lines:raise ValueError('Incomplete or stale bundle: '+lecture)
        results[lecture]={'lines':len(expected_lines),'artifact_id':artifact['artifact_id'],'method':artifact['generation_method']}
    return results

def restore_saved_installation(root,out,run,lecture):
    from .install import check_installable
    receipt=read_json(run/'installation.json');saved=read_json(run/'bundle'/f'{lecture}.json')
    check_installable(saved,allow_unreviewed_preview=True)
    if saved['artifact_id']!=receipt['artifact_id']:raise ValueError('Saved installation receipt differs: '+lecture)
    destination=root/'extension/data/explanations'/f'{lecture}.json'
    if destination.exists():
        current=read_json(destination);check_installable(current,allow_unreviewed_preview=True)
        if current['artifact_id']==saved['artifact_id']:return
        write_json(out/'restored-installation-backups'/f'{lecture}-{current["artifact_id"]}.json',current)
    write_json(destination,saved)


def method_for(lecture,method,comparison):
    return 'both' if lecture==comparison else method


def check_resume_identity(saved,requested):
    changed=[k for k,v in requested.items() if saved.get(k)!=v]
    if changed:raise ValueError('Resume identity differs ('+', '.join(changed)+'); use a fresh --out')


def main():
    p=argparse.ArgumentParser(description=__doc__);choice=p.add_mutually_exclusive_group(required=False)
    choice.add_argument('--lecture');choice.add_argument('--all-lectures',action='store_true')
    p.add_argument('--list',action='store_true')
    p.add_argument('--source',choices=('main','live'),default='main',help='main recording-day trace or current public viewer trace')
    p.add_argument('--compare-lecture',help='Generate both methods for this lecture while keeping the batch default elsewhere')
    p.add_argument('--method',choices=('full','qwen_selected','both'),default='qwen_selected')
    p.add_argument('--install-method',choices=('full','qwen_selected','auto'),default='auto')
    p.add_argument('--out',type=Path);p.add_argument('--resume',action='store_true');p.add_argument('--dry-run',action='store_true');p.add_argument('--no-install',action='store_true')
    p.add_argument('--resources',type=Path,default=ROOT/'explanations/.cache/textbooks/registry.json')
    p.add_argument('--max-minutes',type=float,default=45);p.add_argument('--repair-seconds',type=float,default=300)
    p.add_argument('--backend',choices=('local','endpoint'),default='local',
                   help='local: MLX models on this Mac (default). endpoint: same prompts and checks, answered by an '
                        'OpenAI-compatible endpoint (LLM_BASE_URL, LLM_API_KEY in the environment)')
    p.add_argument('--endpoint-model',help='endpoint model for writing and repair (default: LLM_MODEL)')
    p.add_argument('--endpoint-extractor-model',help='endpoint model for fact extraction and selection (default: the writing model)')
    p.add_argument('--list-endpoint-models',action='store_true',help='list the models the endpoint serves and exit')
    p.add_argument('--targeted-notes',action='store_true',
                   help='keep each note only on the lines it is about, instead of on every line of its section '
                        '(targeted_notes.py; off by default). Both bindings are scored in the run\'s metrics.')
    a=p.parse_args();available=discover_lectures(ROOT)
    if a.list_endpoint_models:
        from .local_teaching import endpoint_models
        print('\n'.join(endpoint_models()));return
    if a.backend=='endpoint':
        os.environ['EDTRACE_MODEL_BACKEND']='endpoint'   # read by LocalRunner in every worker process
        if a.endpoint_model:os.environ['LLM_MODEL']=a.endpoint_model
        if a.endpoint_extractor_model:os.environ['LLM_EXTRACTOR_MODEL']=a.endpoint_extractor_model
        from .local_teaching import endpoint_settings
        endpoint_settings()   # fail now, not inside a worker, if a setting is missing
    else:os.environ.pop('EDTRACE_MODEL_BACKEND',None)
    if a.list:
        print('\n'.join(available));return
    if not (a.lecture or a.all_lectures):p.error('Choose --lecture NAME or --all-lectures')
    if a.compare_lecture and a.compare_lecture not in available:p.error('Unknown comparison lecture')
    if a.lecture and a.lecture not in available:p.error('Unknown lecture; available: '+', '.join(available))
    if not a.resources.exists():p.error('Prepare textbook registry first: python -m explanations.textbook_sources')
    if a.resume and a.out is None:p.error('--resume requires the original --out')
    out=a.out or ROOT/'explanations/output/all-lectures'/datetime.now().strftime('%Y%m%d-%H%M%S')
    out=out.resolve();lectures=available if a.all_lectures else [a.lecture]
    if a.compare_lecture in lectures:lectures=[a.compare_lecture]+[x for x in lectures if x!=a.compare_lecture]
    install=a.install_method if a.install_method!='auto' else ('full' if a.method in ('full','both') else 'qwen_selected')
    if a.method!='both' and install!=a.method and not a.no_install:p.error('Installation method must be generated')
    manifest={'lectures':lectures,'method':a.method,'install_method':install,'per_lecture_minutes':a.max_minutes,'runs':{}}
    from .local_teaching import endpoint_identity
    if endpoint_identity():manifest['backend']=endpoint_identity()
    registry=read_json(a.resources)
    from .textbook_sources import validate_registry
    validate_registry(registry)
    source_preparation_started=time.monotonic()
    manifest['source_version']=a.source
    if a.source=='live' and not a.resume:
        from .lecture_catalog import refresh_live_traces
        print('Freeze current viewer sources',flush=True);refresh_live_traces(ROOT,lectures)
    source_preparation_seconds=time.monotonic()-source_preparation_started
    manifest['source_preparation_seconds']=source_preparation_seconds
    for lecture in lectures:
        upfront=source_preparation_seconds if lecture==lectures[0] else 0
        started=time.monotonic()-upfront;run_method=method_for(lecture,a.method,a.compare_lecture)
        run=out/lecture;inputs=out/'prepared'/lecture
        from .token_accounting import original_deadline
        original_deadline(run,a.max_minutes,a.resume,now=time.time()-upfront)
        if a.resume and (inputs/'prepared.json').exists():
            prepared=read_json(inputs/'prepared.json');book=read_json(inputs/'book.json')
            if (prepared.get('trace_origin',{}).get('kind')=='live_trace')!=(a.source=='live'):raise ValueError('Resume source version differs')
        else:
            prepared=prepare_lecture(ROOT,lecture,source_version=a.source);book=select_package(registry,lecture)
        write_json(inputs/'prepared.json',prepared);write_json(inputs/'book.json',book)
        command=[sys.executable,'-m','explanations.local_pipeline','--method',run_method,
                 '--prepared',str(inputs/'prepared.json'),'--book',str(inputs/'book.json'),
                 '--out',str(run),'--install-method',install,'--max-minutes',str(a.max_minutes),
                 '--repair-seconds',str(a.repair_seconds)]
        if a.no_install:command+=['--no-install']
        if a.targeted_notes:command+=['--targeted-notes']
        if a.dry_run:command+=['--dry-run']
        if a.resume and (run/'identity.json').exists():
            prior=read_json(run/'run.json') if (run/'run.json').exists() else {}
            from .local_pipeline import implementation_identity,EXTRACTOR,WRITER,METHODS
            expected={
                'prepared':fingerprint(prepared),'book':fingerprint(book),
                'methods':list(METHODS) if run_method=='both' else [run_method],
                'implementation':implementation_identity(),'generation_minutes':30,
                'repair_seconds':a.repair_seconds,'evaluation_seconds':2700,
                'extractor':str(EXTRACTOR.resolve()),'writer':str(WRITER.resolve()),
                'install_full':not a.no_install,'install_method':install,
                'extension_data':str((ROOT/'extension/data').resolve())}
            if endpoint_identity():expected['backend']=endpoint_identity()
            if a.targeted_notes:
                from .targeted_notes import VERSION as targeting,SECTION_LINES
                expected.update(note_targeting=targeting,note_targeting_section_lines=SECTION_LINES)
            check_resume_identity(read_json(run/'identity.json'),expected)
            if prior.get('status','').startswith('complete'):
                if not a.no_install and not a.dry_run:restore_saved_installation(ROOT,out,run,lecture)
                manifest['runs'][lecture]={'status':prior['status'],'reused_complete_run':True};continue
            command+=['--resume']
        out.mkdir(parents=True,exist_ok=True)
        print(f'=== {lecture}: {run_method}, up to {a.max_minutes:g} minutes ===',flush=True)
        with (out/(lecture+'.log')).open('a') as log:
            result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                env={**os.environ,'HF_HUB_OFFLINE':'1','TOKENIZERS_PARALLELISM':'false'})
        manifest['runs'][lecture]={'exit_code':result.returncode,'run':str(run),'method':run_method,'wall_seconds':time.monotonic()-started,
            'status':read_json(run/'run.json').get('status') if (run/'run.json').exists() else 'failed'}
        write_json(out/'batch.json',manifest)
        print(lecture+': '+str(manifest['runs'][lecture]),flush=True)
    good=all(r.get('status','').startswith('complete') for r in manifest['runs'].values()) and len(manifest['runs'])==len(lectures)
    if good and not a.dry_run and not a.no_install:
        expected={lecture:read_json(out/lecture/'installation.json')['artifact_id'] for lecture in lectures}
        manifest['bundles']=verify_bundle(ROOT,lectures,a.source,expected)
        from .local_pipeline import package_extension
        manifest['extension_zip']=package_extension(out,ROOT/'extension')
    manifest['evaluations_complete']=all((out/l/'run.json').exists() and read_json(out/l/'run.json').get('evaluation_complete',False) for l in lectures) if not a.dry_run else False
    manifest['token_accounting_complete']=all((out/l/'token-accounting.json').exists() and all(v['complete'] for v in read_json(out/l/'token-accounting.json')['methods'].values()) for l in lectures) if not a.dry_run else False
    manifest['complete']=good;write_json(out/'batch.json',manifest)
    print('Report: '+str(out/'batch.json'),flush=True)
    raise SystemExit(0 if good or a.dry_run else 1)
if __name__=='__main__':main()
