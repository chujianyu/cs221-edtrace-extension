# Lecture explanations

Generate **expert notes**, not paraphrases or rendering descriptions: define terms, explain mechanisms, connect methods, and state supported benefits/trade-offs. Presentation text/math does not get forced Function/Outcome bullets. Executable lines explain how the computation implements the idea.

**Two methods:** `full` receives the complete transcript plus highlighted local context; `qwen_selected` retrieves candidate passages first, then Qwen selects/organizes supplements. Both use identical generation instructions, execution-aware nearby speech, and bounded external evidence. Primary timestamps come from alignment and cannot be replaced by background citations.

**Current state:** the new pilot covers 12 RL targets per method, in four prompts each. Both sets of supplied JSON now validate for all 12 targets. The deployed extension and the previous complete 559-line metrics remain unchanged. Old outputs and evaluator snapshots are preserved. This README is the maintained workflow guide; each exported run has a `START.md` index, and prompts use `.txt`.

Run from the repository root. `exchange/`, `output/`, and `.cache/` are private and Git-ignored. A's code stays in `explanations/`; C owns extension integration.

## 1. Setup

Python 3.12; Apple Silicon/Metal for local Qwen. Export/import tests use fixtures; generation supports manual responses and the automatic pipeline in section 8. Install optional model/PDF dependencies:

```sh
uv venv --python python3.12 explanations/.cache/metrics-venv
PY=explanations/.cache/metrics-venv/bin/python
uv pip install --python "$PY" -r alignment/requirements.txt -r alignment/requirements-dev.txt -r explanations/requirements-metrics.txt
"$PY" - <<'MODELS'
from huggingface_hub import snapshot_download
for model, revision in [
    ('mlx-community/Qwen2.5-Coder-7B-Instruct-4bit', '019cc73c45c770444708a6dd8690c66243cc5c80'),
    ('cross-encoder/nli-deberta-v3-small', 'fa2804872c3b4bd748f38c0185cc85775361e735')]:
    snapshot_download(model, revision=revision, cache_dir='explanations/.cache/huggingface')
MODELS
```

## 2. Freeze only the relevant external section

**Input:** the supplied Sutton/Barto PDF. The SARSA pilot uses **§6.4 only**: PDF pages 151–153, printed pages 129–131, ending before §6.5. Only that section is extracted/indexed. A temporary downloaded PDF is not a whole-book model input.

```sh
curl -L --fail http://incompleteideas.net/book/RLbook2020.pdf -o /tmp/cs221-rlbook2020.pdf
"$PY" -m explanations.book_section /tmp/cs221-rlbook2020.pdf --start-page 151 --end-page 153 --heading '^6\.4 Sarsa: On-policy TD Control' --next-heading '^6\.5 Q-learning:' --url http://incompleteideas.net/book/RLbook2020.pdf --section 6.4 --printed-start 129 --out explanations/.cache/external/sarsa-section-v2.json
```

**Output:** a hashed section package with verified page locations and small passages. Each target receives at most 180 book words, only when relevant. Both methods receive exactly the same passages. External notes carry visible `[Textbook]`/`[External]` markers.

Optional targeted internet research: save a specific 3–180-word passage to a private text file, then run `python -m explanations.web_evidence --url SOURCE_URL --title SOURCE_TITLE --quote-file PASSAGE.txt --out WEB_PACKAGE.json`. The loader fetches the source and verifies the quote; long documents require bounded ingestion. Pass the resulting package via export's `--web-sources`. No independent browsing occurs during generation; research is frozen identically for both methods.

## 3. Export the two methods

**Inputs:** `alignment/data/reinforcement_learning/{trace.json,transcript.txt,descriptions.json}`, `config.json`, the external package, and `prompts/expert.template.txt`. Alignment is read/recomputed without modifying its files. Execution order and local speech distinguish recap from introduction even when source-line numbers are misleading.

```sh
"$PY" -m explanations.expert_notes export --directory explanations/exchange/expert-notes-pilot-v2 --section explanations/.cache/external/sarsa-section-v2.json
```

Use a new directory for each export. The prepared local pilot is already at `exchange/expert-notes-pilot-v2/`; do not re-export into it. Open its `START.md` for the exact file list.

**Outputs:** `full/prompts/*.txt` and `qwen_selected/prompts/*.txt`, matching `response-templates/*.json`, immutable context/evidence packages, and `returned/` directories. Qwen sees retrieved candidates, chooses small integer indices, and Python maps those indices back to source spans. The mandatory nearby speech and its primary anchor cannot be displaced by global definitions.

## 4. Generate, save, and import JSON

Paste each entire prompt into a fresh conversation using the **same model/settings** for both methods. Save JSON under the matching method's `returned/<group>.r0.json`. Keep exact request IDs and all target keys. The skeleton shows `what`, `lecture`, `external`, `evidence_map`, and `support_state`; the model fills these fields. Each note uses one source kind (code, lecture, or external), with multiple passages of that kind allowed. Split cross-source additions into linked notes; this keeps textbook material out of the professor-attribution denominator. Complementary cited passages are scored jointly.

```sh
PAIR=explanations/exchange/expert-notes-pilot-v2
for method in full qwen_selected; do
  for response in "$PAIR/$method/returned/"*.json; do
    "$PY" -m explanations.expert_notes import "$PAIR" "$response"
  done
 done
"$PY" -m explanations.expert_notes status "$PAIR"
```

Run the import loops only after saving responses. **Outputs:** preserved raw attempts, citation/provenance errors, and accepted `validated/*.json`. Import checks target coverage, exact quotes, source IDs, visible external markers, every note's evidence mapping, and primary versus supplementary roles. Different valid returns cannot overwrite each other. Unknown generation settings remain unknown; conflicting known settings block evaluation.

## 5. Independent references and metrics

**Inputs:** the paired experiment and original sources. Reference construction sees the full transcript and permitted external section, **not candidate answers or generation selections**; it can run before returns arrive. Evaluation waits for both complete validated return sets before loading a model or creating scoring outputs.

```sh
REFS=explanations/output/expert-pilot-references-v5
RESULTS=explanations/output/expert-pilot-metrics-v1
"$PY" -m explanations.expert_evaluate freeze-references --directory "$PAIR" --out "$REFS"
"$PY" -m explanations.expert_evaluate evaluate --directory "$PAIR" --references "$REFS" --out "$RESULTS"
"$PY" -m explanations.expert_evaluate table --directory "$PAIR" --results "$RESULTS" --out "$RESULTS/table.tex"
```

The current 12-target pilot is evaluated: `output/expert-pilot-metrics-v1/table.csv` (pooled scores and denominators), `table.tex`, and `independent_averaging_audit.json`. References are in `output/expert-pilot-references-v5/`. The audit independently checks all 11 metric means against every saved per-line record. Generator model/settings were not recorded in the supplied responses, so equality of generation settings is unverified; token counts are reconstructed rather than billing records. These are pilot results, not a complete-RL replacement.

**Outputs:** frozen source-only references, cached calls, per-line scores, source/version identities, evaluator snapshots, reports, a reaggregation audit, and a **pilot-labelled** table. Reference extraction logs and excludes invalid or unsupported facts; known sparse caption selections include intervening original captions, with the extracted IDs retained. Qwen atomizes student-facing notes; provenance routes code, lecture, and external support separately. Recall uses the original notes. Explanatory recall covers definitions, mechanisms, relationships, benefits and limitations; added-value requires support, relevance, and information beyond the clicked text. Evidence-description metadata is diagnosed separately and cannot inflate student-facing coverage.

All averages pool eligible claims/facts across every requested target, not group/line averages; denominators and N/A are explicit. Generation tokens count each prompt/response once. End-to-end tokens additionally include Qwen selection, with unknown usage reported as N/A. Scores are uncalibrated proxies; unsupported does not mean false, novelty does not prove insight, and temporal consistency does not establish timestamp accuracy.

Use fresh output directories after source/code/model changes. Unchanged commands resume caches. Pilot results cannot overwrite the complete RL table.

## 6. Full RL and Section 4, after the pilot

Export a **new** experiment with `expert_notes export --all` and the same bounded section policy; collect both complete return sets, then repeat reference construction/evaluation in fresh directories. For example:

```sh
PAIR=explanations/exchange/expert-notes-rl-v1
"$PY" -m explanations.expert_notes export --directory "$PAIR" --section explanations/.cache/external/sarsa-section-v2.json --all
REFS=explanations/output/expert-rl-references-v1
RESULTS=explanations/output/expert-rl-metrics-v1
```

Collect/import both full return sets as in Step 4, then run Step 5 with these variables. Only two full RL sets covering all 559 targets can publish:

```sh
"$PY" -m explanations.expert_evaluate table --directory "$PAIR" --results "$RESULTS" --out "$RESULTS/table.tex" --update-document
mkdir -p explanations/output/metrics-document
latexmk -pdf -cd -outdir="$PWD/explanations/output/metrics-document" explanations/docs/atomic_metrics.tex
```

This updates metric definitions, the actual SARSA example, Section 4's table, and appendix pseudocode. Previous LaTeX/table/PDF files are backed up in `$RESULTS/previous-document/`. The new document uses `docs/expert_metrics.template.tex`; current historical results remain in `docs/atomic_metrics.tex` until publication passes the full-run gate.

## 7. Handoff and checks

The output remains compatible with saved `what` bullets. A complete run can be packaged using `explanations.build bundle --unreviewed-preview` or the existing `explanations.install` command; the latter changes local extension data and must be coordinated with C. Trusted external URLs/sections/pages are copied from frozen evidence into bundle metadata, never accepted from model-generated URLs. Pilot bundles fail the full-coverage gate. No automatic installation, commit, or push occurs.

```sh
"$PY" -m pytest explanations/tests explanations/archive/tests alignment/tests -q
node extension/tests/background.test.cjs
node extension/tests/content.test.cjs
git diff --check
```

Legacy `build`, `compare_concept`, and `render_concept_metrics` commands remain for the previous C/fact-guided experiment and its snapshot-verified table. Historical batch atomization and sentence splitting are in `archive/`; they are not used for the new expert-note protocol.

## 8. Independent Qwen generation

**Completed:** both 12-line pilots and all 559 full-transcript RL explanations. The installed bundle is `extension/data/explanations/reinforcement_learning.json`. Separate results: [metric table (CSV)](output/qwen3-grounded-pilot-metrics-v9/table.csv), [LaTeX table](output/qwen3-grounded-pilot-metrics-v9/table.tex), and [pooled-average audit](output/qwen3-grounded-pilot-metrics-v9/independent_averaging_audit.json). The [ready extension ZIP](output/qwen3-grounded-rl-v6/cs221-edtrace-qwen3.zip) and [runtime verification](output/qwen3-grounded-rl-v6/READY.json) are saved separately. Automatic support scores are low; the notes remain unreviewed.

**Input:** the frozen 12-line expert pilot and its source-only references. **Backend:** a working compatible endpoint configured by `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` (also accepts matching `QWEN_*` or `OPENAI_*` variables); otherwise local `mlx-community/Qwen3-8B-4bit`. No endpoint pair is configured for the current run. The pinned local snapshot downloads automatically if absent; subsequent cached generation can run offline. Credentials are never written to artifacts. A pilot pins one backend across both methods; endpoint failure after selection stops the run rather than silently mixing generators.

Use fresh export/result directories for a new experiment. Skip export for an existing run; rerun `generate` to resume. The current run uses these paths:

```sh
PY=explanations/.cache/metrics-venv/bin/python
SOURCE=explanations/exchange/expert-notes-pilot-v2
PAIR=explanations/exchange/qwen3-grounded-pilot-v9
REFS=explanations/output/qwen3-grounded-pilot-references-v9
RESULTS=explanations/output/qwen3-grounded-pilot-metrics-v9
CALLS=explanations/.cache/qwen3-generation
"$PY" -m explanations.qwen_pipeline export-pilot --source "$SOURCE" --directory "$PAIR"
"$PY" -m explanations.qwen_pipeline generate --run "$PAIR/full" --calls "$CALLS" --batch-size 2 --rounds 6
"$PY" -m explanations.qwen_pipeline generate --run "$PAIR/qwen_selected" --calls "$CALLS" --batch-size 2 --rounds 6
"$PY" -m explanations.qwen_pipeline reuse-references --source-references explanations/output/expert-pilot-references-v5 --source-experiment "$SOURCE" --directory "$PAIR" --out "$REFS"
"$PY" -m explanations.expert_evaluate evaluate --directory "$PAIR" --references "$REFS" --out "$RESULTS"
"$PY" -m explanations.expert_evaluate table --directory "$PAIR" --results "$RESULTS" --out "$RESULTS/table.tex"
```

**Outputs:** new raw calls, `returned/`, immutable `validated/`, per-call token/setting receipts, per-line metrics, and a separate pilot table. Generation runs one target per request in two stages: a private draft bounded to 512 output tokens, then a complete source-grounded revision. An unfinished private draft may be revised, but incomplete final JSON is rejected. Both methods share the same pinned generator, revision implementation, and budgets. A repeated final length rule caps private drafts at one short boilerplate note or two conceptual notes (100 words total). Full mode keeps all 644 captions and repeats the mandatory nearby speech beside the target; selected mode uses the frozen post-retrieval Qwen selections plus that nearby speech. The same bounded §6.4 passages are available to both. The revision receives the exact clicked line/display and frozen occurrence, all nearby speech, and up to 12 supplementary captions retrieved only from that method's allowed evidence. It returns `notes` with integer `source_indices`. Python builds standard `what`/evidence arrays and copies original quotes/times. A generation-only JSON normalizer doubles invalid literal backslash escapes (for example, LaTeX commands), preserving the text; valid JSON escapes are unchanged, and malformed/truncated JSON still fails. Raw responses remain immutable and the normalizer is included in the shared pipeline identity. A conservative wording filter removes vague algorithm rankings and pronoun-based causal claims that early updating makes a method on/off-policy; it retains the concrete preceding mechanism and adds no facts. Raw model responses remain available for audit. No evaluation reference facts or manually supplied algorithm answers enter generation. Notes use one source kind each; unneeded benefit/caveat bullets are not forced. Invalid responses retry with errors; rerunning `generate` resumes unfinished targets and advances failed attempts. Input plus reserved output must fit the local 32k context; no transcript truncation occurs. New token metrics include verified draft, revision, retry and selection costs. The table distinguishes draft evidence availability from reference-caption availability in the accepted revision catalog; that catalog and its model call are bound to the final receipt. Generation uses pinned Qwen3-8B with thinking output disabled with a maximum batch size of two on the 24 GB machine; actual batch size and peak memory are recorded. Frozen selection/reference extraction and claim atomization use Qwen2.5-Coder-7B; DeBERTa handles entailment. These remain automatic proxies with possible evaluator bias.

For the chosen **full-transcript** version, generate every visible RL line and install only after all 559 validate:

```sh
FULL=explanations/exchange/qwen3-grounded-rl-v6/full
OUT=explanations/output/qwen3-grounded-rl-v6
"$PY" -m explanations.qwen_pipeline export-full --source "$SOURCE" --run "$FULL"
"$PY" -m explanations.qwen_pipeline generate --run "$FULL" --calls "$CALLS" --batch-size 2 --rounds 6
"$PY" -m explanations.install "$FULL" --out "$OUT" --authorization "User explicitly requested the complete local Qwen full-transcript explanation preview and installation."
```

The installer requires every Qwen generation receipt, backs up the old sidecar, preserves alignments/source compatibility, and records the generator identity. Reload the unpacked `extension/` in `chrome://extensions`, then reload the lecture page. Saved explanations need no API key or running model. Content below the **AI-generated · unreviewed** badge remains hidden. Old manual-generator tables and canonical `atomic_metrics` files stay unchanged; no `--update-document` is used for this pilot. No commit or push is part of this workflow.
