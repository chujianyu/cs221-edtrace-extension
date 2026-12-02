# CS221 Lecture Linker (prototype)

A Chrome extension for the CS221 lecture notes at `stanford-cs221.github.io/lectures/?trace=...`. Click any line number to open a card with:

- **When it's explained:** the moment in the lecture recording where the professor starts on that line, plus a **Watch from here** button that opens Panopto at that time.
- **An explanation** with saved notes on mechanisms, concepts, and relationships, grounded in code, lecture evidence, and identified textbook references. Available for lectures with a source-matched explanation bundle. See the [generation guide](../explanations/README.md) for all-lecture commands and reports.

The viewer's own click behavior (jumping to that step) still works as before.

## Install (for a demo)

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose this `extension/` folder.
3. Nothing to set up: timestamps, Panopto links and completed explanation bundles are included; reading saved notes needs no model or API key. The settings page (**Details → Extension options**) lists the linked lectures and holds maintainer mode.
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
2. Turn on **Maintainer mode**; in **1. Connect GitHub**, set the repository to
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

The GitHub repository and token are saved in this browser's extension storage, so they survive browser restarts
and extension reloads; **Disconnect GitHub** removes the token. The token is not exposed to the Panopto page,
content-script replies, Claude, or exported files, and is sent only to `https://api.github.com`. The repository field
defaults to `chujianyu/cs221-edtrace-extension`. Uploads inherit the repository's visibility. Existing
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

## Where the data comes from

- **Timestamps:** `data/panopto/<lecture>.json` (listed in `data/panopto/index.json`), copies of `release/panopto/` written by the ingest pipeline (`recording_ingest_pipeline/`, `release/README.md`). Each file holds, per recording, the Panopto session and every line's text with its time. Format: `docs/panopto-mapping.md`.
- **Matching lines:** the current notes (the trace file the viewer itself loads) are matched to the mapping by exact line text (`mapping_match.js`). A line with no entry, such as one edited after the lecture, shows the nearest linked line within 12 lines, with a note. An older recording is used for a line the newest one doesn't cover.
- **Explanations:** `data/explanations/<lecture>.json` (see below), keyed by line number of one notes version and shown only when the current notes match its source hash.
- **Maintainer mode** (settings page) fetches captions of every recording in the course's Panopto folder that `data/panopto/index.json` doesn't list yet. **Send to repo** writes them to `release/inbox/` on the repository connected in step 1 (same saved token; the worker sends it), on the branch you choose (default `main`). On `main` that starts the `process-recordings` workflow, which opens a PR with the new mapping files.

## Adding lectures

New recordings come in through maintainer mode (or the `add-lecture` skill), not by hand. After the pipeline's PR is merged, reload the extension.

## Prototype limitations

- **Bundled course material.** The explanation bundles quote lecture captions. Keep this repo and any packaged copies private. The mapping files contain no transcript text.
- **Live generation.** `background.js` still contains the live-generation fallback, but it has no settings and stays off.
- **Timestamp accuracy.** The known failure modes, such as Q&A tangents and quiet code lines, are in `alignment/experiments/EXPERIMENTS.md`.

## Saved explanations

Saved explanation bundles under `data/explanations/` are runtime assets and should be committed with the extension. Raw generation exchanges, experimental outputs, and model caches remain excluded from Git. The extension looks for `data/explanations/<lecture>.json`; if there is none, the card says no explanation is available. A bundle with invalid structure is an error, and one written for a different version of the notes is withheld.

See [explanations/README.md](../explanations/README.md) for the generation, evaluation, and installation workflow. The bundled RL explanations were generated with local Qwen3 using the full-transcript method for all 559 target lines, with AI-generated/unreviewed labels. Expand **Additional lecture timestamps** below the badge to see saved evidence, quotations, and video links. When a main timestamp is available, only suggestions more than three minutes earlier or later are shown. These suggestions use the original lecture recording and do not replace the aligned timestamp above. Repeated timestamps are omitted; lines without additional evidence show no placeholder. Reload the extension and refresh the lecture page after installing a bundle.
