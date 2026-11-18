"""Turn new Panopto recordings into mapping files: the release pipeline.

Input: one or more "inbox" files written by the extension's maintainer button (or the add-lecture skill):

    {"recordings": [{"recording_title": "CS221 on 10/15/2026 (Thu)",
                     "recording_session_id": "81931d75-...",
                     "recording_url": "https://.../Viewer.aspx?id=...",
                     "captions_srt": "1\\n00:08:18,680 --> ...",      # or "transcript_path": a transcript.txt
                     "captions_origin": "GenerateSRT.ashx language=0, signed-in browser"}]}

For each recording not yet in release/recordings.json:
  1. match notes        README date -> the notes taught that day (match_recordings.py)
  2. lecture-day notes  last trace commit before class ended (lecture_notes.py; TODO: B's prepare_lecture.py)
  3. read captions      Panopto captions -> transcript (panopto_captions.py)
  4. descriptions       reuse alignment/data/<notes>/descriptions.json when it was written for this exact
                        trace; otherwise align without them (--no-desc-hide). TODO: A's description script
  5. align              all notes of the recording together, in README order (align.align_steps_hmm)
  6. explanations       TODO: A's explanation script (files ship without explanations for now)
  7. export             release/panopto/<notes>.json + extension/data/panopto/<notes>.json
Every step checks its result; a failed check stops that recording with a reason, and the run exits non-zero.
Warnings (e.g. notes edited during class) don't stop it but are listed for review.

    python alignment/tools/process_recordings.py release/inbox/*.json --lectures-repo ../lectures
"""
import argparse
import datetime
import glob
import json
import os
import sys
import tempfile
from collections import Counter

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
ALIGNMENT = os.path.dirname(TOOLS)
ROOT = os.path.dirname(ALIGNMENT)
sys.path.insert(0, ALIGNMENT)
import align  # noqa: E402
from tools import export_mapping, lecture_notes, match_recordings, panopto_captions, panopto_capture  # noqa: E402

LIMITS = {"max_same_time": 0.10, "max_gap": 0.25, "min_coverage": 0.80, "min_captions": 50}


class Stop(Exception):
    """A check failed: stop this recording."""


def check_alignment(segments, steps, times, notes):
    """Sanity checks on aligner output (thresholds sit well outside what good lectures produce)."""
    span = max(segments[-1]["start"] - segments[0]["start"], 1)
    keep = [k for k in align.first_occurrence_steps(steps) if "@hide" not in steps[k]["code"]]
    allt = np.sort(np.array([times[k] for k in keep], dtype=float))
    if (allt[-1] - allt[0]) / span < LIMITS["min_coverage"]:
        raise Stop(f"aligned lines cover only {(allt[-1] - allt[0]) / span:.0%} of the recording")
    gap = np.max(np.diff(allt)) / span if len(allt) > 1 else 0
    if gap > LIMITS["max_gap"]:
        raise Stop(f"a gap of {gap:.0%} of the recording has no lines")
    for n in notes:
        tt = [times[k] for k in keep if steps[k]["path"] == f"{n}.py"]
        if not tt:
            raise Stop(f"{n}: no lines were aligned")
        same = Counter(tt).most_common(1)[0][1] / len(tt)
        if same > LIMITS["max_same_time"] and len(tt) >= 20:
            raise Stop(f"{n}: {same:.0%} of lines got the same time (aligner bunched them)")


def same_trace(a: dict, b: dict) -> bool:
    return a.get("files") == b.get("files") and a.get("steps") == b.get("steps")


def process_one(rec, course, readme, repo, ref, data_dir):
    """Align one recording. Returns {"notes": [...], "recordings": {notes: entry}, "warnings": [...], ...}."""
    title, session = rec.get("recording_title", ""), rec.get("recording_session_id", "")
    if not export_mapping.UUID.match(session):
        raise Stop(f"missing or invalid recording_session_id {session!r}")
    # 1. which notes
    try:
        m = match_recordings.match(title, readme)
    except match_recordings.NoMatch as e:
        raise Stop(str(e))
    notes, warnings = m["notes"], []
    # 2. lecture-day version of each set of notes
    picked = {}
    for n in notes:
        try:
            picked[n] = lecture_notes.lecture_day_notes(repo, n, m["date"], course, ref=ref)
        except lecture_notes.NotesError as e:
            raise Stop(f"{n}: {e}")
        warnings += picked[n]["warnings"]
    # 3. captions
    if rec.get("captions_capture") is not None:
        try:
            segments = panopto_capture.validate(rec["captions_capture"], session=session, host=course["panopto_host"])
        except (ValueError, TypeError) as e:
            raise Stop(f"invalid viewer capture: {e}")
    elif rec.get("captions_srt"):
        segments = panopto_captions.parse_srt(rec["captions_srt"])
        segments = [{"start": int(s["start"] + 0.5), "text": s["text"]} for s in segments]
    elif rec.get("transcript_path"):
        segments = align.load_transcript(os.path.join(ROOT, rec["transcript_path"]))
    else:
        raise Stop("no captions (captions_srt) or transcript_path in the inbox entry")
    if len(segments) < LIMITS["min_captions"]:
        raise Stop(f"only {len(segments)} captions; were you signed in to Panopto when they were fetched?")
    # 4. descriptions: only when they were written for exactly this trace
    desc, have_all = {}, True
    for n in notes:
        path = os.path.join(data_dir, n)
        if (os.path.exists(os.path.join(path, "descriptions.json")) and os.path.exists(os.path.join(path, "trace.json"))
                and same_trace(json.load(open(os.path.join(path, "trace.json"))), picked[n]["trace"])):
            continue
        have_all = False
    if not have_all:
        warnings.append("no descriptions for this notes version; aligned with --no-desc-hide "
                        "(TODO: A's description script)")
    # 5. align all notes together, in README order
    steps, offsets = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for n in notes:
            p = os.path.join(tmp, f"{n}.json")
            json.dump(picked[n]["trace"], open(p, "w"))
            offsets[n] = len(steps)
            for s in align.load_steps(p):
                steps.append({**s, "index": s["index"] + offsets[n]})
    if have_all:
        for n in notes:
            for k, v in align.load_descriptions(os.path.join(data_dir, n, "descriptions.json")).items():
                desc[str(int(k) + offsets[n])] = v
    times = align.align_steps_hmm(segments, steps, desc if have_all else None, skip_hidden=have_all)
    check_alignment(segments, steps, times, notes)
    # 6. explanations: TODO (A's script); 7. export entries
    host = course["panopto_host"]
    out = {}
    for n in notes:
        tr = picked[n]["trace"]
        local = times[offsets[n]: offsets[n] + len(tr["steps"])]
        out[n] = export_mapping.build_recording(
            tr, n, local, term=m["term"], date=m["date"], host=host, session=session,
            notes_commit=picked[n]["commit"], aligner="desc+hide" if have_all else "hmm (no descriptions)")
    return {"title": title, "session": session, "date": m["date"], "notes": notes, "recordings": out,
            "warnings": warnings, "segments": segments, "picked": picked,
            "capture": rec.get("captions_capture"), "captions_origin": rec.get("captions_origin", "Panopto captions")}


def save_data_folder(data_dir, n, result):
    """Create alignment/data/<n>/ for a new lecture (never touches an existing folder)."""
    path = os.path.join(data_dir, n)
    if os.path.exists(path):
        return False
    os.makedirs(path)
    p = result["picked"][n]
    json.dump(p["trace"], open(os.path.join(path, "trace.json"), "w"))
    with open(os.path.join(path, "transcript.txt"), "w", encoding="utf-8") as f:
        f.write(panopto_captions.to_transcript(result["segments"]))
    json.dump({"lecture": n, "lecture_date": result["date"], "recording_title": result["title"],
               "recording_session_id": result["session"], "source_file": f"{n}.py",
               "notes_commit": p["commit"], "notes_commit_time": p["commit_time"],
               "transcript_origin": "Panopto captions via the release pipeline; full recording "
                                    "(shared with other notes taught that day)" if len(result["notes"]) > 1
                                    else "Panopto captions via the release pipeline",
               "alignment_ready": True}, open(os.path.join(path, "metadata.json"), "w"), indent=1)
    if result.get("capture"):
        capture = result["capture"]
        json.dump(capture, open(os.path.join(path, "transcript.panopto.capture.json"), "w"), indent=2)
    return True


def write_index(extension_dir, mapping_dir, registry):
    """extension/data/panopto/index.json: which lectures are bundled, and which recordings are already processed
    (the maintainer button skips those)."""
    lectures = sorted(f[:-5] for f in os.listdir(mapping_dir) if f.endswith(".json")) if os.path.isdir(mapping_dir) else []
    os.makedirs(extension_dir, exist_ok=True)
    json.dump({"lectures": lectures, "sessions": sorted(r["session"] for r in registry["recordings"])},
              open(os.path.join(extension_dir, "index.json"), "w"), indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("inbox", nargs="+", help="inbox JSON files from the maintainer button")
    ap.add_argument("--lectures-repo", required=True, help="local clone of stanford-cs221/lectures (full history)")
    ap.add_argument("--ref", default="HEAD", help="branch or commit of the lectures repo to read")
    ap.add_argument("--config", default=os.path.join(ROOT, "release", "course.json"))
    ap.add_argument("--registry", default=os.path.join(ROOT, "release", "recordings.json"))
    ap.add_argument("--mapping-dir", default=os.path.join(ROOT, "release", "panopto"))
    ap.add_argument("--extension-dir", default=os.path.join(ROOT, "extension", "data", "panopto"))
    ap.add_argument("--data-dir", default=os.path.join(ALIGNMENT, "data"))
    ap.add_argument("--report", default=None, help="write a JSON report here")
    ap.add_argument("--redo", action="store_true", help="reprocess recordings already in the registry")
    ap.add_argument("--dry-run", action="store_true", help="run every check, write nothing")
    args = ap.parse_args(argv)

    course = json.load(open(args.config))
    readme_text = lecture_notes._git(args.lectures_repo, "show", f"{args.ref}:README.md")
    readme = match_recordings.parse_readme(readme_text)
    registry = json.load(open(args.registry)) if os.path.exists(args.registry) else {"recordings": []}
    done = {r["session"] for r in registry["recordings"]}
    report = {"processed": [], "skipped": [], "failed": []}

    inbox = []
    for pattern in args.inbox:
        for path in sorted(glob.glob(pattern)) or [pattern]:
            doc = json.load(open(path))
            if isinstance(doc, dict) and doc.get("schema") == "cs221.panopto-captions.v1":
                # Raw downloads from PR #2 also work when placed in release/inbox/.
                inbox.append({"recording_title": doc.get("title", ""), "recording_session_id": doc.get("session_id", ""),
                              "recording_url": doc.get("recording_url", ""), "captions_capture": doc})
            else:
                inbox += doc["recordings"]
    attempted = set()
    for rec in inbox:
        title, session = rec.get("recording_title", "?"), rec.get("recording_session_id", "?")
        if session in attempted:
            report["skipped"].append({"title": title, "session": session, "reason": "duplicate recording in this batch"})
            continue
        attempted.add(session)
        if session in done and not args.redo:
            report["skipped"].append({"title": title, "session": session, "reason": "already processed"})
            continue
        try:
            result = process_one(rec, course, readme, args.lectures_repo, args.ref, args.data_dir)
        except Stop as e:
            report["failed"].append({"title": title, "session": session, "reason": str(e)})
            print(f"FAILED  {title}: {e}")
            continue
        written = []
        if not args.dry_run:
            for n, entry in result["recordings"].items():
                doc = export_mapping.merge(export_mapping.load(os.path.join(args.mapping_dir, f"{n}.json")), n, entry)
                written += export_mapping.write(doc, args.mapping_dir, args.extension_dir)
                if save_data_folder(args.data_dir, n, result):
                    written.append(os.path.join(args.data_dir, n))
                else:
                    result["warnings"].append(f"Skipped existing alignment/data/{n}/; notes, transcript and labels were preserved")
            registry["recordings"] = [r for r in registry["recordings"] if r["session"] != session] + [{
                "session": session, "title": title, "date": result["date"], "notes": result["notes"],
                "notes_commits": {n: p["commit"] for n, p in result["picked"].items()},
                "aligner": next(iter(result["recordings"].values()))["aligner"],
                "warnings": result["warnings"],
                "processed": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}]
            registry["recordings"].sort(key=lambda r: r["date"])
            os.makedirs(os.path.dirname(args.registry), exist_ok=True)
            json.dump(registry, open(args.registry, "w"), indent=1)
        report["processed"].append({"title": title, "session": session, "notes": result["notes"],
                                    "lines": {n: len(e["lines"]) for n, e in result["recordings"].items()},
                                    "warnings": result["warnings"], "written": written})
        summary = ", ".join(f"{n} ({len(e['lines'])} lines)" for n, e in result["recordings"].items())
        print(f"OK      {title}: {summary}")
        for w in result["warnings"]:
            print(f"        warning: {w}")
    if not args.dry_run:
        write_index(args.extension_dir, args.mapping_dir, registry)
    for s in report["skipped"]:
        print(f"SKIPPED {s['title']}: {s['reason']}")
    if args.report:
        json.dump(report, open(args.report, "w"), indent=1)
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
