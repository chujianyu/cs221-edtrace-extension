"""Copy the installed explanations into the mapping files' "explanations" table (no model calls, no hand editing).

    python recording_ingest_pipeline/attach_explanations.py --lectures-repo ../lectures [--lecture mdp]

Each bundle in extension/data/explanations/<lecture>.json is keyed by line number in one version of the notes (its
source_hash). This finds that version in the course repo's history, turns every explained line number into the
line's text and copy number in that version, and writes {"code", "copy"?, "notes"} entries into
release/panopto/<lecture>.json and the extension's copy. The notes are copied unchanged. Matching by text means an
edit to the notes later only drops the edited lines' explanations, like their times (docs/panopto-mapping.md).
Running it again replaces the table with the current bundles.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import export_mapping  # noqa: E402


def notes_version(repo, lecture, wanted):
    """(commit, source) of the notes whose sha256 is in `wanted`, newest first; None if no version matches."""
    path = f"var/traces/{lecture}.json"
    commits = subprocess.run(["git", "-C", repo, "log", "--all", "--format=%H", "--", path],
                             capture_output=True, text=True, check=True).stdout.split()
    for commit in commits:
        shown = subprocess.run(["git", "-C", repo, "show", f"{commit}:{path}"], capture_output=True, text=True)
        if shown.returncode:
            continue
        source = json.loads(shown.stdout).get("files", {}).get(f"{lecture}.py")
        if isinstance(source, str) and hashlib.sha256(source.encode()).hexdigest() in wanted:
            return commit, source
    return None


def table(bundle, source):
    """Explanations keyed by line text + copy number in `source` (the version the bundle was written for)."""
    lines, copies, seen = source.split("\n"), {}, {}
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if text:
            copies[number] = seen.get(text, 0)
            seen[text] = copies[number] + 1
    out = []
    for key, entry in sorted(bundle["lines"].items(), key=lambda kv: int(kv[0])):
        number = int(key)
        if number not in copies or not entry.get("what"):
            continue
        row = {"code": lines[number - 1].strip(), "notes": list(entry["what"])}
        if copies[number]:
            row["copy"] = copies[number]
        out.append(row)
    return out


def version_label(bundle, commit):
    generator = bundle.get("generator") or {}
    model = generator.get("writer") or generator.get("model") or "unknown model"
    model = os.path.basename(str(model).split("/snapshots/")[0]).replace("models--", "").replace("--", "/")
    review = "unreviewed" if bundle.get("quality_review") != "completed" else "reviewed"
    method = bundle.get('generation_method', 'unknown')
    if bundle.get('note_targeting'):   # each note only on the lines it is about (explanations/targeted_notes.py)
        method += f" ({bundle['note_targeting']})"
    return f"{method}, {model}, {review}, notes {commit[:7]}"


def attach(lecture, repo, bundles_dir, mapping_dir, extension_dir):
    bundle = json.load(open(os.path.join(bundles_dir, f"{lecture}.json"), encoding="utf-8"))
    found = notes_version(repo, lecture, {bundle["source_hash"], *bundle.get("compatible_source_hashes", [])})
    if not found:
        return f"{lecture}: skipped, the notes version these explanations were written for isn't in {repo}"
    doc = export_mapping.load(os.path.join(mapping_dir, f"{lecture}.json"))
    if doc is None:
        return f"{lecture}: skipped, no mapping file yet"
    commit, source = found
    doc["explanations"] = table(bundle, source)
    doc["explanations_version"] = version_label(bundle, commit)
    export_mapping.write(doc, mapping_dir, extension_dir)
    return f"{lecture}: {len(doc['explanations'])} explained lines (notes {commit[:7]})"


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--lectures-repo", required=True, help="clone of stanford-cs221/lectures with full history")
    a.add_argument("--lecture", help="only this lecture (default: every installed bundle)")
    a.add_argument("--bundles-dir", default=os.path.join(ROOT, "extension", "data", "explanations"))
    a.add_argument("--mapping-dir", default=os.path.join(ROOT, "release", "panopto"))
    a.add_argument("--extension-dir", default=os.path.join(ROOT, "extension", "data", "panopto"))
    args = a.parse_args(argv)
    lectures = [args.lecture] if args.lecture else sorted(
        f[:-5] for f in os.listdir(args.bundles_dir) if f.endswith(".json"))
    results = [attach(n, args.lectures_repo, args.bundles_dir, args.mapping_dir, args.extension_dir) for n in lectures]
    print("\n".join(results))
    return 1 if any("skipped" in r for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
