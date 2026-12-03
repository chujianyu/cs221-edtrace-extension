"""The checks that run before mapping files go to the course repo (send-to-course-repo workflow)."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "recording_ingest_pipeline"))
import course_repo_preview as crp  # noqa: E402


def test_current_files_pass_and_are_new_to_an_empty_course_repo(tmp_path):
    for name in ("mdp", "games"):
        (tmp_path / "var" / "traces").mkdir(parents=True, exist_ok=True)
        (tmp_path / "var" / "traces" / f"{name}.json").write_text("{}")
    mapping = tmp_path / "mapping"; mapping.mkdir()
    for name in ("mdp", "games"):
        shutil.copy(ROOT / "release" / "panopto" / f"{name}.json", mapping)
    rows, removed, problems = crp.preview(mapping, ROOT / "extension" / "data" / "panopto", tmp_path)
    assert problems == [] and removed == []
    assert [(r[0], r[1]) for r in rows] == [("games.json", "new"), ("mdp.json", "new")]
    (tmp_path / "var" / "recording_timestamps").mkdir()
    sent = crp.as_sent(json.loads((mapping / "mdp.json").read_text()), "exclude")   # what a timestamps-only send left
    (tmp_path / "var" / "recording_timestamps" / "mdp.json").write_text(json.dumps(sent))
    (tmp_path / "var" / "recording_timestamps" / "old.json").write_text("{}")
    rows, removed, _ = crp.preview(mapping, ROOT / "extension" / "data" / "panopto", tmp_path)
    assert dict((r[0], r[1]) for r in rows)["mdp.json"] == "unchanged" and removed == ["old.json"]


def test_transcripts_explanations_and_stale_copies_are_refused(tmp_path):
    mapping = tmp_path / "mapping"; mapping.mkdir()
    doc = json.loads((ROOT / "release" / "panopto" / "mdp.json").read_text())
    doc["recordings"][0]["lines"][0]["explanation"] = "unreviewed"
    doc["transcript"] = [[0, "hello"]]
    (mapping / "mdp.json").write_text(json.dumps(doc))
    _, _, problems = crp.preview(mapping, ROOT / "extension" / "data" / "panopto", tmp_path)
    text = " ".join(problems)
    assert "unexpected fields ['transcript']" in text
    assert "only code/t/copy" in text
    assert "differs from the extension's copy" in text
    assert "has no var/traces/mdp.json" in text
    assert crp.main(["--mapping-dir", str(mapping), "--summary", str(tmp_path / "s.md")]) == 1


def test_ingestion_keeps_the_explanations_table():
    import export_mapping
    doc = json.loads((ROOT / "release" / "panopto" / "mdp.json").read_text())
    doc["explanations"] = [{"code": "def mdp():", "notes": ["kept"]}]
    new = dict(doc["recordings"][0], date="2027-10-01", panopto={"host": "https://h", "session": "00000000-0000-0000-0000-000000000000"})
    merged = export_mapping.merge(doc, "mdp", new)
    assert merged["explanations"] == [{"code": "def mdp():", "notes": ["kept"]}] and len(merged["recordings"]) == 2


def test_explanations_table_is_left_out_unless_included(tmp_path):
    mapping = tmp_path / "mapping"; ext = tmp_path / "ext"; mapping.mkdir(); ext.mkdir()
    doc = json.loads((ROOT / "release" / "panopto" / "mdp.json").read_text())
    doc["explanations"] = [{"code": "def mdp():", "notes": ["Never stepped through, but explained."]}]
    doc["explanations_version"] = "test"
    for d in (mapping, ext):
        (d / "mdp.json").write_text(json.dumps(doc))
    for choice, kept in (("exclude", False), ("include", True)):
        out = tmp_path / choice
        rows, _, problems = crp.preview(mapping, ext, None, choice, out)
        assert problems == []
        sent = json.loads((out / "mdp.json").read_text())
        assert ("explanations" in sent) is kept and ("explanations_version" in sent) is kept
        assert sent["recordings"] == doc["recordings"]
        assert rows[0][5] == (1 if kept else "1 (not sent)")
    doc["explanations"].append({"code": "def mdp():", "notes": ["duplicate"]})
    (mapping / "mdp.json").write_text(json.dumps(doc)); (ext / "mdp.json").write_text(json.dumps(doc))
    _, _, problems = crp.preview(mapping, ext, None, "include")
    assert any("repeats code+copy" in p for p in problems)


def test_files_go_out_with_the_readme_explaining_the_fields(tmp_path):
    out = tmp_path / "send"
    crp.preview(ROOT / "release" / "panopto", ROOT / "extension" / "data" / "panopto", write_dir=str(out))
    readme = (out / "README.md").read_text()
    doc = json.loads((ROOT / "release" / "panopto" / "mdp.json").read_text())
    fields = {f"`{k}`" for k in doc if k != "explanations_version" and k != "explanations"}
    fields |= {f"recordings[].{k}" for k in doc["recordings"][0] if k not in ("lines",)}
    fields |= {"recordings[].lines[].code", "recordings[].lines[].copy", "recordings[].lines[].t"}
    for field in fields:   # every field a sent file has is explained
        assert field in readme.replace("`, `.", "`, `recordings[].").replace("`recordings[].", "recordings[]."), field
    assert sorted(p.name for p in out.glob("*.json")) == sorted(p.name for p in (ROOT / "release" / "panopto").glob("*.json"))
