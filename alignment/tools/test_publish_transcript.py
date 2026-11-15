"""Exercise real Git publication against an isolated local bare repository."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from publish_transcript import publish, retry_uploads


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bare = self.root / 'remote.git'
        self.repo = self.root / 'project'
        self.repo.mkdir()
        self.git(['init', '--quiet', '--bare', '--initial-branch=main', str(self.bare)], self.root)
        self.git(['init', '--quiet', '--initial-branch=main'], self.repo)
        self.git(['config', 'user.name', 'Test uploader'], self.repo)
        self.git(['config', 'user.email', 'test@example.org'], self.repo)
        (self.repo / 'README.md').write_text('Original main branch\n')
        self.git(['add', 'README.md'], self.repo)
        self.git(['commit', '--quiet', '-m', 'Initial'], self.repo)
        self.git(['remote', 'add', 'origin', str(self.bare)], self.repo)
        self.git(['push', '--quiet', 'origin', 'main'], self.repo)
        self.capture = self.root / 'capture'
        self.capture.mkdir()
        self.transcript = b'Caption\n5:55\n'
        (self.capture / 'transcript.txt').write_bytes(self.transcript)
        self.metadata = {'session_id': 'f84d385a-47f1-4a23-8b87-b4c20169e8ef', 'capture_sha256': 'a' * 64,
                         'transcript_sha256': hashlib.sha256(self.transcript).hexdigest()}
        (self.capture / 'transcript.panopto.metadata.json').write_text(json.dumps(self.metadata))
        (self.capture / 'panopto_capture.json').write_text('Raw capture is not uploaded')

    def git(self, args, cwd):
        result = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def test_upload_isolated_from_main_and_dirty_working_tree(self):
        before_head = self.git(['rev-parse', 'HEAD'], self.repo)
        (self.repo / 'README.md').write_text('Unrelated user change\n')
        (self.repo / 'private-local.txt').write_text('Must not upload')
        before_status = self.git(['status', '--porcelain'], self.repo)
        result = publish(self.capture, lecture='function_approximation', repository=self.repo)
        self.assertTrue(result['changed'])
        self.assertEqual(self.git(['rev-parse', 'HEAD'], self.repo), before_head)
        self.assertEqual(self.git(['status', '--porcelain'], self.repo), before_status)
        self.assertEqual(self.git(['rev-parse', 'refs/heads/main'], self.bare), before_head)
        tree = self.git(['ls-tree', '-r', '--name-only', result['commit']], self.bare).splitlines()
        self.assertEqual(len(tree), 3)  # README plus exactly two published files
        self.assertNotIn('private-local.txt', tree)
        self.assertIn('alignment/data/function_approximation/transcript.txt', tree)
        self.assertFalse(any(name.endswith('panopto_capture.json') for name in tree))
        self.assertEqual(self.git(['show', result['commit'] + ':README.md'], self.bare), 'Original main branch')

    def test_retry_does_not_duplicate_commits(self):
        first = publish(self.capture, lecture='function_approximation', repository=self.repo)
        second = publish(self.capture, lecture='function_approximation', repository=self.repo)
        self.assertEqual(first['commit'], second['commit'])
        self.assertFalse(second['changed'])

    def test_edited_transcript_is_rejected(self):
        (self.capture / 'transcript.txt').write_text('Edited after import')
        with self.assertRaisesRegex(ValueError, 'changed after import'):
            publish(self.capture, lecture='function_approximation', repository=self.repo)

    def test_main_branch_cannot_be_used_for_automatic_upload(self):
        with self.assertRaisesRegex(ValueError, 'dedicated codex/'):
            publish(self.capture, lecture='function_approximation', repository=self.repo, branch='main')

    def test_remote_conflict_is_not_overwritten(self):
        first = publish(self.capture, lecture='function_approximation', repository=self.repo)
        changed = b'Changed caption\n5:55\n'
        (self.capture / 'transcript.txt').write_bytes(changed)
        self.metadata['transcript_sha256'] = hashlib.sha256(changed).hexdigest()
        (self.capture / 'transcript.panopto.metadata.json').write_text(json.dumps(self.metadata))
        result = publish(self.capture, lecture='function_approximation', repository=self.repo)
        self.assertTrue(result['skipped'])
        self.assertIn('already exists', result['message'])
        self.assertEqual(self.git(['rev-parse', 'refs/heads/codex/panopto-transcripts'], self.bare), first['commit'])

    def test_failed_upload_stays_queued_and_retries(self):
        pending = {'folder': {'attempts': 0, 'next_try': 0}}
        def fail(_):
            raise ValueError('Network unavailable')
        event = retry_uploads(pending, fail, now=10)[0]
        self.assertEqual(event['retry_seconds'], 2)
        self.assertEqual(retry_uploads(pending, fail, now=11), [])
        result = retry_uploads(pending, lambda _: {'url': 'saved', 'commit': 'sha'}, now=12)
        self.assertEqual(result[0]['status'], 'uploaded')
        self.assertEqual(pending, {})


    def test_folder_on_main_skips_without_creating_upload_branch(self):
        lecture = self.repo / 'alignment/data/function_approximation'
        lecture.mkdir(parents=True)
        (lecture / 'trace.json').write_text('{}')
        self.git(['add', '.'], self.repo)
        self.git(['commit', '--quiet', '-m', 'Existing lecture'], self.repo)
        self.git(['push', '--quiet', 'origin', 'main'], self.repo)
        result = publish(self.capture, lecture='function_approximation', repository=self.repo)
        self.assertTrue(result['skipped'])
        self.assertFalse(result['changed'])
        self.assertIn('already exists', result['message'])
        self.assertEqual(self.git(['branch', '--list', 'codex/panopto-transcripts'], self.bare), '')


if __name__ == '__main__':
    unittest.main()
