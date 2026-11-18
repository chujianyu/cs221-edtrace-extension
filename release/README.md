# Release pipeline

Turns new Panopto recordings into mapping files (format: `../docs/panopto-mapping.md`) for the Chrome extension and the course's lectures repo.

```
maintainer button / add-lecture skill ──▶ release/inbox/*.json ──▶ process-recordings workflow
     (Panopto captions, signed in)                                  │  alignment/tools/process_recordings.py
                                                                    ▼
                            release/panopto/<lecture>.json  +  extension/data/panopto/<lecture>.json
                            release/recordings.json (what's been processed)
```

| File | What it is |
|---|---|
| `course.json` | Panopto host and course folder, and class times (Pacific). The times decide which notes version was shown: the last commit before class ended. |
| `inbox/` | Files from the maintainer button. Pushing one starts the workflow. `inbox/backfill-2026-11-15.json` back-filled the five recordings we already had transcripts for. |
| `recordings.json` | Every recording processed, with its notes, the notes commit used, the aligner, and any warnings. Generated. |
| `panopto/` | The mapping files. Generated, and copied to `extension/data/panopto/`. |

**Pipeline steps** (`alignment/tools/process_recordings.py`): match notes, find the lecture-day notes, read captions, descriptions, align, explanations, export. Step 4 (descriptions for new notes) and step 6 (explanations) are TODOs waiting on the explanations work. Until then, new lectures are aligned without descriptions. Every step checks its result, and a failed check stops that recording with a reason.

## Try it locally

**Setup, once:**
```sh
git fetch && git checkout feature/release-integration
pip install numpy scipy scikit-learn pytest
git clone --filter=blob:none https://github.com/stanford-cs221/lectures ../lectures
```

**1. Tests**
```sh
cd alignment && python -m pytest tests -q && cd ..
```
Expect all passing. The JavaScript matching test needs `node`; without it, that one test is skipped.

**2. The extension**
1. `chrome://extensions` → remove the old prototype → **Load unpacked** → choose `extension/`.
2. Open https://stanford-cs221.github.io/lectures/?trace=games and click line numbers:
   - an unchanged line, for example **Game 1**: shows a time and a Watch button that opens Panopto there;
   - the Minimax bullet that was edited after the lecture ("…optimality (against π_min)…"): shows the nearest linked line with a note;
   - https://stanford-cs221.github.io/lectures/?trace=mdp: shows "No lecture recording has been linked".
3. Open the extension's settings (Details → Extension options):
   - it lists 6 lectures;
   - turn on **Maintainer mode** and allow Panopto access;
   - make sure you're signed in to Panopto in Chrome, then click **Check for new recordings**.
   - Expect: "15 recordings in the folder; 10 new with captions". Close any Panopto tab first to also check that it opens and closes its own.
4. Click **Download file**.

**3. The pipeline on the real new recordings** (dry run: checks only, writes nothing)
```sh
python alignment/tools/process_recordings.py ~/Downloads/inbox-*.json --lectures-repo ../lectures --dry-run
```
Each recording prints one of:
- `OK`, with line counts;
- `FAILED`, with the reason;
- warnings for review, such as "notes changed during class".

Without `--dry-run` it writes the mapping files, `recordings.json` and new `alignment/data/<lecture>/` folders. Undo with:
```sh
git checkout -- release extension/data && git clean -fd release extension/data alignment/data
```

The `process-recordings` workflow itself only runs on GitHub. It starts when an inbox file is pushed, or by hand from the Actions tab.

## PR #2 capture handoff

The single-recording toolbar exporter submits a deterministic
`release/inbox/panopto-<session-id>.json`, containing a recording entry with
`captions_capture` in the original `cs221.panopto-captions.v1` format. A raw exporter
capture dropped into the inbox also works. The pipeline validates identity, caption
count/order/text, and completion evidence before consuming original video times.
It does not invent SRT end times. For new lecture folders it saves the full capture
as `transcript.panopto.capture.json` alongside notes, transcript, and metadata.
Existing folders are preserved and reported explicitly.

Repeated session IDs are attempted only once per run, even with `--redo`, including
failed records and duplicates across several inbox files. The exporter additionally
checks pending inbox files and the processed registry before committing, so repeated
exports do not generate new inbox commits. Workflow runs on the same branch are
serialized, and Python/Node regression checks run on generated results before the
result branch and PR are published.

The follow-up targets `feature/release-integration`; it does not replace the mapping
UI or merge this branch's older extension implementation over current `main`.
When integrating the release branch into `main`, retain the newer explanation work
and this inbox adapter. GitHub repository settings must allow Actions to create
pull requests. Generated PRs remain subject to repository review/CI approval rules.
