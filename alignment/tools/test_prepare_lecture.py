"""Offline tests for historical note selection and safe lecture preparation."""

import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import prepare_lecture as prep


SHA = "a" * 40
NOTES = "https://stanford-cs221.github.io/lectures/?trace=example"
RECORDING = "https://example.org/recording?id=123"


class FakeGitHub:
    def __init__(self):
        self.calls = []
        self.chosen = {"sha": SHA, "commit": {"committer": {"date": "2026-10-20T21:50:00Z"}}}
        self.commits = [self.chosen]
        self.content = json.dumps({"files": {"example.py": 'text("Hello")\n'}, "steps": [
            {"stack": [{"path": "example.py", "line_number": 1, "function_name": "main", "code": 'text("Hello")'}],
             "renderings": [{"type": "markdown", "data": "Hello"}]}]}).encode()

    def get_json(self, url):
        self.calls.append(url)
        return self.commits if "?" in url else self.chosen

    def get_bytes(self, url):
        self.calls.append(url)
        return self.content


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "data"
        self.client = FakeGitHub()

    def run_preparation(self, **kwargs):
        return prep.prepare_lecture(NOTES, RECORDING, "2026-10-20", root=self.root, client=self.client, **kwargs)

    def test_start_cutoff_uses_lecture_timezone(self):
        self.assertEqual(prep.cutoff_for("2026-10-20", "15:00"), "2026-10-20T22:00:00Z")
        self.assertEqual(prep.cutoff_for("2026-12-01", "15:00"), "2026-12-01T23:00:00Z")

    def test_date_only_cutoff_and_invalid_clock_times(self):
        self.assertEqual(prep.cutoff_for("2026-10-20"), "2026-10-21T06:59:59Z")
        for value in ["25:00", "3:00", "15:99"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                prep.cutoff_for("2026-10-20", value)
        with self.assertRaisesRegex(ValueError, "does not exist"):
            prep.cutoff_for("2026-03-08", "02:30")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            prep.cutoff_for("2026-11-01", "01:30")

    def test_frozen_trace_download_and_provenance(self):
        result = self.run_preparation(start_time="15:00")
        query = parse_qs(urlsplit(self.client.calls[0]).query)
        self.assertEqual(query['path'], ['var/traces/example.json'])
        self.assertEqual(query['until'], ['2026-10-20T22:00:00Z'])
        self.assertIn(f'/{SHA}/var/traces/example.json', self.client.calls[1])
        folder = self.root / 'example'
        self.assertEqual((folder / 'trace.json').read_bytes(), self.client.content)
        metadata = json.loads((folder / 'metadata.json').read_text())
        self.assertEqual(metadata['notes_commit'], SHA)
        self.assertEqual(metadata['notes_selection_method'], 'latest_trace_change_before_start')
        self.assertIn('candidate', metadata['notes_version_status'])
        self.assertEqual((folder / 'example.py').read_text(), 'text("Hello")\n')
        self.assertFalse(result['reused'])
        self.assertFalse((folder / 'labels.json').exists())
        self.assertFalse((folder / 'transcript.txt').exists())

    def test_date_only_selection_stays_provisional(self):
        self.run_preparation()
        metadata = json.loads((self.root / 'example' / 'metadata.json').read_text())
        self.assertEqual(metadata['notes_selection_method'], 'latest_trace_change_by_end_of_day')
        self.assertIsNone(metadata['lecture_start_time'])

    def test_override_resolves_full_sha_without_date_search(self):
        self.run_preparation(commit='a' * 7)
        self.assertTrue(self.client.calls[0].endswith('/commits/aaaaaaa'))
        self.assertNotIn('?', self.client.calls[0])

    def test_identical_rerun_preserves_every_existing_file(self):
        self.run_preparation()
        folder = self.root / 'example'
        (folder / 'annotations_human.json').write_text('{"human":"original"}')
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        result = self.run_preparation()
        self.assertTrue(result['reused'])
        self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_reformatted_existing_trace_is_reused_without_rewriting(self):
        self.run_preparation()
        p = self.root / 'example' / 'trace.json'
        p.write_text(json.dumps(json.loads(p.read_text()), indent=4))
        before = p.read_bytes()
        self.assertTrue(self.run_preparation()['reused'])
        self.assertEqual(p.read_bytes(), before)

    def test_different_trace_cannot_replace_human_data(self):
        self.run_preparation()
        folder = self.root / 'example'
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        trace = json.loads(self.client.content)
        trace['files']['example.py'] = 'text("Changed")\n'
        self.client.content = json.dumps(trace).encode()
        with self.assertRaisesRegex(ValueError, 'different or incomplete'):
            self.run_preparation()
        self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_other_recording_does_not_reuse_same_folder(self):
        self.run_preparation()
        p = self.root / 'example' / 'metadata.json'
        metadata = json.loads(p.read_text())
        metadata['recording_url'] = 'https://example.org/another-video'
        p.write_text(json.dumps(metadata))
        with self.assertRaisesRegex(ValueError, 'another recording/date'):
            self.run_preparation()

    def test_missing_historical_trace_leaves_no_folder(self):
        self.client.commits = []
        with self.assertRaisesRegex(ValueError, 'No historical trace'):
            self.run_preparation()
        self.assertFalse(self.root.exists())

    def test_bad_trace_leaves_no_partial_dataset(self):
        for content in [b'not json', b'{}', b'{"files":{"example.py":"x"},"steps":[]}']:
            self.client.content = content
            with self.subTest(content=content), self.assertRaises(ValueError):
                self.run_preparation()
            self.assertFalse(self.root.exists())

    def test_bad_inputs_do_not_issue_downloads(self):
        for kwargs in [{'commit': 'main'}, {'repository': '../invalid/repo'}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_preparation(**kwargs)
        for notes in ['https://example.org/?trace=../escape', 'https://example.org/?trace=a&trace=b', 'file:///tmp/x']:
            with self.subTest(notes=notes), self.assertRaises(ValueError):
                prep.lecture_name(notes)
        self.assertEqual(self.client.calls, [])

    def test_network_errors_are_actionable(self):
        for error, text in [(HTTPError('https://api.github.com', 403, 'rate limit', {}, None), 'rate limit'),
                            (HTTPError('https://api.github.com', 404, 'missing', {}, None), 'not found'),
                            (URLError('offline'), 'network')]:
            with self.subTest(error=error), patch.object(prep, 'urlopen', side_effect=error):
                with self.assertRaisesRegex(ValueError, text):
                    prep.GitHub().get_bytes('https://api.github.com/repos/example/repo/commits')


if __name__ == '__main__':
    unittest.main()
