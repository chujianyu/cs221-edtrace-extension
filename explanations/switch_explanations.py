"""Switch saved, complete explanation methods without generation or model calls."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import time

from .install import check_installable
from .local_pipeline import install_explanations, package_extension, validate_prepared
from .local_repair import load_review_input
from .store import fingerprint, read_json, source_hash, write_json

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_RELEASE=ROOT/'explanations/output/all-lectures/selected-release-final-20261124'


def _runs(release):
    release=Path(release).resolve()
    if release.is_relative_to(ROOT/'explanations/archive'):
        raise ValueError('Choose a current release outside archive/')
    return {lecture:Path(row.get('run',release/lecture)).resolve()
            for lecture,row in read_json(Path(release)/'batch.json')['runs'].items()}


def available_methods(release=DEFAULT_RELEASE):
    result={}
    for lecture,run in _runs(release).items():
        methods=[]
        if run.is_relative_to(ROOT/'explanations/archive'):
            result[lecture]=methods
            continue
        if (run/'run.json').exists() and (run/'identity.json').exists():
            if read_json(run/'run.json').get('status','').startswith('complete'):
                methods=[m for m in read_json(run/'identity.json')['methods']
                         if (run/m/'repaired/explanations.json').exists()]
        result[lecture]=methods
    return result


def _atomic_write(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name('.'+path.name+'.switch-tmp')
    try:
        temp.write_bytes(content)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def switch(method,lectures,*,root=ROOT,release=DEFAULT_RELEASE,run=None,out=None):
    method='qwen_selected' if method=='selected' else method
    if method not in ('full','qwen_selected'):raise ValueError('Choose full or selected')
    root=Path(root).resolve();lectures=list(dict.fromkeys(lectures))
    if not lectures:raise ValueError('Choose at least one lecture')
    if run is not None and len(lectures)!=1:raise ValueError('--run supports one lecture at a time')
    runs={lectures[0]:Path(run).resolve()} if run is not None else _runs(release)
    plans={}
    # Check every requested lecture before touching the extension or creating an export.
    for lecture in lectures:
        if lecture not in runs:raise ValueError('No saved run for '+lecture)
        source=runs[lecture]
        if source.is_relative_to(root/'explanations/archive'):
            raise ValueError('Archived experiments cannot be installed by the current pipeline')
        identity=read_json(source/'identity.json');report=read_json(source/'run.json')
        if method not in identity.get('methods',[]) or not (source/method/'repaired/explanations.json').exists():
            raise ValueError(method+' is not available for '+lecture+'. Generate it first with run_lectures --lecture '+lecture+' --method both, then pass --run PATH.')
        if not report.get('status','').startswith('complete'):
            raise ValueError('Saved run is incomplete: '+str(source))
        prepared=read_json(source/'inputs/prepared.json');validate_prepared(prepared)
        if prepared['lecture']!=lecture or identity['prepared']!=fingerprint(prepared):
            raise ValueError('Saved run/source identity differs: '+lecture)
        live=prepared.get('trace_origin',{}).get('kind')=='live_trace'
        trace_path=(root/'explanations/.cache/live-traces'/f'{lecture}.json' if live
                    else root/'alignment/data'/lecture/'trace.json')
        trace=read_json(trace_path);current=trace['files'][prepared['file']]
        if source_hash(current)!=prepared['source_hash']:
            raise ValueError('Current local trace source differs from saved explanations: '+lecture)
        hidden=set(trace.get('hidden_line_numbers',{}).get(prepared['file'],[]))
        expected={f'{prepared["file"]}:{i}' for i,text in enumerate(current.splitlines(),1) if text.strip() and i not in hidden}
        verified=load_review_input(source/method/'repaired');inputs=verified['inputs']
        cards=verified['artifact']['lines']
        if (inputs['method']!=method or inputs['prepared_hash']!=fingerprint(prepared)
                or set(cards)!=expected):
            raise ValueError('Method/source identity or complete line coverage differs: '+lecture)
        destination=root/'extension/data/explanations'/f'{lecture}.json'
        before=destination.read_bytes() if destination.exists() else None
        if before is not None:check_installable(read_json(destination),allow_unreviewed_preview=True)
        plans[lecture]=(source,identity,prepared,cards,destination,before)
    out=Path(out).resolve() if out else root/'explanations/output/switches'/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()))
    if out.exists() or out.is_relative_to(root/'extension') or out.is_relative_to(root/'explanations/archive'):
        raise ValueError('Choose a fresh output directory outside extension/ and archive/')
    out.mkdir(parents=True)
    (out/'staged-data').mkdir()
    staged={};details={}
    for lecture,(source,identity,prepared,cards,destination,before) in plans.items():
        if before is not None:
            backup=out/'backups'/destination.name;backup.parent.mkdir(parents=True,exist_ok=True);backup.write_bytes(before)
            old=out/'staged-data/explanations'/destination.name;old.parent.mkdir(parents=True,exist_ok=True);old.write_bytes(before)
        legacy=root/'extension/data'/f'{lecture}.json'
        if legacy.exists():shutil.copy2(legacy,out/'staged-data'/legacy.name)
        generator=({'backend':'endpoint','model':identity['backend']['writer_model'],'identity':fingerprint(identity)}
                   if 'backend' in identity else {'backend':'local_mlx','model':identity['writer'],'identity':fingerprint(identity)})
        artifact=install_explanations(method,prepared,cards,out/'staged-data',out/'exports'/lecture,generator)
        staged[lecture]=(out/'exports'/lecture/'bundle'/f'{lecture}.json').read_bytes()
        details[lecture]={'run':str(source),'artifact_id':artifact['artifact_id'],'lines':len(cards)}
    written=[]
    try:
        for lecture,plan in plans.items():
            # Include this file in rollback even if an OS write fails partway.
            written.append(lecture);_atomic_write(plan[4],staged[lecture])
        zip_path=package_extension(out,root/'extension')
        result={'method':method,'lectures':details,'zip':zip_path,'generation_calls':0,
                'status':'installed_unreviewed','reload':'Reload the extension in chrome://extensions, then reload the lecture page.'}
        write_json(out/'switch.json',result)
        return result
    except Exception:
        for lecture in reversed(written):
            destination,before=plans[lecture][4:]
            if before is None:destination.unlink(missing_ok=True)
            else:_atomic_write(destination,before)
        (out/'extension.zip').unlink(missing_ok=True)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method',choices=('full','selected','qwen_selected'))
    choice=parser.add_mutually_exclusive_group()
    choice.add_argument('--lecture');choice.add_argument('--all-lectures',action='store_true')
    parser.add_argument('--release',type=Path,default=DEFAULT_RELEASE)
    parser.add_argument('--run',type=Path,help='Use a particular completed generation run')
    parser.add_argument('--out',type=Path);parser.add_argument('--list',action='store_true')
    args=parser.parse_args()
    try:
        if args.list:
            for lecture,methods in available_methods(args.release).items():
                print(lecture+': '+', '.join('selected' if m=='qwen_selected' else m for m in methods))
            return
        if not args.method:parser.error('--method is required unless using --list')
        lectures=list(_runs(args.release)) if args.all_lectures else [args.lecture or 'reinforcement_learning']
        result=switch(args.method,lectures,release=args.release,run=args.run,out=args.out)
        print('Installed '+result['method']+' for '+', '.join(lectures)+'. No generation calls.')
        print(result['reload']);print('ZIP: '+result['zip'])
    except (ValueError,OSError,KeyError) as exc:parser.exit(2,str(exc)+'\n')


if __name__=='__main__':main()
