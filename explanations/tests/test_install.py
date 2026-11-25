import pytest

from explanations.install import check_installable
from explanations.store import fingerprint


def bundle(**changes):
    value = dict(schema_version=1, private_demo=True, source_hash='source',
                 file='example.py', lines={'1': {'review_status': 'unreviewed'}},
                 publication_mode='unreviewed_private_preview',
                 preview_authorization_hash='authorized', quality_review='not_completed')
    value.update(changes)
    return dict(value, artifact_id=fingerprint(value))


def test_unreviewed_bundle_requires_explicit_installation_opt_in():
    value = bundle()
    with pytest.raises(ValueError, match='opt-in'):
        check_installable(value)
    assert check_installable(value, allow_unreviewed_preview=True) is value


def test_source_or_note_tampering_is_rejected():
    value = bundle()
    value['lines']['1']['what'] = ['Changed after hashing.']
    with pytest.raises(ValueError, match='hash mismatch'):
        check_installable(value, allow_unreviewed_preview=True)


def test_preview_cannot_claim_review_was_completed():
    with pytest.raises(ValueError, match='quality review'):
        check_installable(bundle(lines={'1': {'review_status': 'reviewed'}}),
                          allow_unreviewed_preview=True)


def test_reviewed_release_requires_decision_provenance():
    with pytest.raises(ValueError, match='reviewed decision'):
        check_installable(bundle(publication_mode='reviewed'))
