# CS221 Lecture Linker

A Chrome extension for the CS221 lecture notes at `stanford-cs221.github.io/lectures/?trace=...`. Click any line number to see the moment in the lecture recording where the professor explains that line, with a **Watch from here** button that opens Panopto at that time. The viewer's own click behavior (jumping to that step) still works.

There's nothing to set up: no API key, no settings. Explanations will appear on the card once pre-written explanations are added to the mapping files (TODO, owned by the explanations work).

## Install (unpacked, for testing)

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose this `extension/` folder.
3. Open https://stanford-cs221.github.io/lectures/?trace=games and click a line number.

## How it works

- **Data:** `data/panopto/<lecture>.json` are mapping files in the format of `../docs/panopto-mapping.md`. These are the same files given to the course's lectures repo. The release pipeline (`alignment/tools/process_recordings.py`) writes them; don't edit them by hand. `data/panopto/index.json` lists the bundled lectures and the recordings already processed.
- **Matching** (`mapping_match.js`): the extension reads the current notes from the trace file the viewer loads, and matches each line to the mapping by its exact text. The rule is in the spec and shared with the Python reference.
  - Unchanged lines keep their link, even if they moved.
  - Edited and new lines get none.
  - A line with no link shows the nearest linked line within 12 lines, with a note saying so.
- **Older recordings:** if a line only appears in an older term's recording, the card says which term.
- **No network calls** besides the page itself. Nothing is sent anywhere.

## Maintainer mode

For whoever adds new recordings. In the extension's settings, turn on **Maintainer mode**. This asks once for access to Panopto, and regular users never see that request. Then:

1. Click **Check for new recordings**. The extension uses a Panopto tab (an open one, or one it opens in the background) and, with your Panopto sign-in, it:
   - lists the course's Panopto folder;
   - skips recordings already processed;
   - downloads captions for the new ones.
   If you're not signed in, it opens the tab and asks you to sign in.
2. Get the result into our repo, either way:
   - **Download file**, then put it in `release/inbox/` and push it;
   - **Send to repo**, which commits it directly using a fine-grained GitHub token you save under the button (Contents: read and write on this repo only). It goes to `main` unless you change **Branch to send to** in the same section. That setting is stored only in your browser; use it to test an unmerged branch.
3. The `process-recordings` workflow picks the file up, runs the pipeline, and opens a PR with the new mapping files. If a check fails, it opens an issue instead. The backup procedure for that case is `.agents/skills/add-lecture/SKILL.md`.

## Releasing a new version (after new mapping files are merged)

1. Bump `"version"` in `manifest.json`.
2. Run the tests: `cd alignment && python -m pytest tests -q`. They check the bundled data matches `release/panopto/`.
3. Zip the contents of `extension/` and upload it to the Chrome Web Store listing (unlisted).

## Lectures included

See `data/panopto/index.json`. As of this version: `backpropagation`, `deep_learning`, `games`, `improved_policy_gradient`, `linear_regression`, `reinforcement_learning`. The reinforcement-learning times come from the aligner without descriptions, because the descriptions we have were written for a later version of those notes.

## Submit one recording with the PR #2 exporter

The single-recording exporter is an alternative to **Check for new recordings**.
It scans the viewer's rendered Captions list, so it also works when the caption
API download is unavailable.

1. Reload this unpacked extension and enable **Maintainer mode** in its options.
2. In **GitHub settings for Send to repo**, save a fine-grained token with
   **Contents: Read and write** on this private repository. Save also requests
   optional GitHub API access. Tokens are kept only in trusted extension session
   storage; reconnect after Chrome restarts or the extension reloads. **Disconnect
   GitHub** removes the session token. Legacy persistent tokens are removed when
   settings open.
3. Until the release pipeline is merged into `main`, set **Branch to send to** to
   `feature/release-integration`. To test this follow-up before merging it, use
   `codex/transcript-pipeline-handoff` after that branch is available in this repository.
4. Open the full Panopto viewer while signed in, click the extension icon, and wait
   for **Ready**. Scroll the exporter panel if needed. Click **Send capture to
   release pipeline**. Settings and TXT/JSON downloads remain available there.
5. Follow the returned inbox-file link. In the repository's **Actions** tab, the
   `process-recordings` run prepares the lecture data and opens a PR targeting the
   branch that received the input. Failed recordings produce an issue. Review and
   merge the generated PR manually.

The exporter commits only `release/inbox/panopto-<session-id>.json`. The pipeline
matches the recording title/date to the course schedule, retrieves lecture-day
notes, and creates `alignment/data/<lecture>/` plus mapping files. It does not
precreate a transcript-only lecture folder. Existing lecture folders and human
labels stay untouched, with a warning in the generated PR.

A recording already processed or already present in any JSON inbox file on the
selected or default branch is skipped with a visible notice and link, including
batch inbox files from the older maintainer flow. A failed/pending inbox entry is
not overwritten: resolve its issue and rerun the workflow to retry it. Concurrent
submissions use non-force branch updates and recheck pending state before retrying.
Only the browser performs authenticated Panopto access; GitHub Actions processes
stored inputs and does not sign in to Panopto.

Collection completeness means stable overlapping DOM scans, not an API-verified
total. Original whole-second video times and capture provenance are preserved.
Descriptions/explanations remain subject to the release pipeline's existing TODOs;
this does not generate human labels or claim new accuracy measurements.

For a download-only handoff, put the exporter's `.captions.json` in `release/inbox/`
and push it to a branch containing the workflow. Raw `cs221.panopto-captions.v1`
captures and `{ "recordings": [{ "captions_capture": ... }] }` envelopes are both
accepted. Existing SRT and transcript-path inputs continue to work.

Verification:

```sh
cd alignment && python -m pytest tests -q
# From the repository root:
node --test extension/tools/test_*.cjs
```
