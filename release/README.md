# Release pipeline

Turns new Panopto recordings into mapping files (format: `../docs/panopto-mapping.md`) for the Chrome extension and the course's lectures repo.

```
maintainer button / add-lecture skill ──▶ release/inbox/*.json ──▶ process-recordings workflow
     (Panopto captions, signed in)                                  │  recording_ingest_pipeline/process_recordings.py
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

**Pipeline steps** (`recording_ingest_pipeline/process_recordings.py`): match notes, find the lecture-day notes, read captions, descriptions, align, explanations, export. Step 4 (descriptions for new notes) and step 6 (explanations) are TODOs waiting on the explanations work. Until then, new lectures are aligned without descriptions. Every step checks its result, and a failed check stops that recording with a reason.

## Send the mapping files to the course repo

Manual, after the ingestion PR is merged: Actions → **send-to-course-repo** → Run workflow.

1. **mode `preview`** (default): checks every file (spec, timestamps only, same as the extension's copy, notes exist in
   the course repo) and lists what would be new or changed in `stanford-cs221/lectures/var/panopto/`, in the run
   summary. Sends nothing. Have a teammate look at it.
2. **mode `push to fork`**: waits for approval if the `course-repo` environment has required reviewers, then pushes a
   branch to your fork and prints a link.
3. Open the PR to `stanford-cs221/lectures` yourself from that link. Nothing reaches the course staff before this.

Setup, once: fork `stanford-cs221/lectures`; add the repo variable `LECTURES_FORK` (e.g. `chujianyu/lectures`) and the
secret `LECTURES_FORK_TOKEN` (fine-grained token, that fork only, Contents read and write); optionally add required
reviewers to the `course-repo` environment (Settings → Environments). Locally: `python
recording_ingest_pipeline/course_repo_preview.py --upstream ../lectures`.

## Try it locally

**Setup, once:**
```sh
git fetch && git checkout feature/release-on-main
pip install numpy scipy scikit-learn pytest
git clone --filter=blob:none https://github.com/stanford-cs221/lectures ../lectures
```

**1. Tests**
```sh
python -m pytest alignment/tests recording_ingest_pipeline/tests -q
```
Expect all passing. The JavaScript matching test needs `node`; without it, that one test is skipped.

**2. The extension**
1. `chrome://extensions` → remove the old prototype → **Load unpacked** → choose `extension/`.
2. Open https://stanford-cs221.github.io/lectures/?trace=games and click line numbers:
   - an unchanged line, for example **Game 1**: shows a time and a Watch button that opens Panopto there;
   - the Minimax bullet that was edited after the lecture ("…optimality (against π_min)…"): shows the nearest linked line with a note;
   - https://stanford-cs221.github.io/lectures/?trace=mdp: shows "No lecture recording has been linked".
3. In the extension's settings:
   - turn on **Maintainer mode** and allow Panopto access;
   - make sure you're signed in to Panopto in Chrome, then click **Check for new recordings**.
   - Expect: "15 recordings in the folder; 10 new with captions". Close any Panopto tab first to also check that it opens and closes its own.
4. Click **Download file**, or test one-click ingestion:
   - under **Panopto → GitHub**, connect the repository with a fine-grained token (Contents: read and write, this repository only);
   - leave **Branch to send to** as `main` (on any other branch the workflow doesn't start by itself; run `process-recordings` on that branch from the Actions tab);
   - click **Send to repo**. The workflow opens a PR with the mapping files into that branch within a few minutes.

**3. The pipeline on the real new recordings** (dry run: checks only, writes nothing)
```sh
python recording_ingest_pipeline/process_recordings.py ~/Downloads/inbox-*.json --lectures-repo ../lectures --dry-run
```
Each recording prints one of:
- `OK`, with line counts;
- `FAILED`, with the reason;
- warnings for review, such as "notes changed during class".

Without `--dry-run` it writes the mapping files, `recordings.json` and new `alignment/data/<lecture>/` folders. Undo with:
```sh
git checkout -- release extension/data && git clean -fd release extension/data alignment/data
```

The `process-recordings` workflow itself only runs on GitHub. It starts when an inbox file is pushed to `main`, or by hand from the Actions tab for any branch.
