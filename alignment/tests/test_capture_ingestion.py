"""Validate viewer provenance, deduplication and the new-data-folder boundary."""
import json
from pathlib import Path

import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import panopto_capture, process_recordings

SESSION = 'f84d385a-47f1-4a23-8b87-b4c20169e8ef'
HOST = 'https://stanford-pilot.hosted.panopto.com'


def capture():
    rows = [{'id': 'a', 'seconds': 355, 'time': '5:55', 'text': 'Hello π'},
            {'id': 'b', 'seconds': 355, 'time': '5:55', 'text': 'Distinct same-time caption'}]
    return {'schema': 'cs221.panopto-captions.v1', 'session_id': SESSION,
            'recording_url': f'{HOST}/Panopto/Pages/Viewer.aspx?id={SESSION}',
            'title': 'CS221 on 10/20/2026 (Tue)', 'method': 'logged_in_viewer_dom',
            'completeness': {'passes': 2, 'stable': True, 'server_total_verified': False},
            'caption_count': len(rows), 'captions': rows,
            'transcript': ''.join(f"{r['text']}\n{r['time']}\n" for r in rows)}


def test_capture_preserves_absolute_seconds_unicode_and_distinct_equal_times():
    c = capture()
    segs = panopto_capture.validate(c, session=SESSION, host=HOST)
    assert [s['start'] for s in segs] == [355, 355]
    assert segs[0]['text'] == 'Hello π'
    assert panopto_capture.recording(c)['captions_capture'] == c


@pytest.mark.parametrize('field,value', [('transcript', 'tampered'), ('caption_count', 5),
                                        ('session_id', 'bad'), ('method', 'unknown'),
                                        ('recording_url', 'https://evil.test')])
def test_bad_capture_rejected(field, value):
    c = capture()
    c[field] = value
    with pytest.raises(ValueError):
        panopto_capture.validate(c)


def test_incomplete_capture_or_mismatched_session_rejected():
    c = capture()
    c['completeness']['stable'] = False
    with pytest.raises(ValueError):
        panopto_capture.validate(c)
    with pytest.raises(ValueError):
        panopto_capture.validate(capture(), session='another recording')


def test_new_folder_contains_notes_transcript_metadata_and_capture(tmp_path):
    c = capture()
    result = {'capture': c, 'picked': {'toy': {'trace': {'steps': []}, 'commit': 'abc', 'commit_time': 'date'}},
              'segments': panopto_capture.validate(c), 'date': '2026-10-20', 'title': c['title'],
              'session': SESSION, 'notes': ['toy']}
    assert process_recordings.save_data_folder(str(tmp_path), 'toy', result)
    folder = tmp_path / 'toy'
    assert (folder / 'transcript.txt').read_text() == c['transcript']
    assert json.loads((folder / 'transcript.panopto.capture.json').read_text()) == c
    assert (folder / 'trace.json').exists() and (folder / 'metadata.json').exists()
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert not process_recordings.save_data_folder(str(tmp_path), 'toy', result)
    assert before == {p.name: p.read_bytes() for p in folder.iterdir()}


@pytest.mark.parametrize('redo', [False, True])
def test_failed_recording_is_not_retried_for_duplicate_inbox_entries(tmp_path, monkeypatch, redo):
    calls = []
    def fail(*args):
        calls.append(args[0]['recording_session_id'])
        raise process_recordings.Stop('captions unavailable')
    monkeypatch.setattr(process_recordings, 'process_one', fail)
    monkeypatch.setattr(process_recordings.lecture_notes, '_git', lambda *args: '')
    monkeypatch.setattr(process_recordings.match_recordings, 'parse_readme', lambda text: {})
    inbox, report = tmp_path / 'inbox.json', tmp_path / 'report.json'
    rec = {'recording_title': 'Lecture', 'recording_session_id': SESSION}
    inbox.write_text(json.dumps({'recordings': [rec, rec]}))
    args = [str(inbox), '--lectures-repo', str(tmp_path), '--registry', str(tmp_path / 'registry.json'),
            '--report', str(report), '--dry-run'] + (['--redo'] if redo else [])
    assert process_recordings.main(args) == 1
    result = json.loads(report.read_text())
    assert calls == [SESSION] and len(result['failed']) == 1 and len(result['skipped']) == 1
