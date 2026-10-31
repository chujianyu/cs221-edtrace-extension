# Alignment experiments log

This file records every method tried for mapping EdTrace steps to Panopto timestamps: what it is, how it scored, and whether it was kept. Add new experiments at the end.

## Data and labels

- **Lectures.** Three CS221 Autumn 2026 lectures: `reinforcement_learning`, `games` and `improved_policy_gradient`. The games and policy-gradient traces are the versions committed just before each lecture (`9129d59` and `6ace542` in stanford-cs221/lectures).
- **Labels.** 330 steps across the three lectures. Each label is the transcript segment where the professor first starts on that step.
  - **Two independent passes per lecture, made by Claude agents (not humans):**
    - RL: an initial labeler (the same session that built the aligner), plus a blind agent pass.
    - Games and policy gradient: two blind agent passes each.
  - **Agreement.** Within 10s on 96–98% of steps.
  - **Adjudication.** Disagreements over 10s (9 steps) were settled by a third agent that saw the candidates anonymized.
  - **Files.** The result is `labels/verified.json`. The raw passes and decisions are also in `labels/`.
  - **Caveat.** Every annotator is the same model family. Agreement shows the labels are consistent, not that a person would agree with them. Human labels are still needed for reported results.
- **Step descriptions.** `descriptions/*.json` has one spoken-style sentence per code or figure step. They were written by a Claude agent that saw only the lecture source, the trace step list and images. It never saw a transcript or labels. The prompt was written once and never tuned.

## Protocol

- **Metric.** The share of labeled steps whose predicted start is within 10s of the label (primary metric), plus within 5s, 15s, 30s and 60s, and the median error.
- **Free parameters** are chosen leave-one-lecture-out: tuned on two lectures, scored on the third.
- **Acceptance rule**, fixed before the results were seen: an option is kept only if it raises pooled ≤10s and lowers no lecture's ≤10s by more than 1 point.
- **Paired sign test.** Step by step, count the ≤10s hits gained and lost against the previous configuration.
- **Caveats.**
  - About 50 configurations have now been compared on these same three lectures, so the best numbers are optimistic.
  - Confirm any final choice once, on a held-out lecture that has never been looked at, ideally with human labels.

## Current best

The best configuration has five parts:
- LLM step descriptions;
- a 1-segment transcript window;
- per-step score normalization;
- a skip cost of 0.5;
- posterior (forward-backward) decoding with τ = 1.

| | RL | Games | PG | ≤5s | ≤10s | ≤15s | ≤30s | ≤60s |
|---|---|---|---|---|---|---|---|---|
| Committed aligner (`align.py`) | 73% | 57% | 57% | 33% | 62% | 70% | 83% | 94% |
| **Current best** | 83% | 70% | 77% | 59% | **77%** | 82% | 93% | 97% |

To reproduce it, run `python explore2.py` (about 3 minutes). It needs `wordllama` only for the learned-emission and embedding options.

## Experiments, in order tried

All numbers are pooled ≤10s against the verified labels unless noted.

| # | Method | Result | Verdict |
|---|---|---|---|
| 1 | Hand-written ASR fixes (`ASR_FIXES`) on vs. off | No change. At most 3 of about 450 step times move on any lecture. | **Remove.** It has no effect. |
| 2 | Spread skipped steps across the previous step's stretch (even, snapped, or text-weighted) | 59–60% vs. 63%. RL drops 10–12 points. | **Rejected.** About half the skipped steps really do start when the next step starts. |
| 3 | LLM step descriptions added to code and figure steps (TF-IDF) | 63% → 66%. Hits +21 / −10, p = 0.07. | **Kept.** |
| 4 | WordLlama sentence embeddings (alone, or z-score mixed with TF-IDF, weight chosen leave-one-out) | 57–65% vs. 66%. Leave-one-out weights flipped between folds. | **Rejected**, but only with this weak model. A stronger embedding model hasn't been tested. |
| 5 | On-screen values: numbers kept whole, plus inspected `env` values | 61% vs. 62%, and the gain from descriptions shrinks. | **Rejected.** Common numbers (0.4, −1, state ids) give spurious matches. |
| 6 | Round 1 of single HMM options (base = #3) | Window size 68%, PASS: leave-one-out picks 1 segment in every fold. Per-step normalization 70%, but policy gradient −2. Char n-grams 67%, but policy gradient −3. Learned LR emission 66%. Others ≤ 66%. | **Kept: 1-segment window.** |
| 7 | Round 2 of single options (base = #3 + 1-segment window, 68%) | Posterior decoding 76%. Per-step normalization 75%. Char n-grams 74%. Learned emission 74%. Skip cost 72–74%. Context, floor, advance cost and cue snapping 67–68%. | See #8. |
| 8 | Greedy forward selection over #7 | + posterior (τ = 1) → 75.8%. + skip cost (0.5) → 76.4%. + per-step normalization → 77.0%. Then nothing passes. | **Kept: current best.** The skip cost and normalization steps are not significant on their own (p ≈ 0.7–0.85). |
| 9 | Ablations of the current best | Without descriptions: 75%. Simple version (descriptions + 1-segment window + posterior): 76%. Putting the 3-segment window back: 71%. | The window and posterior decoding are the main drivers. |
| 10 | Round 5, new options on top of the current best (`explore3.py`) | Base is 77.0%. Keeping stop words: 78%, but policy gradient −4 (+17/−15). Posterior threshold 0.3–0.7: 76%. Duration prior (all steps or text only): 75–76%. IDF from all lectures: 76%. Unigrams only: 76%, policy gradient −6. Position prior: 77%, +0/−1. Code-step emission scale: 73%. | **Nothing passes.** Leave-one-out choices for threshold, duration prior and code scale differ between folds, so the effects are noise. Small HMM tweaks have plateaued at about 77%. |
| 11 | bge-small-en-v1.5 sentence embeddings as an extra emission signal (`explore4.py`). The weights came from a third-party npm copy of the Xenova ONNX export, unverified against the official hash. | bge alone instead of TF-IDF: 66% (games 56%, PG 59%). Current best + bge, weight 0.25 chosen leave-one-out in every fold: 78% vs 77%, +2/−0 steps. Larger weights: 76–77%. | **Technically passes the rule, but only on 2 steps.** Not worth the extra 130 MB model. Embeddings don't help this task much, even with a decent model. |
| 12 | LLM proposes, HMM checks (`explore5.py`). Claude agents timed every first-visit step (1,222 steps) from the trace and transcript only, without knowing which steps are labeled. Proposals are in `proposals/`. They're added to the emission as w × [1 at the proposed segment, 0.5 either side]. | **Anchors only** (labeled steps' own proposals deleted, so the HMM places them from the LLM's times on other steps): ≤10s 77% vs 77% (+14/−15, fails), but ≤15s 82→85% and ≤30s 93→96%. Anchors plus interpolation without the HMM: 72%. **All proposals (circular):** LLM times alone 94% within 10s; HMM + LLM 85%. | **Not adopted on the fair test.** It cuts large errors but doesn't help within 10s. The 94% is Claude agreeing with Claude-made labels, roughly the agreement between label passes (96–98%). Whether it's real needs human labels. |

**Options that never passed the rule:**
- neighbor slide text added to code steps;
- a "filler" floor for Q&A;
- an advance cost;
- skip cost on text steps only (once posterior decoding was added);
- snapping to cue words like "Okay, so…";
- char n-grams, and the learned logistic-regression emission, once posterior decoding was in.

## Experiment 13: locked test on `deep_learning`

**Setup.**
- **Data.** The lecture from Oct 1 2026, with the trace from `3565cb2`, the last commit before the lecture.
- **Frozen first.** The steps to label and every method's settings were fixed in `locked_test_plan.json` before any labels, descriptions, proposals or predictions existed for this lecture.
- **Labels.** 110 steps, labeled in two blind passes that agreed within 10s on 99% of steps. Four disagreements were settled by blind adjudication. The final set is `labels/deep_learning_verified.json`: 106 labeled steps and 4 nulls.
- **One run.** Every method was run once with `locked_test.py`, and nothing was changed afterwards.

| Method | ≤5s | ≤10s | ≤15s | ≤30s | ≤60s |
|---|---|---|---|---|---|
| Committed aligner | 33% | 63% | 73% | 91% | 97% |
| **Current best** | 61% | **75%** | 81% | 89% | 95% |
| No-LLM version (corrected, see note) | 55% | 71% | 82% | 92% | 97% |
| Simple version | 58% | 74% | 79% | 92% | 96% |
| Current best + bge (w = 0.25) | 60% | 76% | 81% | 90% | 95% |
| Current best + LLM anchors (w = 2, fair) | 60% | 75% | 83% | 92% | 96% |
| *LLM's own times (circular)* | *92%* | *99%* | *99%* | *100%* | *100%* |

**Findings.**
- **The ≤10s gain holds on unseen data.** The current best beat the committed aligner by 63% → 75% (+18/−5 steps, p = 0.01). That's close to the 77% seen during development.
- **No gain at ≤30s.** The current best scores 89% vs. 91% (+5/−7, p = 0.77); it has 12 misses over 30s vs. 10.
- **Correction (round 7).** The first run reported the no-LLM version as identical to the current best (75%). That was a bug: `explore3.word_sim` cached similarity by lecture name, so the no-LLM run reused the with-descriptions scores. Fixed by keying on the Lecture object. Corrected: no-LLM gets 71% (+15/−7 vs. committed, p = 0.13). The descriptions add +10/−5 on top. No other result used two step-text versions of the same lecture in one process, so nothing else was affected.
- **The add-ons stay within noise:** bge and the LLM anchors.
- **The circular LLM number is 99%.** It still only measures agreement with Claude-made labels.

## Experiment 14: one fix per failure-mode root cause (`explore6.py`)

**Setup.**
- **Base:** the no-LLM current best, 73.6% within 10s across all 4 lectures (436 steps). All 4 lectures have now been looked at, so there is no untouched test lecture left.
- **One fix at a time.** Each fix was tested alone, with settings fixed before the results were seen.
- **Failure modes** come from a rule-based sort of the 115 misses over 10s (`miss_categories.json`).

| Failure mode | Root cause | Fix tested | Target misses fixed | All steps ≤10s | Verdict |
|---|---|---|---|---|---|
| Figures (28) | Hidden `Node(...)` lines are separate steps with almost no text | `hide_group`: leave hidden lines out of the HMM and give them the time of the visible step before them | 5/28 | 75% (+5/−1) | Keep. It barely matters for students, since hidden lines can't be clicked. |
| Figures (28) | LaTeX is read aloud as words | `math_words`: map LaTeX to spoken words | 2/28 | 74% (+4/−3) | Marginal |
| Boundary (26) | Neighboring steps share words | `contrast`: subtract 0.5 × the best neighbor's score | 2/26 | 70% (+6/−20) | Rejected. The shared words are real signal. |
| Near-duplicates (17) | Identical text, identical scores | `neutral_dup`: give duplicates a neutral score | 7/17 | 69% (+12/−31) | Rejected. A duplicate's own matches still help once order is enforced. |
| Q&A (16) | Questions reuse lecture words | `qa_damp`: halve scores for the 7 captions from a question cue | 1/16 | 73% (+5/−7) | Rejected |
| Q&A (16) | He has clicked on while students ask about an earlier slide | `lookback`: a step may also explain the 10 steps before it, at 0.8 | 3/16 | 45% (+32/−158) | Rejected. It removes the reason to stay, so everything advances early. |
| Quiet code (16) | Numbers are spoken as words | `spoken_nums`: map digits and number words to shared tokens | 2/16 | 74% (+13/−12) | No net effect |
| Quiet code (16) | Per-step z-scoring amplifies noise in quiet columns | `std_floor`: floor each column's std at the median | 2/16 | 72% (+9/−17) | Rejected |
| Quiet code (16) | Code words don't match how he talks | `descriptions`: LLM step descriptions (experiment 3) | 4/16 | 77% (+29/−16, p = 0.07) | Keep |

**Combination.** Descriptions plus hidden-node grouping (`desc+hide`) gets **78.2%** of all steps within 10s. On the 421 clickable steps it gets **79.1%** vs 75.1% (+29/−12, p = 0.01). Per lecture on clickable steps: RL 83%, games 80%, PG 77%, DL 75%, and no lecture got worse.
- **What it fixed:** 33 misses in total. That's 9 boundary, 7 figure, 7 near-duplicate, 4 quiet code, 3 Q&A and 3 other.
- **What it broke:** 13 steps that were within 10s before.
- **Adding `math_words`:** reaches 78.7%, but only +3 steps, so it's left out.
- **Cost:** within 30s on clickable steps slips slightly, from 93.3% to 92.4%.

## Experiments 15–16: more root-cause ideas on top of `desc+hide` (`explore7.py`, `explore8.py`)

**Base:** `desc+hide`, 79.1% of the 421 clickable steps within 10s. Each idea was tested alone, with settings fixed in advance.

| Idea | Root cause targeted | ≤10s | vs. base | Verdict |
|---|---|---|---|---|
| Call → first child (all calls) | Section calls have no content | 78.4% | +4/−7 | Rejected. Ordinary calls are talked about at the call itself. |
| Call → first child (section calls from `main` only) | Same, restricted | 79.6% | +3/−1 | Noise |
| Section-level emission (weight 0.5) | Section-opening slides reuse the previous section's words | 77.4% | +2/−9 | Rejected |
| Self-training: add captions aligned with posterior ≥ 0.7 to the step text | The professor's own phrasing | 77.7% | +5/−11 | Rejected |
| Picture steps take the previous step's time | Pictures land late | 78.9% | +2/−3 | Noise |
| Look-back inside detected Q&A only | He has moved on while students ask about an earlier slide | 77.0% | +7/−16 | Rejected |
| Transition-cue prior: +0.5 for advancing at "Okay/So/Now…" captions | 61% of starts vs. 45% of all captions open with a cue | 79.1% | +4/−4 | Noise |
| bge-small embeddings (weight 0.25) | Paraphrase | 79.6% | +4/−2 | Noise |
| Ensemble: average the posteriors of TF-IDF, char n-grams and bge | Variance | 78.6% | +13/−15 | Noise |
| LLM anchors on other steps (w = 2) | Semantic matching | 78.9% | +14/−15 | Noise at 10s; ≤30s goes 92.4% → 95.0% |
| Section calls + bge | Combination | 80.0% | +7/−3, p = 0.34 | Noise |

**Conclusion.** Word-overlap features in this HMM have plateaued at about 79–80%. Fourteen ideas across experiments 14–16 gave at most a net +4 steps beyond `desc+hide`. The remaining misses need semantic matching: paraphrase, Q&A about earlier slides, and repeated code.
- **No model to test here.** No reranker or stronger embedding model can be loaded offline in this sandbox, since every reranker package downloads its weights from Hugging Face.
- **The LLM matcher can't be scored fairly.** It is the one method with large headroom, but it can't be evaluated fairly without human labels.

## Experiment 17: RL line 595 (`value = -7.94`, said at 1:13:46) (`explore9.py`, `explore10.py`)

The extension (no-LLM aligner) put line 595 at 1:14:01. `desc+hide` puts it at 1:13:46, which is correct. Line 595 is not in the labeled set, so the miss never counted in the evaluation. There are two causes.
- **Numbers carry no signal.** Inspected values are not in the step text, and the tokenizer drops one-character tokens, so the spoken "-7.9" becomes nothing.
- **One caption covers three lines.** The 1:13:46 caption spans lines 594, 595 and 596, and their emissions are 4.3, 4.8 and 5.2. The HMM gives each observation to one step, so the posterior there splits 31/19/13%. Line 595 crosses 50% only at 1:14:01, which no line matches.

| Idea | ≤10s | vs. base | Verdict |
|---|---|---|---|
| `num_match`: bonus when a caption contains a value the step inspects (rounded to the spoken precision; integers < 10 ignored) | 79.1% at w = 1, 2 and 4 | +0/−0 | No effect. It fires on only 25 steps, and none of the labeled ones changes. |
| Sentence-level observations: split captions at `.?!`; each piece keeps its caption's start time | 76.7% (min 3 or 6 words) | +6/−16 and +3/−13 | Rejected |

## Experiment 18: held-out test 2 — `backpropagation` + `linear_regression` (`test2.py`)

**Setup.**
- **Data.** One recording (Sep 24 2026, 1:25:12) that covers two sets of notes. Traces are from `fe21846`, the last commit before the lecture.
- **Never used before.** Neither lecture had been used for development.
- **Frozen first.** Before any labels, descriptions, proposals or predictions existed, the plan was fixed in `test2_plan.json`: every 2nd first-visit step, options A–F with settings unchanged, run once.
- **Labels.** Two blind agent passes agreed within 10s on 98% (backprop) and 99% (linear regression) of steps. Three disagreements were settled by blind adjudication. The result is 202 labeled steps (127 + 75), plus 7 nulls that the professor never discusses.
- **Two runs.**
  - *Split:* each set of notes is aligned to its own part of the transcript, cut at 1:03:30.
  - *Combined:* both traces are concatenated and aligned to the whole recording, with no split given.

| Option | Split ≤10s | ≤20s | ≤30s | Combined ≤10s | ≤20s | ≤30s |
|---|---|---|---|---|---|---|
| A original | 57.9% | 74.8% | 79.7% | 60.9% | 74.3% | 81.2% |
| B improved, no LLM | 69.3% | 80.2% | 86.6% | 68.8% | 79.7% | 85.6% |
| C + descriptions | 77.7% | 91.1% | 95.5% | 74.8% | 90.6% | 95.5% |
| **D + skip hidden (recommended)** | **77.7%** | **91.1%** | **95.5%** | **74.8%** | **90.6%** | **95.5%** |
| E + section calls + bge | 77.7% | 92.6% | 97.5% | 76.2% | 91.1% | 95.0% |
| F + LLM time hints | 77.2% | 92.6% | 95.0% | 74.8% | 92.1% | 95.5% |

- **D vs. B.** In the split run D wins 24 steps and loses 7 at 10s (p = 0.003). Combined, it wins 20 and loses 8 (p = 0.04). These traces have no `@hide` lines, so C and D are identical.
- **E and F.** Neither is significantly different from D at 10s.
- **Combined vs. split.** Not being told where the second notes start costs about 3 points at 10s and nothing at 30s. The model finds the switch on its own: the first linear-regression lines land 26–44s from the real start (1:03:35), and later lines are on track.

## LLM proposer prompt (experiment 12)

Each agent got the trace, the transcript and a contiguous half of the lecture's first-visit steps, and was told to work only from those files. It used the same labeling rule as the annotators: the segment where the professor first starts on the step's text, code or picture, or null if he never discusses it. It was told not to pick times with text-similarity code. About 100k agent tokens per half lecture.

## Method notes

- **Posterior decoding.** Forward-backward on the left-to-right HMM, where stay and advance are equally weighted, any number of steps can be skipped, and each skip costs a fixed amount. Each step's start is the first segment where P(current step ≥ this step) reaches 1/2. Emissions are z-scored TF-IDF similarities divided by τ.
- **Per-step normalization.** Each step's similarity column is z-scored across segments, so steps with many matching words don't attract the path.
- **1-segment window.** Each transcript segment is matched on its own. A ±1 window blurred each step's start by about one segment.
