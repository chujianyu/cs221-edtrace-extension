"""Converting installed explanation bundles (line numbers) into the mapping files' explanations table (line text)."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "recording_ingest_pipeline"))
import attach_explanations as ax  # noqa: E402
from mapping_match import match_explanations, match_lines  # noqa: E402

OLD = "def f():\n    plot(x)\n    plot(x)\n    y = 1\n"
NEW = "def f():\n    plot(x)\n    plot(x)\n    y = 2\n"   # edited after the explanations were written


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def test_table_uses_text_and_copy_numbers():
    bundle = {"lines": {"3": {"what": ["second plot"]}, "1": {"what": ["the function"]}, "9": {"what": ["gone"]},
                        "4": {"what": []}}}
    assert ax.table(bundle, OLD) == [{"code": "def f():", "notes": ["the function"]},
                                     {"code": "plot(x)", "notes": ["second plot"], "copy": 1}]


def test_end_to_end_from_git_history(tmp_path):
    repo = tmp_path / "lectures"
    (repo / "var" / "traces").mkdir(parents=True)
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("init", "-q")
    for source, message in ((OLD, "lecture day"), (NEW, "edit")):
        (repo / "var" / "traces" / "demo.json").write_text(json.dumps({"files": {"demo.py": source}}))
        run("add", "-A"); run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)
    bundles, mapping, ext = (tmp_path / d for d in ("bundles", "mapping", "ext"))
    for d in (bundles, mapping, ext):
        d.mkdir()
    (bundles / "demo.json").write_text(json.dumps({
        "source_hash": sha(OLD), "generation_method": "qwen_selected", "quality_review": "not_completed",
        "generator": {"model": "/Users/someone/.cache/huggingface/models--mlx-community--Qwen3.5-9B-4bit/snapshots/abc"},
        "lines": {"2": {"what": ["first plot"]}, "4": {"what": ["y is one"]}}}))
    doc = {"format": 1, "lecture": "demo", "file": "demo.py", "recordings": [{"term": "Autumn 2026", "date": "2026-10-01",
           "panopto": {"host": "https://h", "session": "00000000-0000-0000-0000-000000000000"},
           "lines": [{"code": "plot(x)", "t": 10}]}]}
    (mapping / "demo.json").write_text(json.dumps(doc))
    result = ax.attach("demo", str(repo), str(bundles), str(mapping), str(ext))
    assert result.startswith("demo: 2 explained lines")
    out = json.loads((mapping / "demo.json").read_text())
    assert json.loads((ext / "demo.json").read_text()) == out
    assert out["explanations_version"].startswith("qwen_selected, mlx-community/Qwen3.5-9B-4bit, unreviewed, notes ")
    assert "/Users/" not in json.dumps(out)
    # On today's (edited) notes: the edited line loses its explanation, the times are untouched.
    assert match_explanations(NEW, out) == {2: ["first plot"]}
    assert match_lines(NEW, out) == match_lines(NEW, doc)
    # A bundle whose notes version isn't in the history is skipped, not guessed.
    (bundles / "demo.json").write_text(json.dumps({"source_hash": "0" * 64, "lines": {}}))
    assert "skipped" in ax.attach("demo", str(repo), str(bundles), str(mapping), str(ext))


def test_version_label_names_targeted_notes():
    base = {"generation_method": "qwen_selected", "generator": {"model": "Qwen3.5-9B"}}
    assert ax.version_label(base, "abcdef0123") == "qwen_selected, Qwen3.5-9B, unreviewed, notes abcdef0"
    targeted = {**base, "note_targeting": "targeted_v1"}
    assert ax.version_label(targeted, "abcdef0123") == \
        "qwen_selected (targeted_v1), Qwen3.5-9B, unreviewed, notes abcdef0"
