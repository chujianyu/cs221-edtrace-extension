"""Local-only command line. No provider calls or credentials are used."""
import argparse
import json
from pathlib import Path
from .prepare import prepare
from .export import export_run
from .store import read_json, write_json, fingerprint
from .import_outputs import import_response, verified_run
from .bundle import bundle, preview_bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    export=sub.add_parser('export')
    export.add_argument('--lecture',default='reinforcement_learning')
    export.add_argument('--run',required=True,type=Path)
    export.add_argument('--arm',choices=['A_adapted','B','C','all'],default='C')
    export.add_argument('--groups',type=int,default=0,help='0 exports all groups')
    export.add_argument('--replicates',type=int,default=1)
    export.add_argument('--allow-holdout',action='store_true')
    imp=sub.add_parser('import')
    imp.add_argument('run',type=Path)
    imp.add_argument('response',type=Path)
    status=sub.add_parser('status');status.add_argument('run',type=Path)
    publish=sub.add_parser('bundle');publish.add_argument('run',type=Path);publish.add_argument('--arm',choices=['A_adapted','B','C'],required=True);publish.add_argument('--out',type=Path,required=True);publish.add_argument('--private-demo',action='store_true')
    publish.add_argument('--unreviewed-preview',action='store_true')
    publish.add_argument('--authorization',help='explicit user authorization for an unreviewed private preview')
    report=sub.add_parser('report');report.add_argument('run',type=Path)
    judge=sub.add_parser('judge-export');judge.add_argument('run',type=Path)
    ji=sub.add_parser('judge-import');ji.add_argument('run',type=Path);ji.add_argument('response',type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    if args.command=='export':
        if args.groups<0 or args.replicates<1:parser.error('groups must be nonnegative and replicates positive')
        if args.lecture=='games' and not args.allow_holdout:parser.error('Games is the reserved holdout. Use --allow-holdout only after freezing settings.')
        data=prepare(root,args.lecture)
        manifest=export_run(data,args.run,args.groups,args.replicates,arms=('A_adapted','B','C') if args.arm=='all' else (args.arm,))
        print(f"Exported {len(manifest['requests'])} requests for {len(manifest['sample_groups'])} groups to {args.run}")
    elif args.command=='import':
        try:
            response=read_json(args.response)
        except (ValueError,UnicodeError):
            raw=args.response.read_bytes()
            dest=args.run/'raw'/f'{fingerprint(list(raw))}.invalid.txt'
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            raise ValueError(f'Invalid JSON archived at {dest}; retain as a failed first attempt')
        report=import_response(args.run,response)
        print(json.dumps(report,indent=2))
        if not report['valid']:raise SystemExit(1)
    elif args.command=='status':
        manifest,_=verified_run(args.run)
        completed={p.stem:fingerprint(read_json(p)) for p in (args.run/'validated').glob('*.json')}
        print(json.dumps({'expected':len(manifest['requests']),'valid':len(completed),'missing':[k for k in manifest['requests'] if k not in completed], 'response_hashes':completed},indent=2))
    elif args.command=='bundle':
        if args.unreviewed_preview:
            result=preview_bundle(args.run,args.arm,args.out,args.private_demo,args.authorization)
        else:
            result=bundle(args.run,args.arm,args.out,args.private_demo)
        print(f"Bundled {len(result['lines'])} line explanations")
    else:
        from .evaluate import export_judges, import_judgment, report_run
        if args.command=='report':print(json.dumps(report_run(args.run),indent=2))
        elif args.command=='judge-export':print(json.dumps(export_judges(args.run),indent=2))
        else:print(json.dumps(import_judgment(args.run,read_json(args.response)),indent=2))

if __name__=='__main__':main()
