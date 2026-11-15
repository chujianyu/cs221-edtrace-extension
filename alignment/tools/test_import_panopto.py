import copy
import json
from pathlib import Path
import tempfile
import unittest

from import_panopto import import_capture, scan_downloads, validate


SESSION = 'f84d385a-47f1-4a23-8b87-b4c20169e8ef'


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'capture.json'
        self.out = self.root / 'data'
        self.capture = {'schema': 'cs221.panopto-captions.v1', 'session_id': SESSION,
                        'recording_url': f'https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id={SESSION}',
                        'completeness': {'passes': 2, 'stable': True, 'server_total_verified': False},
                        'caption_count': 3, 'captions': [
                            {'id': 'a', 'time': '48:14', 'seconds': 2894, 'text': 'Previous topic'},
                            {'id': 'b', 'time': '48:42', 'seconds': 2922, 'text': 'Policy gradient'},
                            {'id': 'c', 'time': '1:26:03', 'seconds': 5163, 'text': 'Until next time'}],
                        'transcript': 'Previous topic\n48:14\nPolicy gradient\n48:42\nUntil next time\n1:26:03\n'}
        self.write()

    def write(self):
        self.path.write_text(json.dumps(self.capture))

    def test_full_import_and_exact_rerun(self):
        self.assertEqual(import_capture(self.path, self.out), 3)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.assertEqual(import_capture(self.path, self.out), 3)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})
        self.assertEqual((self.out / 'transcript.txt').read_text(), self.capture['transcript'])

    def test_split_preserves_absolute_times_and_full_capture(self):
        self.assertEqual(import_capture(self.path, self.out, start='48:42'), 2)
        text = (self.out / 'transcript.txt').read_text()
        self.assertTrue(text.startswith('Policy gradient\n48:42\n'))
        self.assertEqual(json.loads((self.out / 'panopto_capture.json').read_text())['caption_count'], 3)
        other = self.root / 'before'
        self.assertEqual(import_capture(self.path, other, end='48:42'), 1)

    def test_conflicts_preserve_transcripts_and_annotations(self):
        self.out.mkdir()
        (self.out / 'transcript.txt').write_text('Existing transcript')
        (self.out / 'labels.json').write_text('{"human":"checked"}')
        with self.assertRaisesRegex(ValueError, 'different content'):
            import_capture(self.path, self.out)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['labels.json', 'transcript.txt'])
        self.assertEqual((self.out / 'transcript.txt').read_text(), 'Existing transcript')

    def test_wrong_session_is_rejected_before_writing(self):
        with self.assertRaisesRegex(ValueError, 'different recording'):
            import_capture(self.path, self.out, expected_session='0' * 36)
        self.assertFalse(self.out.exists())

    def test_incomplete_or_inconsistent_captures_fail(self):
        variants = [lambda c: c.update(caption_count=4), lambda c: c['completeness'].update(stable=False),
                    lambda c: c['completeness'].update(passes=1), lambda c: c.update(transcript='tampered'),
                    lambda c: c['captions'][1].update(id='a'), lambda c: c['captions'][1].update(seconds=0),
                    lambda c: c['captions'][1].update(text='bad\ncaption'), lambda c: c.update(recording_url='https://example.org/?id=wrong')]
        for mutate in variants:
            c = copy.deepcopy(self.capture)
            mutate(c)
            with self.subTest(c=c), self.assertRaises(ValueError):
                validate(c)

    def test_empty_or_reversed_ranges_fail_without_partial_files(self):
        for start, end in [('49:00', '48:00'), ('1:27:00', None)]:
            with self.subTest(start=start), self.assertRaises(ValueError):
                import_capture(self.path, self.out, start=start, end=end)
            self.assertFalse(self.out.exists())

    def test_watcher_imports_once_and_separates_revisions(self):
        downloads = self.root / 'downloads'
        downloads.mkdir()
        file = downloads / f'panopto-{SESSION}.captions.json'
        file.write_bytes(self.path.read_bytes())
        (downloads / 'unrelated.json').write_text('private unrelated content')
        seen = {}
        first = scan_downloads(downloads, self.out, seen)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]['status'], 'imported')
        self.assertEqual(scan_downloads(downloads, self.out, seen), [])
        self.capture['title'] = 'New export revision'
        file.write_text(json.dumps(self.capture))
        second = scan_downloads(downloads, self.out, seen)
        self.assertEqual(second[0]['status'], 'imported')
        self.assertNotEqual(first[0]['out'], second[0]['out'])
        # A watcher restart reuses identical files without changing their contents.
        again = scan_downloads(downloads, self.out, {})
        self.assertEqual(again[0]['out'], second[0]['out'])
        duplicate = downloads / f'panopto-{SESSION}.captions (1).json'
        duplicate.write_bytes(file.read_bytes())
        self.assertEqual(scan_downloads(downloads, self.out, seen)[0]['out'], second[0]['out'])

    def test_watcher_reports_invalid_download_once_per_content(self):
        downloads = self.root / 'downloads'
        downloads.mkdir()
        file = downloads / f'panopto-{SESSION}.captions.json'
        file.write_text('invalid JSON')
        seen = {}
        self.assertEqual(scan_downloads(downloads, self.out, seen)[0]['status'], 'error')
        self.assertEqual(scan_downloads(downloads, self.out, seen), [])
        self.assertFalse(self.out.exists())

    def test_watcher_ignores_other_recordings_when_lecture_is_selected(self):
        downloads = self.root / 'downloads'
        downloads.mkdir()
        (downloads / f'panopto-{SESSION}.captions.json').write_bytes(self.path.read_bytes())
        self.assertEqual(scan_downloads(downloads, self.out, {}, expected_session='0' * 36), [])
        self.assertFalse(self.out.exists())
        self.assertEqual(scan_downloads(downloads, self.out, {}, expected_session=SESSION)[0]['status'], 'imported')


if __name__ == '__main__':
    unittest.main()
