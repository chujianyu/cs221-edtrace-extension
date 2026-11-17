"""Shared immutable-run loading and source-only reference construction."""
import ast
from pathlib import Path
from .atomic_backend import valid_span, validate_references
from .code_context import relevant_context
from .import_outputs import verified_run, validate_response
from .store import fingerprint, read_json, write_json

INVENTORY_INSTRUCTION = '''Extract at most 8 important, nonduplicate atomic teaching facts from these lecture captions. Never fill a quota. Each fact must be a complete self-contained sentence with an explicit subject and verb, expressing one proposition supported by a complete original caption span. "Learning rate" and "away from the estimate" are fragments, NOT facts. Preserve conditions and negation. Do not invent examples or repair transcript uncertainties by adding knowledge. Avoid announcements and filler. Use concise English without "the professor says". Cite the smallest complete contiguous span. Return {"facts":[{"text":"...","caption_ids":["c0000"]}]}. If and only if there are no teaching facts, return {"facts":[],"no_teaching_facts":true}.'''
REFERENCE_INSTRUCTION = '''For every TARGET line, extract 1-2 concise atomic facts about what that exact line does, using only SOURCE. State one proposition per fact, including relevant conditions. Comments do not execute; definitions create callables without executing their bodies; display calls render rather than execute formulas. Do not assume missing implementations or numerical results. Also select 0-2 candidate lecture fact IDs ONLY when they teach this exact line's behavior or conceptual role; a shared keyword is insufficient. Imports, comments, signatures and bookkeeping usually need no lecture fact. Return {"lines":{"exact line ID":{"code_facts":["..."],"lecture_fact_ids":["f0001"]}}}. Include every target exactly once. These are source-only reference facts: no candidate explanation is provided.'''


def write_artifact(path, value):
    body = {k:v for k,v in value.items() if k!='artifact_hash'}
    write_json(path, {**body, 'artifact_hash': fingerprint(body)})


def read_artifact(path):
    saved = read_json(path)
    digest = saved.pop('artifact_hash', None)
    if digest != fingerprint(saved):
        raise ValueError('Evaluation artifact modified: ' + str(path))
    return {**saved, 'artifact_hash': digest}


def load_run(run, arm):
    run = Path(run)
    manifest, prepared = verified_run(run)
    requests = [r for r in manifest['requests'].values() if r['arm'] == arm and r['replicate'] == 0]
    if not requests:
        raise ValueError('No replicate-zero requests for selected arm')
    outputs, request_by_line, responses = {}, {}, {}
    for request in requests:
        if fingerprint((run / request['prompt_file']).read_text(encoding='utf-8')) != request['request_hash']:
            raise ValueError('Saved generation prompt changed')
        path = run / 'validated' / (request['id'] + '.json')
        response = read_json(path)
        errors = validate_response(response, request, prepared)
        if errors:
            raise ValueError('Invalid saved response: ' + '; '.join(errors[:3]))
        responses[request['id']] = response
        for key in request['target_ids']:
            if key in outputs:
                raise ValueError('Duplicate selected target')
            outputs[key] = response['lines'][key]
            request_by_line[key] = request
    return manifest, prepared, requests, outputs, request_by_line, responses


def build_inventory(models, prepared, output, caption_limit=None):
    captions = prepared['captions']
    items = list(captions.items())[:caption_limit]
    identity = fingerprint([prepared['transcript_hash'], models.identity, INVENTORY_INSTRUCTION, caption_limit])
    destination = output / 'lecture_inventory.json'
    chunks = {}
    if destination.exists():
        saved = read_artifact(destination)
        if saved['identity'] != identity:
            raise ValueError('Inventory configuration changed; use a new output directory')
        if saved['status'] == 'complete':
            return saved
        chunks = saved.get('chunks', {})

    def save():
        facts, rejected, failures = {}, [], []
        for chunk_start, result in sorted(chunks.items(), key=lambda pair:int(pair[0])):
            facts.update(result['facts']); rejected.extend(result['rejected'])
            if result['status'] != 'complete':
                failures.append({'chunk_start': int(chunk_start), 'error': result['error']})
        saved = {'identity': identity, 'facts': facts, 'rejected': rejected, 'failures': failures,
                 'chunks': chunks, 'caption_count': len(items), 'total_caption_count': len(captions),
                 'processed_chunks': len(chunks),
                 'status': 'complete' if not failures and len(chunks)==(len(items)+31)//32 and len(items)==len(captions) else 'incomplete',
                 'source_support_threshold': .5}
        write_artifact(destination,saved)
        return read_artifact(destination)

    for start in range(0, len(items), 32):
        if chunks.get(str(start),{}).get('status')=='complete':
            continue
        chunk = dict(items[start:start+32])
        result={'facts':{},'rejected':[],'status':'failed','error':'not evaluated'}
        for attempt in range(2):
            try:
                instruction=INVENTORY_INSTRUCTION + ('' if attempt==0 else '\nRetry: produce valid JSON with only supplied caption IDs and complete support.')
                answer = models.json(instruction, {'captions': chunk}, max_tokens=2000+attempt*500)
                entries=answer.get('facts')
                if not isinstance(entries,list) or (not entries and answer.get('no_teaching_facts') is not True):
                    raise ValueError('Empty extraction requires explicit no-teaching-facts decision')
                valid, rejected = [], []
                for fact in entries:
                    if not isinstance(fact,dict) or not isinstance(fact.get('text'),str) or not fact['text'].strip() or not valid_span(fact.get('caption_ids'),chunk):
                        rejected.append({'chunk_start':start,'fact':fact,'reason':'invalid provenance'})
                    else:valid.append(fact)
                premises=[' '.join(captions[c]['text'] for c in f['caption_ids']) for f in valid]
                scores=models.entail(list(zip(premises,[f['text'] for f in valid])))
                accepted={}
                for index,(fact,score) in enumerate(zip(valid,scores)):
                    if score<.5:
                        rejected.append({'chunk_start':start,'fact':fact,'score':score,'reason':'NLI support below 0.5'})
                    else:accepted[f'f{start:04d}_{index:02d}']={**fact,'source_entailment':score}
                result={'facts':accepted,'rejected':rejected,'status':'complete','no_teaching_facts':not entries}
                if entries and not accepted:
                    raise ValueError('All extracted facts rejected; reference availability unresolved')
                break
            except (ValueError,KeyError,TypeError) as exc:
                result.update(status='failed',error=str(exc))
        chunks[str(start)]=result
        saved=save()
        print(f'Lecture inventory: {min(start+32,len(items))}/{len(items)} captions; {len(saved["facts"])} accepted facts',flush=True)
    return save()


def reference_candidates(prepared, targets, inventory):
    """Search full-transcript inventory, independent of generator evidence R."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    import numpy as np
    ids = list(inventory)
    if not ids:
        return {key: [] for key in targets}
    texts = [inventory[k]['text'] for k in ids]
    queries = []
    source_lines = prepared['source'].splitlines()
    for key in targets:
        n = prepared['lines'][key]['line_number']
        # Local neighborhood gives expressions names/concepts; timestamp is only a prior.
        queries.append('\n'.join(source_lines[max(0,n-4):n+3]).replace('_', ' '))
    vectorizer = TfidfVectorizer(ngram_range=(1,2), sublinear_tf=True)
    matrix = vectorizer.fit_transform(texts + queries)
    similarity = (matrix[len(ids):] @ matrix[:len(ids)].T).toarray()
    result = {}
    for i, key in enumerate(targets):
        anchor = prepared['lines'][key].get('anchor')
        timing = np.zeros(len(ids))
        if anchor is not None:
            starts = [prepared['captions'][inventory[k]['caption_ids'][0]]['start'] for k in ids]
            timing = .12 * np.exp(-np.abs(np.asarray(starts) - anchor) / 90)
        chosen = np.argsort(-(similarity[i] + timing))[:5]
        result[key] = [ids[n] for n in chosen]
    return result


def batch_context(prepared, targets):
    numbers = [prepared['lines'][k]['line_number'] for k in targets]
    context = relevant_context(prepared['source'], numbers, prepared['file'])
    selected = set(context['line_numbers'])
    for node in ast.walk(ast.parse(prepared['source'])):
        if isinstance(node, ast.ClassDef) and any(node.lineno <= n <= node.end_lineno for n in numbers):
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.name == '__init__':
                    if child.end_lineno - child.lineno <= 60:
                        selected.update(range(child.lineno, child.end_lineno+1))
    source = prepared['source'].splitlines()
    context['line_numbers'] = sorted(selected)
    context['text'] = '\n'.join(f"{prepared['file']}:{n}: {source[n-1]}" for n in sorted(selected))
    return context


def syntax_facts(source, number):
    """Exact syntax facts for boilerplate where neighboring semantics mislead LMs."""
    if source.splitlines()[number-1].strip().startswith('#'):
        return ['This comment has no Python execution effect.']
    for node in ast.walk(ast.parse(source)):
        if getattr(node,'lineno',None)!=number:
            continue
        if isinstance(node,ast.ImportFrom):
            names=', '.join(a.name+(' as '+a.asname if a.asname else '') for a in node.names)
            return [f'Imports {names} from {node.module}.']
        if isinstance(node,ast.Import):
            names=', '.join(a.name+(' as '+a.asname if a.asname else '') for a in node.names)
            return [f'Imports {names}.']
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            return [f'Defines the callable {node.name} without executing its body.']
        if isinstance(node,ast.ClassDef):
            return [f'Defines the class {node.name}.']
    return None


def model_context(prepared,targets):
    context=batch_context(prepared,targets)
    # Source is already numbered; planner bookkeeping repeats no semantic evidence.
    return {k:context[k] for k in ('text','limitations','omitted_dependency_bodies')}


def build_references(models, prepared, targets, inventory, output, batch_size):
    facts = inventory['facts']
    candidates = reference_candidates(prepared, targets, facts)
    identity = fingerprint([prepared['source_hash'], prepared['transcript_hash'], models.identity,
                            REFERENCE_INSTRUCTION, fingerprint(inventory), targets, batch_size])
    path = output / 'references.json'
    if path.exists():
        result = read_artifact(path)
        if result['identity'] != identity:
            raise ValueError('Reference identity changed; use new output directory')
        if result['status'] == 'complete':
            return result
    records, failures = {}, []

    def reference_payload(batch):
        return {'source_context':model_context(prepared,batch),
                'targets':{k:prepared['lines'][k]['code'] for k in batch},
                'candidate_fact_ids_by_line':{k:candidates[k] for k in batch},
                'lecture_facts':{fid:facts[fid] for k in batch for fid in candidates[k]}}

    if hasattr(models,'prefetch'):
        jobs=[(REFERENCE_INSTRUCTION,reference_payload(targets[start:start+batch_size]),
               max(1000,len(targets[start:start+batch_size])*160)) for start in range(0,len(targets),batch_size)]
        # Oversized jobs are split by the normal fallback rather than silently truncated.
        safe=[]
        for job in jobs:
            try:models.request(*job);safe.append(job)
            except ValueError:pass
        models.prefetch(safe)

    def extract(batch):
        payload = reference_payload(batch)
        try:
            answer = models.json(REFERENCE_INSTRUCTION, payload, max_tokens=max(1000,len(batch)*160))
            rows = validate_references(answer, batch, payload['lecture_facts'])
            for key, row in rows.items():
                exact=syntax_facts(prepared['source'],prepared['lines'][key]['line_number'])
                if exact is not None:
                    row['code_facts']=exact
                    row['code_fact_origin']='python_syntax'
                else:row['code_fact_origin']='local_model'
            records.update(rows)
        except (ValueError, KeyError, TypeError) as exc:
            if len(batch) > 1:
                half = len(batch)//2; extract(batch[:half]); extract(batch[half:])
            else:
                failures.append({'line_id': batch[0], 'error': str(exc)})

    for start in range(0,len(targets),batch_size):
        batch = targets[start:start+batch_size]
        extract(batch)
        result = {'identity': identity, 'lines': records, 'failures': failures,
                  'status': 'complete' if len(records)==len(targets) and not failures else 'incomplete',
                  'reference_construction': 'source-only; candidate facts retrieved from full-transcript inventory, top 5 per line'}
        write_artifact(path,result)
        print(f'Source-only references: {min(start+batch_size,len(targets))}/{len(targets)} lines',flush=True)
    return read_artifact(path)
