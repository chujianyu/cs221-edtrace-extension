"""Validate source-identified explanation bundles before extension installation."""
from .store import fingerprint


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
