# Lecture explanations

Generate expert notes for any of the **21 lectures on main** using local Qwen3.5.
Selected context retrieves complementary passages, then asks Qwen to select
supplements. Full context scans every caption into a cited fact bank; its writer
also receives a bounded topic packet, not the entire transcript at once.
Both methods use the same writer, teaching instructions, code and bounded external
evidence. Notes explain definitions, mechanisms, relationships and qualified
trade-offs; presentation text does not receive rendering/Function/Outcome filler.

## Current local release

`output/all-lectures/selected-release-final-20261124/` contains the ready-to-load
`extension.zip`, complete `batch.json`, and `metrics.md` (all 21 selected lectures
plus the RL full/selected comparison). The unpacked `extension/` is updated too.
Coverage is 9,631 visible lines. All final saved runs have complete production
token ledgers and evaluation; cached timings are not cold benchmarks. Earlier runs
and tables are preserved separately. Explanations remain AI-generated, unreviewed.

## One-line commands

Run from the repository root with the existing cached models/environments:

```sh
# List available lecture names.
explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --list

# One lecture: selected generation -> repair -> evaluation -> install -> ZIP.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture search --source live --method qwen_selected --install-method qwen_selected

# Compare both methods on RL; install selected notes.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture reinforcement_learning --source live --method both --install-method qwen_selected

# Full method for any lecture.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture bayes --source live --method full --install-method full

# All lectures: selected notes, with a complete evaluation and extension ZIP.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --all-lectures --source live --method qwen_selected --install-method qwen_selected

# All lectures: selected notes in the extension; compare both methods on RL first.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --all-lectures --source live --method qwen_selected --install-method qwen_selected --compare-lecture reinforcement_learning

# Check all inputs and plans without generation or extension changes.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --all-lectures --source live --dry-run --no-install
```

Add `--no-install` to preserve extension files. `--install-method full` or
`--install-method qwen_selected` explicitly chooses the installed method when both
are generated. `--dry-run` prepares and validates plans without model generation.
`--out PATH` fixes the output directory. Resume with the identical command plus
`--resume --out PATH`; source, methods, models, code and settings must match.
Resume retains the original lecture deadline. After that deadline, use a fresh
output directory; valid exact-prompt raw responses can still be reused, with
cached work identified rather than reported as a cold benchmark.
The cleanup changed implementation identities: start a fresh output directory for
new runs rather than resuming a pre-cleanup run. Saved reports and the existing
extension remain valid, and exact verified raw responses can still be reused.

`local_pipeline` remains the internal worker interface for frozen `--prepared`
and `--book` inputs. Prefer `run_lectures` for lecture discovery and packaging.

Only the current pipeline and its dependencies remain active: preparation,
selection/generation, bounded repair, scoring, token accounting and installation.
`generation_json.py` supplies strict response parsing; `semantic_scoring.py`
supplies the shared CPU NLI evaluator. `local_pipeline_metrics.py` also supplies
reference-packet helpers and the isolated test evaluator used by this pipeline.
Seven `local_*.template.txt` prompts and the current regression tests are retained.
Retired runners, prompts, tests, LaTeX write-ups and development notes are preserved
under the Git-ignored `archive/`; the cleanup inventory records original paths and
checksums. Only `archive/` is ignored; it contains retired exchanges, obsolete
outputs and unused caches/models. Current `.cache/` and `output/` are deliberately
visible to Git, including model weights, environments, logs and intermediate
artifacts. Visibility does not stage or commit these large files. The pipeline no
longer bootstraps from historical experiment outputs. Archived scripts are
historical snapshots, not supported entry points. The installed extension and
final release reports are retained.

## Run the same pipeline on the course API (optional)

`--backend endpoint` keeps every stage, prompt, check, repair, textbook evidence and
receipt, but sends the model calls to an OpenAI-compatible endpoint instead of the local
MLX models. Run it on the same Mac setup: the pinned local tokenizers still format and
count prompts, and the textbook registry stays local. The default stays `--backend local`.

```sh
export LLM_BASE_URL=https://cs221-proxy-stanford.northcentralus.cloudapp.azure.com/v1
export LLM_API_KEY=...          # the course key; never commit it
# Which models the endpoint serves:
explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --list-endpoint-models
# One lecture; --endpoint-extractor-model defaults to the writing model:
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture society --source live --method qwen_selected --install-method qwen_selected --backend endpoint --endpoint-model MODEL
```

Endpoint answers are cached and resumable like local ones but never mixed with them:
their receipts carry the endpoint model, and a run's identity records the backend
(never the key). Installed bundles name the endpoint model as their generator, so
`attach_explanations.py` labels the mapping files with it.

## Targeted notes (optional, `--targeted-notes`)

Off by default; the course-API ingestion pipeline (`recording_ingest_pipeline/explain_new_lectures.py`) turns it on.
It keeps every stage, prompt, check and repair, and changes two things (`targeted_notes.py`):

- generation sections of about 20 visible lines, split at function boundaries, instead of at most six per lecture,
  so the writer produces more notes, each for less material;
- after repair, each line gets the notes from its section that best match it: first every matched line gets its
  best note, then the rest are filled at most 3 per line and 10 lines per note; a note that mostly repeats its line
  is not shown there; a line no note matches keeps none.

Her evaluation then scores both bindings (`qwen_selected` and `qwen_selected+targeted`). To compare with a run without
the flag against one set of frozen references, plus repetition measures (lines per note, adjacent repeats):

```sh
explanations/.cache/metrics-venv/bin/python -m explanations.targeted_notes --run TARGETED_RUN --baseline PLAIN_RUN --compare
```

On tensors, welcome and ucs_astar (course API, Dec 2026): lines per note fell from 35–62 to 5–8; a blind review found
notes about their own line rose from about 12% to about 38%; recall and added value stayed within the spread of two
runs without the flag; the restatement diagnostic roughly doubled (notes about a line share its words).

## Switch saved explanations

Use one extension folder. These commands replace saved sidecars in the repository's
`extension/`, without generation, model calls, downloads or changes to metric tables:

```sh
# RL is the default lecture. Switch to its saved full explanation.
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --method full

# Restore its saved selected explanation.
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --method selected

# List complete saved methods, or restore selected notes for all lectures.
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --list
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --method selected --all-lectures
```

Currently only RL has both methods; the other 20 lectures have selected notes only.
Add `--lecture NAME` to choose a lecture. `--all-lectures --method full` fails before
changing any files until full explanations exist for every requested lecture.
The default source is the run inventory in the current local release above; a new
completed generation can be selected with `--run PATH/TO/LECTURE_RUN`, or a different
batch inventory with `--release PATH/TO/BATCH`. No archived experiment is consulted.

The switch checks completion, saved source and method identity, current local trace
content, complete visible-line coverage, and that notes match their saved units and
evidence. The extension's live source check remains in effect. Successful switches
save backups, `switch.json` and a new `extension.zip` under `output/switches/`;
write/packaging failures roll back installed changes. Other lectures are untouched.
Reload the extension in `chrome://extensions`, then reload the lecture page. A
previously unzipped copy elsewhere is not modified; use the repository's `extension/`
or load the newly produced ZIP. The switch does not constitute human quality review.

## Preparation and external references

`--source main` (default) uses the recording-day trace on main. `--source live`
fetches and freezes the current public viewer trace, retaining main's transcript
and mapping; it does not silently fall back if the fetch fails. Use live source
for a release intended for today's viewer. A source change after generation still
requires regeneration; incompatible notes are withheld rather than mislabeled.

Inputs are the original `alignment/data/<lecture>/{trace.json,transcript.txt}`
and main's `extension/data/panopto/<lecture>.json`. Preparation freezes source,
transcript and mapping hashes. It does not recompute or edit mappings. Unvisited
lines do not inherit timestamps from another line with the same text. The two
backpropagation/linear-regression inputs share their checked combined recording.

One-time public textbook preparation, using the metrics environment with
`pypdf`, `fonttools` and `requests`:

```sh
explanations/.cache/metrics-venv/bin/python -m explanations.textbook_sources --download
```

| Reference | Material actually prepared |
|---|---|
| Russell and Norvig, *Artificial Intelligence: A Modern Approach* | Bounded pages from the authors' official algorithm supplement: search, games, logic, probabilistic inference, MDPs and learning. |
| Koller and Friedman, *Probabilistic Graphical Models* | Six pages of the authors' public introduction; local macOS OCR handles the PDF's broken Unicode encoding. OCR is tied to the original PDF hash. |
| Sutton and Barto, *Reinforcement Learning: An Introduction* | Explicit bounded page excerpts on interfaces, values, TD learning, SARSA, approximation and policy gradients. |
| Hastie, Tibshirani and Friedman, *The Elements of Statistical Learning* | Publisher-provided two-page previews of regression, classification and neural-network chapters. The unavailable full-book download is not claimed as evidence. |

Only configured pages enter `explanations/.cache/textbooks/registry.json`.
Packages are filtered by lecture before retrieval; each writing topic receives
at most 180 external words. Models never receive a whole textbook. Identical
external selection is used in both methods. Original URLs, pages, section labels
and hashes are retained; external additions are visibly marked as textbook
material and are not attributed to the professor. Unavailable sources are explicit.
Working excerpts stay in private run inputs; installed bundles contain textbook
citation metadata and page links, without reproducing those passages.

The local writer/extractor are the pinned Qwen3.5-9B/4B snapshots declared in
`local_pipeline.py`. Runtime requirements are in `requirements-local.txt`; the
separate metrics environment supplies the fixed CPU DeBERTa NLI evaluator.
No API key or running server is needed. Generation runs offline after preparation.

## Pipeline and outputs

| Stage | Behavior | Output inside each lecture run |
|---|---|---|
| Prepare | All visible source lines; AST sections and original alignment links. | `inputs/`, `plan.json`, immutable implementation identity. |
| Select | Diverse non-overlapping question coverage; Qwen chooses supplements after retrieval; adjacent original captions complete selected thoughts. | `qwen_selected/selections/`, original source IDs and raw receipts. |
| Full alternative | Source-only facts from the complete caption inventory; topic-specific retrieval of facts and original passages. | `full/facts.json`, writing packets and receipts. |
| Generate | Reusable topic notes, bound to individual lines; explicit RL target/comparison checks and six protected AST/probe-backed RL code facts. | `<method>/draft/{inputs,units,explanations}.json`, binding diagnostics. |
| Repair | Audit, propose, independently verify; prioritize detected correctness problems; preserve source permissions and checked core facts. | `<method>/repaired/`, changes, rejected edits and review coverage. |
| Evaluate | Frozen source-only reference extraction, sentence-level NLI and complete-target aggregation. | `metrics/{references,metrics,per-line}.json`, `metrics/table.md`. |
| Install | Require complete coverage and valid source identity; back up old explanations; write only explanation sidecars. | `installation.json`, backups and `extension.zip`. |

Batch output defaults to `output/all-lectures/<timestamp>/`: `batch.json`, one
log/run directory per lecture, and the final `extension.zip`. The batch manifest
distinguishes per-lecture completion and methods. Failed lectures retain their
checkpoints and do not masquerade as completed generation.
Use the final ZIP at the batch root; lecture-level ZIPs are checkpoints that may
predate the rest of the batch.

## Five diagnostics and token accounting

| Diagnostic | Calculation |
|---|---|
| Added value | Content-token-weighted mean of `min(display-NLI neutral probability, 1 - directional content-token containment)`. Measures additional content, not truth. |
| Essential-fact recall | Mean reference entailment from the complete line explanation, over positively bound source-only fact/target associations. |
| Evidence availability | Fraction of those associations whose complete original provenance is present in the final writer packet. |
| Restatement diagnostic | Content-token-weighted mean of `max(display entailment, content-token containment)`; lower is better. It is not the complement of added value. |
| End-to-end tokens per target | All recorded production input/output tokens divided by the complete target count. Includes preparation/selection, generation, rejected attempts and repair; excludes evaluation. |

`token-accounting.json` is the authoritative new ledger summary. Every call has a
method and stage. Shared production work counts once in each standalone method
and once in the combined physical receipt inventory. Cached receipts retain their
logical token counts; fresh inference is separate. Cooperative interruptions save
exact emitted-token counters. Hard-killed or otherwise unobserved work makes the
affected totals unavailable, with known subtotals retained. Evaluation has its own
totals. Counts are deduplicated by actual receipt identity, not averaged across
methods or inferred from the final response alone.
Input counts measure the submitted prompt; an interrupted prefill may process
fewer tokens. Uncached counts use the same units and do not estimate GPU work.
Counts describe that saved run; earlier tuning and failed runs remain separate.

Scores pool occurrences across the complete explanation, not means of group or
line means. Units are deterministic sentences, not Qwen-extracted atomic claims.
Reference extraction receives source-only teaching questions, never candidate
answers. References and NLI are uncalibrated automatic proxies, not human-verified truth or
learning gains. Reference recall is limited to the frozen inventory; evidence
availability measures access, not correct use. The supplementary source-supported
novelty score is not computed by this five-metric evaluator and is marked unavailable.
Historical comparisons and their evaluator snapshots remain preserved separately.

## Timing, checks and extension use

Each lecture has a **45-minute end-to-end wall cap**, including local input
preparation: generation up to 30 minutes, repair up to five minutes per method,
then evaluation with the remaining time. Evaluation cannot take time from
Generate -> repair. The all-lecture batch is sequential and takes multiple lecture
runs, not 45 minutes total. A cap does not guarantee completion or teaching quality.

Repair may retain a complete draft when review times out; review gaps and rejected
edits remain explicit. Explanations stay **AI-generated, unreviewed**. Installation
is structural validation, not a claim of factual or pedagogical certification.
The extension's live source-hash check withholds explanations for mismatched notes.
Additional lecture timestamps appear only more than three minutes from the existing
link. Mapping files remain untouched.

```sh
explanations/.cache/metrics-venv/bin/python -m pytest explanations/tests alignment/tests recording_ingest_pipeline/tests -q
node extension/tests/background.test.cjs
node extension/tests/content.test.cjs
```

Reload unpacked `extension/` in `chrome://extensions`, then reload the lecture page.
Alternatively unzip the final `extension.zip` and load that directory. Saved notes
need no model or API key at viewing time. Current inputs, textbook/model caches,
environments and detailed run outputs are not ignored. `archive/` is the location
for unrelated historical material. The one-liner does not read the archive or an
old exchange directory. Python bytecode is routed into `.cache/python-bytecode/`,
including in child processes; verification caches use `.cache/pytest/` through the
root `pytest.ini`. This workflow does not stage, commit, push or publish files.
