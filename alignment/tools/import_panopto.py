"""Validate an extension caption capture and prepare an aligner transcript.

python3 alignment/tools/import_panopto.py capture.json --out alignment/data/lecture
Optional --start M:SS --end M:SS selects a topic without rebasing video times.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

from publish_transcript import DEFAULT_BRANCH, publish, retry_uploads


def seconds(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:\d+:)?\d{1,2}:[0-5]\d", value):
        raise ValueError("Expected a timestamp in M:SS or H:MM:SS format.")
    parts = [int(p) for p in value.split(":")]
    if len(parts) == 3 and parts[1] > 59:
        raise ValueError("Minutes must be below 60 in H:MM:SS.")
    result = 0
    for part in parts:
        result = result * 60 + part
    return result


def validate(capture, expected_session=None):
    if not isinstance(capture, dict) or capture.get("schema") != "cs221.panopto-captions.v1":
        raise ValueError("Expected a capture JSON from the extension's Panopto exporter.")
    session = capture.get("session_id")
    if not isinstance(session, str) or not re.fullmatch(r"[0-9a-f-]{36}", session, re.I):
        raise ValueError("Capture has an invalid recording session ID.")
    if expected_session and session.lower() != expected_session.lower():
        raise ValueError("Capture belongs to a different recording than --session-id.")
    url = urlsplit(capture.get("recording_url", ""))
    if url.scheme != "https" or not url.hostname or url.username or url.password or parse_qs(url.query).get("id") != [session]:
        raise ValueError("Capture URL and session ID do not match.")
    scan = capture.get("completeness", {})
    if not isinstance(scan, dict) or scan.get("stable") is not True or type(scan.get("passes")) is not int or scan["passes"] < 2:
        raise ValueError("Capture did not complete at least two stable scroll passes.")
    rows = capture.get("captions")
    if not isinstance(rows, list) or not rows or type(capture.get("caption_count")) is not int or capture["caption_count"] != len(rows):
        raise ValueError("Caption count is empty or does not match the capture.")
    seen, previous = set(), -1
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in seen:
            raise ValueError("Caption IDs must be present and unique.")
        seen.add(row["id"])
        start = seconds(row.get("time"))
        if type(row.get("seconds")) is not int or row["seconds"] != start or start < previous:
            raise ValueError("Caption timestamps are inconsistent or decreasing.")
        previous = start
        text = row.get("text")
        if not isinstance(text, str) or not text.strip() or "\n" in text or "\r" in text:
            raise ValueError("Caption text must be a nonempty normalized line.")
    transcript = "".join(f'{r["text"]}\n{r["time"]}\n' for r in rows)
    if capture.get("transcript") != transcript:
        raise ValueError("Capture's transcript does not match its caption rows.")
    return rows


def import_capture(path, output, start=None, end=None, expected_session=None):
    original = Path(path).read_bytes()
    capture = json.loads(original)
    rows = validate(capture, expected_session)
    lo, hi = seconds(start) if start is not None else 0, seconds(end) if end is not None else None
    if hi is not None and hi <= lo:
        raise ValueError("End must be after start.")
    selected = [r for r in rows if r["seconds"] >= lo and (hi is None or r["seconds"] < hi)]
    if not selected:
        raise ValueError("No captions fall in the selected time range.")
    transcript = "".join(f'{r["text"]}\n{r["time"]}\n' for r in selected)
    metadata = {"recording_url": capture["recording_url"], "session_id": capture["session_id"],
                "method": capture.get("method"), "captured_at_utc": capture.get("captured_at_utc"),
                "capture_sha256": hashlib.sha256(original).hexdigest(),
                "capture_caption_count": len(rows), "selected_caption_count": len(selected),
                "start_inclusive_seconds": lo, "end_exclusive_seconds": hi,
                "timestamp_basis": "original recording time; no offset subtracted",
                "timestamp_precision": "displayed whole seconds", "completeness": capture["completeness"],
                "transcript_sha256": hashlib.sha256(transcript.encode()).hexdigest()}
    output = Path(output)
    files = {"transcript.txt": transcript.encode(), "panopto_capture.json": original,
             "transcript.panopto.metadata.json": (json.dumps(metadata, indent=2) + "\n").encode()}
    # Check all conflicts before writing any file; existing annotations are never touched.
    for name, content in files.items():
        target = output / name
        if target.exists() and target.read_bytes() != content:
            raise ValueError(f"{target} already exists with different content. Choose a separate --out directory.")
    if output.exists():
        metadata_path = output / "metadata.json"
        if metadata_path.exists():
            existing = json.loads(metadata_path.read_text())
            existing_session = existing.get("recording_session_id") or existing.get("session_id")
            if not existing_session and existing.get("recording_url"):
                existing_session = parse_qs(urlsplit(existing["recording_url"]).query).get("id", [None])[0]
            if existing_session and existing_session.lower() != capture["session_id"].lower():
                raise ValueError("Destination metadata belongs to another recording.")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".panopto-import-", dir=output.parent) as temporary:
            staged = Path(temporary) / "recording"
            staged.mkdir()
            for name, content in files.items():
                (staged / name).write_bytes(content)
            if output.exists():
                raise ValueError("Destination appeared during import. Retry without replacing it.")
            staged.rename(output)
        return len(selected)
    for name, content in files.items():
        target = output / name
        if not target.exists():
            with target.open("xb") as stream:
                stream.write(content)
    return len(selected)


def scan_downloads(downloads, recordings_root, seen, expected_session=None):
    """Import completed extension downloads once per file content; never read cookies."""
    events = []
    for path in sorted(Path(downloads).glob('panopto-*.json')):
        if not re.fullmatch(r'panopto-[0-9a-f-]{36}\.captions(?: \(\d+\))?\.json', path.name, re.I):
            continue
        try:
            if path.stat().st_size > 20 * 1024 * 1024:
                key = ('too-large', path.stat().st_mtime_ns)
                if seen.get(str(path)) != key:
                    seen[str(path)] = key
                    events.append({'status': 'error', 'file': str(path), 'message': 'Capture exceeds 20 MB.'})
                continue
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if seen.get(str(path)) == digest:
                continue
            seen[str(path)] = digest
            capture = json.loads(content)
            validate(capture)
            if expected_session and capture["session_id"].lower() != expected_session.lower():
                continue
            # Separate revisions keep later caption edits from replacing earlier inputs.
            output = Path(recordings_root) / capture['session_id'] / digest[:12]
            count = import_capture(path, output, expected_session=capture['session_id'])
            events.append({'status': 'imported', 'file': str(path), 'out': str(output), 'caption_count': count})
        except (ValueError, TypeError, KeyError, OSError) as error:
            events.append({'status': 'error', 'file': str(path), 'message': str(error)})
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs='?')
    parser.add_argument("--out", type=Path)
    parser.add_argument("--watch", type=Path, help="Watch a downloads directory for extension captures")
    parser.add_argument("--recordings-root", type=Path, default=Path(__file__).resolve().parents[1] / 'recordings')
    parser.add_argument("--start", help="Topic start, inclusive, in original video time")
    parser.add_argument("--end", help="Topic end, exclusive, in original video time")
    parser.add_argument("--session-id", help="Reject a capture from any other recording")
    parser.add_argument("--lecture", help="Destination lecture folder name under alignment/data (required with --push)")
    parser.add_argument("--push", action='store_true', help="Upload completed imports to a dedicated Git branch")
    parser.add_argument("--remote", default='origin', help="Configured Git remote for --push (default: origin)")
    parser.add_argument("--github-branch", default=DEFAULT_BRANCH, help="Dedicated codex/ upload branch")
    args = parser.parse_args()
    if args.push and (not args.lecture or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", args.lecture)):
        parser.error("--push requires --lecture, for example --lecture function_approximation")
    if args.watch:
        if args.push and not args.session_id:
            parser.error("--watch --push requires --session-id UUID to associate captures with --lecture")
        if args.capture or args.out or args.start or args.end:
            parser.error('--watch cannot be combined with a capture, --out, or time range')
        if not args.watch.is_dir():
            parser.error('--watch must name an existing downloads directory')
        print(f'Watching {args.watch} for panopto-*.captions.json; Ctrl-C stops the watcher.', flush=True)
        seen, pending = {}, {}
        if args.push:
            print(f'Automatic transcript uploads enabled: {args.remote} → {args.github_branch}', flush=True)
        try:
            while True:
                for event in scan_downloads(args.watch, args.recordings_root, seen, args.session_id):
                    if event['status'] == 'imported':
                        print(f"Prepared {event['caption_count']} captions: {event['out']}/transcript.txt", flush=True)
                        if args.push:
                            pending.setdefault(event['out'], {'attempts': 0, 'next_try': 0})
                    else:
                        print(f"Could not import {event['file']}: {event['message']}", flush=True)
                if args.push:
                    for event in retry_uploads(pending, lambda folder: publish(folder, remote=args.remote, branch=args.github_branch, lecture=args.lecture), time.monotonic()):
                        if event['status'] == 'uploaded':
                            print(event["message"] if event.get("skipped") else f"Transcript uploaded: {event['url']}", flush=True)
                        else:
                            print(f"Upload pending; local transcript preserved. Retrying in {event['retry_seconds']}s: {event['message']}", flush=True)
                time.sleep(2)
        except KeyboardInterrupt:
            return
    if not args.capture or not args.out:
        parser.error('Provide CAPTURE --out DIR, or use --watch DOWNLOADS_DIR')
    try:
        count = import_capture(args.capture, args.out, args.start, args.end, args.session_id)
    except (ValueError, TypeError, KeyError, OSError) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(f"Prepared {count} captions in {args.out / 'transcript.txt'}; original video times preserved.")
    print("Full capture and provenance saved alongside the transcript. This does not generate human labels.")
    if args.push:
        try:
            result = publish(args.out, remote=args.remote, branch=args.github_branch, lecture=args.lecture)
        except (ValueError, OSError) as error:
            parser.exit(1, f'Local import succeeded, but upload failed: {error}\nRerun the same command to retry.\n')
        print(result["message"] if result.get("skipped") else f"Transcript uploaded: {result['url']}")


if __name__ == "__main__":
    main()
