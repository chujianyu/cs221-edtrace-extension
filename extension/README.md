# CS221 Lecture Linker (prototype)

A Chrome extension for the CS221 lecture notes at `stanford-cs221.github.io/lectures/?trace=...`. Click any line number to open a card with:

- **When it's explained:** the moment in the lecture recording where the professor starts on that line, plus a **Watch from here** button that opens Panopto at that time.
- **An explanation** with saved expert-style notes on mechanisms, concepts, and relationships, grounded in the code and lecture.
- **What he says at this moment:** the transcript right there, so you can check the explanation against it.

The viewer's own click behavior (jumping to that step) still works as before.

## Install (for a demo)

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose this `extension/` folder.
3. Open the extension's **Details → Extension options**, or use **Settings** at the bottom of any card. There:
   - the shipped RL explanations are precomputed and need no API key or running model; optional live fallback has separate settings;
   - check the Panopto session IDs. Only `reinforcement_learning` is filled in. You can paste the full Panopto URL; the ID is extracted automatically.
4. Go to https://stanford-cs221.github.io/lectures/?trace=reinforcement_learning and click a line number, for example 577.

## Export Panopto transcripts without an API client

The extension now has a toolbar action for authenticated Panopto viewers. It uses
your normal browser login and reads the Captions panel; no OAuth client, password,
cookie export, or Panopto API token is needed. Collection starts only when you
click the extension icon. `activeTab` and `scripting` provide temporary access to
that tab; no persistent Panopto host permission was added. Collection and downloads
stay local; clicking **Upload transcript to GitHub** sends the transcript and
provenance to your configured GitHub repository. This flow does not call Claude.

### Upload directly in the extension (no terminal)

1. Reload this extension in `chrome://extensions`, then open its **Details →
   Extension options**. You can also use **GitHub settings** in the Panopto export panel.
2. In **Panopto → GitHub**, set the repository to
   `owner/repository` for your destination repository and keep the
   `codex/panopto-transcripts` branch.
3. Use the provided link to create a **fine-grained GitHub token**, restricted to
   that one repository, with **Contents: Read and write**. Paste it into the
   extension's GitHub token field, click **Save and check GitHub**, and approve
   Chrome's requested access to `api.github.com`.
4. Open a Panopto recording in logged-in Chrome, click this extension's icon, and
   wait for **Ready**. The panel displays the repository, its visibility, and branch.
   Enter the lecture folder name, such as `function_approximation`, then click
   **Upload transcript to GitHub**. Names use lowercase letters, digits, and underscores.
   It returns a link to the uploaded file, or a skip notice and link to the existing folder.

No watcher, Python process, download, or Git command is required for this route.
Files are saved as `alignment/data/<lecture>/transcript.txt` and
`transcript.panopto.metadata.json` on the dedicated branch. Before writing, the
uploader checks that lecture path on both the upload branch and the current default
branch. If the path already exists (even with only notes or labels), it skips the
entire upload and displays **Skipped: alignment/data/<lecture> already exists. No
files were uploaded.** Existing files are never filled in or replaced. Main is not
merged or updated, and branch races are retried without force updates.

This creates the transcript portion of the existing lecture layout. `trace.json`
and `descriptions.json` still need to be prepared from the lecture notes; the
exporter does not fabricate them. If an upload fails,
the panel keeps its download buttons and lets you retry.

The GitHub token is held in extension **session storage**, restricted to trusted
extension contexts. It is not exposed to the Panopto page, content-script replies,
Claude, or exported files. It is sent only to `https://api.github.com`, and you
must reconnect after Chrome restarts or the extension reloads. Use **Disconnect
GitHub** to clear it sooner. Uploads inherit the repository's visibility. Existing
SSH Git authentication cannot be reused by a browser extension; this scoped token
is the extension-only authentication method.

This route has automated tests using a simulated GitHub API, covering two-file
commits, existing-folder skips, authentication errors, branch races,
non-force updates, and token isolation. To smoke-test a live upload, connect your token in the reloaded extension, upload
a capture, follow the returned link, and repeat the upload to check the existing-folder skip notice.

### Optional terminal watcher setup

1. In Chrome, open `chrome://extensions` and reload this unpacked extension. If it
   is not installed, use **Load unpacked** and select this repository's `extension/`
   folder. The exporter requires the updated manifest and background worker.
2. Optionally start the local download watcher from the repository root:

   ```sh
   python3 alignment/tools/import_panopto.py --watch "$HOME/Downloads"
   ```

   Leave that terminal running. It imports only files named
   `panopto-<session-id>.captions.json` (including Chrome's numbered duplicate
   filenames). Other downloads are ignored. Captures go into
   `alignment/recordings/<session-id>/<capture-hash>/` as `transcript.txt`, the full
   capture, and provenance. Re-exported revisions get separate folders.

### Automatically upload completed transcripts to GitHub

Start the watcher with `--push`:

```sh
python3 alignment/tools/import_panopto.py --watch "$HOME/Downloads" --push --lecture function_approximation --session-id RECORDING-UUID
```

Each validated import is committed and pushed to **`codex/panopto-transcripts`**
on this checkout's `origin` remote. The uploader uses your existing Git SSH or
credential-helper login; it requires Git push access. It creates that branch from
the remote's default branch when needed. It does not create a pull request or
merge into `main`.

Only `transcript.txt` and `transcript.panopto.metadata.json` are uploaded under
`alignment/data/<lecture>/`. `--lecture` is required with `--push`; use the lecture
name from its notes URL. The local capture archive remains under `alignment/recordings/`.
For `--watch --push`, `--session-id` is also required: replace `RECORDING-UUID`
with the recording URL’s `id`. Downloads from other recordings are ignored.
A watcher invocation targets one lecture; stop it before collecting a different lecture. Raw capture files and all
unrelated local changes are excluded. Commit creation happens in a temporary
clone, leaving your checkout, index, and current branch untouched. When a Git
author is configured it is used; otherwise commits identify the Panopto transcript
importer. Choose another configured remote with `--remote NAME`, or another
dedicated `codex/` branch with `--github-branch codex/NAME`.

Upload failures keep the local transcript and stay queued for retry, with a delay
that increases to at most five minutes. Keep the watcher running. Restarting it
rediscovers completed capture downloads; an existing lecture folder on the upload or default branch is skipped with a
clear notice and no new commit. Existing content is never overwritten, and pushes
never use force. Transcripts inherit the destination repository's visibility and
access permissions. Invalid or synthetic HTTP fixture captures are rejected before
upload. Previously downloaded valid captures in the watched directory are also
processed when the watcher starts.

To upload one completed capture without watching:

```sh
python3 alignment/tools/import_panopto.py /path/to/panopto-SESSION.captions.json \
  --out /path/to/prepared-recording --push --lecture function_approximation
```

The terminal prints the GitHub file URL after a successful upload. If a one-shot
upload fails after import, rerun the exact same command to retry.

### For each recording

1. Sign in to Panopto in Chrome and open the full recording viewer, rather than a
   Canvas iframe. Supported viewer hosts end in `.hosted.panopto.com` or
   `.hosted.panopto.eu`.
2. Click **CS221 Lecture Linker** in Chrome's extensions toolbar/menu. The page
   opens Captions, scans the full scrollable list with overlapping positions, then
   repeats the scan until the caption count is stable. Keep the tab open.
3. When the panel says **Ready**, click **Download capture for import (.json)**.
   The watcher prepares the transcript automatically. **Download transcript
   (.txt)** also works without the watcher and already uses the aligner's format.

Log in again normally if your session expires. The exporter does not bypass
recording access permissions. It reports missing captions, changing captions,
recording navigation, cancellation, and timeouts instead of producing a completed
export. It supports the English viewer's current `UserCreatedTranscript` rows;
other caption layouts or tracks may require adapting the selectors. Completeness
means two full overlapping DOM scroll passes with a stable count, not a verified
API-reported total. Speech times use the displayed whole-second caption labels.

For a recording covering multiple note files, import an explicitly checked topic
range without rebasing timestamps. For example:

```sh
python3 alignment/tools/import_panopto.py /path/to/panopto-SESSION.captions.json \
  --out /tmp/function-approximation-input --end 48:42

python3 alignment/tools/import_panopto.py /path/to/panopto-SESSION.captions.json \
  --out /tmp/policy-gradient-input --start 48:42
```

The 48:42 split is specific to the October 20 recording. Use `--session-id UUID`
to enforce the recording identity. The start is inclusive and end exclusive. The
importer refuses to overwrite different existing files; choose a separate output
folder to review a changed transcript. It does not generate human answer-key labels,
thresholds, or descriptions, and it does not infer topic boundaries automatically.

### Verification

```sh
node --test extension/tools/test_panopto_export.cjs extension/tools/test_github_upload.cjs
python3 -m unittest discover -s alignment/tools -p 'test_*.py'
```

The exporter tests include a virtualized list that exposes only a few rows at a
time. The importer tests cover ranges, transcript consistency, conflicting files,
recording identity, and automatic download ingestion. The parser/importer was also
checked against all 661 real captions of the October 20 recording and matched the
two existing topic transcripts exactly. The exporter panel and download were tested
in a local synthetic browser fixture. For a live smoke test, reload the extension, export a recording, check its first
and last caption against the viewer, then verify that the GitHub upload contains
only the transcript and provenance on the configured branch.

## Mapping files and maintainer mode (release pipeline)

- **Where timestamps come from** is a setting, **Read timestamps from the release pipeline's mapping files** (`useMappingFiles` in `defaults.js`), **off by default**:
  - off: the original per-lecture files, `data/<lecture>.json` (described below);
  - on: `data/panopto/<lecture>.json`, written by the release pipeline (`release/README.md`) and matched to the current notes by exact line text (`mapping_match.js`, rule in `docs/panopto-mapping.md`). Explanations and nearby speech still come from the original files where they exist.
  - TODO: consolidate on the mapping files, then remove the setting, `data/<lecture>.json`, `data/lectures.json` and `tools/build_data.py`.
- **Maintainer mode** (settings page) fetches captions of every recording in the course's Panopto folder that `data/panopto/index.json` doesn't list yet. **Send to repo** writes them to `release/inbox/` on the repository connected under **Panopto → GitHub** (same session-only token; the worker sends it), on the branch you choose (default `main`). That starts the `process-recordings` workflow.

## Lecture-line linking

- **Timestamps** are computed offline by the recommended `alignment/` HMM with step descriptions, hidden-step filtering, and forward-backward decoding. Results are bundled in `data/<lecture>.json`; see [alignment](../alignment/README.md) for evaluation.
- **Live notes that changed after the lecture.** The extension fetches the viewer's own trace file, diffs its source against the source from lecture day (bundled), and maps each live line number to the line it was during the lecture. Lines edited or added since then are flagged on the card.
- **Lines that weren't stepped through** (imports, blank lines, `def` lines) show the nearest line that was, with a note saying so.
- **Explanations** load from the local bundle first. Optional live fallback makes one Claude API call per line from the background worker. The call includes:
  - the line;
  - ±6 lines of lecture-day source;
  - the slide text the line renders;
  - the transcript from 20s before to 90s after the aligned time.

  Live answers are cached per line.

## Lectures included

`reinforcement_learning`, `games`, `improved_policy_gradient`, `deep_learning`, `backpropagation`, `linear_regression`.
- **Shared recording.** The last two come from one recording, split at 1:03:30.
- **Experiment-only folder.** `backprop_linreg` holds both traces joined together for an experiment, and the build skips it.

To add a lecture:

1. Put its `trace.json` (the version from lecture day) and `transcript.txt` in `alignment/data/<lecture>/`.
2. Add `descriptions.json`: one spoken-style sentence per code or figure step, written by an LLM that sees the notes but not the transcript.
3. Run `python extension/tools/build_data.py`. It uses the recommended aligner by default; `--no-desc-hide` goes back to the previous one, and is needed if there are no descriptions.
4. Add its Panopto session ID in Settings.

## Prototype limitations

- **API key storage.** The key is stored in this browser's extension storage and sent straight to the Claude API. That's fine for a demo. A real release should call the API through a small backend so students don't need keys.
- **Bundled course material.** The data files include the lecture transcripts. Keep this repo and any packaged copies private.
- **Panopto session ID.** The `reinforcement_learning` ID is the one from our notes. Check that it opens the right recording.
- **Timestamp accuracy.** The known failure modes, such as Q&A tangents and quiet code lines, are in `alignment/experiments/EXPERIMENTS.md`.

## Saved explanations

Saved explanation bundles under `data/explanations/` are runtime assets and should be committed with the extension. Raw generation exchanges, experimental outputs, and model caches remain excluded from Git. If a referenced bundle is unavailable, the extension uses live generation only when live fallback is enabled in Settings; otherwise it reports that no precomputed explanation is available. Loaded bundles with invalid structure or mismatched source hashes remain errors.

See [explanations/README.md](../explanations/README.md) for the generation, evaluation, and installation workflow. The bundled RL explanations were generated with local Qwen3 using the full-transcript method for all 559 target lines, with AI-generated/unreviewed labels. Additional lecture evidence below the badge is currently hidden; the evidence remains available to evaluation. Reload the extension and refresh the lecture page after installing a bundle.
