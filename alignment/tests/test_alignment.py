"""
End-to-end regression test for the alignment pipeline.

Runs the default aligner (desc+hide) on every lecture that has labels and checks:
  1. accuracy against the labels stays above the floors in thresholds.json;
  2. the output is well formed for the extension (coverage, ordering, bounds, schema);
  3. a committed alignment.json, where there is one, matches what the current code produces.
It also checks that --no-desc-hide still gives the previous aligner's accuracy, so switching back is safe.

Run from the alignment/ directory:  python -m pytest tests -q
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import align  # noqa: E402
from gold import GOLD  # noqa: E402

THRESHOLDS = json.loads((Path(__file__).parent / "thresholds.json").read_text())
# Every lecture folder with labels.json is tested; add a floor in thresholds.json when you add one.
LECTURES = sorted(p.parent.name for p in (ROOT / "data").glob("*/labels.json"))


def lecture_paths(lecture: str) -> dict[str, Path]:
    d = ROOT / "data" / lecture
    return {"trace": d / "trace.json", "transcript": d / "transcript.txt", "output": d / "alignment.json",
            "labels": d / "labels.json"}


@pytest.fixture(scope="module", params=LECTURES)
def run(request):
    """Run the default pipeline once per lecture and share the result across tests."""
    lecture = request.param
    paths = lecture_paths(lecture)
    segments = align.load_transcript(str(paths["transcript"]))
    steps = align.load_steps(str(paths["trace"]))
    output = align.build_output(str(paths["trace"]), str(paths["transcript"]))
    times = np.array([s["seconds"] for s in output["steps"]], dtype=float)
    labels = {int(k): t for k, t in json.loads(paths["labels"].read_text()).items()}
    return {"lecture": lecture, "paths": paths, "segments": segments, "steps": steps,
            "output": output, "times": times, "labels": labels}


# ---------------------------------------------------------------- 1. accuracy floors

def check_floors(m, floors, name):
    report = (f'{name}: <=10s {m["within_10s"]:.0%}, <=30s {m["within_30s"]:.0%}, '
              f'<=60s {m["within_60s"]:.0%}, median {m["median_err_s"]:.0f}s (n={m["n"]})')
    print(report)
    assert m["within_10s"] >= floors["min_within_10s"], report
    assert m["within_30s"] >= floors["min_within_30s"], report
    assert m["within_60s"] >= floors["min_within_60s"], report
    assert m["median_err_s"] <= floors["max_median_err_s"], report


def test_accuracy_floors(run):
    assert run["lecture"] in THRESHOLDS["desc_hide"], f'add a floor for {run["lecture"]} to thresholds.json'
    # score only lines a student can click: @hide lines are not shown in the notes
    clickable = {k: t for k, t in run["labels"].items() if "@hide" not in run["steps"][k]["code"]}
    check_floors(align.evaluate(run["times"], clickable), THRESHOLDS["desc_hide"][run["lecture"]], run["lecture"])


def test_previous_aligner_still_works():
    """--no-desc-hide must keep giving the previous aligner's results, so switching back is safe."""
    lecture = "reinforcement_learning"
    paths = lecture_paths(lecture)
    output = align.build_output(str(paths["trace"]), str(paths["transcript"]), desc_hide=False)
    times = np.array([s["seconds"] for s in output["steps"]], dtype=float)
    check_floors(align.evaluate(times, GOLD), THRESHOLDS["previous"][lecture], f"{lecture} (previous aligner)")


def test_missing_descriptions_is_an_error(tmp_path):
    paths = lecture_paths("reinforcement_learning")
    trace = tmp_path / "trace.json"
    trace.write_bytes(paths["trace"].read_bytes())  # no descriptions.json next to this copy
    with pytest.raises(FileNotFoundError, match="no-desc-hide"):
        align.build_output(str(trace), str(paths["transcript"]))


# ---------------------------------------------------------------- 2. output sanity

def test_every_visited_line_has_an_entry(run):
    visited = {f'{s["path"]}:{s["line"]}' for s in run["steps"]}
    assert set(run["output"]["lines"]) == visited


def test_one_time_per_step(run):
    assert [s["step"] for s in run["output"]["steps"]] == list(range(len(run["steps"])))


def test_times_never_go_backwards(run):
    # Repeat visits to a line inherit the first visit's time, so check order over first visits.
    first = align.first_occurrence_steps(run["steps"])
    t = run["times"][first]
    backwards = np.nonzero(np.diff(t) < 0)[0]
    assert len(backwards) == 0, f"time decreases after first-visit steps {[first[i] for i in backwards[:5]]}"


def test_times_inside_the_video(run):
    last = run["segments"][-1]["start"]
    assert run["times"].min() >= 0
    assert run["times"].max() <= last


def test_schema_for_the_extension(run):
    for key, entry in run["output"]["lines"].items():
        path, line = key.rsplit(":", 1)
        assert path.endswith(".py") and line.isdigit(), key
        assert set(entry) == {"step", "seconds", "time", "code"}, key
        assert isinstance(entry["step"], int) and isinstance(entry["seconds"], int), key
        assert align.parse_time(entry["time"]) == entry["seconds"], key


# ---------------------------------------------------------------- 3. committed output is fresh

def test_committed_alignment_is_up_to_date(run):
    if not run["paths"]["output"].exists():
        pytest.skip("no committed alignment.json for this lecture")
    committed = json.loads(run["paths"]["output"].read_text())
    regenerated = json.loads(json.dumps(run["output"]))  # same JSON types as the committed file
    assert committed == regenerated, (
        f'{run["paths"]["output"].relative_to(ROOT)} is stale: run `python align.py` and commit the result')
