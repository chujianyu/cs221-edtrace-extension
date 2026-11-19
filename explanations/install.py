"""Install a complete local preview as the extension's saved explanations: extension/data/explanations/<lecture>.json.

The extension looks the bundle up by lecture name and shows it only when the current notes match its
source_hash (or one of compatible_source_hashes). Timestamps live separately in the ingest pipeline's mapping files.
"""
import argparse
from pathlib import Path

from .bundle import preview_bundle
from .import_outputs import verified_run
from .store import fingerprint, read_json, write_json


def check_installable(artifact, allow_unreviewed_preview=False):
    """The checks a bundle must pass before the extension ships it (formerly in extension/tools/build_data.py)."""
    checked = dict(artifact)
    if checked.pop('artifact_id', None) != fingerprint(checked):
        raise ValueError('Explanation artifact hash mismatch')
    if artifact.get('schema_version') != 1 or not artifact.get('private_demo'):
        raise ValueError('Unsupported explanation bundle')
    if not isinstance(artifact.get('source_hash'), str) or not artifact.get('file') or not artifact.get('lines'):
        raise ValueError('Explanation bundle has no source identity or lines')
    if artifact.get('publication_mode') == 'unreviewed_private_preview':
        if not allow_unreviewed_preview or not artifact.get('preview_authorization_hash'):
            raise ValueError('Unreviewed preview requires explicit opt-in and authorization record')
        if artifact.get('quality_review') != 'not_completed' or any(v.get('review_status') != 'unreviewed' for v in artifact['lines'].values()):
            raise ValueError('Preview must not claim quality review')
    elif not artifact.get('decision_hash'):
        raise ValueError('Explanation bundle has no reviewed decision')
    return artifact


def install(run, output, extension_data, authorization, arm='C'):
    run, output, extension_data = map(Path, (run, output, extension_data))
    manifest, prepared = verified_run(run)
    lecture = prepared['lecture']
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
    check_installable(artifact, allow_unreviewed_preview=True)
    write_json(output / f'{lecture}.json', artifact)
    write_json(destination, artifact)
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
