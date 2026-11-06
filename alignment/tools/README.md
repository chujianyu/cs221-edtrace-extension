# Lecture preparation and human video annotation

## Stage 1: fetch historical notes

From the repository root:

```sh
python3 alignment/tools/prepare_lecture.py \
  --notes-url 'https://stanford-cs221.github.io/lectures/?trace=function_approximation' \
  --recording-url 'https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=f84d385a-47f1-4a23-8b87-b4c20169e8ef' \
  --date 2026-10-20
```

For the other topic in this recording, change the notes URL's trace parameter to `policy_gradient`.

The command searches the public `stanford-cs221/lectures` repository for the most recent commit changing `var/traces/<lecture>.json` before the cutoff, then downloads that trace pinned to its full SHA. It writes `trace.json`, the embedded Python source, and `metadata.json` under `alignment/data/<lecture>/`. The source is extracted, never executed. Metadata records the commit, selection method, cutoff, URLs, download hash, and preparation status.

With only a date, the cutoff is **23:59:59 on that date in the lecture timezone**. This can include post-class edits, so the result is explicitly a candidate to check against the video. To use a known class start time, supply `--start-time HH:MM --timezone America/Los_Angeles`. Times use 24-hour notation. The default timezone is Stanford's `America/Los_Angeles`, regardless of your computer's timezone; daylight saving is accounted for. Ambiguous or nonexistent clock-change times are rejected.

To pin a verified version, use `--commit <7-to-40-character-SHA>` instead of automatic commit selection. The script resolves and records the full SHA. An override takes precedence over the cutoff; it does not prove the selected version appeared on screen. Use `--repository owner/name` and `--branch branch-name` for another public repository with the same trace layout.

Safety and reruns:

- All downloads and trace validation finish before a new lecture folder is published.
- An existing equivalent trace for the same recording and date is reused without rewriting its metadata, source, or annotations. Existing metadata is preserved, so the new selection is not presented as a provenance update to that folder.
- Different traces or recording/date conflicts are rejected. Use `--out-root /path/to/separate/data` to inspect another candidate without replacing the dataset.
- Errors for absent history, malformed traces, connection failures, and GitHub rate limits leave existing files intact. The script uses Python's standard library; optional `GITHUB_TOKEN` authenticates API requests and is not saved to metadata.

This is **notes retrieval only**: the recording URL is recorded, not fetched, and no transcript, descriptions, labels, thresholds, or annotation samples are fabricated. The next stages will normalize/download transcripts and connect this command to the Add lecture screen. A newly downloaded trace will not appear in the annotation dropdown until its sample has been prepared. New metadata sets `alignment_ready: false`, so default extension builds skip the dataset. Mark it `true` only after the matching inputs are prepared and validated. Explicit alignment builds still need the missing inputs.

## Annotate prepared samples

From the repository root, run:

```sh
python3 alignment/tools/annotate.py
```

Open **http://127.0.0.1:8765**. No Python packages, API key, or build step are required. Leave the terminal running; Ctrl-C stops the server. If the port is busy, use `--port 8766` and open the URL printed by the server.

If the page stays open after its server stops, the dropdown cannot load another lecture. A failed connection now shows a notice at the top with the startup command and **Retry connection**. Keep the tab open to retain any unsaved fields, restart the server, and retry. Switching these two prepared topics changes the notes; they share the same Panopto recording.

## Add another lecture

Expand **Add lecture** above the annotation workspace. Supply a new lecture ID, the lecture date, a recording URL, and an EdTrace JSON file containing `files` and `steps`. Source code is read from the trace itself. If there are multiple Python files and none matches the ID, specify the embedded source filename. A commit/version can be supplied for provenance; if omitted, the version is explicitly marked unverified. The importer does not find historical commits automatically.

An optional `.txt` transcript uses the existing format (caption text, followed by a timestamp on its own line), and must retain recording-relative timestamps. It is saved for later alignment and is not used to choose annotation samples or suggest times. A transcript is not required to annotate a video.

Click **Add & prepare lecture**. The tool validates the trace, creates the metadata and frozen selection, and opens that lecture. It selects 30 eligible lines by default, or all eligible lines if there are fewer (at least two). Existing folders are never overwritten; choose a distinct ID for another recording/version. A failed import does not leave a partial lecture folder. Uploads are limited to 10 MB total in the UI. Other notes formats and raw videos without an EdTrace are not yet supported.

Imported lectures are ready for annotation only: metadata sets `alignment_ready: false` so default extension builds skip them. Matching still requires a suitable transcript, descriptions, and any additional pipeline setup; mark the dataset ready only after validation. The importer does not fabricate labels or thresholds.

1. Choose a lecture and enter your name.
2. Open the recording in a separate tab (Panopto may require your Stanford login).
3. Find the selected lecture-day source line in the video. Enter when the professor first starts explaining it, using the original playback time in `M:SS` or `H:MM:SS` format. Do not subtract the topic start time.
4. Choose **Clear**, **Ambiguous / needs review**, or **Not discussed**, and add evidence or uncertainty notes. Leave undiscussed timestamps blank. Highlighting alone is not an explanation-onset annotation.
5. Click **Save & next**. Save, navigating to another sample, and switching lectures save the current entry to disk. Ctrl/Command + Enter saves and advances. A red error means changes were not saved; fix it before leaving. The page warns if you close with unsaved edits.

Progress lives in `alignment/data/<lecture>/annotations_human.json` and resumes after restarting the server. The server checks the frozen sample and trace fingerprints and refuses conflicting saves from another tab. The tool supports one annotation pass per lecture; independent reviewers should use a separate checkout and exchange exports afterward, rather than reading the first annotator's answers.

## Exports

- **Download all annotations** exports the full saved state, including provenance, notes, pending samples, and excluded cases. Available at any stage.
- **Download clear timestamp labels** requires an annotator name and every selected sample to be reviewed. Clear entries need timestamps; ambiguous and undiscussed entries need explanatory notes; undiscussed entries must not have timestamps. Only Clear entries enter the exported `{zero_based_step: timestamp}` mapping. Ambiguous entries are excluded until separately adjudicated. Save the full annotations alongside the labels so exclusions can be audited.

Downloads are named `<lecture>.annotations_human.json` and `<lecture>.labels_human.json`. They do not overwrite `labels.json`, existing agent-generated labels, or regression thresholds. Human labels are not yet wired into the existing test suite. Do not report the number of selected lines as the number scored: report the exported Clear count and the ambiguous/undiscussed exclusions. No second human review is implied by an export.

The UI reads only the selected trace lines, embedded source, metadata, and saved human annotations. It never loads alignment predictions or transcript-derived timestamp suggestions. Video playback remains in Panopto; there is no automatic access to its playback clock.

## Future lecture selection

After adding a lecture's `trace.json` and `metadata.json`, run:

```sh
python3 alignment/tools/prepare_annotation.py <lecture>
```

This creates `annotation_selection.json` and a Markdown worksheet with 30 samples by default. It refuses to overwrite either file. Sampling is evenly spaced through eligible distinct first visits, excluding hidden lines, imports, definitions, comments, and blanks. It does not use transcripts or predictions. Keep this selection frozen during annotation.

## Test

```sh
python3 -m unittest discover -s alignment/tools -p 'test_*.py'
```
