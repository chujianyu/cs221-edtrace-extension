"""Publish validated transcripts on an isolated Git branch, without staging user edits."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote, urlsplit

REPOSITORY = Path(__file__).resolve().parents[2]
DEFAULT_BRANCH = 'codex/panopto-transcripts'


def git(args, cwd, *, check=True):
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env.setdefault('GIT_SSH_COMMAND', 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes')
    try:
        result = subprocess.run(['git', *args], cwd=cwd, env=env, capture_output=True,
                                text=True, timeout=90)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Git upload timed out; local transcript was preserved.') from error
    if check and result.returncode:
        raise ValueError('Git upload failed: ' + (result.stderr.strip() or result.stdout.strip())[-1200:])
    return result


def upload_payload(folder, lecture):
    if not isinstance(lecture, str) or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", lecture):
        raise ValueError("Specify --lecture with a name such as function_approximation.")
    folder = Path(folder)
    metadata = json.loads((folder / 'transcript.panopto.metadata.json').read_text())
    session, digest = metadata.get('session_id', ''), metadata.get('capture_sha256', '')
    if not re.fullmatch(r'[0-9a-f-]{36}', session, re.I) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Transcript provenance has an invalid session ID or capture hash.')
    transcript = (folder / 'transcript.txt').read_bytes()
    if hashlib.sha256(transcript).hexdigest() != metadata.get('transcript_sha256'):
        raise ValueError('Transcript changed after import; refusing to publish it.')
    relative = Path('alignment/data') / lecture
    return {relative / 'transcript.txt': transcript,
            relative / 'transcript.panopto.metadata.json': (folder / 'transcript.panopto.metadata.json').read_bytes()}


def publish(folder, repository=REPOSITORY, remote='origin', branch=DEFAULT_BRANCH, lecture=None):
    payload = upload_payload(folder, lecture)
    repository = Path(repository)
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+', remote):
        raise ValueError('Specify a configured Git remote name, such as origin.')
    git(['check-ref-format', '--branch', branch], repository)
    if not branch.startswith('codex/'):
        raise ValueError('Automatic uploads require a dedicated codex/ branch.')
    url = git(['remote', 'get-url', remote], repository).stdout.strip()
    parsed = urlsplit(url)
    if parsed.scheme in ('https', 'http') and (parsed.username or parsed.password):
        raise ValueError('Use a credential helper or SSH remote, rather than credentials embedded in the remote URL.')
    if not url or url.startswith('-'):
        raise ValueError('Invalid Git remote URL.')
    ref = 'refs/heads/' + branch
    lookup = git(['ls-remote', '--exit-code', '--heads', url, ref], repository, check=False)
    if lookup.returncode not in (0, 2):
        raise ValueError('Cannot access the upload branch: ' + lookup.stderr.strip()[-1000:])
    exists = lookup.returncode == 0
    with tempfile.TemporaryDirectory(prefix='panopto-github-') as temporary:
        checkout = Path(temporary) / 'checkout'
        clone = ['clone', '--quiet', '--depth', '1']
        if exists:
            clone += ['--branch', branch]
        git([*clone, '--', url, str(checkout)], repository)
        if not exists:
            git(['checkout', '--quiet', '-b', branch], checkout)
        lecture_path = Path('alignment/data') / lecture
        # Also check current default branch when the upload branch is older.
        git(['fetch', '--quiet', 'origin', 'HEAD'], checkout)
        default_commit = git(['rev-parse', 'FETCH_HEAD'], checkout).stdout.strip()
        for revision in dict.fromkeys([default_commit, 'HEAD']):
            present = git(['ls-tree', revision, '--', lecture_path.as_posix()], checkout).stdout.strip()
            if present:
                commit = git(['rev-parse', revision], checkout).stdout.strip()
                match = re.fullmatch(r'git@github\.com:([^/]+/[^/]+?)(?:\.git)?', url)
                slug = match.group(1) if match else parsed.path.strip('/').removesuffix('.git') if parsed.hostname == 'github.com' else None
                return {'commit': commit, 'branch': branch, 'changed': False, 'skipped': True,
                        'message': f'Skipped: {lecture_path} already exists. No files were uploaded.',
                        'url': f'https://github.com/{slug}/tree/{commit}/{lecture_path}' if slug else str(lecture_path)}
        changed = []
        for relative, content in payload.items():
            target = checkout / relative
            # Check before reading or writing, including dangling file symlinks.
            if target.is_symlink() or any((checkout / p).is_symlink() for p in relative.parents):
                raise ValueError('Remote upload path contains a symlink.')
            if target.exists():
                if target.read_bytes() != content:
                    raise ValueError(f'Remote transcript already exists with different content: {relative}')
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            changed.append(relative.as_posix())
        if changed:
            git(['add', '--', *changed], checkout)
            name = git(['config', 'user.name'], repository, check=False).stdout.strip() or 'Panopto transcript importer'
            email = git(['config', 'user.email'], repository, check=False).stdout.strip() or 'panopto-import@localhost'
            git(['-c', f'user.name={name}', '-c', f'user.email={email}', 'commit', '--quiet', '-m',
                 f'Import Panopto transcript for {lecture}'], checkout)
            # Ordinary push: never force, merge, or change the main checkout.
            git(['push', '--quiet', 'origin', f'HEAD:{ref}'], checkout)
        commit = git(['rev-parse', 'HEAD'], checkout).stdout.strip()
    match = re.fullmatch(r'git@github\.com:([^/]+/[^/]+?)(?:\.git)?', url)
    slug = match.group(1) if match else parsed.path.strip('/').removesuffix('.git') if parsed.hostname == 'github.com' else None
    transcript_path = next(p for p in payload if p.name == 'transcript.txt').as_posix()
    result_url = (f'https://github.com/{slug}/blob/{commit}/{quote(transcript_path, safe="/")}'
                  if slug else f'{remote}:{branch}:{transcript_path}')
    return {'commit': commit, 'branch': branch, 'url': result_url, 'changed': bool(changed)}


def retry_uploads(pending, publisher, now):
    """Try due uploads with capped backoff; local imports remain available on failure."""
    events = []
    for folder, entry in list(pending.items()):
        if entry['next_try'] > now:
            continue
        try:
            result = publisher(folder)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            entry['attempts'] += 1
            delay = min(300, 2 ** min(entry['attempts'], 9))
            entry['next_try'] = now + delay
            events.append({'status': 'upload_error', 'out': folder, 'retry_seconds': delay, 'message': str(error)})
        else:
            del pending[folder]
            events.append({'status': 'uploaded', 'out': folder, **result})
    return events
