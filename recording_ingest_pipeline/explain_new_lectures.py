"""Explanations for lectures that have a mapping file but no notes yet, inside the ingestion workflow.

Runs Alisha's generator (explanations/run_lectures.py, qwen_selected method) unchanged except for
--backend endpoint, so the model calls go to the course API instead of local MLX. Then copies each new
bundle's notes into the mapping files (attach_explanations.py), the same as for the other lectures.

    python recording_ingest_pipeline/explain_new_lectures.py --lectures-repo ../lectures --out /tmp/explanations
        [--lectures missing|none|a,b] [--model Qwen/Qwen3.5-9B] [--setup] [--summary summary.md]

--setup fetches what the generator expects in explanations/.cache/ (done once per runner): the pinned Qwen
tokenizer files (no weights; the endpoint generates), the NLI model its evaluation uses, and the textbook
excerpt library. Run it with the generation environment (explanations/requirements-local.txt; on Linux that
installs everything but MLX) and create the evaluation environment first, as on Alisha's Mac:
explanations/.cache/metrics-venv with explanations/requirements-metrics.txt. Needs LLM_BASE_URL and LLM_API_KEY in the environment. A lecture that fails is reported
and skipped; the timestamps for it are unaffected.
"""
import argparse
import json
import re
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAPPING_DIR = ROOT / "release" / "panopto"
CACHE = ROOT / "explanations" / ".cache"
TOKENIZER_FILES = ["config.json", "generation_config.json", "tokenizer*", "special_tokens_map.json", "vocab*",
                   "merges.txt", "chat_template*", "*.jinja", "added_tokens.json"]


def runnable_lectures():
    """Lectures Alisha's runner knows (it needs the lecture-day trace and captions in alignment/data/)."""
    sys.path.insert(0, str(ROOT))
    from explanations.lecture_catalog import discover_lectures
    return set(discover_lectures(ROOT))


def missing_lectures(mapping_dir=MAPPING_DIR, runnable=None):
    runnable = runnable_lectures() if runnable is None else runnable
    out = []
    for path in sorted(Path(mapping_dir).glob("*.json")):
        doc = json.loads(path.read_text())
        if not doc.get("explanations") and doc["lecture"] in runnable:
            out.append(doc["lecture"])
    return out


def choose(spec, mapping_dir=MAPPING_DIR, runnable=None):
    if spec == "none":
        return []
    if spec == "missing":
        return missing_lectures(mapping_dir, runnable)
    runnable = runnable_lectures() if runnable is None else runnable
    names = [x for x in re.split(r"[,\s]+", spec) if x]   # commas or spaces (--list prints spaces)
    unknown = [n for n in names if n not in runnable]
    if unknown:
        raise SystemExit(f"Unknown lectures: {unknown}")
    return names


def setup():
    """What run_lectures expects under explanations/.cache/, fetched on a fresh machine."""
    from huggingface_hub import snapshot_download
    sys.path.insert(0, str(ROOT))
    from explanations.local_pipeline import EXTRACTOR, WRITER
    hub = CACHE / "huggingface"
    for pinned in (EXTRACTOR, WRITER):   # .../models--mlx-community--Qwen3.5-9B-4bit/snapshots/<revision>
        repo = pinned.parent.parent.name.removeprefix("models--").replace("--", "/")
        snapshot_download(repo, revision=pinned.name, cache_dir=hub, allow_patterns=TOKENIZER_FILES)
        if not (pinned / "config.json").exists():
            raise SystemExit(f"Tokenizer snapshot missing after download: {pinned}")
    snapshot_download("cross-encoder/nli-deberta-v3-small", cache_dir=hub)
    metrics = CACHE / "metrics-venv" / "bin" / "python"   # her evaluation environment (transformers<5, CPU torch)
    if not metrics.exists():
        raise SystemExit(f"Missing evaluation environment {metrics} (explanations/requirements-metrics.txt)")
    subprocess.run([str(metrics), "-m", "explanations.textbook_sources", "--download"], cwd=ROOT, check=True)


def run(lectures, lectures_repo, out, model, python=sys.executable, runner=subprocess.run, targeted=True):
    """One run_lectures call per lecture (so one failure doesn't stop the rest), then attach its notes."""
    rows = []
    for lecture in lectures:
        started = time.monotonic()
        command = [python, "-m", "explanations.run_lectures", "--lecture", lecture, "--source", "live",
                   "--method", "qwen_selected", "--install-method", "qwen_selected",
                   "--backend", "endpoint", "--endpoint-model", model, "--out", str(Path(out) / lecture)]
        if targeted:   # each note only on the lines it is about (explanations/targeted_notes.py)
            command.append("--targeted-notes")
        print(f"=== {lecture}: Alisha's qwen_selected pipeline on {model} ===", flush=True)
        result = runner(command, cwd=ROOT)
        if result.returncode != 0:   # the model's answers vary; a second try resumes from the saved answers
            print(f"=== {lecture}: retrying once ===", flush=True)
            result = runner(command, cwd=ROOT)
        row = {"lecture": lecture, "minutes": round((time.monotonic() - started) / 60, 1)}
        if result.returncode != 0:
            log = Path(out) / lecture / f"{lecture}.log"   # where run_lectures sends the worker's output
            if log.exists():   # show the error in the workflow output, not only in the saved log
                print(f"--- end of {log} ---\n" + "\n".join(log.read_text(errors="replace").splitlines()[-60:]), flush=True)
            rows.append({**row, "ok": False, "reason": f"generator exited {result.returncode} (end of its log is in the run output)"})
            continue
        attach = runner([python, str(ROOT / "recording_ingest_pipeline" / "attach_explanations.py"),
                         "--lectures-repo", str(lectures_repo), "--lecture", lecture], cwd=ROOT)
        if attach.returncode != 0:
            rows.append({**row, "ok": False, "reason": "generated, but attaching the notes to the mapping file failed"})
            continue
        doc = json.loads((MAPPING_DIR / f"{lecture}.json").read_text())
        rows.append({**row, "ok": True, "explained_lines": len(doc.get("explanations", [])),
                     "version": doc.get("explanations_version", ""),
                     "metrics": metrics_table(Path(out) / lecture)})
    return rows


def metrics_table(run):
    """Alisha's metrics for the run (both bindings when targeted), as she writes them in metrics/table.md."""
    path = Path(run) / "metrics" / "table.md"
    return path.read_text().replace("# Complete-lecture comparison", "").strip() if path.exists() else ""


def summary(rows, model):
    if not rows:
        return ""
    lines = [f"\n### Explanations ({model} on the course API, Alisha's qwen_selected method; AI-generated, unreviewed)\n"]
    for r in rows:
        if r["ok"]:
            lines.append(f"- **{r['lecture']}**: {r['explained_lines']} explained lines ({r['minutes']} min)")
            if r.get("metrics"):
                lines.append("\n  Alisha's metrics (`qwen_selected`: her binding; `+targeted`: what was attached):\n\n"
                             + "\n".join("  " + x for x in r["metrics"].splitlines()) + "\n")
        else:
            lines.append(f"- ❌ **{r['lecture']}**: {r['reason']}. Its timestamps are unaffected.")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lectures", default="missing", help='"missing" (default), "none", or lecture names (commas or spaces)')
    p.add_argument("--lectures-repo", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--model", default=os.environ.get("LLM_MODEL") or "Qwen/Qwen3.5-9B")
    p.add_argument("--setup", action="store_true", help="fetch tokenizers, the NLI model and the textbook library first")
    p.add_argument("--summary", type=Path, help="append a markdown summary here (for the results PR)")
    p.add_argument("--list", action="store_true", help="print the lectures that would get explanations, and stop")
    p.add_argument("--targeted-notes", action=argparse.BooleanOptionalAction, default=True,
                   help="keep each note only on the lines it is about (default); --no-targeted-notes for Alisha's binding")
    a = p.parse_args(argv)
    lectures = choose(a.lectures)
    if a.list:
        print(" ".join(lectures))
        return 0
    if not lectures:
        print("No lecture needs explanations.")
        return 0
    if not os.environ.get("LLM_API_KEY") or not os.environ.get("LLM_BASE_URL"):
        print("::warning::LLM_API_KEY or LLM_BASE_URL is not set; skipping explanations for " + ", ".join(lectures))
        if a.summary:
            with a.summary.open("a") as f:
                f.write("\n### Explanations\n\nSkipped: the LLM_API_KEY secret or LLM_BASE_URL is not set.\n")
        return 0
    if a.lectures_repo is None or a.out is None:
        p.error("--lectures-repo and --out are required to generate")
    print("Explanations needed for: " + ", ".join(lectures), flush=True)
    if a.setup:
        setup()
    rows = run(lectures, a.lectures_repo, a.out, a.model, targeted=a.targeted_notes)
    if a.summary:
        with a.summary.open("a") as f:
            f.write(summary(rows, a.model))
    print(summary(rows, a.model))
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
