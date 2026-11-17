# Lecture explanations

Generate one explanation per visible source line: **Concept** summarizes relevant lecture speech, then **Function** and **Outcome** explain the code. Quoted evidence is stored separately. C uses the full transcript; fact-guided uses Qwen-selected lecture facts and caption spans.

**Current state:** both RL methods have complete, validated returns for 559 lines. The extension currently uses **C: full transcript**, with an unreviewed badge; extra quoted evidence below the badge is hidden. Complete-set metrics are in Section 4 of [atomic_metrics.tex](docs/atomic_metrics.tex), with generated values in [concept_metrics_table.tex](docs/concept_metrics_table.tex).

Run commands from the repository root. `exchange/`, `output/`, and `.cache/` are private local artifacts, excluded from Git. Existing local data is required to reproduce the saved experiment; `archive/` preserves earlier experiments, notes, and the old sentence-splitting evaluator. This is the only active Markdown documentation for this component; the prompt template and generated instructions use `.txt`.

## 1. Setup

Python 3.12 is required; extension checks use Node 22 and PDF compilation uses `latexmk`. Local evaluation additionally needs Apple Silicon/Metal, Qwen, and DeBERTa; exporting/importing does not call a model.

```sh
uv venv --python python3.12 explanations/.cache/metrics-venv
PY=explanations/.cache/metrics-venv/bin/python
uv pip install --python "$PY" -r alignment/requirements.txt -r alignment/requirements-dev.txt -r explanations/requirements-metrics.txt
"$PY" - <<'PY'
from huggingface_hub import snapshot_download
for model, revision in [
    ('mlx-community/Qwen2.5-Coder-7B-Instruct-4bit', '019cc73c45c770444708a6dd8690c66243cc5c80'),
    ('cross-encoder/nli-deberta-v3-small', 'fa2804872c3b4bd748f38c0185cc85775361e735')]:
    snapshot_download(model, revision=revision, cache_dir='explanations/.cache/huggingface')
PY
```

## 2. Export prompts

**Inputs:** `alignment/data/reinforcement_learning/{trace.json,transcript.txt,descriptions.json}`, `config.json`, and `prompts/C.template.txt`. Export recomputes timestamp hints through `alignment/align.py`; it does not modify alignment files. The comparison also needs frozen source-only selections in `output/atomic-rl-v3/`.

```sh
PAIR=explanations/exchange/comparison-next
"$PY" -m explanations.compare_concept export --directory "$PAIR" --selection-references explanations/output/atomic-rl-v3
```

**Outputs:** eight prompts per method under `$PAIR/{C,fact_guided}/prompts/C/*.txt`; matching JSON skeletons under `response-templates/C/`. Generated `.txt` instructions list groups and return locations. Use a new directory for each export. For C alone: `"$PY" -m explanations.build export --run explanations/exchange/c-next --arm C --groups 0 --replicates 1`.

## 3. Generate and import returns

Paste each complete prompt into a fresh conversation using the same model/settings. Save JSON to `$PAIR/<method>/returned/C/<group>.r0.json`, preserving request IDs and every target key. Do not edit frozen prompts or overwrite earlier attempts. Record actual generation settings/usage when available.

```sh
for method in C fact_guided; do
  for response in "$PAIR/$method/returned/C/"*.json; do
    "$PY" -m explanations.build import "$PAIR/$method" "$response"
  done
  "$PY" -m explanations.build status "$PAIR/$method"
done
```

**Outputs:** raw attempts, validation errors, and accepted `validated/*.json`. Each method needs eight valid returns and no missing requests. Import checks structure, coverage, and verbatim citations, not semantic truth. The saved completed pair is `exchange/concept-comparison-v1/`.

## 4. Calculate complete-lecture metrics

**Inputs:** both complete return sets and independent frozen scoring references. The existing `output/concept-scoring-references-v1/` matches the unchanged RL source; its lecture inventory/mappings were built separately from generation guidance. For a changed source, first use `compare_concept freeze-references` with that complete pair and a new `--out` directory. `freeze-lecture-references` can reuse unexposed code facts with a fresh inventory. Neither reference builder consumes generated answers.

```sh
RESULTS=explanations/output/metrics-next
"$PY" -m explanations.compare_concept evaluate --directory "$PAIR" --evaluation-references explanations/output/concept-scoring-references-v1 --out "$RESULTS"
"$PY" -m explanations.render_concept_metrics --directory "$PAIR" --results "$RESULTS" --out explanations/docs/concept_metrics_table.tex
mkdir -p explanations/output/metrics-document
latexmk -pdf -cd -outdir="$PWD/explanations/output/metrics-document" explanations/docs/atomic_metrics.tex
```

**Outputs:** per-line scores, model-call caches, evaluator snapshots, JSON reports, an aggregation audit, Section 4's LaTeX table, and `output/metrics-document/atomic_metrics.pdf`. Existing measured results remain in `output/concept-comparison-v1/`.

Qwen splits each bullet; Concept and lecture claims use transcript evidence, while Function/Outcome use code references. Table values pool all eligible facts/claims over all 559 targets, not group averages. Tokens count each prompt/response once, divided by 559. Unsupported means reference support was not established, not that a claim is false. Scores are uncalibrated proxies. Resume only with identical inputs and implementation; use a fresh results directory after code changes. Historical tables verify against their saved evaluator snapshot.

## 5. Install one method into the local extension

**Input:** one complete validated run. Choose the saved C run below, or replace its final `/C` with `/fact_guided`.

```sh
"$PY" -m explanations.install explanations/exchange/concept-comparison-v1/C --authorization 'Install this local unreviewed preview'
```

**Outputs:** `output/reinforcement_learning.json` and `extension/data/explanations/reinforcement_learning.json`. The installer preserves timestamp alignment, source compatibility, and the lecture index; it retains the previous bundle under `output/previous-installations/`. Reload the unpacked extension and refresh the lecture page. Whole-source identity checks remain active. Reviewed-release/judge commands remain available through `explanations.build`; local installation does not claim that review passed.

## 6. Check changes

```sh
"$PY" -m pytest explanations/tests alignment/tests -q
node extension/tests/background.test.cjs
node extension/tests/content.test.cjs
git diff --check
git diff --stat
```

Tests use fixtures and mocked model calls. They do not generate new explanations or rerun costly metrics. Extra lecture evidence remains saved for evaluation even though the extension currently hides it.
