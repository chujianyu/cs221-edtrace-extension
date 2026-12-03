"""Tests for the release pipeline: matching rule, ingestion tools, export, checks, and the bundled extension data.

Run from the alignment/ directory:  python -m pytest tests -q
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

PIPELINE = Path(__file__).resolve().parents[1]
ROOT = PIPELINE.parent
ALIGNMENT = ROOT / "alignment"
sys.path[:0] = [str(PIPELINE), str(ALIGNMENT)]

import align  # noqa: E402
import export_mapping, lecture_notes, match_recordings, panopto_captions, process_recordings  # noqa: E402,E401
from mapping_match import match_explanations, match_lines  # noqa: E402

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "mapping_match_cases.json").read_text())
CASES, EXPLANATION_CASES = FIXTURES["cases"], FIXTURES["explanation_cases"]
SESSION = "3d2bc70a-3e58-4561-acef-b4c20169e91a"


# ---------------------------------------------------------------- matching rule (Python and JavaScript)

@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_python_matching_rule(case):
    got = {str(k): v for k, v in match_lines(case["source"], case["mapping"]).items()}
    assert got == case["expected"]


@pytest.mark.parametrize("case", EXPLANATION_CASES, ids=[c["name"] for c in EXPLANATION_CASES])
def test_python_explanation_rule(case):
    got = {str(k): v for k, v in match_explanations(case["source"], case["mapping"]).items()}
    assert got == case["expected_explanations"]
    assert {str(k): v for k, v in match_lines(case["source"], case["mapping"]).items()} == case["expected_times"]
    assert export_mapping.validate_explanations(case["mapping"].get("explanations")) == []


def test_explanations_table_is_validated():
    bad = [{"code": " x ", "notes": ["a"]}, {"code": "y", "copy": -1, "notes": []}, {"code": "z", "notes": ["n"]},
           {"code": "z", "notes": ["again"]}]
    text = " ".join(export_mapping.validate_explanations(bad))
    for problem in ("code must be non-empty trimmed", "copy must be a non-negative", "notes must be a non-empty list",
                    "repeats code+copy"):
        assert problem in text
    assert export_mapping.validate_explanations("nope") == ["explanations must be a list"]


def test_javascript_matching_rule_agrees():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = """
      const {matchLines, matchExplanations} = require(process.argv[1]);
      const all = require(process.argv[2]);
      const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
      const bad = all.cases.filter(c => !same(matchLines(c.source, c.mapping), c.expected)).map(c => c.name)
        .concat(all.explanation_cases.filter(c => !same(matchExplanations(c.source, c.mapping), c.expected_explanations)
                                               || !same(matchLines(c.source, c.mapping), c.expected_times)).map(c => c.name));
      console.log(JSON.stringify(bad));"""
    out = subprocess.run([node, "-e", script, str(ROOT / "extension" / "mapping_match.js"),
                          str(Path(__file__).parent / "fixtures" / "mapping_match_cases.json")],
                         capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == []


# ---------------------------------------------------------------- README matching

README = """## CS221 Autumn 2026 Lectures

### Lecture 2 (Thu Sep 24): Learning I

- [backpropagation](https://stanford-cs221.github.io/lectures/?trace=backpropagation)
- [linear_regression](https://stanford-cs221.github.io/lectures/?trace=linear_regression)

### Lecture 8 (Thu Oct 15): RL II

- [reinforcement_learning](https://stanford-cs221.github.io/lectures/?trace=reinforcement_learning)

### Lecture 11 (Tue Oct 27): Games I

- [games](https://stanford-cs221.github.io/lectures/?trace=games)
"""


def test_readme_matching():
    parsed = match_recordings.parse_readme(README)
    assert parsed["term"] == "Autumn 2026"
    m = match_recordings.match("CS221 on 9/24/2026 (Thu)", parsed)
    assert m["notes"] == ["backpropagation", "linear_regression"] and m["date"] == "2026-09-24"
    assert match_recordings.match("CS221 on 10/15/2026 (Thu)", parsed)["notes"] == ["reinforcement_learning"]
    with pytest.raises(match_recordings.NoMatch, match="no lecture on 2026-11-03"):
        match_recordings.match("CS221 on 11/3/2026 (Tue)", parsed)
    with pytest.raises(match_recordings.NoMatch):
        match_recordings.match("Office hours recording", parsed)
    with pytest.raises(match_recordings.NoMatch):
        match_recordings.parse_readme("# something else entirely")


# ---------------------------------------------------------------- Panopto captions

SRT = ("1\r\n00:08:18,680 --> 00:08:23,520\r\n[Auto-generated transcript. Edits may have been applied for clarity.]\n"
       "Okay. So last time we talked about Markov decision processes.\n\n"
       "2\r\n00:08:24,480 --> 00:08:27,800\r\nAnd these are essentially search problems.\n\n"
       "17\r\n01:10:02,080 --> 01:10:11,680\r\nOkay, so remember our familiar example\nwith a flaky tram\n\n"
       "18\r\n01:10:12,000 --> 01:10:13,000\r\n\n")


def test_panopto_captions(tmp_path):
    segs = panopto_captions.parse_srt(SRT)
    assert [s["text"] for s in segs] == ["Okay. So last time we talked about Markov decision processes.",
                                         "And these are essentially search problems.",
                                         "Okay, so remember our familiar example with a flaky tram"]
    path = tmp_path / "transcript.txt"
    path.write_text(panopto_captions.to_transcript(segs))
    loaded = align.load_transcript(str(path))
    # rounded to the nearest second, as Panopto's viewer shows them (8:18.68 -> 8:19)
    assert [s["start"] for s in loaded] == [499, 504, 4202]
    assert [s["text"] for s in loaded] == [s["text"] for s in segs]


# ---------------------------------------------------------------- export

TRACE = {"files": {"toy.py": "def main():\n    text(\"A\")\n\n    plot(x)\n    plot(x)\n    # comment\n    text(\"B\")\n"},
         "steps": [{"stack": [{"path": "toy.py", "line_number": n, "function_name": "main", "code": ""}], "env": {}, "renderings": []}
                   for n in (2, 4, 5, 7, 2)]}


def test_build_lines():
    lines = export_mapping.build_lines(TRACE, "toy", [10.4, 20, 30, 40, 99])
    assert lines == [{"code": "text(\"A\")", "t": 10}, {"code": "plot(x)", "t": 20},
                     {"code": "plot(x)", "t": 30, "copy": 1}, {"code": "text(\"B\")", "t": 40}]
    with_exp = export_mapping.build_lines(TRACE, "toy", [10, 20, 30, 40, 99], explanations={"7": "Shows B."})
    assert with_exp[-1]["explanation"] == "Shows B."


def recording(date, session=SESSION, term="Autumn 2026"):
    return export_mapping.build_recording(TRACE, "toy", [10, 20, 30, 40, 99], term=term, date=date,
                                          host="https://stanford-pilot.hosted.panopto.com", session=session,
                                          notes_commit="abc", aligner="desc+hide")


def test_merge_and_validate():
    doc = export_mapping.merge(None, "toy", recording("2026-10-27"))
    assert export_mapping.validate(doc) == []
    doc = export_mapping.merge(doc, "toy", recording("2027-10-26", session="11111111-2222-3333-4444-555555555555", term="Autumn 2027"))
    assert [r["term"] for r in doc["recordings"]] == ["Autumn 2027", "Autumn 2026"]
    doc = export_mapping.merge(doc, "toy", recording("2026-10-27"))      # same session again: replaced, not added
    assert len(doc["recordings"]) == 2 and export_mapping.validate(doc) == []
    bad = json.loads(json.dumps(doc))
    bad["recordings"][0]["lines"][0]["t"] = -1
    bad["recordings"][1]["panopto"]["session"] = "not-an-id"
    bad["recordings"].reverse()
    problems = export_mapping.validate(bad)
    assert any("newest first" in p for p in problems)
    assert any("non-negative" in p for p in problems)
    assert any("session id" in p for p in problems)
    with pytest.raises(ValueError):
        export_mapping.write(bad, "/tmp/should-not-be-written")


# ---------------------------------------------------------------- lecture-day notes (a small git repo)

COURSE = {"timezone": "America/Los_Angeles", "class_start": "15:00", "class_end": "16:20", "edit_grace_minutes": 10}


def git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def commit_trace(repo, lecture, trace, when, py=None):
    (repo / "var" / "traces").mkdir(parents=True, exist_ok=True)
    (repo / "var" / "traces" / f"{lecture}.json").write_text(json.dumps(trace))
    (repo / f"{lecture}.py").write_text(py if py is not None else trace["files"][f"{lecture}.py"])
    git(repo, "add", "-A")
    git(repo, "commit", "-m", when, when=when)


def toy_trace(text):
    return {"files": {"toy.py": text}, "steps": []}


def test_lecture_day_notes(tmp_path):
    repo = tmp_path / "lectures"
    repo.mkdir()
    git(repo, "init", "-q")
    commit_trace(repo, "toy", toy_trace("v1"), "2026-10-27T10:00:00-07:00")
    commit_trace(repo, "toy", toy_trace("v2"), "2026-10-27T15:02:00-07:00")   # pushed at class start: fine
    commit_trace(repo, "toy", toy_trace("v3"), "2026-10-27T16:49:00-07:00")   # after class: ignored
    r = lecture_notes.lecture_day_notes(str(repo), "toy", "2026-10-27", COURSE)
    assert r["trace"]["files"]["toy.py"] == "v2" and r["warnings"] == []
    commit_trace(repo, "toy", toy_trace("v4"), "2026-10-29T15:40:00-07:00", py="v4 edited")  # mid-class, .py differs
    r = lecture_notes.lecture_day_notes(str(repo), "toy", "2026-10-29", COURSE)
    assert r["trace"]["files"]["toy.py"] == "v4"
    assert any("during class" in w for w in r["warnings"]) and any("doesn't match" in w for w in r["warnings"])
    with pytest.raises(lecture_notes.NotesError):
        lecture_notes.lecture_day_notes(str(repo), "missing", "2026-10-27", COURSE)


# ---------------------------------------------------------------- pipeline checks

def test_alignment_checks_catch_bunching_and_gaps():
    segs = [{"start": t, "text": "x"} for t in range(0, 5000, 10)]
    steps = [{"index": i, "path": "toy.py", "line": i + 1, "code": "", "doc": ""} for i in range(100)]
    good = np.linspace(0, 4990, 100)
    process_recordings.check_alignment(segs, steps, good, ["toy"])
    with pytest.raises(process_recordings.Stop, match="same time"):
        process_recordings.check_alignment(segs, steps, np.r_[np.full(30, 100.0), np.linspace(200, 4990, 70)], ["toy"])
    with pytest.raises(process_recordings.Stop, match="gap"):
        process_recordings.check_alignment(segs, steps, np.r_[np.linspace(0, 1000, 50), np.linspace(3000, 4990, 50)], ["toy"])
    with pytest.raises(process_recordings.Stop, match="cover"):
        process_recordings.check_alignment(segs, steps, np.linspace(0, 2000, 100), ["toy"])


def test_pipeline_end_to_end(tmp_path):
    """A recording of the games lecture goes through every step and produces a valid, accurate mapping file."""
    repo = tmp_path / "lectures"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "README.md").write_text(README)
    trace = json.loads((ALIGNMENT / "data" / "games" / "trace.json").read_text())
    commit_trace(repo, "games", trace, "2026-10-27T14:58:00-07:00")
    inbox = tmp_path / "inbox.json"
    inbox.write_text(json.dumps({"recordings": [{"recording_title": "CS221 on 10/27/2026 (Tue)", "recording_session_id": SESSION,
                                                 "transcript_path": "alignment/data/games/transcript.txt"}]}))
    out = {k: tmp_path / k for k in ("panopto", "ext", "data")}
    (out["data"] / "games").mkdir(parents=True)
    for f in ("trace.json", "descriptions.json"):           # descriptions written for exactly this trace
        shutil.copy(ALIGNMENT / "data" / "games" / f, out["data"] / "games" / f)
    args = [str(inbox), "--lectures-repo", str(repo), "--config", str(ROOT / "release" / "course.json"),
            "--registry", str(tmp_path / "recordings.json"), "--mapping-dir", str(out["panopto"]),
            "--extension-dir", str(out["ext"]), "--data-dir", str(out["data"])]
    assert process_recordings.main(args) == 0
    doc = json.loads((out["panopto"] / "games.json").read_text())
    assert export_mapping.validate(doc) == [] and doc["recordings"][0]["aligner"] == "desc+hide"
    assert (out["ext"] / "games.json").read_text() == (out["panopto"] / "games.json").read_text()
    assert json.loads((out["ext"] / "index.json").read_text()) == {"lectures": ["games"], "sessions": [SESSION]}
    links = match_lines(trace["files"]["games.py"], doc)
    labels = json.loads((ALIGNMENT / "data" / "games" / "labels.json").read_text())
    errs = [abs(links[trace["steps"][int(k)]["stack"][-1]["line_number"]]["t"] - align.parse_time(v))
            for k, v in labels.items() if "@hide" not in trace["steps"][int(k)]["stack"][-1]["code"]]
    assert np.mean(np.array(errs) <= 10) >= 0.77
    assert process_recordings.main(args) == 0                 # second run: already processed, nothing changes
    report = tmp_path / "report.json"                         # sent twice: processed once
    assert process_recordings.main([str(inbox), str(inbox)] + args[1:] + ["--redo", "--report", str(report)]) == 0
    assert len(json.loads(report.read_text())["processed"]) == 1
    assert json.loads((tmp_path / "recordings.json").read_text())["recordings"][0]["session"] == SESSION


# ---------------------------------------------------------------- what the extension ships

def test_bundled_extension_data_matches_release():
    ext, rel = ROOT / "extension" / "data" / "panopto", ROOT / "release" / "panopto"
    index = json.loads((ext / "index.json").read_text())
    names = sorted(p.stem for p in rel.glob("*.json"))
    assert index["lectures"] == names
    registry = json.loads((ROOT / "release" / "recordings.json").read_text())
    assert index["sessions"] == sorted(r["session"] for r in registry["recordings"])
    for n in names:
        doc = json.loads((rel / f"{n}.json").read_text())
        assert export_mapping.validate(doc) == [], n
        assert (ext / f"{n}.json").read_text() == (rel / f"{n}.json").read_text(), f"{n}: extension copy is stale"
        allowed = {"code", "t", "copy", "explanation"}
        assert all(set(line) <= allowed for r in doc["recordings"] for line in r["lines"]), f"{n}: unexpected line fields"


def test_extension_settings_match_course_config():
    course = json.loads((ROOT / "release" / "course.json").read_text())
    defaults = (ROOT / "extension" / "defaults.js").read_text()
    assert f'"{course["panopto_host"]}"' in defaults and f'"{course["panopto_folder"]}"' in defaults
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
    # Panopto access is optional: only maintainer mode asks for it.
    assert f'{course["panopto_host"]}/*' not in manifest.get("host_permissions", [])
    assert f'{course["panopto_host"]}/*' in manifest["optional_host_permissions"]
    assert "mapping_match.js" in manifest["content_scripts"][0]["js"]
