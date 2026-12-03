"""Check the mapping files before they go to the course repo, and show what the PR there would change.

Used by .github/workflows/send-to-course-repo.yml (both the preview and the send run); also runnable locally:
    python recording_ingest_pipeline/course_repo_preview.py --upstream ../lectures --summary preview.md

Fails (exit 1) unless every file in release/panopto/:
  - follows docs/panopto-mapping.md (export_mapping.validate);
  - holds no transcript text: no fields beyond format/lecture/file/recordings (+ explanations/explanations_version),
    per recording term/date/panopto/notes_commit/aligner/lines, per line code/t/copy;
  - is identical to the extension's copy in extension/data/panopto/;
  - names notes that exist in the course repo (when --upstream is given).
Explanations (the top-level "explanations" table) are left out of what is sent unless --explanations include;
--write-dir writes the files exactly as they would be sent.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import export_mapping  # noqa: E402

TOP = {"format", "lecture", "file", "recordings", "explanations", "explanations_version"}
EXPLANATION_FIELDS = ("explanations", "explanations_version")
RECORDING = {"term", "date", "panopto", "notes_commit", "aligner", "lines"}
PANOPTO = {"host", "session"}
LINE = {"code", "t", "copy"}


def problems_in(name, text, extension_text, upstream):
    doc = json.loads(text)
    p = [f"{name}: {x}" for x in export_mapping.validate(doc)]
    if doc.get("lecture") + ".json" != name:
        p.append(f"{name}: lecture field is {doc.get('lecture')!r}")
    if set(doc) - TOP:
        p.append(f"{name}: unexpected fields {sorted(set(doc) - TOP)}")
    for i, r in enumerate(doc.get("recordings", [])):
        if set(r) - RECORDING:
            p.append(f"{name}: recordings[{i}] unexpected fields {sorted(set(r) - RECORDING)}")
        if set(r.get("panopto", {})) - PANOPTO:
            p.append(f"{name}: recordings[{i}].panopto unexpected fields")
        extra = sorted({k for line in r.get("lines", []) for k in line} - LINE)
        if extra:
            p.append(f"{name}: recordings[{i}] lines carry {extra}; only code/t/copy may go to the course repo "
                     "(explanations belong in the top-level explanations table)")
    if extension_text is None:
        p.append(f"{name}: missing from extension/data/panopto/")
    elif json.loads(extension_text) != doc:
        p.append(f"{name}: differs from the extension's copy")
    if upstream and not os.path.exists(os.path.join(upstream, "var", "traces", name)):
        p.append(f"{name}: the course repo has no var/traces/{name}")
    return doc, p


def as_sent(doc, explanations):
    return doc if explanations == "include" else {k: v for k, v in doc.items() if k not in EXPLANATION_FIELDS}


COURSE_DIR = os.path.join("var", "recording_timestamps")   # where the files go in stanford-cs221/lectures
COURSE_README = os.path.join(os.path.dirname(os.path.abspath(__file__)), "course_repo_README.md")


def preview(mapping_dir, extension_dir, upstream=None, explanations="exclude", write_dir=None):
    files = sorted(f for f in os.listdir(mapping_dir) if f.endswith(".json"))
    rows, problems = [], []
    for name in files:
        text = open(os.path.join(mapping_dir, name)).read()
        ext = os.path.join(extension_dir, name)
        doc, p = problems_in(name, text, open(ext).read() if os.path.exists(ext) else None, upstream)
        problems += p
        explained = len(doc.get("explanations", []))
        doc = as_sent(doc, explanations)
        if write_dir:
            os.makedirs(write_dir, exist_ok=True)
            with open(os.path.join(write_dir, name), "w") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write("\n")
        theirs = os.path.join(upstream, COURSE_DIR, name) if upstream else None
        if not theirs:
            change = "?"
        elif not os.path.exists(theirs):
            change = "new"
        else:
            change = "unchanged" if json.load(open(theirs)) == doc else "changed"
        recs = doc.get("recordings", [])
        rows.append((name, change, len(recs), sum(len(r.get("lines", [])) for r in recs),
                     ", ".join(r.get("date", "?") for r in recs),
                     explained if explanations == "include" else (f"{explained} (not sent)" if explained else 0)))
    if write_dir:   # the folder's README, explaining the fields, goes with the files
        with open(COURSE_README) as src, open(os.path.join(write_dir, "README.md"), "w") as dst:
            dst.write(src.read())
    removed = []
    if upstream and os.path.isdir(os.path.join(upstream, COURSE_DIR)):
        removed = sorted(f for f in set(os.listdir(os.path.join(upstream, COURSE_DIR))) - set(files) if f.endswith(".json"))
    return rows, removed, problems


def summary(rows, removed, problems, explanations="exclude"):
    what = ("Line text, times, Panopto sessions and explanations" if explanations == "include"
            else "Timestamps only (line text, time, Panopto session); explanations left out")
    out = ["## Mapping files for the course repo", "", f"{what}. Format: `docs/panopto-mapping.md`.", "",
           "| File | In the course repo | Recordings | Timed lines | Recording dates | Explained lines |",
           "|---|---|---|---|---|---|"]
    out += [f"| `var/recording_timestamps/{n}` | {c} | {k} | {l} | {d} | {x} |" for n, c, k, l, d, x in rows]
    counts = {c: sum(1 for r in rows if r[1] == c) for c in ("new", "changed", "unchanged")}
    out += ["", f"**{counts['new']} new, {counts['changed']} changed, {counts['unchanged']} unchanged.**"]
    if removed:
        out.append("Only in the course repo (left as they are): " + ", ".join(f"`{x}`" for x in removed))
    out += ["", "### Checks", "- " + ("all passed" if not problems else f"**{len(problems)} problem(s):**")]
    out += [f"  - {p}" for p in problems]
    return "\n".join(out) + "\n"


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--mapping-dir", default=os.path.join(ROOT, "release", "panopto"))
    a.add_argument("--extension-dir", default=os.path.join(ROOT, "extension", "data", "panopto"))
    a.add_argument("--upstream", help="checkout of stanford-cs221/lectures, to compare and check notes exist")
    a.add_argument("--summary", help="write the Markdown summary here (default: print it)")
    a.add_argument("--explanations", choices=("exclude", "include"), default="exclude",
                   help="send the top-level explanations table too (default: leave it out)")
    a.add_argument("--write-dir", help="write the files exactly as they would be sent")
    args = a.parse_args(argv)
    rows, removed, problems = preview(args.mapping_dir, args.extension_dir, args.upstream, args.explanations, args.write_dir)
    text = summary(rows, removed, problems, args.explanations)
    if args.summary:
        with open(args.summary, "a") as f:
            f.write(text)
    else:
        print(text)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
