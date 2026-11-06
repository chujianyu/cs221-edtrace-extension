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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALIGN = os.path.join(ROOT, "alignment")
sys.path.insert(0, ALIGN)

import align  # noqa: E402


def lectures():
    """Lecture folders, excluding combined traces and explicitly unfinished datasets."""
    names = []
    for d in sorted(os.listdir(os.path.join(ALIGN, "data"))):
        metadata_path = os.path.join(ALIGN, "data", d, "metadata.json")
        if os.path.exists(metadata_path) and json.load(open(metadata_path)).get("alignment_ready") is False:
            continue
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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--desc-hide", action=argparse.BooleanOptionalAction, default=align.DEFAULT_DESC_HIDE,
                    help="recommended aligner (default on); --no-desc-hide goes back to the previous one")
    ap.add_argument("--out", default=os.path.join(ROOT, "extension", "data"))
    ap.add_argument("--lectures", nargs="*", help="only these lectures (default: all in alignment/data)")
    args = ap.parse_args()
    names = args.lectures or lectures()
    os.makedirs(args.out, exist_ok=True)
    for lec in names:
        data = build(lec, args.desc_hide)
        with open(os.path.join(args.out, f"{lec}.json"), "w") as f:
            json.dump(data, f, separators=(",", ":"))
        print(f"{lec}: {len(data['lines'])} lines, {len(data['transcript'])} captions")
    with open(os.path.join(args.out, "lectures.json"), "w") as f:
        json.dump(names, f)
