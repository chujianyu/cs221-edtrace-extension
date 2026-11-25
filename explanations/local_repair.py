"""Bounded local review, targeted repair, and source-grounded re-checking.

This stage never installs anything. Original artifacts are immutable; coverage,
rejected edits, open findings, and time limits are explicit in the new report.
"""
import argparse
import copy
import re
import time
from pathlib import Path

from .local_teaching import (Deadline, LocalRunner, LABELS, compile_cards,
                             indexed_evidence, review_markdown, validate_notes, usage_summary)
from .store import fingerprint, read_json, write_json

ROOT = Path(__file__).parent
CATEGORIES = {'correctness', 'precision', 'unsupported', 'repetition'}
SEVERITIES = {'high': 0, 'medium': 1, 'low': 2}


def load_review_input(source):
    source = Path(source)
    inputs, units, artifact = (read_json(source / name) for name in
                               ['inputs.json', 'units.json', 'explanations.json'])
    validate_notes(units, inputs['contexts'], inputs['evidence'])
    if compile_cards(units, inputs['contexts'], inputs['evidence']) != artifact['lines']:
        raise ValueError('Rendered explanations do not match the original units and evidence')
    return {'inputs': inputs, 'units': units, 'artifact': artifact,
            'artifact_hash': fingerprint({'inputs': inputs, 'units': units})}


def _indices(values, allowed):
    return isinstance(values, list) and all(type(i) is int and i in allowed for i in values)


def validate_audit(value, requested, source_count):
    checked, findings = value.get('checked'), value.get('findings')
    if not _indices(checked, set(requested)) or len(checked) != len(set(checked)) or set(checked) != set(requested):
        raise ValueError('Audit must explicitly check exactly the requested units')
    if not isinstance(findings, list):
        raise ValueError('Missing audit findings')
    for finding in findings:
        if (not isinstance(finding, dict) or type(finding.get('unit')) is not int or finding['unit'] not in requested
                or finding.get('category') not in CATEGORIES or finding.get('severity') not in SEVERITIES
                or not isinstance(finding.get('reason'), str) or not finding['reason'].strip()
                or not _indices(finding.get('sources'), set(range(source_count)))):
            raise ValueError('Invalid audit finding or evidence reference')
        if finding['category'] != 'repetition' and not finding['sources']:
            raise ValueError('Correctness findings require original source references')
    return value


def validate_repairs(value, allowed, source_count):
    edits = value.get('edits')
    if not isinstance(edits, list):
        raise ValueError('Expected an edits array')
    seen = set()
    for edit in edits:
        if not isinstance(edit, dict):
            raise ValueError('Each edit must be an object')
        index = edit.get('unit')
        if type(index) is not int or index not in allowed or index in seen or edit.get('action') not in {'replace', 'delete'}:
            raise ValueError('Only explicitly flagged units can be edited, once each')
        seen.add(index)
        if edit['action'] == 'replace':
            if (edit.get('label') not in LABELS or not isinstance(edit.get('text'), str)
                    or not edit['text'].strip() or len(edit['text'].split()) > 55
                    or not _indices(edit.get('sources'), set(range(source_count))) or not edit['sources']):
                raise ValueError('Invalid replacement or unsupported evidence index')
    return edits


def apply_repairs(units, edits, source_ids, contexts, evidence):
    result = copy.deepcopy(units)
    removed = set()
    for edit in edits:
        unit = result['units'][edit['unit']]
        if unit.get('locked_core'):
            raise ValueError('Verified core facts cannot be rewritten or deleted by the repair model')
        if edit['action'] == 'delete':
            removed.add(unit['id'])
        else:
            replacement = {'label': edit['label'], 'text': edit['text'],
                           'sources': list(dict.fromkeys(source_ids[i] for i in edit['sources']))}
            # A repair must preserve an external note's teaching role. Swapping
            # it for code commentary can invalidate its shared target bindings.
            old_kinds={evidence[s]['kind'] for s in unit['sources']}
            new_kinds={evidence[s]['kind'] for s in replacement['sources']}
            if old_kinds=={'external'} and new_kinds=={'code'}:
                raise ValueError('Cannot replace a textbook insight with code-only commentary; correct its original teaching point or leave it unreviewed')
            if unit['id'].startswith('simultaneous_games'):
                from .teaching_precision import precision_errors
                errors=precision_errors(unit['id'].split(':',1)[0],[replacement])
                if errors:raise ValueError(' '.join(errors))
            if all(unit[k] == replacement[k] for k in replacement):
                raise ValueError('A no-op replacement cannot resolve a finding')
            # Stable unit IDs keep shared bindings intact; the new artifact hash
            # and before/after report distinguish its content versions.
            unit.update(label=edit['label'], text=edit['text'],
                        sources=list(dict.fromkeys(source_ids[i] for i in edit['sources'])))
    result['units'] = [u for u in result['units'] if u['id'] not in removed]
    for uid in removed:
        original=next(u for u in units['units'] if u['id']==uid)
        affected=[k for k,r in units['lines'].items() if uid in r['unit_ids']]
        if len(affected)>1:
            retained={u['id']:u for u in result['units']}
            canonical=lambda text:' '.join(re.findall(r'\w+',text.lower()))
            if any(not any(v in retained and canonical(retained[v]['text'])==canonical(original['text'])
                           for v in units['lines'][key]['unit_ids']) for key in affected):
                raise ValueError('Cannot delete shared insight without an equivalent retained note on every binding')
    for row in result['lines'].values():
        row['unit_ids'] = [uid for uid in row['unit_ids'] if uid not in removed]
    validate_notes(result, contexts, evidence)
    by_id = {unit['id']: unit for unit in result['units']}
    for key, row in result['lines'].items():
        allowed = contexts[key].get('allowed_source_ids')
        if allowed is not None and any(
                not set(by_id[uid]['sources']) <= set(allowed)
                for uid in row['unit_ids']):
            raise ValueError('Repair crosses a teaching-unit evidence boundary')
    # Keep the writer's operational RL checks after review as well. Validate
    # complete topic groups, so a single edited note need not repeat its peers.
    from .teaching_precision import precision_errors
    for topic in ('interface','sarsa','q_learning','monte_carlo'):
        before=[u for u in units['units'] if u['id'].startswith(topic+':')]
        after=[u for u in result['units'] if u['id'].startswith(topic+':')]
        if before and not precision_errors(topic,before):
            errors=precision_errors(topic,after)
            if errors:raise ValueError('Repair regresses checked RL teaching requirements: '+' '.join(errors))
    return result


def _relative_edits(original, current, edits):
    positions = {u['id']: i for i, u in enumerate(current['units'])}
    return [{**edit, 'unit': positions[original['units'][edit['unit']]['id']]} for edit in edits]


def _remaining(deadline):
    return max(0, deadline.seconds - (deadline.clock() - deadline.started))


def _packet(data, indices, phase, extra_sources=(), current_units=None):
    units = data['units']['units']; contexts = data['inputs']['contexts']
    current = current_units or data['units']
    selected_ids = {units[i]['id'] for i in indices}
    related = {key: ctx for key, ctx in contexts.items()
               if selected_ids & set(data['units']['lines'][key]['unit_ids'])}
    context_ids = {uid for key in related for uid in current['lines'][key]['unit_ids']} - selected_ids
    siblings_units = [u for u in current['units'] if u['id'] in context_ids]
    used = set(extra_sources) | {s for i in indices for s in units[i]['sources']}
    used.update(s for u in siblings_units for s in u['sources'])
    used.update(s for ctx in related.values() for s in ctx.get('mandatory_source_ids', []))
    permissions = [set(ctx['allowed_source_ids']) for ctx in related.values() if 'allowed_source_ids' in ctx]
    if permissions and not used <= set.intersection(*permissions):
        raise ValueError('Repair packet crosses a teaching-unit evidence boundary')
    evidence = {sid: row for sid, row in data['inputs']['evidence'].items() if sid in used}
    mapping = {sid: i for i, sid in enumerate(evidence)}
    def representative_targets(i):
        rows=[{'id':key,'code':ctx['display'],'kind':ctx.get('kind')}
              for key,ctx in related.items() if units[i]['id'] in data['units']['lines'][key]['unit_ids']]
        return rows if len(rows)<=6 else [rows[round(j*(len(rows)-1)/5)] for j in range(6)]
    rows=[{'index':local,'label':units[i]['label'],'text':units[i]['text'],
           'sources':[mapping[s] for s in units[i]['sources']],
           'targets':representative_targets(i),
           'target_count':sum(units[i]['id'] in row['unit_ids'] for row in data['units']['lines'].values())}
          for local,i in enumerate(indices)]
    siblings = [{'id': 'context_' + str(local), 'label': u['label'], 'text': u['text'],
                 'sources': [mapping[s] for s in u['sources']],
                 'targets':[key for key in related if u['id'] in current['lines'][key]['unit_ids']][:12],
                 'target_count':sum(u['id'] in row['unit_ids'] for row in current['lines'].values())}
                for local, u in enumerate(siblings_units)]
    return {'phase': phase, 'units': rows, 'context_notes': siblings,
            'original_evidence': indexed_evidence(evidence),
            'required_checked_indices': list(range(len(rows)))}, evidence


def _groups(data, indices, limit=12):
    buckets = {}
    for i in indices:
        uid = data['units']['units'][i]['id']
        owners = [sid for key, row in data['units']['lines'].items() if uid in row['unit_ids']
                  for sid in data['inputs']['contexts'][key].get('mandatory_source_ids', [])]
        scopes = [data['inputs']['contexts'][key].get('allowed_source_ids')
                  for key, row in data['units']['lines'].items() if uid in row['unit_ids']]
        scoped = sorted({tuple(sorted(s)) for s in scopes if s is not None})
        key = ((owners[0] if owners else 'lecture'), fingerprint(scoped) if scoped else None)
        buckets.setdefault(key, []).append(i)
    return [rows[start:start + limit] for rows in buckets.values() for start in range(0, len(rows), limit)]


def _seeds(path, data):
    if path is None:
        return []
    package = read_json(path)
    if package.get('artifact_hash') != data['artifact_hash']:
        raise ValueError('Provided review findings belong to another explanation artifact')
    if not isinstance(package.get('findings'), list):
        raise ValueError('Provided findings must be an array')
    known = {u['id']: i for i, u in enumerate(data['units']['units'])}
    result = []
    for finding in package.get('findings', []):
        if (not isinstance(finding, dict) or finding.get('unit_id') not in known or finding.get('category') not in CATEGORIES
                or finding.get('severity') not in SEVERITIES
                or not isinstance(finding.get('reason'), str) or not finding['reason'].strip()
                or not isinstance(finding.get('source_ids'), list)
                or any(not isinstance(s, str) or s not in data['inputs']['evidence'] for s in finding['source_ids'])):
            raise ValueError('Invalid provided review finding')
        result.append({**finding, 'unit': known[finding['unit_id']], 'origin': 'provided_review'})
        if 'approved_edit' in finding and package.get('review_status') != 'source_checked':
            raise ValueError('Exact provided edits require an explicitly source-checked review package')
    return result


def _duplicates(data):
    by_id = {u['id']: (i, u) for i, u in enumerate(data['units']['units'])}
    result, flagged = [], set()
    for row in data['units']['lines'].values():
        seen = set()
        for uid in row['unit_ids']:
            i, unit = by_id[uid]
            text = ' '.join(re.findall(r'\w+', unit['text'].lower()))
            if text in seen and uid not in flagged:
                result.append({'unit': i, 'unit_id': uid, 'category': 'repetition', 'severity': 'low',
                    'reason': 'This target repeats the same explanation text in another note.',
                    'source_ids': unit['sources'], 'origin': 'exact_duplicate_check'})
                flagged.add(uid)
            seen.add(text)
    return result


def run_repair(source, output, runner_factory, budget_seconds=300, findings_path=None):
    """Cooperative worker; the CLI/process supervisor enforces the wall deadline."""
    if not 0 < budget_seconds <= 300:
        raise ValueError('The additional repair budget must be positive and no more than 300 seconds')
    deadline = Deadline(budget_seconds)
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output or source in output.parents:
        raise ValueError('Repair output must be separate from the immutable source run')
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a fresh repair output directory')
    data = load_review_input(source)
    units, contexts, evidence = data['units'], data['inputs']['contexts'], data['inputs']['evidence']
    global_sources = list(evidence)
    source_index = {sid: i for i, sid in enumerate(global_sources)}
    provided = _seeds(findings_path, data)
    from .teaching_precision import precision_findings
    findings = provided + precision_findings(data) + _duplicates(data)
    core_indices={i for i,u in enumerate(units['units']) if u.get('locked_core')}
    reviewed = {f['unit'] for f in findings}|core_indices
    model_reviewed=set()
    report = {'source': str(source), 'source_artifact_hash': data['artifact_hash'],
        'budget_seconds': budget_seconds, 'api_cost_usd': 0, 'timed_out': False,
        'errors': [], 'applied_unit_ids': [], 'changes': [], 'verification': [],
        'source_checked_core_unit_ids':[units['units'][i]['id'] for i in sorted(core_indices)],
        'target_review_scope':'Model packets show representative target examples; unit checks do not certify relevance for every binding.',
        'repair_implementation': fingerprint(Path(__file__).read_text()),
        'limit': 'Model review is an automatic proxy, not a proof of semantic correctness.'}
    write_json(output / 'review.json', {**report, 'status': 'running'})
    result, runner = copy.deepcopy(units), None

    # A supplied, source-checked correction is already the outcome of review.
    # Apply it exactly instead of letting a model paraphrase it back into error.
    for finding in provided:
        if 'approved_edit' not in finding:
            continue
        try:
            edit = dict(finding['approved_edit'])
            edit['unit'] = finding['unit']
            if edit.get('action') == 'replace':
                refs = edit.pop('source_ids', None)
                if not isinstance(refs, list) or any(not isinstance(s, str) or s not in source_index for s in refs):
                    raise ValueError('Provided correction references unknown source evidence')
                edit['sources'] = [source_index[s] for s in refs]
            validate_repairs({'edits': [edit]}, {finding['unit']}, len(global_sources))
            result = apply_repairs(result, _relative_edits(units, result, [edit]), global_sources, contexts, evidence)
            old = units['units'][finding['unit']]
            report['applied_unit_ids'].append(old['id'])
            report['changes'].append({'unit_id': old['id'], 'action': edit['action'], 'before': old,
                'after': next((u for u in result['units'] if u['id'] == old['id']), None),
                'origin': 'provided_source_checked_edit'})
            report['verification'].append({'unit': finding['unit'], 'supported': True, 'resolved': True,
                'method': 'provided_source_checked_edit',
                'reason': 'Exact reviewed correction; source artifact and evidence IDs match the reviewed version.'})
        except (ValueError, TypeError, KeyError) as exc:
            report['errors'].append({'phase': 'provided_edit_validation', 'unit': finding['unit'], 'error': str(exc)})

    def call(phase, seconds, payload, tokens):
        deadline.check()
        if seconds <= 0:
            raise TimeoutError('No time remains for ' + phase)
        runner.deadline = Deadline(min(seconds, _remaining(deadline)))
        instruction = (ROOT / 'prompts' / f'local_{phase}.template.txt').read_text()
        if hasattr(runner, 'fits') and not runner.fits(instruction, payload, tokens):
            raise ValueError(phase + ' packet exceeds local context budget')
        answer = runner.complete(instruction, payload, tokens)
        deadline.check()
        return answer

    def audit(current, seconds):
        start = time.monotonic()
        original_indices = {u['id']: i for i, u in enumerate(units['units'])}
        pending = [i for i, u in enumerate(current['units']['units']) if original_indices[u['id']] not in reviewed]
        def priority(index):
            uid=current['units']['units'][index]['id']
            related=[contexts[key] for key,row in current['units']['lines'].items() if uid in row['unit_ids']]
            topics={c.get('teaching_topic') for c in related}
            if 'sarsa' in topics:return 0
            if 'q_learning' in topics:return 1
            if 'monte_carlo' in topics:return 2
            if any(c.get('teaching_role')=='recap' for c in related):return 3
            if any(set(c.get('scope',[])) & {'SARSA','QLearning','ModelFreeMonteCarlo','EstimatedMDP'} for c in related):return 1
            return 2
        pending.sort(key=priority)
        for batch in _groups(current, pending,limit=6):
            left = min(seconds - (time.monotonic() - start), _remaining(deadline))
            if left <= 5:
                break
            packet, originals = _packet(current, batch, 'audit')
            try:
                for attempt in range(2):
                    left = min(seconds - (time.monotonic() - start), _remaining(deadline))
                    try:
                        answer = validate_audit(call('audit', left, packet, 700), list(range(len(batch))), len(originals))
                        break
                    except (ValueError, TypeError, KeyError) as exc:
                        if attempt: raise
                        packet = {**packet, 'validation_error': str(exc)
                            + '. checked must equal '+str(list(range(len(batch))))
                            + '; finding.unit must be in that list. Every sources entry must be an integer in '
                            +str(list(range(len(originals))))+'. Do not invent indices.'}
                        report.setdefault('audit_retries',[]).append({'error':str(exc),'units':len(batch)})
                ids = list(originals)
                for local in answer['checked']:
                    reviewed.add(original_indices[current['units']['units'][batch[local]]['id']])
                    model_reviewed.add(original_indices[current['units']['units'][batch[local]]['id']])
                for finding in answer['findings']:
                    uid = current['units']['units'][batch[finding['unit']]]['id']
                    findings.append({**finding, 'unit': original_indices[uid], 'unit_id': uid,
                        'source_ids': [ids[i] for i in finding['sources']], 'origin': 'local_model_review',
                        'status': 'unconfirmed_model_hypothesis'})
            except (ValueError, TypeError, KeyError, TimeoutError) as exc:
                report['errors'].append({'phase': 'audit', 'error': str(exc)})
                report['timed_out'] |= isinstance(exc, TimeoutError)
                break

    try:
        deadline.check()
        runner = runner_factory(deadline)
        deadline.check()
        # Accepted review findings get repair time first. Without them, discover
        # candidates through a bounded source-region audit before spending tokens.
        if not provided:
            audit(data, min(90, max(0, _remaining(deadline) - 150)))
        priorities = sorted(findings, key=lambda f: (SEVERITIES[f['severity']],
            0 if f['origin'] == 'provided_review' else 1, f['unit']))
        selected = list(dict.fromkeys(f['unit'] for f in priorities
                                     if f['unit_id'] not in report['applied_unit_ids']
                                     and not units['units'][f['unit']].get('locked_core')))[:6]
        for batch in _groups(data, selected, limit=4):
            if _remaining(deadline) <= 35:
                break
            source_ids = {s for f in findings if f['unit'] in batch for s in f['source_ids']}
            packet, originals = _packet(data, batch, 'repair', source_ids, result)
            ids = list(originals)
            local_index = {i: local for local, i in enumerate(batch)}
            packet['findings'] = [{'unit': local_index[f['unit']], 'category': f['category'], 'reason': f['reason'],
                'sources': [ids.index(s) for s in f['source_ids']]} for f in findings if f['unit'] in batch]
            try:
                answer = call('repair', min(80, _remaining(deadline) - 30), packet, 900)
                edits = validate_repairs(answer, set(range(len(batch))), len(ids))
                admissible = []
                for edit in edits:
                    normalized = {**edit, 'unit': batch[edit['unit']]}
                    if edit['action'] == 'replace':
                        normalized['sources'] = [source_index[ids[i]] for i in edit['sources']]
                    try:
                        apply_repairs(result, _relative_edits(units, result, admissible + [normalized]), global_sources, contexts, evidence)
                        admissible.append(normalized)
                    except ValueError as exc:
                        report['errors'].append({'phase': 'repair_validation', 'unit': normalized['unit'], 'error': str(exc)})
                if not admissible:
                    continue
                requested = [edit['unit'] for edit in admissible]
                used_sources = {global_sources[i] for edit in admissible for i in edit.get('sources', [])}
                check, check_evidence = _packet(data, requested, 'verify', source_ids | used_sources, result)
                check_ids = list(check_evidence)
                check_map = {i: local for local, i in enumerate(requested)}
                check['findings'] = [{'unit': check_map[f['unit']], 'category': f['category'], 'reason': f['reason']}
                                     for f in findings if f['unit'] in check_map]
                check['proposed_edits'] = [{**edit, 'unit': check_map[edit['unit']],
                    **({'sources': [check_ids.index(global_sources[i]) for i in edit['sources']]}
                       if edit['action'] == 'replace' else {})} for edit in admissible]
                answer = call('verify', min(65, _remaining(deadline)), check, 500)
                verdicts = answer.get('verdicts')
                expected = set(range(len(requested)))
                if (not isinstance(verdicts, list) or len(verdicts) != len(expected)
                        or any(not isinstance(v, dict) or type(v.get('unit')) is not int
                               or type(v.get('supported')) is not bool or type(v.get('resolved')) is not bool
                               or not isinstance(v.get('reason'), str) or not v['reason'].strip() for v in verdicts)
                        or {v['unit'] for v in verdicts} != expected):
                    raise ValueError('Verification must explicitly support AND resolve every proposed edit')
                mapped = [{**v, 'unit': requested[v['unit']]} for v in verdicts]
                report['verification'].extend(mapped)
                accepted = {v['unit'] for v in mapped if v['supported'] and v['resolved']}
                approved = [edit for edit in admissible if edit['unit'] in accepted]
                result = apply_repairs(result, _relative_edits(units, result, approved), global_sources, contexts, evidence)
                for edit in approved:
                    old = units['units'][edit['unit']]
                    report['applied_unit_ids'].append(old['id'])
                    report['changes'].append({'unit_id': old['id'], 'action': edit['action'], 'before': old,
                        'after': next((u for u in result['units'] if u['id'] == old['id']), None)})
                    reviewed.add(edit['unit'])
            except (ValueError, TypeError, KeyError, TimeoutError) as exc:
                report['errors'].append({'phase': 'repair_or_verify', 'error': str(exc)})
                report['timed_out'] |= isinstance(exc, TimeoutError)
        if _remaining(deadline) > 10:
            audit({**data, 'units': result}, _remaining(deadline))
    except (ValueError, TypeError, KeyError, OSError, TimeoutError) as exc:
        report['errors'].append({'phase': 'startup', 'error': str(exc)})
        report['timed_out'] |= isinstance(exc, TimeoutError)
    applied = set(report['applied_unit_ids'])
    report.update(model_reviewed_unit_ids=[units['units'][i]['id'] for i in sorted(model_reviewed)],findings=findings,
        open_findings=[f for f in findings if units['units'][f['unit']]['id'] not in applied],
        reviewed_unit_ids=[units['units'][i]['id'] for i in sorted(reviewed)],
        unreviewed_unit_ids=[u['id'] for i, u in enumerate(units['units']) if i not in reviewed],
        model=getattr(runner, 'identity', None), usage=usage_summary(getattr(runner, 'calls', [])))
    report['token_accounting_complete'] = all(type(c['receipt'].get(k)) is int for c in getattr(runner,'calls',[]) for k in ('input_tokens','output_tokens'))
    report['trusted_correction_count'] = sum(c.get('origin') == 'provided_source_checked_edit' for c in report['changes'])
    report['model_hypotheses'] = [f for f in findings if f['origin'] == 'local_model_review']
    report['status'] = 'needs_review' if report['open_findings'] or report['unreviewed_unit_ids'] or report['errors'] else 'model_review_complete'
    cards = compile_cards(result, contexts, evidence)
    assert set(cards) == set(data['artifact']['lines'])
    assert all(cards[k]['primary_time'] == data['artifact']['lines'][k]['primary_time'] for k in cards)
    write_json(output / 'inputs.json', data['inputs'])
    write_json(output / 'units.json', result)
    write_json(output / 'explanations.json', {**data['artifact'], 'lines': cards,
        'status': 'awaiting_user_review', 'repair_status': report['status']})
    text = review_markdown(cards, contexts, 'Repaired local explanation preview')
    text += f"\n## Review coverage\n\nApplied {len(applied)} unit edits; {len(report['open_findings'])} unresolved review items; {len(report['unreviewed_unit_ids'])} units not reviewed. Status: {report['status']}. Automatic model findings are unconfirmed hypotheses, not established bugs.\n"
    (output / 'review.md').write_text(text)
    report['wall_seconds'] = deadline.clock() - deadline.started
    report['result_units_hash']=fingerprint(result)
    report['budget_overrun_seconds'] = max(0, report['wall_seconds'] - budget_seconds)
    write_json(output / 'review.json', report)
    write_json(output / 'run.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--model-path', type=Path, required=True)
    parser.add_argument('--findings', type=Path)
    parser.add_argument('--budget-seconds', type=float, default=300)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        report = run_repair(args.source, args.out,
            lambda deadline: LocalRunner(args.model_path, args.out, deadline), args.budget_seconds, args.findings)
    else:
        from .local_repair_budget import supervised_repair
        report = supervised_repair(args.source, args.out, args.model_path, args.budget_seconds, args.findings)
    print(f"Repair: {report['status']}; {len(report['applied_unit_ids'])} edits; {report['wall_seconds']:.1f}s. {args.out / 'review.md'}")


if __name__ == '__main__': main()
