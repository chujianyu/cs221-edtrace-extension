"""Fetch a historical public GitHub EdTrace without executing lecture code.

Example (date-only selection is a candidate, not a verified lecture-time version):
  python3 alignment/tools/prepare_lecture.py \
    --notes-url 'https://stanford-cs221.github.io/lectures/?trace=function_approximation' \
    --recording-url 'https://example.org/recording' --date 2026-10-20
"""

import argparse
from datetime import date, datetime, time, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DATA = Path(__file__).resolve().parents[1] / "data"
MAX_DOWNLOAD = 20 * 1024 * 1024


def web_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URLs must use HTTP(S), include a hostname, and contain no embedded credentials.")
    return parsed


def lecture_name(notes_url):
    query = parse_qs(web_url(notes_url).query)
    values = query.get("trace", [])
    if len(values) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", values[0]):
        raise ValueError("Notes URL must contain one trace=<lecture_name> parameter.")
    return values[0]


def cutoff_for(lecture_date, start_time=None, zone="America/Los_Angeles"):
    day = date.fromisoformat(lecture_date)
    if start_time is not None and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start_time):
        raise ValueError("Start time must be HH:MM in 24-hour format.")
    local_time = time.fromisoformat(start_time) if start_time else time(23, 59, 59)
    naive = datetime.combine(day, local_time)
    tz = ZoneInfo(zone)
    local = naive.replace(tzinfo=tz)
    if local.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) != naive:
        raise ValueError("Lecture time does not exist in this timezone because of a clock change.")
    if local.utcoffset() != naive.replace(tzinfo=tz, fold=1).utcoffset():
        raise ValueError("Lecture time is ambiguous because of a clock change. Use a timezone with an explicit UTC offset.")
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GitHub:
    def get_bytes(self, url):
        headers = {"User-Agent": "cs221-edtrace-prepare", "Accept": "application/vnd.github+json"}
        token = os.environ.get("GITHUB_TOKEN")
        if token and urlsplit(url).hostname == "api.github.com":
            headers["Authorization"] = f"Bearer {token}"
        try:
            with urlopen(Request(url, headers=headers), timeout=30) as response:
                content = response.read(MAX_DOWNLOAD + 1)
        except HTTPError as error:
            if error.code == 404:
                raise ValueError(f"GitHub resource not found: {url}") from error
            if error.code in (403, 429):
                raise ValueError("GitHub denied the request or its rate limit was reached. Retry later; "
                                 "GITHUB_TOKEN can be set for authenticated API requests.") from error
            raise ValueError(f"GitHub download failed (HTTP {error.code}): {url}") from error
        except (URLError, TimeoutError) as error:
            raise ValueError("Could not reach GitHub. Check the network and retry; existing lecture files were preserved.") from error
        if len(content) > MAX_DOWNLOAD:
            raise ValueError("GitHub response exceeds the 20 MB download limit.")
        return content

    def get_json(self, url):
        try:
            return json.loads(self.get_bytes(url))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("GitHub returned invalid JSON.") from error


def validate_trace(content, source_file):
    try:
        trace = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("Downloaded trace is not valid JSON.") from error
    if not isinstance(trace, dict) or not isinstance(trace.get("files"), dict):
        raise ValueError("Trace must contain embedded source files.")
    source = trace["files"].get(source_file)
    if not isinstance(source, str) or not source.strip():
        raise ValueError(f"Trace is missing embedded source {source_file}.")
    if not isinstance(trace.get("steps"), list) or not trace["steps"]:
        raise ValueError("Trace has no execution steps.")
    seen_source = False
    for step in trace["steps"]:
        if not isinstance(step, dict) or not isinstance(step.get("stack"), list) or not step["stack"]:
            raise ValueError("Every trace step must have a nonempty stack.")
        frame = step["stack"][-1]
        if not isinstance(frame, dict) or not all(isinstance(frame.get(k), str) for k in ("path", "code", "function_name")):
            raise ValueError("Trace frames need path, code, and function_name strings.")
        line = frame.get("line_number")
        if type(line) is not int or line < 1:
            raise ValueError("Trace frames need positive line numbers.")
        if frame["path"] == source_file:
            seen_source = True
            if line > len(source.splitlines()):
                raise ValueError("Trace line is outside the embedded source.")
        renderings = step.get("renderings")
        if not isinstance(renderings, list) or any(not isinstance(r, dict) or not isinstance(r.get("type"), str)
            or (r["type"] == "markdown" and not isinstance(r.get("data"), str)) for r in renderings):
            raise ValueError("Trace contains invalid renderings.")
    if not seen_source:
        raise ValueError("No execution steps visit the requested source file.")
    return trace


def prepare_lecture(notes_url, recording_url, lecture_date, *, start_time=None,
                    zone="America/Los_Angeles", repository="stanford-cs221/lectures",
                    branch="main", commit=None, root=DATA, client=None):
    name = lecture_name(notes_url)
    web_url(recording_url)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repository):
        raise ValueError("Repository must be owner/name.")
    if commit and not re.fullmatch(r"[a-fA-F0-9]{7,40}", commit):
        raise ValueError("Commit override must be a 7–40 character hexadecimal SHA.")
    cutoff = cutoff_for(lecture_date, start_time, zone)
    client = client or GitHub()
    trace_path = f"var/traces/{name}.json"
    api = f"https://api.github.com/repos/{repository}"
    if commit:
        chosen = client.get_json(f"{api}/commits/{commit}")
        method = "explicit_commit_override"
    else:
        query = urlencode({"sha": branch, "path": trace_path, "until": cutoff, "per_page": 1})
        commits = client.get_json(f"{api}/commits?{query}")
        if not isinstance(commits, list) or not commits:
            raise ValueError(f"No historical trace found for {name} by {cutoff}. Check the lecture date/name, "
                             "or supply --commit for a known lecture-day version.")
        chosen = commits[0]
        method = "latest_trace_change_before_start" if start_time else "latest_trace_change_by_end_of_day"
    sha = chosen.get("sha", "")
    if not re.fullmatch(r"[a-fA-F0-9]{40}", sha):
        raise ValueError("GitHub did not return a full commit SHA.")
    trace_url = f"https://raw.githubusercontent.com/{repository}/{sha}/{quote(trace_path, safe='/')}"
    content = client.get_bytes(trace_url)
    source_file = f"{name}.py"
    trace = validate_trace(content, source_file)
    commit_time = chosen.get("commit", {}).get("committer", {}).get("date")
    metadata = {"lecture": name, "lecture_date": lecture_date, "lecture_start_time": start_time,
                "lecture_timezone": zone, "recording_url": recording_url, "notes_url": notes_url,
                "notes_repository": f"https://github.com/{repository}", "notes_branch": branch,
                "notes_commit": sha, "notes_commit_time_utc": commit_time,
                "notes_commit_url": f"https://github.com/{repository}/commit/{sha}",
                "notes_selection_method": method, "notes_cutoff_utc": cutoff,
                "notes_version_status": "candidate; exact on-screen version must be checked against recording",
                "trace_url": trace_url, "trace_sha256": hashlib.sha256(content).hexdigest(),
                "trace_step_count": len(trace["steps"]), "source_file": source_file,
                "source_origin": "embedded in the pinned GitHub trace; lecture code was not executed",
                "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                "timestamp_basis": "absolute recording playback time; no offset subtracted",
                "alignment_ready": False,
                "preparation_status": "historical notes fetched; transcript, descriptions, human labels, and thresholds pending"}
    root = Path(root)
    folder = root / name
    if folder.exists():
        if not (folder / "trace.json").is_file() or json.loads((folder / "trace.json").read_bytes()) != trace:
            raise ValueError(f"{folder} already exists with different or incomplete trace data. "
                             "Use --out-root for a separate destination; existing files were preserved.")
        existing = folder / "metadata.json"
        if existing.exists():
            saved = json.loads(existing.read_text())
            if saved.get("recording_url") != recording_url or saved.get("lecture_date") != lecture_date:
                raise ValueError("Existing lecture belongs to another recording/date. Use --out-root; existing files were preserved.")
        else:
            # Exclusive creation cannot replace provenance written by another preparation.
            with existing.open("x", encoding="utf-8") as stream:
                json.dump(metadata, stream, indent=2)
                stream.write("\n")
        return {"folder": str(folder), "commit": sha, "reused": True,
                "step_count": len(trace["steps"]), "selection_method": method}
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=root) as temporary:
        staged = Path(temporary) / name
        staged.mkdir()
        (staged / "trace.json").write_bytes(content)
        (staged / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        (staged / source_file).write_text(trace["files"][source_file], encoding="utf-8")
        if folder.exists():
            raise ValueError("Lecture destination appeared during download. Existing files were preserved; retry.")
        staged.rename(folder)
    return {"folder": str(folder), "commit": sha, "reused": False,
            "step_count": len(trace["steps"]), "selection_method": method}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes-url", required=True)
    parser.add_argument("--recording-url", required=True)
    parser.add_argument("--date", required=True, help="Lecture date YYYY-MM-DD in the lecture timezone")
    parser.add_argument("--start-time", help="Optional local lecture start HH:MM; otherwise select an end-of-day candidate")
    parser.add_argument("--timezone", default="America/Los_Angeles", help="Lecture timezone (default: Stanford's America/Los_Angeles)")
    parser.add_argument("--repository", default="stanford-cs221/lectures")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--commit", help="Explicit historical commit SHA instead of automatic selection")
    parser.add_argument("--out-root", type=Path, default=DATA)
    args = parser.parse_args()
    try:
        result = prepare_lecture(args.notes_url, args.recording_url, args.date, start_time=args.start_time,
                                 zone=args.timezone, repository=args.repository, branch=args.branch,
                                 commit=args.commit, root=args.out_root)
    except (ValueError, KeyError, TypeError, OSError, ZoneInfoNotFoundError) as error:
        parser.exit(1, f"Preparation failed: {error}\n")
    print(f"{'Reused matching notes' if result['reused'] else 'Downloaded notes'}: {result['folder']}")
    print(f"Commit: {result['commit']} ({result['selection_method']}); {result['step_count']} steps")
    print("The notes version is a candidate until checked against the recording. Existing metadata/annotations were preserved.")
    print("This stage fetches notes only. Transcript, descriptions, and annotation preparation are separate stages.")


if __name__ == "__main__":
    main()
