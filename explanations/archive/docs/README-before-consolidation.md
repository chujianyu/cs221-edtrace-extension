# Offline lecture explanations

## Automatic atomic-fact metrics

`atomic_evaluate` is a separate local evaluation path; it does not modify
saved explanations, bundles, or release approvals. It measures lecture
attribution precision, code-fact recall, unsupported code-claim rate,
lecture-fact recall, provenance evidence retrieval recall, and named-tokenizer
tokens per requested line. Semantic scores are estimates from frozen models.

Install optional dependencies in an isolated Python 3.12 environment:

```bash
uv venv --python python3.12 explanations/.cache/metrics-venv
uv pip install --python explanations/.cache/metrics-venv/bin/python -r explanations/requirements-metrics.txt
```

Download `mlx-community/Qwen2.5-Coder-7B-Instruct-4bit` and
`cross-encoder/nli-deberta-v3-small` using `huggingface_hub.snapshot_download`
with `cache_dir="explanations/.cache/huggingface"`. Include their JSON,
safetensors, tokenizer model, and tokenizer text files. Inference uses local
snapshots only; model inference does not send course material to a provider.
MLX requires an Apple Silicon Mac with Metal access.

```bash
explanations/.cache/metrics-venv/bin/python -m explanations.atomic_evaluate \
  explanations/exchange/c-selected-v1 --arm C \
  --out explanations/output/atomic-rl-run
```

The output contains a full-transcript lecture inventory, source-only line
references, atomic candidate claims, per-fact scores, cached model calls,
model/configuration hashes, and `report.json` / `report.md`. All generated
artifacts remain in the ignored `output/` directory. Re-run the same command
to resume; changed source, response, or model identity requires a new output
directory. `--limit`, `--start-line`, and `--inventory-caption-limit` support
explicit smoke evaluations; partial-inventory runs are marked incomplete.
Independent requests are prefetched in local GPU batches of three. Numbered
source and helper limitations are preserved; duplicated planner bookkeeping
is omitted from model input. Syntax facts replace learned references for
imports, definitions, and standalone comments.

Source-only references are frozen before candidate claim extraction. Missing
or failed extraction is never treated as an empty successful reference.
Unknown code claims count as unsupported but are reported separately from
contradictions. Full-transcript C requests provide all accepted reference
spans, so provenance retrieval recall is an availability baseline. Token
counts use compact response serialization and the evaluator's named tokenizer;
historical billed usage, original message wrappers, and hidden reasoning are
unknown. Evaluation inference usage is reported separately. See
[`docs/atomic_metrics.tex`](docs/atomic_metrics.tex) for definitions and an
actual Monte Carlo update example.

### Complete reference-based fallback

The local generative atomizer can misroute code bullets into its lecture field
or misnumber parent bullets. The strict pipeline retains these as failures
rather than silently scoring omitted text. A separate CPU-only path preserves
all original explanation bullets using deterministic sentence/semicolon units:

```bash
explanations/.cache/metrics-venv/bin/python -m explanations.atomic_fallback \
  explanations/exchange/c-selected-v1 \
  --references explanations/output/atomic-rl-v3 \
  --out explanations/output/atomic-rl-reference-fallback
```

This reuses complete source-only references and the frozen NLI model; it makes
no new generative calls. Its unsupported code-claim rate means **not supported
by the extracted reference facts**, not proven unsupported by raw code. The
references may be incomplete or wrong, and sentence/semicolon units are not
guaranteed semantically atomic. Reports identify the backend, include threshold
sensitivity, and link the preserved strict evaluator's partial report. Do not
interpret either run as a quality certification or evidence of student learning.

## Current selected workflow: C

The user selected C on 2026-11-12; this is a workflow choice, not proof that C won the benchmark. Open `exchange/c-selected-v1/START_HERE.md`. The new complete RL export has **8 C prompts covering all 559 visible nonblank lines** (49–84 targets per group), with one generation per group. Existing `archive/experiments/runs/` artifacts and judgments are preserved as the earlier experiment. Their group IDs are different: never mix their answers with the new requests.

Every target returns the existing `what`, `lecture`, and `support_state` schema. New exports put an optional transcript-grounded Concept summary first, followed by Function and Outcome. Concept orients the student within nearby/relevant teaching discussion and requires supporting claims and quotes in `lecture`; omit it when relevant teaching speech is unavailable. Function and Outcome explain the code and its expected effects. Numerical outcomes require actual evidence; comments and definitions must not be described as executing their bodies. The extension can render these strings without a schema change. This template revision does not rewrite frozen requests, saved responses, or the existing RL preview.

Grouping now uses deterministic dynamic programming over contiguous top-level AST units, targeting eight balanced groups while keeping definitions intact and preferring introduction/review boundaries. For files with fewer than eight units, fewer groups are possible; a large indivisible definition can create an oversized group. The selector includes locally inherited methods where resolvable. Dynamic dispatch and external implementations remain limited. Execution visits stay in local prepared data, but are no longer pasted into generation requests.

```bash
python -m explanations.build export --run explanations/exchange/another-c-run --arm C --groups 0 --replicates 1
python -m explanations.build import explanations/exchange/c-selected-v1 RESPONSE.json
```

Return new answers under `exchange/c-selected-v1/returned/C/` using matching response templates, or paste them into the chat. Each prompt is about 89–100 thousand characters including the full transcript, not a token estimate. Check model input/output capacity; a response must cover all target keys. Start with one request before running all eight. No model calls have been made.

The current pairwise judge exporter requires two arms; it cannot certify this C-only run. Quality review and release approval remain outstanding. The old pairwise benchmark results are not transferable proof for these revised prompts.

## Archived experiments

The previous A/B/C experiment and its responses are in `archive/experiments/`. Its original plan and documentation are in `archive/docs/`; A/B prompt templates are in `archive/prompts/`. See `archive/README.md` for the complete inventory. Archived experiment files remain private and ignored by Git. Their contents and request IDs have not been rewritten.

The optional A/B exporter reads its templates from the archive so existing tests and reproduction commands continue to work. Current C generation reads `prompts/C.template.md`. To reproduce comparisons, explicitly use `--arm all` with a new run directory; do not export into the immutable archive.

## Return and judge contracts

Each populated prompt includes its request ID and target line keys. Return `request_id` and a `lines` object. Every target has a nonempty `what` array, `lecture` array, and `support_state`. Empty lecture arrays use `code_only`. A populated lecture bullet requires `text`, `caption_ids`, `t`, and `quote`. Add optional `execution` metadata for actual model/settings/usage, with null for unknown fields.

Import archives the raw response and reports structural errors. Different valid responses cannot overwrite a request. Return independent repeated generations under the exported replicate request IDs. Malformed JSON is archived as a failed attempt. The raw-response archive and validation results remain separate from validated results.

Judge export supports incremental results. For each available pair it creates both randomized and reversed presentations. Send only the judge prompt text to the independent judge. Keep its mapping manifest private from the judge. The judge returns the case ID, X/Y scores for every target, a winner, rationale, and critical errors. Copy outputs into `judge/returned/` and import them. Unknown captions, invalid scores, altered prompts, and stale generator results are rejected.

The report gives coverage, code-only rates, attempt/repair diagnostics, B-only window agreement, paired preferences, and group-level bootstrap intervals. `inconclusive_pending_review` is intentional. Model settings, human calibration, judge order consistency, actual cost, and critical errors still need review. A bootstrap interval from one lecture is not evidence of generalization to all lectures.

## Publication gate

A pilot has incomplete lecture coverage and cannot be bundled. After choosing an arm, export an all-group run and return its results. A reviewed `decision.json` in that run must identify:

- `status` = `approved`, selected `arm`, exact `plan_hash` and `manifest_hash`.
- `reviewer`, `rationale`, `private_demo` = true.
- `report_hash` matching the current report JSON fingerprint.
- `quality_review` = `passed`, `human_calibration_complete` = true, `unresolved_critical_errors` = 0.
- `cost_review` = `approved` or `approved_external_ui_unknown` with an explanation in the rationale.
- `response_hashes` for the selected arm's replicate-zero results, obtainable from `status`.

This is an explicit human approval record, not an automatic quality certificate. It must be supported by the experiment and independent judge results. At least one imported judge comparison is required, and all generation results are revalidated. The importer does not infer semantic truth from existing quotation text.

```bash
python -m explanations.build bundle RUN --arm B --out explanations/output --private-demo
python extension/tools/build_data.py --explanations-dir explanations/output --private-demo
```

The builder verifies artifact/source identity and reviewed-decision metadata. Keep course transcripts and bundles private. The acknowledgement flag does not grant redistribution rights.

## Chrome behavior

Reload the unpacked extension and the lecture page after changes. Valid bundled results take precedence over credentials. Results display code bullets, lecture claims/quotes, and AI-generated/unreviewed labels. Evidence links seek to the cited caption, while the main timestamp link uses the existing alignment.

The whole live source must match the recorded source before exact-line explanations are displayed. Changed/unverified source produces a clear message. Timestamp navigation retains existing LCS behavior. No bundle produces a pending message. Optional live fallback is off by default and may incur API charges if explicitly enabled in Settings.

## Tests

```bash
python -m pytest explanations/tests alignment/tests -q
node extension/tests/background.test.cjs
node extension/tests/content.test.cjs
```

Tests use fixtures and fake external responses, with no paid calls. Browser rendering is exercised through a lightweight DOM harness. Chrome visual verification is still a separate final check.

## Authorized unreviewed private preview

The user authorized a local unreviewed preview on 2026-11-12. This does not assert that quality review, independent judging, human calibration, or cost review passed. The strict reviewed-release path is unchanged.

```bash
python -m explanations.build bundle explanations/exchange/c-selected-v1 --arm C --out explanations/output --private-demo --unreviewed-preview --authorization 'User explicitly authorized: Proceed with the unreviewed private preview.'
```

This writes `preview-authorization.json` with exact input hashes and incomplete-review status, and a bundle with `publication_mode=unreviewed_private_preview`. Every line remains `review_status=unreviewed`. Full coverage and structural/citation validation are still required. The extension builder requires an additional `allow_unreviewed_preview=True` opt-in (CLI `--allow-unreviewed-preview`) to attach this artifact.

The local RL data now references `extension/data/explanations/reinforcement_learning.json`. Only that lecture was attached through `attach_explanations`; existing alignments and the lecture index were preserved. Generated explanation sidecars are ignored by Git. Reload the unpacked extension and refresh the lecture page to load the new bundle. Live API fallback remains disabled by default. If live source differs from the recorded source, explanations are withheld by the existing identity check.
