"""Select trace lines for blind human video annotation, without loading predictions.

From the repo root:
    python alignment/tools/prepare_annotation.py function_approximation policy_gradient
"""

import argparse
import hashlib
import json
from pathlib import Path


DATA = Path(__file__).resolve().parents[1] / "data"


def prepare(lecture, count, data_root=DATA):
    folder = data_root / lecture
    trace_bytes = (folder / "trace.json").read_bytes()
    trace = json.loads(trace_bytes)
    metadata = json.loads((folder / "metadata.json").read_text())
    source_file = metadata.get("source_file", f"{lecture}.py")
    source = trace["files"][source_file].splitlines()
    seen, candidates = set(), []
    for index, step in enumerate(trace["steps"]):
        frame = step["stack"][-1]
        key = (frame["path"], frame["line_number"])
        if key in seen:
            continue
        seen.add(key)
        code = frame["code"].strip()
        if frame["path"] != source_file or not code or "@hide" in code:
            continue
        if code.startswith(("import ", "from ", "def ", "class ", "#")):
            continue
        markdown = "\n".join(r["data"] for r in step["renderings"] if r["type"] == "markdown").strip()
        visual = any(r["type"] not in ("markdown", "text") for r in step["renderings"])
        candidates.append({"step": index, "line": frame["line_number"], "code": code,
                           "kind": "prose" if markdown else "figure" if visual else "code",
                           "rendered_text": markdown})
    if count < 2 or len(candidates) < count:
        raise ValueError(f"{lecture}: need 2 <= count <= {len(candidates)}")
    # Fixed spacing through first-visit trace order, including the first and last candidates.
    selected = [candidates[i * (len(candidates) - 1) // (count - 1)] for i in range(count)]
    selection = {"lecture": lecture, "count": count,
                 "trace_sha256": hashlib.sha256(trace_bytes).hexdigest(),
                 "notes_commit": metadata["notes_commit"],
                 "candidate_count": len(candidates),
                 "selection_method": "Evenly spaced in first-visit execution order, endpoints included; "
                                     "exclude hidden lines, imports, definitions, comments, and blank lines. "
                                     "No transcript, descriptions, labels, or predictions used for selection.",
                 "samples": selected}
    doc = [f"# {lecture}: human video annotation", "",
           f"Recording: {metadata['recording_url']}", "",
           f"Lecture date: {metadata['lecture_date']}. Notes commit: `{metadata['notes_commit']}`.", "",
           f"Annotator: __________  Annotation date: __________", "",
           "## Instructions", "",
           "Watch the video and record when the professor first starts explaining the selected line. "
           "A highlight alone does not establish when explanation begins. Use the video player's "
           "original timestamp (`M:SS` or `H:MM:SS`); do not subtract the topic's start time or round to a caption boundary.", "",
           "Use `clear`, `ambiguous`, or `not_discussed` for Status. Leave unreviewed rows as `pending`. "
           "For an ambiguous start, record your best estimate and an uncertainty range in Evidence / notes. "
           "For an undiscussed line, leave Start blank and explain why. Do not replace difficult samples "
           "with easier ones. If only a group of lines is explained together, note that explicitly.", "",
           "Use the saved source file and the context below to identify lines; current online notes "
           "may have different line numbers. These samples are frozen before annotation, and contain "
           "no model predictions. An independent reviewer can fill the reviewer fields without seeing "
           "the first annotator's times, then disagreements can be adjudicated.", "",
           "This worksheet is not a completed answer key. Do not copy blanks or pending samples into labels.json.", "",
           "## Coverage", "",
           f"Selected {count} of {len(candidates)} eligible distinct first-visit lines, spread across execution order. "
           "This is a reproducible coverage sample, not a random statistical sample or a guarantee of equal time intervals.", ""]
    for number, sample in enumerate(selected, 1):
        line = sample["line"]
        context = "\n".join(f"{n + 1:4} {'>' if n + 1 == line else ' '} {source[n]}"
                            for n in range(max(0, line - 3), min(len(source), line + 2)))
        doc.extend([f"## {number:02}: line {line} — {sample['kind']} (step {sample['step']}, zero-based)", "",
                    "```text", context, "```", ""])
        if sample["rendered_text"]:
            # Kept verbatim in the machine-readable selection; bounded in the worksheet.
            rendered = sample["rendered_text"]
            if len(rendered) > 800:
                rendered = rendered[:800] + " … [see annotation_selection.json for full text]"
            doc.extend(["Rendered text:", "", "````text", rendered, "````", ""])
        doc.extend(["- Start: ", "- Status: pending", "- Evidence / notes: ",
                    "- Independent reviewer start / status: ", "- Adjudicated start / notes: ", ""])
    return {folder / "annotation_selection.json": json.dumps(selection, indent=2) + "\n",
            folder / "annotation_worksheet.md": "\n".join(line.rstrip() for line in doc).rstrip() + "\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lectures", nargs="+")
    parser.add_argument("--count", type=int, default=30)
    args = parser.parse_args()
    outputs = {}
    for lecture in args.lectures:
        if Path(lecture).name != lecture or lecture in (".", ".."):
            parser.error("lecture names must be single directory names")
        outputs.update(prepare(lecture, args.count))
    existing = [str(path) for path in outputs if path.exists()]
    if existing:
        parser.error("refusing to overwrite existing selections or annotations: " + ", ".join(existing))
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(path.relative_to(DATA.parent.parent))


if __name__ == "__main__":
    main()
