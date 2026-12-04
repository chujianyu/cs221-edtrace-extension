"""The ingestion workflow's explanation step: which lectures, which command, what the PR says."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import explain_new_lectures as e  # noqa: E402


def mapping(lecture, explained):
    doc = {"format": 1, "lecture": lecture, "file": f"{lecture}.py", "recordings": []}
    if explained:
        doc["explanations"] = [{"code": "x = 1", "notes": ["a note"]}]
    return doc


class ExplainNewLecturesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for lecture, explained in (("games", True), ("society", False), ("first_order_logic", False), ("unknown", False)):
            (self.dir / f"{lecture}.json").write_text(json.dumps(mapping(lecture, explained)))
        self.runnable = {"games", "society", "first_order_logic"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_lectures_without_notes_that_the_generator_can_run(self):
        self.assertEqual(e.missing_lectures(self.dir, self.runnable), ["first_order_logic", "society"])
        self.assertEqual(e.choose("none", self.dir, self.runnable), [])
        self.assertEqual(e.choose("games, society", self.dir, self.runnable), ["games", "society"])
        # The workflow passes what --list prints: names separated by spaces.
        self.assertEqual(e.choose("first_order_logic society", self.dir, self.runnable), ["first_order_logic", "society"])
        with self.assertRaises(SystemExit):
            e.choose("nope", self.dir, self.runnable)

    def test_runs_alishas_command_with_the_endpoint_then_attaches(self):
        calls = []

        def runner(command, cwd):
            calls.append(command)
            return SimpleNamespace(returncode=1 if "first_order_logic" in command else 0)

        mapping_dir = self.dir / "panopto"
        mapping_dir.mkdir()
        (mapping_dir / "society.json").write_text(json.dumps({**mapping("society", True), "explanations_version": "v"}))
        with mock.patch.object(e, "MAPPING_DIR", mapping_dir):
            rows = e.run(["first_order_logic", "society"], "/lectures", self.dir / "out", "Qwen/Qwen3.5-9B", python="py", runner=runner)
        generate = calls[0]
        self.assertEqual(generate[:3], ["py", "-m", "explanations.run_lectures"])
        for flag in (["--method", "qwen_selected"], ["--install-method", "qwen_selected"], ["--source", "live"],
                     ["--backend", "endpoint"], ["--endpoint-model", "Qwen/Qwen3.5-9B"]):
            self.assertIn(flag, [generate[i:i + 2] for i in range(len(generate) - 1)])
        self.assertEqual(len(calls), 4, "a failed lecture is retried once and not attached; the next one still runs")
        self.assertEqual(calls[0], calls[1], "the retry is the same command")
        self.assertTrue(calls[3][1].endswith("attach_explanations.py") and calls[3][-2:] == ["--lecture", "society"])
        self.assertEqual([r["ok"] for r in rows], [False, True])
        text = e.summary(rows, "Qwen/Qwen3.5-9B")
        self.assertIn("❌ **first_order_logic**", text)
        self.assertIn("Its timestamps are unaffected", text)
        self.assertIn("**society**: 1 explained lines", text)
        self.assertIn("--targeted-notes", generate, "our pipeline keeps each note only on the lines it is about")

    def test_untargeted_is_alishas_binding_and_metrics_go_in_the_summary(self):
        calls = []

        def runner(command, cwd):
            calls.append(command)
            return SimpleNamespace(returncode=0)

        mapping_dir = self.dir / "panopto"
        mapping_dir.mkdir()
        (mapping_dir / "society.json").write_text(json.dumps({**mapping("society", True), "explanations_version": "v"}))
        table = self.dir / "out" / "society" / "metrics" / "table.md"
        table.parent.mkdir(parents=True)
        table.write_text("# Complete-lecture comparison\n\n| Metric | qwen_selected | qwen_selected+targeted |\n|---|---:|---:|\n| Added value | 0.700 | 0.650 |\n")
        with mock.patch.object(e, "MAPPING_DIR", mapping_dir):
            rows = e.run(["society"], "/lectures", self.dir / "out", "m", python="py", runner=runner, targeted=False)
        self.assertNotIn("--targeted-notes", calls[0])
        text = e.summary(rows, "m")
        self.assertIn("| Added value | 0.700 | 0.650 |", text)
        self.assertNotIn("Complete-lecture comparison", text)

    def test_a_lecture_that_fails_once_succeeds_on_the_retry(self):
        outcomes = iter([1, 0, 0])   # generate fails, retry works, attach works
        calls = []

        def runner(command, cwd):
            calls.append(command)
            return SimpleNamespace(returncode=next(outcomes))

        mapping_dir = self.dir / "panopto"
        mapping_dir.mkdir()
        (mapping_dir / "society.json").write_text(json.dumps({**mapping("society", True), "explanations_version": "v"}))
        with mock.patch.object(e, "MAPPING_DIR", mapping_dir):
            rows = e.run(["society"], "/lectures", self.dir / "out", "m", python="py", runner=runner)
        self.assertEqual(len(calls), 3)
        self.assertTrue(rows[0]["ok"])

    def test_without_the_key_it_skips_and_says_so(self):
        summary = self.dir / "summary.md"
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "", "LLM_BASE_URL": ""}), \
                mock.patch.object(e, "choose", return_value=["society"]):
            self.assertEqual(e.main(["--lectures-repo", "x", "--out", "y", "--summary", str(summary)]), 0)
        self.assertIn("Skipped", summary.read_text())


if __name__ == "__main__":
    unittest.main()
