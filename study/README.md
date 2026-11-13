# Explanation quality evaluation

This directory contains the human-review materials for the explanation-quality part of the EdTrace evaluation.

## Current status

- The evaluation checklist and pass rule are defined in `explanation_quality_checklist.md`.
- `explanation_sample.csv` contains a deterministic, stratified sample of 24 lines from the four lecture files currently bundled with the extension.
- The repository does not currently contain the user-facing explanation text. Those cells are intentionally blank. Do not score the one-sentence alignment descriptions in `alignment/data/*/descriptions.json`; they are aligner inputs, not the explanations shown to students.

## Sampling method

The sample uses the extension data committed on the evaluation branch. Lines are classified as `concept`, `formula`, `code`, or `figure` from their code and rendered slide fields. Within each lecture and content type, rows are ordered by the SHA-256 hash of `lecture:content_type:line`. The sample takes two concepts, two formulas, one code line, and one figure per lecture. This produces 24 rows total and avoids choosing only examples that look good after reading the explanations.

The current extension bundle contains four lectures, so this sample covers those four only. If the bundle changes, create a new versioned sample instead of silently replacing rows in a completed score sheet.

## How to run the review

1. Freeze one explanation version. Record a commit, model/prompt version, or generated-file checksum in `explanation_version`.
2. Populate `explanation_text` for every sampled row from that same version.
3. Give each rater the clicked line, surrounding source, rendered slide text, and the transcript excerpt used to generate the explanation.
4. Calibrate on the first six rows. Discuss disagreements and revise ambiguous checklist wording before scoring the remaining rows.
5. Score every row independently with `explanation_quality_checklist.md`.
6. Double-score at least eight rows. Report exact agreement for the pass/fail decision and the mean absolute difference for each 0–2 dimension.
7. Report results only after every scored row has an explanation version and rater ID.

## Intended handoff

- Send failure examples and the aggregate dimension scores to the explanation owner.
- Send the checklist, sampling method, results, and limitations to the final report owner.

