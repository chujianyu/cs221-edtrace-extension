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
