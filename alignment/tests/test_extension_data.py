"""Unfinished lecture preparation must not break the default extension build."""

import importlib.util
import json
from pathlib import Path


def test_discovery_excludes_explicitly_pending_lectures(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "extension/tools/build_data.py"
    spec = importlib.util.spec_from_file_location("extension_build_data", path)
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    monkeypatch.setattr(builder, "ALIGN", str(tmp_path))
    for name, ready in [("existing", None), ("prepared", False), ("complete", True)]:
        folder = tmp_path / "data" / name
        folder.mkdir(parents=True)
        (folder / "trace.json").write_text(json.dumps({"files": {f"{name}.py": ""}}))
        if ready is not None:
            (folder / "metadata.json").write_text(json.dumps({"alignment_ready": ready}))
    combined = tmp_path / "data" / "combined"
    combined.mkdir()
    (combined / "trace.json").write_text(json.dumps({"files": {"other.py": ""}}))
    assert builder.lectures() == ["complete", "existing"]
