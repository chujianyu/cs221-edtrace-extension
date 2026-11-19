"""Install a complete local preview without rebuilding timestamps or the lecture index."""
import argparse
from pathlib import Path

from .bundle import preview_bundle
from .import_outputs import verified_run
from .store import fingerprint, read_json, source_hash, write_json


def install(run, output, extension_data, authorization, arm='C'):
    from extension.tools.build_data import attach_explanations

    run, output, extension_data = map(Path, (run, output, extension_data))
    manifest, prepared = verified_run(run)
    lecture = prepared['lecture']
    data = read_json(extension_data / f'{lecture}.json')
    if source_hash(data['source']) != prepared['source_hash'] or data['file'] != prepared['file']:
        raise ValueError('Extension source differs from the validated explanation source')
    destination = extension_data / 'explanations' / f'{lecture}.json'
    old = read_json(destination) if destination.exists() else None
    if old:
        checked = dict(old)
        if checked.pop('artifact_id', None) != fingerprint(checked):
            raise ValueError('Existing explanation artifact hash mismatch')
    artifact = preview_bundle(run, arm, output, private_demo=True, authorization=authorization)
    if old and old['source_hash'] == artifact['source_hash']:
        for key in ('compatible_source_hashes', 'source_compatibility_review_hash'):
            if key in old:
                artifact[key] = old[key]
        write_json(output / 'previous-installations' / f"{lecture}-{old['artifact_id']}.json", old)
    elif data.get('source_hash') == artifact['source_hash']:
        artifact['compatible_source_hashes'] = data.get('compatible_source_hashes', [])
    requests = [r for r in manifest['requests'].values() if r['arm'] == arm and r['replicate'] == 0]
    full = all(set(r['allowed_caption_ids']) == set(prepared['captions']) for r in requests)
    if manifest.get('protocol')=='expert_notes_v1':full=manifest['method']=='full'
    artifact['generation_method'] = 'full_transcript' if full else ('qwen_selected' if manifest.get('method')=='qwen_selected' else 'fact_guided' if manifest.get('run_id') == 'fact_guided' else 'selected_evidence')
    artifact['generation_run'] = str(run)
    if manifest.get('generation_transport')=='qwen-source-bound-v1':
        generation=read_json(run/'generation.json')
        generator=generation['backend']
        artifact['generation_backend']=generator['backend']
        artifact['generator_model']=generator['model']
        artifact['generator_snapshot']=generator.get('model_snapshot')
        artifact['generator_identity']=fingerprint(generator)
        artifact['generation_pipeline_identity']=fingerprint({k:v for k,v in generation.items() if k!='manifest'})
        artifact['generation_stages']=generation.get('stages',[])
        artifact['generation_limits']={'draft_output_tokens':generation.get('draft_max_tokens'),'final_output_tokens':generation['max_tokens']}
    for row in artifact['lines'].values():
        row['search_basis'] = 'full_transcript' if full else 'selected_lecture_facts'
    artifact.pop('artifact_id', None)
    artifact['artifact_id'] = fingerprint(artifact)
    write_json(output / f'{lecture}.json', artifact)
    # attach_explanations writes only the sidecar. The existing lecture JSON and
    # lectures.json remain untouched, including source compatibility and alignment.
    attached = attach_explanations(data, output, extension_data, True, True)
    if attached != data:
        write_json(extension_data / f'{lecture}.json', attached)
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--out', type=Path, default=Path('explanations/output'))
    parser.add_argument('--extension-data', type=Path, default=Path('extension/data'))
    parser.add_argument('--authorization', required=True, help='explicit local unreviewed-preview authorization')
    args = parser.parse_args()
    artifact = install(args.run, args.out, args.extension_data, args.authorization)
    print(f"Installed {artifact['generation_method']}: {len(artifact['lines'])} {artifact['lecture']} lines (unreviewed).")


if __name__ == '__main__':
    main()
