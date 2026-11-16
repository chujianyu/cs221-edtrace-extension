"""Export immutable, self-contained A/B/C requests for manual execution."""
import json
import random
from pathlib import Path
from .store import fingerprint, write_json
from .code_context import relevant_context

ARMS = ('A_adapted', 'B', 'C')


def sample_groups(groups, count, seed):
    if count == 0:
        return list(groups)
    rng = random.Random(seed)
    buckets = {}
    for group in groups:
        buckets.setdefault((group['kind'],group['has_unvisited']),[]).append(group)
    for bucket in buckets.values():
        rng.shuffle(bucket)
    selected = []
    while len(selected) < min(count,len(groups)):
        for key in sorted(buckets):
            if buckets[key] and len(selected) < count:
                selected.append(buckets[key].pop())
    return selected


def export_run(prepared, directory, count=15, replicates=2, arms=ARMS):
    if not arms or any(a not in ARMS for a in arms): raise ValueError("Unknown or empty arms")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    selected = sample_groups(prepared['groups'],count,prepared['config']['seed'])
    template_dir = Path(__file__).parent/'prompts'
    manifest = {'schema_version':1,'run_id':directory.name,'prepared_hash':prepared['artifact_id'],
                'lecture':prepared['lecture'],'recording_id':prepared['recording_id'],'requests':{},
                'sample_groups':[g['id'] for g in selected], 'replicates':replicates,
                'generator':{'model':None,'snapshot':None,'temperature':None,'top_p':None,'seed':None},
                'arms':list(arms), 'status':'exploratory_until_settings_and_judge_are_verified'}
    plan = {'primary':'selected_arm_quality_review' if len(arms)==1 else 'B_vs_C','secondary':None if len(arms)==1 else 'A_adapted_vs_B','sample_groups':manifest['sample_groups'],
            'seed':prepared['config']['seed'],'replicates':replicates,'margin':0.3,'confidence':0.95,
            'cost_ceiling_ratio':2.0,'human_calibration_complete':False,'holdout':'games'}
    manifest['plan_hash'] = fingerprint(plan)
    write_json(directory/'plan.json',plan)
    write_json(directory/'prepared.json',prepared)
    (directory/'shared').mkdir()
    (directory/'shared/source.txt').write_text(prepared['source'],encoding='utf-8')
    full_transcript = '\n'.join(f"[{cid} @ {c['start']}s] {c['text']}" for cid,c in prepared['captions'].items())
    (directory/'shared/transcript.txt').write_text(full_transcript,encoding='utf-8')
    for group in selected:
        code_context = relevant_context(prepared['source'], [prepared['lines'][k]['line_number'] for k in group['target_ids']], prepared['file'])
        write_json(directory/'shared'/'code_context'/f"{group['id']}.json", code_context)
        context = {key:{'code':prepared['lines'][key]['code'],'visits':prepared['lines'][key]['visits']} for key in group['target_ids']}
        if not prepared['config'].get('include_execution_visits',True):
            context={k:{'code':v['code']} for k,v in context.items()}
        for replicate in range(replicates):
            for arm in arms:
                rid=f'{directory.name}.{arm}.{group["id"]}.r{replicate}'
                arm_templates = template_dir if arm == 'C' else Path(__file__).parent/'archive/prompts'
                template=(arm_templates/f'{arm}.template.{"txt" if arm == "C" else "md"}').read_text()
                template=template[template.index('# External'):]
                template=template.replace('This template must be populated by the exporter before use. Run each populated request in a fresh conversation with the same model and settings.', 'Run this request in a fresh conversation. Use the same model and settings as the other requests in this experiment.')
                allowed = group['window_ids'] if arm=='A_adapted' else list(prepared['captions'])
                evidence='\n'.join(f"[{cid} @ {prepared['captions'][cid]['start']}s] {prepared['captions'][cid]['text']}" for cid in allowed)
                hint=''
                if arm=='C':
                    hint='Tentative timing hint: '+', '.join(group['window_ids'])+'\nThese captions are a tentative timing hint. Check the whole transcript and cite outside the hint whenever the evidence warrants it.'
                replacements={'CODE_CONTEXT':code_context['text']+'\nContext selection: '+json.dumps({k:v for k,v in code_context.items() if k != 'text'}),'TRACE_CONTEXT':json.dumps(context,ensure_ascii=False),
                              'TRANSCRIPT_EVIDENCE':evidence or '(No caption evidence available.)',
                              'HINT_SECTION':hint,'TARGET_GROUP':json.dumps({'id':group['id'],'target_ids':group['target_ids']}), 'REQUEST_ID':rid}
                for key,value in replacements.items():
                    template=template.replace('{{'+key+'}}',value)
                relative=f'prompts/{arm}/{group["id"]}.r{replicate}.txt'
                dest=directory/relative
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_text(template,encoding='utf-8')
                (directory/'returned'/arm).mkdir(parents=True,exist_ok=True)
                request={'id':rid,'arm':arm,'group_id':group['id'],'replicate':replicate,'target_ids':group['target_ids'],
                         'allowed_caption_ids':allowed,'window_ids':group['window_ids'],'prompt_file':relative,
                         'code_hash':fingerprint({'code_context':code_context,'context':context}),
                         'context_line_numbers':code_context['line_numbers'],
                         'code_context_file':f"shared/code_context/{group['id']}.json",
                         'code_context_hash':fingerprint(code_context),
                         'request_hash':fingerprint(template),'characters':len(template)}
                manifest['requests'][rid]=request
                write_json(directory/'response-templates'/arm/f"{group['id']}.r{replicate}.json",
                           {'request_id':rid,'execution':{'model':None,'interface':'external_chat'},
                            'lines':{key:{'what':['REPLACE_WITH_ACTUAL_EXPLANATION'],'lecture':[],'support_state':'code_only'} for key in group['target_ids']}})
    manifest['manifest_hash']=fingerprint(manifest)
    write_json(directory/'manifest.json',manifest)
    (directory/'RETURN_INSTRUCTIONS.txt').write_text('''# Return model outputs

Run every prompts/<arm>/<group>.r<replicate>.txt in a fresh conversation using the same model/settings. Save JSON only to returned/<arm>/<group>.r<replicate>.json. Copy the exact request_id and all target path:line keys. Every line needs a nonempty what array, a lecture array (which may be empty), and support_state. No API or paid calls are made by this exporter.

A lecture bullet requires text, caption_ids, t, and a verbatim quote. Use code_only when lecture is empty, otherwise lecture_supported. Return actual outputs, including refusals or failures, rather than silently omitting difficult requests. Preserve original raw text for failed JSON attempts.

Record model, model_snapshot, interface, temperature, top_p, seed, input_tokens, cached_input_tokens, output_tokens and latency_seconds in an optional execution object. Use null when unknown. Never invent usage statistics.

Then run: python -m explanations.build import RUN_DIRECTORY RESPONSE_JSON

The import validates structure, not semantic correctness. Judge prompts become available after comparable outputs have been imported. The pilot is not a release bundle.
''',encoding='utf-8')
    review = ['# Review the sampled code groups', '', 'Groups use Python structure, not a learned topic model. Inspect coherence and omitted dependencies before running.', '']
    for group in selected:
        review.extend([f"## {group['id']} ({group['kind']}; {len(group['target_ids'])} target lines)", '', '```python'])
        review.extend(f"{key}: {prepared['lines'][key]['code']}" for key in group['target_ids'])
        review.extend(['```', '', f"Context selection: shared/code_context/{group['id']}.json", ''])
    (directory/'GROUP_REVIEW.txt').write_text('\n'.join(review),encoding='utf-8')
    first = next((g for g in selected if g['window_ids']),selected[0])
    intro = ['# Start here', '', 'Use the same model/settings in a fresh conversation for each prompt. Start with the linked request(s):', '']
    for arm in arms:
        name=f"{first['id']}.r0"
        intro.append(f"- [{arm} prompt](prompts/{arm}/{name}.txt) → save JSON to `returned/{arm}/{name}.json`.")
    intro.extend(['', 'Copy request IDs exactly. Matching JSON skeletons are in response-templates/.', '',
                  f"This pilot contains {len(selected)} groups, {len({k for g in selected for k in g['target_ids']})} unique target lines, and {len(manifest['requests'])} prompts. Coverage: {'all prepared groups' if len(selected)==len(prepared['groups']) else 'sample only' }.", '',
                  'Review GROUP_REVIEW.txt and the source-context omissions before running. Check your model context limit; transcripts are not truncated. Games remains reserved. No paid calls have been made.'])
    (directory/'START_HERE.txt').write_text('\n'.join(intro)+'\n',encoding='utf-8')
    return manifest
