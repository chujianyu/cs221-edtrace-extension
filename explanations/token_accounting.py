"""Explicit per-call ownership; production, evaluation and physical totals stay separate."""
import os
import time
from contextlib import contextmanager
from pathlib import Path
from .store import read_json,write_json,fingerprint

@contextmanager
def call_scope(method,stage):
    keys={'EDTRACE_TOKEN_METHOD':method,'EDTRACE_TOKEN_STAGE':stage}
    old={k:os.environ.get(k) for k in keys};os.environ.update(keys)
    try:yield
    finally:
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

def begin_call(runner,instruction,payload,max_tokens):
    root=os.environ.get('EDTRACE_TOKEN_LEDGER')
    if not root:return None,None
    method=getattr(runner,'accounting_method',os.environ.get('EDTRACE_TOKEN_METHOD','shared'))
    stage=getattr(runner,'accounting_stage',os.environ.get('EDTRACE_TOKEN_STAGE','preparation'))
    prompt=runner.format_prompt(instruction,payload)
    row={'call_id':fingerprint([runner.identity,prompt,max_tokens]),'method':method,'stage':stage,
         'input_tokens':len(runner.tokenizer.encode(prompt,add_special_tokens=False)),
         'output_tokens':None,'cached':False,'complete':False,'status':'started',
         'max_output_tokens':max_tokens,'started_ns':time.time_ns()}
    path=Path(root)/f'{os.getpid()}-{time.time_ns()}.json';write_json(path,row)
    return path,row

def finish_call(path,row,receipt,cached,error=None):
    if path is None:return
    if receipt is not None:
        row.update(input_tokens=receipt['input_tokens'],output_tokens=receipt['output_tokens'],
                   receipt_hash=receipt.get('receipt_hash'),finish_reason=receipt.get('finish_reason'),cached=cached,complete=True,
                   status='completed' if not error else 'rejected')
    else:row.update(status='interrupted',error=str(error))
    write_json(path,row)

def _totals(rows,targets):
    by={}
    for row in rows:
        if row.get('status')=='skipped_before_inference':continue
        key=(row.get('receipt_hash') or row['call_id']) if row.get('complete') else row['call_id']+':unfinished:'+str(row.get('started_ns',0))
        previous=by.get(key)
        if previous is None:by[key]=dict(row)
        elif row.get('complete') and not previous.get('complete'):by[key]={**row,'cached':row['cached'] and previous.get('cached',False)}
        else:previous['cached']=previous.get('cached',False) and row.get('cached',False)
    rows=list(by.values());complete=all(r.get('complete') and type(r.get('input_tokens')) is int and type(r.get('output_tokens')) is int for r in rows)
    inputs=sum(r.get('input_tokens') or 0 for r in rows);outputs=sum(r.get('output_tokens') or 0 for r in rows)
    logical=inputs+outputs if complete else None
    fresh=sum((r.get('input_tokens') or 0)+(r.get('output_tokens') or 0) for r in rows if not r.get('cached')) if complete else None
    return {'logical_tokens':logical,'tokens_per_target':logical/targets if logical is not None and targets else None,
            'known_input_tokens':inputs,'known_output_tokens':outputs,'fresh_tokens':fresh,
            'complete':complete,'unique_calls':len(rows),'incomplete_calls':sum(not r.get('complete',False) for r in rows)}

def summarize_calls(rows,methods,targets):
    production=[r for r in rows if not r['stage'].startswith('evaluation')]
    evaluation=[r for r in rows if r['stage'].startswith('evaluation')]
    return {'protocol':'explicit_call_ownership_v1','targets':targets,
        'methods':{m:_totals([r for r in production if r['method'] in (m,'shared')],targets) for m in methods},
        'combined':_totals(production,targets),'evaluation':_totals(evaluation,targets),
        'scope':'Logical cold-equivalent input+output tokens; shared calls once per standalone method, once physically combined; cached counts retained; evaluation excluded from production; incomplete totals are null.'}

def collect_calls(root,methods,targets):
    rows=[read_json(p) for p in Path(root).glob('*.json')]
    result=summarize_calls(rows,methods,targets)
    if not rows:
        result['accounting_available']=False
        for value in [*result['methods'].values(),result['combined'],result['evaluation']]:
            value.update(complete=False,logical_tokens=None,tokens_per_target=None,fresh_tokens=None)
    else:result['accounting_available']=True
    return result

def original_deadline(out,minutes,resume=False,now=None):
    """Immutable wall clock across resumptions, not a renewed per-invocation budget."""
    now=time.time() if now is None else now;out=Path(out);path=out/'clock.json'
    if path.exists():
        clock=read_json(path)
        if clock['limit_seconds']!=minutes*60:raise ValueError('Resume wall limit differs from original run')
    else:
        began=(out/'identity.json').stat().st_mtime if resume and (out/'identity.json').exists() else now
        clock={'started_wall':began,'limit_seconds':minutes*60};write_json(path,clock)
    return clock['started_wall']+clock['limit_seconds']

def finalize_accounting(out,methods,targets):
    out=Path(out);result=collect_calls(out/'accounting/calls',methods,targets)
    write_json(out/'token-accounting.json',result)
    metric_path=out/'metrics/metrics.json'
    if metric_path.exists():
        report=read_json(metric_path)
        if not isinstance(report.get('methods'),dict):return result
        for method,data in report.get('methods',{}).items():
            count=result['methods'].get(method) or result['methods'].get(method.split('+')[0])   # 'qwen_selected+targeted': same calls, re-bound
            if count is None:continue
            data['End-to-end tokens per target']={'value':count['tokens_per_target'],
                'denominator':targets,'total_tokens':count['logical_tokens'],'complete':count['complete']}
        report['token_accounting_protocol']=result['protocol'];write_json(metric_path,report)
        table=out/'metrics/table.md'
        if table.exists():
            lines=[line for line in table.read_text().splitlines() if not line.startswith('| End-to-end tokens per target |')]
            values=[(result['methods'].get(m) or result['methods'][m.split('+')[0]])['tokens_per_target'] for m in report['methods']]
            lines.append('| End-to-end tokens per target | '+' | '.join('N/A' if v is None else f'{v:.1f}' for v in values)+' |')
            table.write_text('\n'.join(lines)+'\n')
    return result

def finalize_persisted(out):
    """Supervisor recovery: never retain stale totals after killing a worker."""
    out=Path(out);identity=read_json(out/'identity.json') if (out/'identity.json').exists() else {'methods':[]}
    if (out/'plan.json').exists():targets=len(read_json(out/'plan.json')['target_ids'])
    elif (out/'inputs/prepared.json').exists():targets=sum(not r['hidden'] for r in read_json(out/'inputs/prepared.json')['lines'].values())
    else:targets=0
    return finalize_accounting(out,identity['methods'],targets)
