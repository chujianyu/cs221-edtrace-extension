# CS221 — October 20, 2026

Recording: https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=f84d385a-47f1-4a23-8b87-b4c20169e8ef

`transcript.txt` preserves the user's original caption copy, byte for byte. Its 661 captions run from 5:55 to 1:26:03. Speech precedes its timestamp, as expected by `align.load_transcript`.

## Browser retrieval check

`transcript.browser.txt` was independently exported from the Captions panel in the user's logged-in Chrome Panopto viewer. `captions.browser.json` preserves the 661 DOM caption rows and `transcript.browser.metadata.json` records provenance and validation. The export uses the viewer's displayed whole-second timestamps. The parsed captions exactly match the original supplied transcript; that original was not replaced.

This confirms browser-based caption retrieval for this recording with the current logged-in session. It does not establish public or token-based REST API access: direct navigation to the session API failed, without a confirmed response status. The viewer actions menu exposed a podcast download but no native transcript-download item was observed. A reusable browser retrieval implementation remains separate work; this check did not copy cookies or credentials into the project.

## Prepared inputs

- `../../data/function_approximation/`: 5:55 up to, but not including, 48:42.
- `../../data/policy_gradient/`: 48:42 through the end.

The split is based on the professor announcing the transition to policy gradient at 48:42. A user-supplied screenshot shows `policy_gradient.py`, title line 12 highlighted, at 48:46 with the matching transition subtitle. This supports the split, but does not establish the exact second the file switched or explanation began. All caption timestamps remain relative to the original recording; do not subtract the split time when making Panopto links or labels.

Both traces come from lecture-day commit `671532680c861e3bca6b3d61dd462b2e246735bd` in `stanford-cs221/lectures`, committed at 2026-10-20 22:00:22 UTC (15:00:22 America/Los_Angeles). Its message describes splitting the RL III/IV notes into function approximation, policy gradient, and enhancements. This is the lecture-day candidate whose content matches the transcript; the exact on-screen version and recording start time have not been independently verified. Each folder's `metadata.json` records provenance. The `.py` file is extracted verbatim from that trace's embedded source.

## Remaining work

1. Check the notes version and topic boundary against the video.
2. Fill each topic's `annotation_worksheet.md`: 30 distinct visible first-visit lines have been selected before inspecting predictions, with the frozen selection in `annotation_selection.json`. Watch the video and record when explanation begins; mark ambiguous or undiscussed lines explicitly. These are human annotations, not transcript guesses or model predictions.
3. Prepare transcript-blind `descriptions.json` files for the recommended aligner.
4. Add the finalized human labels and measured accuracy thresholds, then connect them to the test suite. No placeholder labels or invented thresholds are included here.

The new folders are prepared inputs, not completed benchmark datasets. Their metadata sets `alignment_ready: false`, so the extension builder's default discovery skips them. After descriptions and required matching inputs have been prepared and validated, change this to `true` to include them in default builds. Explicit `--lectures` builds still require descriptions. Existing labeled-lecture regression tests do not include these topics yet.

## Preparing future worksheets

From the repository root, run `python alignment/tools/prepare_annotation.py <lecture> [<lecture> ...]` after adding a trace and metadata. The default is 30 samples per topic. The script reads the trace and metadata only; it never reads predictions, transcripts, or labels. It refuses to overwrite existing selections or worksheets so that running it again cannot erase annotations. Sampling is evenly spaced through eligible first-visit steps, not uniformly through video time or random sampling.
