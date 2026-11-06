"""Local, prediction-free annotation UI. Run: python alignment/tools/annotate.py"""

import argparse
from datetime import date
import hashlib
import json
import os
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from prepare_annotation import prepare

DATA = Path(__file__).resolve().parents[1] / "data"
UI = Path(__file__).with_name("annotation.html")
LOCK = threading.Lock()
STATUSES = {"pending", "clear", "ambiguous", "not_discussed"}


def parse_time(value):
    if not re.fullmatch(r"(?:\d{1,3}:)?\d{1,3}:[0-5]\d", value):
        raise ValueError("Use M:SS or H:MM:SS, for example 6:24 or 1:02:10.")
    parts = [int(p) for p in value.split(":")]
    if len(parts) == 3 and parts[1] > 59:
        raise ValueError("Minutes must be below 60 in H:MM:SS.")
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def format_time(seconds):
    return (f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}" if seconds >= 3600
            else f"{seconds // 60}:{seconds % 60:02}")


def dataset(name, root=None):
    root = DATA if root is None else root
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("Invalid lecture name.")
    folder = root / name
    selection_bytes = (folder / "annotation_selection.json").read_bytes()
    selection = json.loads(selection_bytes)
    trace_bytes = (folder / "trace.json").read_bytes()
    if hashlib.sha256(trace_bytes).hexdigest() != selection["trace_sha256"]:
        raise ValueError("Trace changed since sample selection. Restore the frozen trace before annotating.")
    metadata = json.loads((folder / "metadata.json").read_text())
    source_file = metadata.get("source_file", f"{name}.py")
    source = json.loads(trace_bytes)["files"][source_file].splitlines()
    samples = []
    for sample in selection["samples"]:
        line = sample["line"]
        context = "\n".join(f"{n + 1:4} {'>' if n + 1 == line else ' '} {source[n]}"
                            for n in range(max(0, line - 5), min(len(source), line + 4)))
        samples.append({**sample, "context": context})
    fingerprint = hashlib.sha256(selection_bytes).hexdigest()
    return folder, {"lecture": name, "source_file": source_file, "samples": samples, "fingerprint": fingerprint,
                    "notes_commit": selection["notes_commit"],
                    "recording_url": metadata["recording_url"],
                    "lecture_date": metadata["lecture_date"]}


def read_state(folder, data):
    path = folder / "annotations_human.json"
    if path.exists():
        state = json.loads(path.read_text())
        if state["fingerprint"] != data["fingerprint"]:
            raise ValueError("Selection changed since annotations were saved. Restore the frozen selection.")
        return state
    return {"lecture": data["lecture"], "fingerprint": data["fingerprint"],
            "notes_commit": data["notes_commit"], "method": "human_video_review_predictions_hidden",
            "revision": 0, "annotator": "", "entries": {}}


def validate_entry(entry):
    if not isinstance(entry, dict):
        raise ValueError("Invalid annotation entry.")
    result = {key: str(entry.get(key, "")).strip() for key in ("start", "status", "notes")}
    if result["status"] not in STATUSES:
        raise ValueError("Unknown annotation status.")
    if len(result["notes"]) > 10000:
        raise ValueError("Notes must be shorter than 10,000 characters.")
    if result["start"]:
        result["start"] = format_time(parse_time(result["start"]))
    return result


def export_labels(data, state):
    if not state["annotator"].strip():
        raise ValueError("Enter the annotator's name before exporting labels.")
    labels = {}
    for sample in data["samples"]:
        entry = validate_entry(state["entries"].get(str(sample["step"]), {"status": "pending"}))
        line = sample["line"]
        if entry["status"] == "pending":
            raise ValueError(f"Line {line} is still pending. Finish all samples before exporting labels.")
        if entry["status"] == "clear":
            if not entry["start"]:
                raise ValueError(f"Line {line} needs a start time.")
            labels[str(sample["step"])] = entry["start"]
        else:
            if not entry["notes"]:
                raise ValueError(f"Line {line} needs notes explaining the ambiguity or why it was not discussed.")
            if entry["status"] == "not_discussed" and entry["start"]:
                raise ValueError(f"Line {line} is not discussed: clear its start time.")
    if not labels:
        raise ValueError("No clear timestamps to export.")
    return labels


def write_state(folder, state):
    # Atomic replacement prevents partial JSON files after interruption.
    fd, temporary = tempfile.mkstemp(prefix=".annotations-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, folder / "annotations_human.json")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def import_lecture(body, root=None):
    """Validate an uploaded EdTrace and prepare it without replacing existing data."""
    root = DATA if root is None else root
    name = body.get("lecture", "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", name):
        raise ValueError("Use a lecture ID containing letters, digits, underscores, or hyphens (up to 80 characters).")
    if (root / name).exists():
        raise ValueError("That lecture folder already exists. Choose another ID; existing data will not be overwritten.")
    lecture_date = date.fromisoformat(body.get("lecture_date", "")).isoformat()
    url = body.get("recording_url", "").strip()
    parsed_url = urlsplit(url)
    if parsed_url.scheme not in ("https", "http") or not parsed_url.hostname or parsed_url.username or parsed_url.password:
        raise ValueError("Enter an HTTP(S) recording URL without credentials.")
    trace_text = body.get("trace", "")
    trace = json.loads(trace_text)
    if not isinstance(trace, dict) or not isinstance(trace.get("files"), dict) or not isinstance(trace.get("steps"), list) or not trace["steps"]:
        raise ValueError("Expected an EdTrace JSON with embedded files and a nonempty steps array.")
    source_file = body.get("source_file", "").strip()
    choices = [key for key, value in trace["files"].items() if key.endswith(".py") and isinstance(value, str)]
    if not source_file:
        source_file = f"{name}.py" if f"{name}.py" in choices else choices[0] if len(choices) == 1 else ""
    if source_file not in choices:
        raise ValueError("Specify the Python source filename embedded in the trace: " + ", ".join(choices[:20]))
    source_lines = trace["files"][source_file].splitlines()
    eligible, seen = set(), set()
    for step in trace["steps"]:
        if not isinstance(step, dict) or not isinstance(step.get("stack"), list) or not step["stack"]:
            raise ValueError("Every trace step needs a nonempty stack.")
        frame = step["stack"][-1]
        if not isinstance(frame, dict) or not isinstance(frame.get("code"), str) or not isinstance(frame.get("path"), str):
            raise ValueError("Every step needs code and a source path.")
        line = frame.get("line_number")
        if type(line) is not int or line < 1:
            raise ValueError("Every step needs a positive integer line_number.")
        if frame["path"] == source_file and line > len(source_lines):
            raise ValueError("Trace line numbers exceed the embedded source length.")
        renderings = step.get("renderings")
        if not isinstance(renderings, list) or any(not isinstance(r, dict) or not isinstance(r.get("type"), str)
            or (r["type"] == "markdown" and not isinstance(r.get("data"), str)) for r in renderings):
            raise ValueError("Every step needs a valid renderings array.")
        code = frame["code"].strip()
        key = (frame["path"], line)
        first_visit = key not in seen
        seen.add(key)
        if first_visit and frame["path"] == source_file and code and "@hide" not in code and not code.startswith(("import ", "from ", "def ", "class ", "#")):
            eligible.add(line)
    count = body.get("count", 30)
    if type(count) is not int or not 2 <= count <= 100:
        raise ValueError("Choose between 2 and 100 samples.")
    count = min(count, len(eligible))
    if count < 2:
        raise ValueError("The selected source needs at least two eligible lines.")
    transcript = body.get("transcript", "")
    if not isinstance(transcript, str):
        raise ValueError("Transcript must be text.")
    if transcript.strip():
        previous, captions, buffer = -1, 0, []
        for line in transcript.splitlines():
            line = line.strip()
            if not line:
                continue
            if re.fullmatch(r"\d{1,3}(:\d{2}){1,2}", line):
                seconds = parse_time(line)
                if not buffer or seconds < previous:
                    raise ValueError("Transcript captions must precede their timestamps, with times in order.")
                previous, captions, buffer = seconds, captions + 1, []
            else:
                buffer.append(line)
        if buffer or not captions:
            raise ValueError("Expected caption text followed by M:SS or H:MM:SS on its own line.")
    commit = body.get("notes_commit", "").strip() or "unverified"
    metadata = {"lecture": name, "lecture_date": lecture_date, "recording_url": url,
                "source_file": source_file, "notes_commit": commit,
                "notes_version_status": "user-uploaded trace; lecture-day version must be verified against the video",
                "trace_origin": "uploaded through local annotation tool",
                "timestamp_basis": "absolute recording playback time; no offset subtracted",
                "transcript_origin": "user-uploaded text" if transcript.strip() else "not supplied",
                "alignment_ready": False,
                "preparation_status": "annotation samples prepared; alignment descriptions, labels, and thresholds not generated"}
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".import-", dir=root) as temporary:
        staged_root = Path(temporary)
        folder = staged_root / name
        folder.mkdir()
        (folder / "trace.json").write_text(trace_text, encoding="utf-8")
        (folder / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        if transcript.strip():
            (folder / "transcript.txt").write_text(transcript, encoding="utf-8")
        for path, content in prepare(name, count, staged_root).items():
            path.write_text(content, encoding="utf-8")
        # Dataset parsing also verifies the frozen trace before publishing the folder.
        dataset(name, staged_root)
        if (root / name).exists():
            raise ValueError("Lecture was added in another tab; existing data was preserved.")
        folder.rename(root / name)
    return {"lecture": name, "count": count, "transcript_supplied": bool(transcript.strip())}


class Handler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200, filename=None):
        content = json.dumps(data, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(content)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        request = urlsplit(self.path)
        try:
            if request.path == "/":
                content = UI.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)
                return
            if request.path == "/api/lectures":
                self.send_json(sorted(p.parent.name for p in DATA.glob("*/annotation_selection.json")))
                return
            if request.path not in ("/api/lecture", "/api/export"):
                self.send_json({"error": "Not found"}, 404)
                return
            query = parse_qs(request.query)
            name = query.get("lecture", [""])[0]
            with LOCK:
                folder, data = dataset(name)
                state = read_state(folder, data)
            if request.path == "/api/lecture":
                self.send_json({"data": data, "state": state})
            elif query.get("kind", ["annotations"])[0] == "labels":
                self.send_json(export_labels(data, state), filename=f"{name}.labels_human.json")
            else:
                self.send_json(state, filename=f"{name}.annotations_human.json")
        except (ValueError, KeyError, TypeError, FileNotFoundError) as error:
            self.send_json({"error": str(error)}, 400)

    def do_POST(self):
        if self.path not in ("/api/save", "/api/import"):
            self.send_json({"error": "Not found"}, 404)
            return
        # Only accept same-origin JSON writes to this loopback server.
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host or self.headers.get("Origin", f"http://{host}") != f"http://{host}":
            self.send_json({"error": "Open the tool using its printed 127.0.0.1 URL."}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = 20 * 1024 * 1024 if self.path == "/api/import" else 100000
            if not 0 < length <= limit or self.headers.get_content_type() != "application/json":
                raise ValueError("Request is too large or is not JSON (imports: 20 MB; annotations: 100 KB).")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            with LOCK:
                if self.path == "/api/import":
                    self.send_json(import_lecture(body), 201)
                    return
                folder, data = dataset(body["lecture"])
                state = read_state(folder, data)
                if body["fingerprint"] != data["fingerprint"] or body["revision"] != state["revision"]:
                    self.send_json({"error": "Another tab saved changes or the selection changed. Reload before editing."}, 409)
                    return
                step = str(body["step"])
                if step not in {str(s["step"]) for s in data["samples"]}:
                    raise ValueError("Step is not in the frozen sample.")
                state["entries"][step] = validate_entry(body["entry"])
                state["annotator"] = str(body["annotator"]).strip()[:200]
                state["revision"] += 1
                write_state(folder, state)
            self.send_json(state)
        except (ValueError, KeyError, TypeError, AttributeError, FileNotFoundError) as error:
            self.send_json({"error": str(error)}, 400)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Annotation tool: http://127.0.0.1:{server.server_port}", flush=True)
    print("Progress is saved in each lecture's annotations_human.json. Ctrl-C stops the server.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
