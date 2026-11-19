"""Validate external responses while preserving immutable raw attempts."""
from pathlib import Path
import math
from .store import fingerprint, read_json, write_json


def normalize(text):
    return ' '.join(text.split())


def validate_response(response, request, prepared):
    errors=[]
    if not isinstance(response,dict):
        return ['Response must be an object']
    if response.get('request_id') != request['id']:
        errors.append('Wrong request_id')
    lines=response.get('lines')
    if not isinstance(lines,dict):
        return errors+['lines must be an object']
    if set(lines)!=set(request['target_ids']):
        errors.append('Target coverage mismatch')
    captions=prepared['captions']
    positions={key:i for i,key in enumerate(captions)}
    for key,entry in lines.items():
        if not isinstance(entry,dict):
            errors.append(f'{key}: entry must be an object')
            continue
        what=entry.get('what')
        if not isinstance(what,list) or not what or any(not isinstance(s,str) or not s.strip() for s in what):
            errors.append(f'{key}: what must be nonempty text bullets')
        if isinstance(what,list) and any(isinstance(s,str) and 'REPLACE_WITH_' in s for s in what):
            errors.append(f'{key}: response still contains template placeholders')
        lecture=entry.get('lecture')
        if not isinstance(lecture,list):
            errors.append(f'{key}: lecture must be an array')
            continue
        state='lecture_supported' if lecture else 'code_only'
        if entry.get('support_state')!=state:
            errors.append(f'{key}: support_state does not match lecture')
        for item in lecture:
            if not isinstance(item,dict):
                errors.append(f'{key}: invalid lecture bullet')
                continue
            ids=item.get('caption_ids')
            if not isinstance(ids,list) or not ids or any(not isinstance(i,str) or i not in captions for i in ids):
                errors.append(f'{key}: invalid caption IDs')
                continue
            if any(i not in request['allowed_caption_ids'] for i in ids):
                errors.append(f'{key}: caption outside supplied evidence')
            indices=[positions[i] for i in ids]
            if indices!=list(range(indices[0],indices[0]+len(indices))):
                errors.append(f'{key}: captions must be adjacent and ordered')
            speech=normalize(' '.join(captions[i]['text'] for i in ids))
            quote=item.get('quote')
            if not isinstance(quote,str) or not quote.strip() or normalize(quote) not in speech:
                errors.append(f'{key}: quote is not verbatim')
            elif len(normalize(quote).split())<3 and normalize(quote)!=speech:
                errors.append(f'{key}: quote too short')
            if not isinstance(item.get('text'),str) or not item['text'].strip():
                errors.append(f'{key}: missing lecture claim')
            if isinstance(item.get('t'),bool) or item.get('t')!=captions[ids[0]]['start']:
                errors.append(f'{key}: wrong caption time')
    if request.get('protocol') == 'expert_notes_v1':
        from .expert_contract import validate_expert_entry
        execution=response.get('execution')
        if execution is not None and not isinstance(execution,dict):
            errors.append('execution must be an object or null')
        elif isinstance(execution,dict):
            for field in ('model','model_snapshot'):
                if execution.get(field) is not None and not isinstance(execution[field],str):errors.append(f'execution.{field} must be text or null')
            for field in ('temperature','top_p','seed'):
                value=execution.get(field)
                if value is not None and (type(value) not in (int,float) or not math.isfinite(value)):
                    errors.append(f'execution.{field} must be a finite number or null')
        for key,entry in lines.items():
            if isinstance(entry,dict) and key in request.get('line_evidence',{}):
                errors.extend(validate_expert_entry(key,entry,request['line_evidence'][key]))
    return errors


def verified_run(run):
    run=Path(run)
    manifest=read_json(run/'manifest.json')
    check=dict(manifest)
    digest=check.pop('manifest_hash')
    if fingerprint(check)!=digest:
        raise ValueError('Manifest has changed')
    prepared=read_json(run/'prepared.json')
    check=dict(prepared)
    digest=check.pop('artifact_id')
    if fingerprint(check)!=digest or digest!=manifest['prepared_hash']:
        raise ValueError('Prepared artifact has changed')
    if fingerprint(read_json(run/'plan.json'))!=manifest['plan_hash']:
        raise ValueError('Frozen plan has changed')
    return manifest,prepared


def import_response(run, response):
    run=Path(run)
    manifest,prepared=verified_run(run)
    rid=response.get('request_id') if isinstance(response,dict) else None
    if rid not in manifest['requests']:
        raise ValueError('Unknown request_id')
    request=manifest['requests'][rid]
    if fingerprint((run/request['prompt_file']).read_text())!=request['request_hash']:
        raise ValueError('Prompt has changed')
    attempt=fingerprint(response)
    write_json(run/'raw'/f'{attempt}.json',response)
    errors=validate_response(response,request,prepared)
    report={'request_id':rid,'response_hash':attempt,'valid':not errors,'errors':errors,'validator_version':1}
    write_json(run/'validation'/f'{attempt}.json',report)
    if not errors:
        dest=run/'validated'/f'{rid}.json'
        if dest.exists() and fingerprint(read_json(dest))!=fingerprint(response):
            raise ValueError('A different valid response exists; export a new replicate instead of overwriting')
        write_json(dest,response)
    return report
