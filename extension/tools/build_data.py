"""Build the extension's per-lecture data files from the alignment pipeline.

For each lecture in alignment/data/ this writes extension/data/<lecture>.json with:
  lines       source line -> {t: seconds, code: the line's code, slide: text it renders}
  transcript  [[seconds, caption], ...] used to ground explanations
Times come from alignment/align.py:
  --desc-hide (default)  the recommended aligner: HMM + LLM step descriptions + @hide steps skipped
                         (needs alignment/data/<lecture>/descriptions.json)
  --no-desc-hide         the previous aligner the extension shipped with (the same HMM without
                         descriptions; nothing is skipped)

Run from the repo root:  python extension/tools/build_data.py [--no-desc-hide] [--out DIR]
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALIGN = os.path.join(ROOT, "alignment")
sys.path.insert(0, ALIGN)

import align  # noqa: E402


def lectures():
    """Folders in alignment/data/ that hold one lecture's notes (a combined experiment trace is skipped)."""
    names = []
    for d in sorted(os.listdir(os.path.join(ALIGN, "data"))):
        path = os.path.join(ALIGN, "data", d, "trace.json")
        if os.path.exists(path) and f"{d}.py" in json.load(open(path))["files"]:
            names.append(d)
    return names


def build(lecture, desc_hide=align.DEFAULT_DESC_HIDE):
    d = os.path.join(ALIGN, "data", lecture)
    segs = align.load_transcript(os.path.join(d, "transcript.txt"))
    steps = align.load_steps(os.path.join(d, "trace.json"))
    if desc_hide:
        desc = align.load_descriptions(os.path.join(d, "descriptions.json"))
        times = align.align_steps_hmm(segs, steps, desc, skip_hidden=True)
        name = "desc+hide HMM: LLM step descriptions, @hide steps skipped (alignment/align.py)"
    else:
        times = align.align_steps_hmm(segs, steps, None, skip_hidden=False)
        name = "no-LLM HMM, forward-backward (see alignment/experiments)"
    lines = {}
    for s in steps:
        key = str(s["line"])
        if s["path"] != f"{lecture}.py":
            continue
        entry = lines.setdefault(key, {"t": int(times[s["index"]]), "code": s["code"].strip(), "slide": ""})
        if s["markdown"] and not entry["slide"]:
            entry["slide"] = s["markdown"].strip()
    transcript = [[int(seg["start"]), seg["text"]] for seg in segs]
    # the source as it was when the lecture was given; the extension diffs it against the live notes
    source = json.load(open(os.path.join(d, "trace.json")))["files"][f"{lecture}.py"]
    return {"lecture": lecture, "file": f"{lecture}.py", "aligner": name,
            "lines": lines, "transcript": transcript, "source": source}


def attach_explanations(data, directory, output, private_demo=False, allow_unreviewed_preview=False):
    """Attach a release-gated explanation bundle for exactly this recorded source."""
    if not private_demo:
        raise ValueError("Explanation bundles require --private-demo")
    sys.path.insert(0, ROOT)
    from explanations.store import read_json, write_json, fingerprint, source_hash
    artifact = read_json(Path(directory) / f"{data['lecture']}.json")
    checked = dict(artifact)
    artifact_id = checked.pop("artifact_id", None)
    if artifact_id != fingerprint(checked):
        raise ValueError("Explanation artifact hash mismatch")
    if artifact.get("schema_version") != 1 or not artifact.get("private_demo"):
        raise ValueError("Unsupported explanation bundle")
    if artifact.get("source_hash") != source_hash(data["source"]) or artifact.get("file") != data["file"]:
        raise ValueError("Explanation source mismatch")
    if artifact.get("publication_mode") == "unreviewed_private_preview":
        if not allow_unreviewed_preview or not artifact.get("preview_authorization_hash"):
            raise ValueError("Unreviewed preview requires explicit opt-in and authorization record")
        if artifact.get("quality_review") != "not_completed" or any(v.get("review_status") != "unreviewed" for v in artifact["lines"].values()):
            raise ValueError("Preview must not claim quality review")
    elif not artifact.get("decision_hash"):
        raise ValueError("Explanation bundle has no reviewed decision")
    relative = f"data/explanations/{data['lecture']}.json"
    write_json(Path(output) / "explanations" / f"{data['lecture']}.json", artifact)
    data["explanations_file"] = relative
    data["source_hash"] = artifact["source_hash"]
    data["compatible_source_hashes"] = artifact.get("compatible_source_hashes", [])
    return data


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--desc-hide", action=argparse.BooleanOptionalAction, default=align.DEFAULT_DESC_HIDE,
                    help="recommended aligner (default on); --no-desc-hide goes back to the previous one")
    ap.add_argument("--out", default=os.path.join(ROOT, "extension", "data"))
    ap.add_argument("--lectures", nargs="*", help="only these lectures (default: all in alignment/data)")
    ap.add_argument("--explanations-dir", help="validated release-gated explanation bundles")
    ap.add_argument("--private-demo", action="store_true", help="acknowledge private course-material use")
    ap.add_argument("--allow-unreviewed-preview", action="store_true")
    args = ap.parse_args()
    names = args.lectures or lectures()
    os.makedirs(args.out, exist_ok=True)
    for lec in names:
        data = build(lec, args.desc_hide)
        if args.explanations_dir:
            data = attach_explanations(data, args.explanations_dir, args.out, args.private_demo, args.allow_unreviewed_preview)
        with open(os.path.join(args.out, f"{lec}.json"), "w") as f:
            json.dump(data, f, separators=(",", ":"))
        print(f"{lec}: {len(data['lines'])} lines, {len(data['transcript'])} captions")
    with open(os.path.join(args.out, "lectures.json"), "w") as f:
        json.dump(names, f)
