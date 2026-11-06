# EdTrace ↔ Panopto alignment prototype

This prototype maps every line of an EdTrace lecture to the point in the Panopto recording where the professor starts explaining it. It was tested on the CS221 Autumn 2026 `reinforcement_learning` lecture.

## Which aligner runs

`align.py` has one flag, `--desc-hide`, which is on by default:

- **On (default): the recommended aligner.**
  - Model: the same in-order model, decoded with forward-backward. A step starts at the first caption where the model is at least 50% sure the lecture has reached it.
  - Descriptions: a one-line LLM description of each code or figure step, written without seeing the transcript, is added to the step's text (`data/<lecture>/descriptions.json`).
  - Hidden lines: `# @hide` lines are left out of the matching.
  - Accuracy: 78.7% of 623 labeled lines within 10s and 93.4% within 30s, across six lectures. See `experiments/EXPERIMENTS.md`.
- **Off (`--no-desc-hide`, or `build_output(..., desc_hide=False)`): the previous aligner.**
  - It is exactly the behaviour described below: 62.1% within 10s and 84.3% within 30s on the same lines.
  - In `extension/tools/build_data.py`, `--no-desc-hide` likewise restores the extension's previous data, byte for byte.

The steps below describe the previous aligner. The recommended one shares steps 1–3, with a 1-caption window instead of 3.

## How it works

1. **Use the trace as the sequence.** `var/traces/<lecture>.json` lists the 597 steps in the order the professor clicks through them on screen. Each step records its line, its code, and any markdown it renders. Only cosmetic edits were made to this lecture's trace after the lecture date, so the step list is identical.
2. **Collapse repeats from loops and repeated calls.** Only the first visit to each source line is kept. Later visits inherit its time.
3. **Score similarity.** Each step is compared with a short window of transcript (the previous, current and next segment) using TF-IDF cosine similarity. The step's side is its rendered markdown with LaTeX cleaned (counted twice), plus its code with identifiers split into words, plus its function name. A small table of ASR fixes runs on the transcript first ("salsa" → sarsa, "model three" → model free, …).
4. **Align with monotone Viterbi.** Each transcript segment is assigned to one step, and the step index never decreases. The path maximizes total similarity in O(segments × steps).
5. **Report times.** A step's time is the first segment where the path reaches or passes it. A clicked line maps to the first step that visits it.

## Labels

`gold.py` holds 114 anchors spread across the whole lecture. Each anchor is the transcript segment where the professor first starts on that step.

The labels were made twice, independently. The second pass was done without seeing the first. The two passes agreed within 10 seconds on 111 of 114 steps, and exactly on 101. All 13 differences were then resolved against the transcript.

Six steps are marked `AMBIGUOUS` because the professor never discusses them individually or jumps around in the code. This roughly ±5–10s of label noise is the floor for any metric below.

## Results

Costs were tuned on the first half of the labels (dev). Results are on the second half (test).

| Config | Test ≤15s | Test ≤30s | Test ≤60s | Median error |
|---|---|---|---|---|
| A. Per-step retrieval (argmax) | 40% | 47% | 51% | 50s |
| B. Monotone DP | 75% | 86% | 96% | 11s |
| C. B + collapse loop repeats | 84% | 91% | 98% | 9s |
| **D. C + symmetric window (default)** | **84%** | **88%** | **98%** | **6s** |
| E. D + per-step score normalization | 84% | 88% | 96% | 6s |

Across all 114 labels, D gets 82% within 15s, 87% within 30s and 97% within 60s, with a 6s median error. E improved dev but not test, so it isn't used.

## Failure modes

1. **Repeated content across sections.** This affects retrieval only. The same words come back in all four algorithms (`incorporate_feedback`, `Q`, `epsilon`, "summary"), so argmax matching sends 38 of 114 steps more than 5 minutes off. Enforcing order (B) removes this almost entirely.
2. **Loop and call repeats.** A rollout loop or three `incorporate_feedback` calls produce identical copies of the same steps. The DP latched onto a later copy, which pulled earlier steps up to 76s too early (SARSA's `update`, the Monte Carlo backward loop). Collapsing repeats (C) fixed these.
3. **Look-ahead bias.** The original window included two segments after the current one. That matched each step to speech just before the professor reached it. Signed median error went from −10s to −5s once the window was made symmetric (D).
4. **Pauses, Q&A and digressions.** When nothing on screen matches what's being said, the path advances early. Examples: "any questions about MDPs" (18:22) and a student question about the agent loop (58:38). This is the main source of what's left. The worst case is "But can we find the optimal policy…": it absorbed the end of the value-iteration section and came out 103s early, dragging three value-iteration steps 40–60s early with it.
5. **Forward references.** The professor sometimes names the next slide's concept before showing it. "Learning rate η" is spoken while the update formula is still on screen, so that step lands 64s early.
6. **Steps with nothing to match.**
   - Generic headers ("Summary:") come out 30–40s early.
   - Graph and figure steps only carry the text `draw_mdp_graph`.
   - Bookkeeping code (`T = len(self.rollout)`) is never spoken, so it inherits the next spoken step's time (+36 to +47s, late).
7. **Code jumps.** At 1:18:49 the professor jumps from Q-learning into inherited SARSA code. The monotone model can't represent this. It came out right here only because the jump stayed local.

## Next steps

These are ordered by how many of the remaining errors they target.

- **Silence and Q&A detection (mode 4).** Add a "no step" state the path can occupy without advancing. Trigger it on cues like "any questions", a student voice or a long gap.
- **Visual signal (modes 4–7).** OCR the screen capture to read which line is highlighted. That gives hard anchors exactly where text matching is weakest.
- **Duration prior (modes 4–5).** Penalize advancing past a text step after less than about 5s, or before its distinctive words appear.
- **Better step text (mode 6).** Render graphs and figures into words (node labels, the SVG's title) and use the surrounding text for headers.
- **More lectures.** Label 2–3 more so the costs aren't tuned to a single lecture.

## Files

- `align.py`: the pipeline.
- `variants.py`: the ablation table.
- `gold.py`: the adjudicated labels for the RL lecture.
- `data/reinforcement_learning/`:
  - `trace.json`: the EdTrace trace, from [stanford-cs221/lectures](https://github.com/stanford-cs221/lectures).
  - `transcript.txt`: the Panopto transcript.
  - `alignment.json`: the output, per-step and per-line times.
  - `relabel.json`: the second annotation pass.

## Setup

For automatic historical-note downloads, run `python3 alignment/tools/prepare_lecture.py --help`
from the repository root. It selects a candidate trace by lecture date/start time or an
explicit commit, preserves existing datasets, and records provenance. See
[`tools/README.md`](tools/README.md#stage-1-fetch-historical-notes) for a complete example.
Transcript retrieval and normalization are subsequent preparation stages.

```
pip install -r requirements.txt
python align.py                  # recommended aligner -> data/reinforcement_learning/alignment.json
python align.py --no-desc-hide   # the previous aligner
python variants.py               # reproduces the results table for the previous aligner
python experiments/confirm_flag.py   # scores both aligners on every labeled lecture
```

## Tests

### Human answer-key annotation

Run `python3 alignment/tools/annotate.py` from the repository root and open
`http://127.0.0.1:8765` to annotate frozen lecture samples with predictions hidden.
Progress is saved to each lecture's `annotations_human.json`; JSON downloads keep
full annotations separate from Clear timestamp labels. See
[`tools/README.md`](tools/README.md) for the workflow, export rules, and tool tests.

### Alignment regression tests

```
pip install -r requirements-dev.txt
python -m pytest tests -v
```

`tests/test_alignment.py` runs the default aligner on every lecture with a `data/<lecture>/labels.json` and checks three things:

1. **Accuracy floors.**
   - It fails if accuracy on clickable lines drops below the floors in `tests/thresholds.json`.
   - A separate test checks that `--no-desc-hide` still meets the previous aligner's floors, so switching back stays safe.
   - When a change improves accuracy, raise the floors in the same commit.
2. **Output sanity.** Every visited line has an entry, times never go backwards, all times fall inside the video, and the JSON has the fields the extension reads.
3. **Freshness.** Where a lecture has a committed `alignment.json`, the test fails if that file is stale. Rerun `python align.py` and commit the result.

GitHub Actions runs these tests on every push and pull request (`.github/workflows/alignment-tests.yml`). To cover a new lecture, add `labels.json` to its data folder and a floor for it in `tests/thresholds.json`.
