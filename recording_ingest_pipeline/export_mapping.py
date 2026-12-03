"""Write the <lecture>.json mapping files (course repo: var/recording_timestamps/) (format: docs/panopto-mapping.md).

build_recording() turns one recording's aligner times into a recording entry; merge() adds it to a lecture's
file (replacing an older entry for the same Panopto session and keeping other recordings, newest first);
validate() checks a file against the spec.

Manual use, from a prepared data folder (trace.json, transcript.txt, optional descriptions.json):

    python recording_ingest_pipeline/export_mapping.py --lecture games --session 3d2bc70a-... --date 2026-10-27 \
        --term "Autumn 2026" --notes-commit 9129d59 --out release/panopto
"""
import argparse
import json
import os
import re
import sys

ALIGNMENT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alignment")
sys.path.insert(0, ALIGNMENT)
import align  # noqa: E402

FORMAT = 1
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def build_lines(trace: dict, lecture: str, times, explanations: dict | None = None) -> list[dict]:
    """Every timed line of <lecture>.py, in file order: {"code", "t", "copy"?, "explanation"?}.

    `times` has one time per trace step (index-aligned with trace["steps"]); a line takes the time of the
    first step that shows it. `explanations` is optional {line number (str): text} (TODO: A's format).
    """
    file = f"{lecture}.py"
    source = trace["files"][file].split("\n")
    first = {}
    for i, step in enumerate(trace["steps"]):
        frame = step["stack"][-1]
        if frame["path"] == file:
            first.setdefault(frame["line_number"], i)
    seen, lines = {}, []
    for number, raw in enumerate(source, 1):
        code = raw.strip()
        if not code:
            continue
        copy = seen.get(code, 0)
        seen[code] = copy + 1
        if number not in first:
            continue
        entry = {"code": code, "t": int(round(float(times[first[number]])))}
        if copy:
            entry["copy"] = copy
        if explanations and explanations.get(str(number)):
            entry["explanation"] = explanations[str(number)]
        lines.append(entry)
    return lines


def build_recording(trace, lecture, times, *, term, date, host, session, notes_commit, aligner,
                    explanations=None, explanation_version=None) -> dict:
    rec = {"term": term, "date": date, "panopto": {"host": host, "session": session},
           "notes_commit": notes_commit, "aligner": aligner}
    if explanation_version:
        rec["explanation_version"] = explanation_version
    rec["lines"] = build_lines(trace, lecture, times, explanations)
    return rec


def merge(doc: dict | None, lecture: str, recording: dict) -> dict:
    doc = doc or {"format": FORMAT, "lecture": lecture, "file": f"{lecture}.py", "recordings": []}
    session = recording["panopto"]["session"]
    others = [r for r in doc["recordings"] if r["panopto"]["session"] != session]
    doc["recordings"] = sorted(others + [recording], key=lambda r: r["date"], reverse=True)
    return doc


def validate(doc: dict) -> list[str]:
    """Problems with a mapping file; empty if it follows the spec."""
    p = []
    if doc.get("format") != FORMAT:
        p.append(f"format must be {FORMAT}")
    if not isinstance(doc.get("lecture"), str) or not doc.get("lecture"):
        p.append("lecture missing")
    recs = doc.get("recordings")
    if not isinstance(recs, list):
        return p + ["recordings must be a list"]
    dates = [r.get("date", "") for r in recs]
    if dates != sorted(dates, reverse=True):
        p.append("recordings must be newest first")
    for i, r in enumerate(recs):
        where = f"recordings[{i}]"
        for f in ("term", "date"):
            if not isinstance(r.get(f), str) or not r.get(f):
                p.append(f"{where}.{f} missing")
        pan = r.get("panopto") or {}
        if not str(pan.get("host", "")).startswith("https://"):
            p.append(f"{where}.panopto.host must be an https URL")
        if not UUID.match(str(pan.get("session", ""))):
            p.append(f"{where}.panopto.session must be a Panopto session id")
        keys = set()
        for j, line in enumerate(r.get("lines") or []):
            w = f"{where}.lines[{j}]"
            code, t, copy = line.get("code"), line.get("t"), line.get("copy", 0)
            if not isinstance(code, str) or not code.strip() or code != code.strip():
                p.append(f"{w}.code must be non-empty trimmed text")
            if not isinstance(t, int) or t < 0:
                p.append(f"{w}.t must be a non-negative whole number of seconds")
            if not isinstance(copy, int) or copy < 0:
                p.append(f"{w}.copy must be a non-negative integer")
            if "explanation" in line and not isinstance(line["explanation"], str):
                p.append(f"{w}.explanation must be text")
            if (code, copy) in keys:
                p.append(f"{w} repeats code+copy of an earlier line")
            keys.add((code, copy))
        if not r.get("lines"):
            p.append(f"{where} has no lines")
    p += validate_explanations(doc.get("explanations"))
    return p


def validate_explanations(entries) -> list[str]:
    """Optional top-level "explanations": [{"code", "copy"?, "notes": [text, ...]}], no time needed."""
    if entries is None:
        return []
    if not isinstance(entries, list):
        return ["explanations must be a list"]
    p, keys = [], set()
    for j, e in enumerate(entries):
        w = f"explanations[{j}]"
        code, copy, notes = e.get("code"), e.get("copy", 0), e.get("notes")
        if not isinstance(code, str) or not code.strip() or code != code.strip():
            p.append(f"{w}.code must be non-empty trimmed text")
        if not isinstance(copy, int) or copy < 0:
            p.append(f"{w}.copy must be a non-negative integer")
        if not isinstance(notes, list) or not notes or not all(isinstance(x, str) and x.strip() for x in notes):
            p.append(f"{w}.notes must be a non-empty list of text")
        if (code, copy) in keys:
            p.append(f"{w} repeats code+copy of an earlier explanation")
        keys.add((code, copy))
    return p


def write(doc: dict, *dirs: str) -> list[str]:
    problems = validate(doc)
    if problems:
        raise ValueError(f"{doc.get('lecture')}: invalid mapping file: " + "; ".join(problems[:5]))
    paths = []
    for d in dirs:
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{doc['lecture']}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        paths.append(path)
    return paths


def load(path: str) -> dict | None:
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lecture", required=True)
    ap.add_argument("--data-dir", default=None, help="default: alignment/data/<lecture>")
    ap.add_argument("--session", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--term", required=True)
    ap.add_argument("--notes-commit", default="")
    ap.add_argument("--host", default="https://stanford-pilot.hosted.panopto.com")
    ap.add_argument("--out", nargs="+", default=["release/panopto"])
    ap.add_argument("--desc-hide", action=argparse.BooleanOptionalAction, default=align.DEFAULT_DESC_HIDE)
    args = ap.parse_args()
    d = args.data_dir or os.path.join(ALIGNMENT, "data", args.lecture)
    trace = json.load(open(os.path.join(d, "trace.json")))
    segs = align.load_transcript(os.path.join(d, "transcript.txt"))
    steps = align.load_steps(os.path.join(d, "trace.json"))
    desc = align.load_descriptions(os.path.join(d, "descriptions.json")) if args.desc_hide else None
    times = align.align_steps_hmm(segs, steps, desc, skip_hidden=args.desc_hide)
    rec = build_recording(trace, args.lecture, times, term=args.term, date=args.date, host=args.host,
                          session=args.session, notes_commit=args.notes_commit,
                          aligner="desc+hide" if args.desc_hide else "hmm (no descriptions)")
    doc = merge(load(os.path.join(args.out[0], f"{args.lecture}.json")), args.lecture, rec)
    for path in write(doc, *args.out):
        print(f"{args.lecture}: {len(rec['lines'])} lines -> {path}")
