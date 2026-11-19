"""Publish only complete, revalidated artifacts with a matching decision record."""
from pathlib import Path
from .store import read_json, write_json, fingerprint
from .import_outputs import verified_run, validate_response


def bundle(run, arm, output, private_demo=False):
    if not private_demo:
        raise ValueError('Private demo acknowledgement required')
    run=Path(run)
    manifest,prepared=verified_run(run)
    decision_path=run/'decision.json'
    if not decision_path.exists():
        raise ValueError('A reviewed decision.json is required before publishing')
    decision=read_json(decision_path)
    if decision.get('status')!='approved' or decision.get('arm')!=arm or decision.get('plan_hash')!=manifest['plan_hash'] or decision.get('manifest_hash')!=manifest['manifest_hash']:
        raise ValueError('Decision does not approve this exact plan, run, and arm')
    if not decision.get('reviewer') or not decision.get('rationale') or not decision.get('private_demo'):
        raise ValueError('Decision must record reviewer, rationale, and private-demo scope')
    from .evaluate import report_run
    report = report_run(run)
    if decision.get('report_hash') != fingerprint(report):
        raise ValueError('Decision must reference the current evaluation report hash')
    if decision.get('quality_review') != 'passed' or decision.get('human_calibration_complete') is not True:
        raise ValueError('Quality review and human calibration are required')
    if decision.get('unresolved_critical_errors') != 0 or decision.get('cost_review') not in ('approved', 'approved_external_ui_unknown'):
        raise ValueError('Critical-error resolution and cost review are required')
    if not any(arm in comparison['pair'] for comparison in report['pairwise']):
        raise ValueError('Independent judge comparisons involving the selected arm are required')
    lines,response_hashes = collect_lines(run,arm,manifest,prepared)
    if decision.get('response_hashes')!=response_hashes:
        raise ValueError('Decision must approve exact response_hashes; run status to obtain them')
    result={'schema_version':1,'lecture':prepared['lecture'],'file':prepared['file'],'source_hash':prepared['source_hash'],
            'transcript_hash':prepared['transcript_hash'],'plan_hash':manifest['plan_hash'],'decision_hash':fingerprint(decision),'arm':arm,'private_demo':True,'lines':lines}
    result['artifact_id']=fingerprint(result)
    write_json(Path(output)/f"{prepared['lecture']}.json",result)
    return result


def collect_lines(run, arm, manifest, prepared):
    lines={}
    response_hashes={}
    for rid,request in manifest['requests'].items():
        if request['arm']!=arm or request['replicate']!=0:
            continue
        response=read_json(run/'validated'/f'{rid}.json')
        if manifest.get('generation_transport')=='qwen-source-bound-v1':
            from .qwen_pipeline import verified_generation_usage
            if verified_generation_usage(run,request,response) is None:
                raise ValueError('Qwen generation receipt required before installation')
        errors=validate_response(response,request,prepared)
        if errors:
            raise ValueError('; '.join(errors))
        response_hashes[rid]=fingerprint(response)
        for key,value in response['lines'].items():
            record=prepared['lines'][key]
            if request.get('protocol')=='expert_notes_v1':
                evidence=request['line_evidence'][key]
                used={b['source_id'] for b in value['external']}
                value={**value,'external_sources':{p['id']:p for p in evidence['external'] if p['id'] in used}}
            lines[str(record['line_number'])]={**value,'group_id':request['group_id'],'hidden':record['hidden'],
                'line_state':'visited' if record['step_indices'] else 'unvisited','review_status':'unreviewed',
                'search_basis':('selected_lecture_facts' if manifest.get('method')=='qwen_selected' else 'window' if arm=='A_adapted' else 'full_transcript'),
                'citation_scope':'outside_window' if any(cid not in request['window_ids'] for bullet in value['lecture'] for cid in bullet['caption_ids']) else 'within_window',
                'anchor':record['anchor']}
    targets={str(r['line_number']) for r in prepared['lines'].values() if not r['hidden']}
    if set(lines)!=targets:
        raise ValueError('Pilot/partial coverage cannot be published. Export all groups with --groups 0.')
    return lines,response_hashes


def preview_bundle(run, arm, output, private_demo=False, authorization=None):
    """Structurally validated private preview; never claims quality approval."""
    if not private_demo or not authorization or not authorization.strip():
        raise ValueError('Private preview requires private-demo scope and explicit authorization')
    run=Path(run)
    manifest,prepared=verified_run(run)
    lines,response_hashes=collect_lines(run,arm,manifest,prepared)
    record={'status':'authorized_unreviewed_private_preview','authorization':authorization,
            'quality_review':'not_completed','human_calibration_complete':False,
            'critical_error_status':'not_assessed','private_demo':True,
            'manifest_hash':manifest['manifest_hash'],'plan_hash':manifest['plan_hash'],
            'response_hashes':response_hashes}
    result={'schema_version':1,'lecture':prepared['lecture'],'file':prepared['file'],
            'source_hash':prepared['source_hash'],'transcript_hash':prepared['transcript_hash'],
            'plan_hash':manifest['plan_hash'],'manifest_hash':manifest['manifest_hash'],
            'publication_mode':'unreviewed_private_preview','quality_review':'not_completed',
            'preview_authorization_hash':fingerprint(record),'arm':arm,'private_demo':True,'lines':lines}
    result['artifact_id']=fingerprint(result)
    write_json(run/'preview-authorization.json',record)
    write_json(Path(output)/f"{prepared['lecture']}.json",result)
    return result
