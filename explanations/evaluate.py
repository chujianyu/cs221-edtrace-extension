"""Export blinded judge requests and calculate conservative paired diagnostics."""
import itertools
import json
import random
from pathlib import Path
from .store import fingerprint, read_json, write_json
from .import_outputs import verified_run, validate_response

CRITERIA=('correctness','faithfulness','relevance','specificity','completeness')


def paired_interval(differences, seed=221, samples=2000):
    if not differences:
        return None
    rng=random.Random(seed)
    means=sorted(sum(rng.choices(differences,k=len(differences)))/len(differences) for _ in range(samples))
    return [means[int(samples*.025)],means[min(samples-1,int(samples*.975))]]


def quality_decision(differences, costs, margin=.3):
    arms={}
    for arm in ('B','C'):
        intervals={k:paired_interval(differences.get(arm,{}).get(k,[])) for k in CRITERIA}
        status='inconclusive'
        if any(v is not None and v[1] < -margin for v in intervals.values()):
            status='fails_quality'
        elif all(v is not None and v[0] > -margin for v in intervals.values()):
            status='quality_provisional'
        arms[arm]={'status':status,'intervals':intervals,'cost':costs.get(arm)}
    return {'status':'inconclusive','arms':arms,'note':'Human calibration, judge reliability, supported-answer coverage, critical-error review, and cost approval remain required.'}


def export_judges(run):
    run=Path(run)
    manifest,prepared=verified_run(run)
    directory=run/'judge'
    cases={}
    pending_prompts={}
    previous = read_json(directory/'manifest.json') if (directory/'manifest.json').exists() else None
    valid={}
    for rid,request in manifest['requests'].items():
        path=run/'validated'/f'{rid}.json'
        if path.exists():
            response=read_json(path)
            if validate_response(response,request,prepared):raise ValueError('Invalid generation artifact')
            valid[(request['group_id'],request['replicate'],request['arm'])]=(request,response)
    for group in manifest['sample_groups']:
        for replicate in range(manifest['replicates']):
            for pair in itertools.combinations(('A_adapted','B','C'),2):
                if any((group,replicate,a) not in valid for a in pair):continue
                order=list(pair)
                random.Random(f'{group}:{replicate}:{pair}:221').shuffle(order)
                for reversal in (0,1):
                    arms=order if reversal==0 else list(reversed(order))
                    cid=fingerprint([manifest['manifest_hash'],group,replicate,pair,reversal])[:20]
                    outputs={}
                    hashes={}
                    request=None
                    for label,arm in zip(('X','Y'),arms):
                        request,response=valid[(group,replicate,arm)]
                        outputs[label]={key:{'what':entry['what'],'lecture':entry['lecture']} for key,entry in response['lines'].items()}
                        hashes[label]=fingerprint(response)
                    context=read_json(run/request['code_context_file'])
                    if fingerprint(context)!=request['code_context_hash']:
                        raise ValueError('Frozen code context has changed')
                    payload={'relevant_source_context':context,'captions':prepared['captions'],'target_ids':request['target_ids'],'outputs':outputs}
                    prompt='''Evaluate two AI explanations against the relevant code context and full transcript below. Code context is bounded; flag uncertainty about omitted implementations rather than assuming their behavior. Output JSON only.
For each target line in X and Y, score correctness, specificity, completeness from 1 to 5. Score faithfulness and relevance to this exact line from 1 to 5 when lecture bullets exist, otherwise null. 1 means serious error/mostly absent, 3 mixed quality, 5 correct, supported and complete. Assess code-only abstention as appropriate, inappropriate, or uncertain. Quotes must entail claims AND concern this line. List any missed important lecture points with actual caption_ids. List critical errors (wrong behavior, invented values, false attribution) with line IDs and reasons.
Do not reward length or citation count. Use winner X, Y, or tie for the overall pairwise judgment and explain why. No benchmark window is supplied.
Return {"case_id":"CASE_ID","winner":"tie","rationale":"...","scores":{"X":{"path:line":{"correctness":5,"faithfulness":null,"relevance":null,"specificity":5,"completeness":5,"abstention":"appropriate","omitted_caption_ids":[]}},"Y":{...}},"critical_errors":[]}.
CASE DATA
'''.replace('CASE_ID',cid)+json.dumps(payload,ensure_ascii=False)
                    pending_prompts[cid] = prompt
                    cases[cid]={'group_id':group,'replicate':replicate,'pair':list(pair),'reversal':reversal,'labels':dict(zip(('X','Y'),arms)),
                                'target_ids':request['target_ids'],'response_hashes':hashes,'prompt_hash':fingerprint(prompt)}
    if not cases:
        raise ValueError('Import valid outputs from at least two arms of the same group/replicate first')
    judge_manifest={'schema_version':1,'generation_manifest_hash':manifest['manifest_hash'],'cases':cases}
    judge_manifest['artifact_id']=fingerprint(judge_manifest)
    if previous:
        for cid, case in previous['cases'].items():
            if cases.get(cid) != case:
                raise ValueError('Existing judge cases changed; retain original run and export a new one')
    for cid, prompt in pending_prompts.items():
        path = directory/'prompts'/f'{cid}.txt'
        if path.exists() and path.read_text() != prompt:
            raise ValueError('Existing judge prompt changed; frozen prompts will not be overwritten')
    for cid, prompt in pending_prompts.items():
        path = directory/'prompts'/f'{cid}.txt'
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(prompt)
    write_json(directory/'manifest.json',judge_manifest)
    (directory/'returned').mkdir(parents=True,exist_ok=True)
    return {'cases':len(cases),'directory':str(directory),'instruction':'Use a different model family. Return case_id JSON files in judge/returned/. Do not show judge/manifest.json to the judge.'}


def checked_judge_manifest(run):
    run = Path(run)
    generation, prepared = verified_run(run)
    manifest = read_json(run/'judge/manifest.json')
    checked = dict(manifest)
    digest = checked.pop('artifact_id')
    if fingerprint(checked) != digest or manifest['generation_manifest_hash'] != generation['manifest_hash']:
        raise ValueError('Judge manifest has changed')
    return generation, prepared, manifest


def validate_judgment(run, response):
    run = Path(run)
    generation, prepared, manifest = checked_judge_manifest(run)
    if not isinstance(response, dict) or response.get('case_id') not in manifest['cases']:
        raise ValueError('Unknown judge case')
    case = manifest['cases'][response['case_id']]
    prompt = (run/'judge/prompts'/f"{response['case_id']}.txt").read_text()
    if fingerprint(prompt) != case['prompt_hash']:
        raise ValueError('Judge prompt has changed')
    errors = []
    if response.get('winner') not in ('X', 'Y', 'tie'):
        errors.append('Invalid winner')
    if not isinstance(response.get('rationale'), str) or not response['rationale'].strip():
        errors.append('Missing rationale')
    scores = response.get('scores')
    if not isinstance(scores, dict) or set(scores) != {'X', 'Y'}:
        return ['scores must contain X and Y']
    for label in ('X', 'Y'):
        arm = case['labels'][label]
        request = next(r for r in generation['requests'].values() if r['group_id']==case['group_id'] and r['replicate']==case['replicate'] and r['arm']==arm)
        output = read_json(run/'validated'/f"{request['id']}.json")
        if fingerprint(output) != case['response_hashes'][label]:
            raise ValueError('Judged generation output has changed')
        rows = scores.get(label)
        if not isinstance(rows, dict) or set(rows) != set(case['target_ids']):
            errors.append('Judge target coverage mismatch')
            continue
        for key, row in rows.items():
            if not isinstance(row, dict):
                errors.append('Judge score row must be an object')
                continue
            for criterion in CRITERIA:
                value = row.get(criterion)
                applicable = criterion not in ('faithfulness', 'relevance') or bool(output['lines'][key]['lecture'])
                if not applicable:
                    if value is not None:
                        errors.append('Empty lecture must have null faithfulness/relevance')
                elif type(value) not in (int, float) or not 1 <= value <= 5:
                    errors.append('Invalid or missing applicable score')
            if row.get('abstention') not in ('appropriate', 'inappropriate', 'uncertain'):
                errors.append('Invalid abstention assessment')
            omitted = row.get('omitted_caption_ids')
            if not isinstance(omitted, list) or any(not isinstance(c,str) or c not in prepared['captions'] for c in omitted):
                errors.append('Invalid omitted caption IDs')
    if not isinstance(response.get('critical_errors'), list):
        errors.append('Missing critical_errors array')
    return errors


def import_judgment(run, response):
    run = Path(run)
    digest = fingerprint(response)
    write_json(run/'judge/raw'/f'{digest}.json', response)
    errors = validate_judgment(run, response)
    if errors:
        raise ValueError('; '.join(errors))
    target = run/'judge/validated'/f"{response['case_id']}.json"
    if target.exists() and read_json(target) != response:
        raise ValueError('Judge case already has a different valid result')
    write_json(target, response)
    return {'case_id': response['case_id'], 'valid': True, 'note': 'Judgment imported; this does not approve publication.'}


def report_run(run):
    run = Path(run)
    generation, prepared = verified_run(run)
    report = {'schema_version': 1, 'plan_hash': generation['plan_hash'], 'manifest_hash': generation['manifest_hash'], 'arms': {}}
    for arm in ('A_adapted', 'B', 'C'):
        requests = [r for r in generation['requests'].values() if r['arm']==arm]
        outputs = []
        for request in requests:
            path = run/'validated'/f"{request['id']}.json"
            if path.exists():
                response = read_json(path)
                if validate_response(response, request, prepared):
                    raise ValueError('Generation output no longer validates')
                outputs.append((request, response))
        lines = [entry for _, response in outputs for entry in response['lines'].values()]
        report['arms'][arm] = {'expected_calls': len(requests), 'valid_calls': len(outputs),
            'missing_calls': len(requests)-len(outputs), 'expected_lines': sum(len(r['target_ids']) for r in requests),
            'valid_lines': len(lines), 'code_only_lines': sum(not line['lecture'] for line in lines),
            'execution_metadata': [response.get('execution') for _,response in outputs]}
        if arm=='B':
            inside=total=0
            unmatched_inside=unmatched_total=0
            for request, response in outputs:
                for key, line in response['lines'].items():
                    anchor=prepared['lines'][key]['anchor']
                    for cid in {c for b in line['lecture'] for c in b['caption_ids']}:
                        if anchor is None:
                            unmatched_total += 1
                            unmatched_inside += cid in request['window_ids']
                        else:
                            total += 1
                            inside += anchor-20 <= prepared['captions'][cid]['start'] <= anchor+90
            report['arms'][arm]['window_agreement']={'direct':inside/total if total else None,'direct_denominator':total,
                'group_window':unmatched_inside/unmatched_total if unmatched_total else None,'group_denominator':unmatched_total}
    report['attempts'] = [read_json(p) for p in (run/'validation').glob('*.json')]
    report['malformed_json_attempts'] = len(list((run/'raw').glob('*.invalid.txt')))
    differences = {'B': {}, 'C': {}}
    comparisons = []
    primary_grouped = {}
    if (run/'judge/manifest.json').exists():
        _, _, judge_manifest = checked_judge_manifest(run)
        grouped = {}
        for path in (run/'judge/validated').glob('*.json'):
            judgment = read_json(path)
            if validate_judgment(run, judgment):
                raise ValueError('Judge output no longer validates')
            case = judge_manifest['cases'][judgment['case_id']]
            comparisons.append({'group':case['group_id'],'pair':case['pair'],'replicate':case['replicate'],'reversal':case['reversal'],
                'winner':case['labels'].get(judgment['winner'],'tie'),'critical_errors':judgment['critical_errors']})
            if 'A_adapted' not in case['pair']:
                labels = {arm: label for label, arm in case['labels'].items()}
                for criterion in CRITERIA:
                    deltas = []
                    for key in case['target_ids']:
                        c = judgment['scores'][labels['C']][key][criterion]
                        b = judgment['scores'][labels['B']][key][criterion]
                        if c is not None and b is not None:
                            deltas.append(c-b)
                    if deltas:
                        primary_grouped.setdefault((criterion,case['group_id']),[]).append(sum(deltas)/len(deltas))
                continue
            candidate = next(a for a in case['pair'] if a!='A_adapted')
            labels = {arm: label for label,arm in case['labels'].items()}
            for criterion in CRITERIA:
                deltas=[]
                for key in case['target_ids']:
                    left=judgment['scores'][labels[candidate]][key][criterion]
                    right=judgment['scores'][labels['A_adapted']][key][criterion]
                    if left is not None and right is not None:
                        deltas.append(left-right)
                if deltas:
                    grouped.setdefault((candidate,criterion,case['group_id']),[]).append(sum(deltas)/len(deltas))
        for (arm,criterion,group), values in grouped.items():
            differences[arm].setdefault(criterion,[]).append(sum(values)/len(values))
    primary = {}
    for criterion in CRITERIA:
        deltas = [sum(values)/len(values) for (name,group),values in primary_grouped.items() if name==criterion]
        primary[criterion] = {'group_count':len(deltas),'mean_C_minus_B':sum(deltas)/len(deltas) if deltas else None,'interval':paired_interval(deltas)}
    orders = {}
    for comparison in comparisons:
        key = (comparison['group'], tuple(comparison['pair']), comparison['replicate'])
        orders.setdefault(key,{})[comparison['reversal']] = comparison['winner']
    complete_orders = [values for values in orders.values() if set(values)=={0,1}]
    report['primary_B_vs_C'] = primary
    report['order_consistency'] = {'paired_cases':len(complete_orders),'consistent':sum(v[0]==v[1] for v in complete_orders)}
    report['pairwise']=comparisons
    report['quality_diagnostics']=quality_decision(differences,{})
    report['decision']='inconclusive_pending_review'
    write_json(run/'report.json',report)
    return report
