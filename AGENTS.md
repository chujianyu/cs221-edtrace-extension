# Notes for coding agents

- **Repo layout:**
  - `alignment/`: the aligner and its experiments (`alignment/tools/`: Panopto transcript import/upload tools).
  - `recording_ingest_pipeline/`: turns new lecture recordings into mapping files (entry point `process_recordings.py`).
  - `extension/`: the Chrome extension (store zip: `python extension/tools/package_extension.py`; it reads only `extension/data/panopto/`).
  - `release/`: the pipeline's config, registry and output.
  - `docs/panopto-mapping.md`: the mapping-file format given to the course.
- **Tests:** `python -m pytest alignment/tests recording_ingest_pipeline/tests -q`.
- **Skills:** agent-neutral skills live in `.agents/skills/<name>/SKILL.md`. Read the matching one before doing that task. `.claude/skills/` links to the same files.
  - `add-lecture`: add a new lecture recording when the extension's maintainer button can't, or when the `process-recordings` workflow stopped on a recording.
- **Generated files:** don't edit `release/panopto/`, `release/recordings.json` or `extension/data/panopto/` by hand. `recording_ingest_pipeline/process_recordings.py` writes them; `recording_ingest_pipeline/attach_explanations.py` fills their `explanations` table from the installed explanation bundles.
- **Course material:** transcripts and captions stay in this private repo. Files that go to the course's public repo contain no transcript text.
