"""Build canonical source identities and structural targets without model calls."""
import ast
from pathlib import Path
from alignment import align
from .store import fingerprint, source_hash, read_json
from .code_context import structural_groups, lecture_groups


def prepare(root, lecture, config=None):
    root = Path(root)
    config = config or read_json(root / 'explanations/config.json')
    directory = root / 'alignment/data' / lecture
    trace = read_json(directory / 'trace.json')
    path = lecture + '.py'
    source = trace['files'][path]
    source_lines = source.splitlines()
    parsed = ast.parse(source)
    hidden = set(trace.get('hidden_line_numbers', {}).get(path, []))
    blocks = [n for n in ast.walk(parsed) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.Try))]
    statements = [n for n in ast.walk(parsed) if isinstance(n, ast.stmt) and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.Try))]
    records = {}
    for number, text in enumerate(source_lines, 1):
        if not text.strip():
            continue
        containers = [n for n in blocks if n.lineno <= number <= n.end_lineno]
        owner = min(containers, key=lambda n: n.end_lineno-n.lineno) if containers else None
        atomic = [n for n in statements if n.lineno <= number <= n.end_lineno]
        statement = min(atomic, key=lambda n:n.end_lineno-n.lineno) if atomic else None
        key = f'{path}:{number}'
        records[key] = {'path':path, 'line_number':number, 'code':text, 'hidden':number in hidden,
                        'step_indices':[], 'visits':[], 'anchor':None,
                        'block':f'{type(owner).__name__}:{owner.lineno}' if owner else 'module',
                        'kind':type(owner).__name__ if owner else 'module',
                        'statement_start':statement.lineno if statement else number,
                        'statement_end':statement.end_lineno if statement else number}
    output = align.build_output(str(directory/'trace.json'), str(directory/'transcript.txt'))
    for index, step in enumerate(trace['steps']):
        frame = step['stack'][-1]
        key = f"{frame['path']}:{frame['line_number']}"
        if key not in records:
            continue
        record = records[key]
        if record['code'].strip() != frame['code'].strip():
            raise ValueError(f'Trace/source mismatch at {key}, step {index}')
        record['step_indices'].append(index)
        # Preserve all visit identities. Only compact scalar values go into prompts.
        values = {k:v for k,v in step.get('env', {}).items() if isinstance(v,(str,int,float,bool,type(None))) and len(str(v)) <= 120}
        record['visits'].append({'step':index, 'stack':[{'path':f['path'],'line':f['line_number'],'function':f['function_name']} for f in step['stack']], 'scalar_values':values})
        if record['anchor'] is None:
            record['anchor'] = output['steps'][index]['seconds']
    segments = align.load_transcript(str(directory/'transcript.txt'))
    recording = config['recordings'].get(lecture, lecture)
    if recording == 'backprop_linear_regression':
        combined = align.load_transcript(str(root/'alignment/data/backprop_linreg/transcript.txt'))
        split = align.load_transcript(str(root/'alignment/data/backpropagation/transcript.txt')) + align.load_transcript(str(root/'alignment/data/linear_regression/transcript.txt'))
        if combined != split:
            raise ValueError('Combined recording differs from split captions')
        segments = combined
    captions = {f'c{i:04d}':{'start':s['start'], 'text':s['text']} for i,s in enumerate(segments)}
    groups = (lecture_groups(source, records, config['target_group_count']) if config.get('target_group_count')
              else structural_groups(source, records, config['max_targets_per_group']))
    for group in groups:
        anchors = [records[k]['anchor'] for k in group['target_ids'] if records[k]['anchor'] is not None]
        available = [cid for cid,c in captions.items() if any(a-config['window_before_seconds'] <= c['start'] <= a+config['window_after_seconds'] for a in anchors)]
        ranked = sorted(available, key=lambda cid:(min(abs(captions[cid]['start']-a) for a in anchors),cid))
        chosen, size = [], 0
        for cid in ranked:
            length = len(captions[cid]['text'])
            if size + length <= config['max_window_characters']:
                chosen.append(cid)
                size += length
        group['oversized_statement'] = len(group['target_ids']) > config['max_targets_per_group']
        group['window_ids'] = sorted(chosen)
        group['window_truncated'] = len(chosen) < len(available)
        group['has_unvisited'] = any(not records[k]['step_indices'] for k in group['target_ids'])
    result = {'schema_version':1,'lecture':lecture,'file':path,'source':source,'source_hash':source_hash(source),
              'recording_id':recording,'transcript_hash':fingerprint(captions),'captions':captions,'lines':records,'groups':groups,
              'context_builder_hash':source_hash(Path(__file__).with_name('code_context.py').read_text()),
              'config':config,'trace_hash':fingerprint(trace), 'aligner_hash':source_hash(Path(align.__file__).read_text())}
    result['artifact_id'] = fingerprint(result)
    return result
