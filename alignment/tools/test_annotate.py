"""Run with: python -m unittest discover -s alignment/tools -p 'test_*.py'"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import annotate


class AnnotationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name) / "example"
        self.folder.mkdir()
        trace = json.dumps({"files": {"example.py": 'text("First")\ntext("Second")\n'}}).encode()
        (self.folder / "trace.json").write_bytes(trace)
        selection = {"trace_sha256": hashlib.sha256(trace).hexdigest(), "notes_commit": "frozen",
                     "samples": [{"step": 1, "line": 1, "code": 'text("First")', "kind": "prose", "rendered_text": "First"},
                                 {"step": 3, "line": 2, "code": 'text("Second")', "kind": "prose", "rendered_text": "Second"}]}
        (self.folder / "annotation_selection.json").write_text(json.dumps(selection))
        (self.folder / "metadata.json").write_text(json.dumps({"recording_url": "https://example.org/video", "lecture_date": "2026-10-20"}))
        _, self.data = annotate.dataset("example", self.folder.parent)
        self.state = annotate.read_state(self.folder, self.data)
        self.state["annotator"] = "Human reviewer"

    def test_timestamp_normalization_and_invalid_values(self):
        self.assertEqual(annotate.parse_time("1:02:03"), 3723)
        self.assertEqual(annotate.format_time(3723), "1:02:03")
        self.assertEqual(annotate.format_time(annotate.parse_time("62:03")), "1:02:03")
        for value in ["6:99", "-1:00", "1:60:00", "6.5", "", "12:3"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                annotate.parse_time(value)

    def test_annotations_survive_reload(self):
        self.state["entries"]["1"] = {"start": "6:24", "status": "clear", "notes": "Introduces the topic"}
        self.state["revision"] = 1
        annotate.write_state(self.folder, self.state)
        self.assertEqual(annotate.read_state(self.folder, self.data), self.state)
        self.assertEqual(list(self.folder.glob(".annotations-*.tmp")), [])

    def test_changed_trace_is_rejected(self):
        (self.folder / "trace.json").write_text('{}')
        with self.assertRaisesRegex(ValueError, "Trace changed"):
            annotate.dataset("example", self.folder.parent)

    def test_changed_selection_does_not_reuse_annotations(self):
        annotate.write_state(self.folder, self.state)
        changed = {**self.data, "fingerprint": "different-selection"}
        with self.assertRaisesRegex(ValueError, "Selection changed"):
            annotate.read_state(self.folder, changed)

    def test_pending_or_incomplete_clear_cannot_be_exported(self):
        with self.assertRaisesRegex(ValueError, "pending"):
            annotate.export_labels(self.data, self.state)
        self.state["entries"]["1"] = {"start": "", "status": "clear", "notes": ""}
        with self.assertRaisesRegex(ValueError, "needs a start"):
            annotate.export_labels(self.data, self.state)

    def test_export_uses_step_indices_and_excludes_ambiguous(self):
        self.state["entries"] = {"1": {"start": "6:24", "status": "clear", "notes": "Introduction"},
                                 "3": {"start": "7:01", "status": "ambiguous", "notes": "Could begin at 6:55–7:01"}}
        self.assertEqual(annotate.export_labels(self.data, self.state), {"1": "6:24"})
        self.assertEqual(len(self.state["entries"]), 2)

    def test_not_discussed_requires_reason_and_no_time(self):
        self.state["entries"] = {"1": {"start": "6:24", "status": "clear", "notes": ""},
                                 "3": {"start": "", "status": "not_discussed", "notes": ""}}
        with self.assertRaisesRegex(ValueError, "needs notes"):
            annotate.export_labels(self.data, self.state)
        self.state["entries"]["3"].update(start="7:00", notes="Not mentioned")
        with self.assertRaisesRegex(ValueError, "clear its start"):
            annotate.export_labels(self.data, self.state)
        self.state["entries"]["3"]["start"] = ""
        self.assertEqual(annotate.export_labels(self.data, self.state), {"1": "6:24"})

    def test_export_requires_annotator(self):
        self.state["annotator"] = ""
        with self.assertRaisesRegex(ValueError, "annotator"):
            annotate.export_labels(self.data, self.state)

    def test_paths_cannot_escape_dataset(self):
        for name in ["../example", "/tmp", "", "a/b"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                annotate.dataset(name, self.folder.parent)

    def upload(self):
        code = ['text("First")', 'text("Second")', 'text("Third")']
        trace = {"files": {"example.py": '\n'.join(code)}, "steps": [
            {"stack": [{"path": "example.py", "line_number": i + 1, "code": text}],
             "renderings": [{"type": "markdown", "data": str(i)}]} for i, text in enumerate(code)]}
        return {"lecture": "new_lecture", "lecture_date": "2026-10-20",
                "recording_url": "https://example.org/video", "trace": json.dumps(trace), "count": 30}

    def test_import_prepares_frozen_samples_with_source_alias(self):
        body = self.upload()
        result = annotate.import_lecture(body, self.folder.parent)
        self.assertEqual(result['count'], 3)
        folder, data = annotate.dataset("new_lecture", self.folder.parent)
        self.assertEqual(data['source_file'], 'example.py')
        self.assertEqual(data['notes_commit'], 'unverified')
        self.assertEqual(len(data['samples']), 3)
        self.assertTrue((folder / 'annotation_worksheet.md').exists())
        self.assertFalse((folder / 'labels.json').exists())
        self.assertFalse((folder / 'annotations_human.json').exists())

    def test_duplicate_import_cannot_overwrite_progress(self):
        body = self.upload()
        annotate.import_lecture(body, self.folder.parent)
        folder, data = annotate.dataset("new_lecture", self.folder.parent)
        state = annotate.read_state(folder, data)
        state['annotator'] = 'Existing human'
        annotate.write_state(folder, state)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            annotate.import_lecture(body, self.folder.parent)
        self.assertEqual(annotate.read_state(folder, data)['annotator'], 'Existing human')

    def test_bad_import_does_not_leave_partial_lecture(self):
        for updates in [{'lecture': '../escape'}, {'recording_url': 'javascript:alert(1)'},
                        {'lecture_date': 'bad date'}, {'trace': '{}'},
                        {'source_file': 'unknown.py'}, {'count': 1},
                        {'transcript': '00:00\ncaption'}, {'transcript': 'caption\n1:00\nlater\n0:59'}]:
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                annotate.import_lecture({**self.upload(), **updates}, self.folder.parent)
            self.assertFalse((self.folder.parent / 'new_lecture').exists())
            self.assertEqual(list(self.folder.parent.glob('.import-*')), [])

    def test_import_preserves_uploaded_transcript(self):
        body = {**self.upload(), 'transcript': 'First caption\n5:55\nSecond caption\n6:00\n'}
        annotate.import_lecture(body, self.folder.parent)
        self.assertEqual((self.folder.parent / 'new_lecture' / 'transcript.txt').read_text(), body['transcript'])


if __name__ == "__main__":
    unittest.main()
