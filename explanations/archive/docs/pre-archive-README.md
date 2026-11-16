# Offline lecture explanations

## Current selected workflow: C

The user selected C on 2026-11-12; this is a workflow choice, not proof that C won the benchmark. Open `exchange/c-selected-v1/START_HERE.md`. The new complete RL export has **8 C prompts covering all 559 visible nonblank lines** (49–84 targets per group), with one generation per group. Existing `exchange/runs/` artifacts and judgments are preserved as the earlier experiment. Their group IDs are different: never mix their answers with the new requests.

Every target returns the existing `what`, `lecture`, and `support_state` schema. `what` contains labeled Function, optional Concept, and Outcome bullets: what the code does, the precise concept it illustrates when applicable, and the expected result/state change/display plus its interpretation. Numerical outcomes require actual evidence; comments and definitions must not be described as executing their bodies. Lecture claims still require complete supporting quotes. The extension can render these strings without a schema change.

Grouping now uses deterministic dynamic programming over contiguous top-level AST units, targeting eight balanced groups while keeping definitions intact and preferring introduction/review boundaries. For files with fewer than eight units, fewer groups are possible; a large indivisible definition can create an oversized group. The selector includes locally inherited methods where resolvable. Dynamic dispatch and external implementations remain limited. Execution visits stay in local prepared data, but are no longer pasted into generation requests.

```bash
python -m explanations.build export --run explanations/exchange/another-c-run --arm C --groups 0 --replicates 1
python -m explanations.build import explanations/exchange/c-selected-v1 RESPONSE.json
```

Return new answers under `exchange/c-selected-v1/returned/C/` using matching response templates, or paste them into the chat. Each prompt is about 89–100 thousand characters including the full transcript, not a token estimate. Check model input/output capacity; a response must cover all target keys. Start with one request before running all eight. No model calls have been made.

The current pairwise judge exporter requires two arms; it cannot certify this C-only run. Quality review and release approval remain outstanding. The old pairwise benchmark results are not transferable proof for these revised prompts.

## Earlier experiment (preserved)

This implementation exports A_adapted/B/C prompts and imports results without making model/API calls. All three arms receive the same deterministic relevant-code context and target groups; the full Python file is not embedded in prompts. B versus C tests the timing hint. Source/caption processing uses the existing alignment helpers. Games is reserved for a later frozen holdout run.

## Start here

The current private pilot is `exchange/runs/`. Open its `START_HERE.md` for the first prompts and exact return paths. There are 15 sampled AST groups, 147 target lines, three arms, and two replicates (90 requests). Generated transcripts/prompts and returns are ignored by Git.

Use Python 3.12 with `alignment/requirements.txt` installed. The current machine has a temporary environment at `/private/tmp/cs221-extension-py312/bin/python`. It can disappear, so create a project environment when needed.

```bash
python -m explanations.build export --run explanations/exchange/runs/new-run --groups 15 --replicates 2
python -m explanations.build import explanations/exchange/runs RESPONSE.json
python -m explanations.build status explanations/exchange/runs
python -m explanations.build judge-export explanations/exchange/runs
python -m explanations.build judge-import explanations/exchange/runs JUDGMENT.json
python -m explanations.build report explanations/exchange/runs
```

`--groups 0` exports all visible nonblank source lines. `--allow-holdout` is required to export games. Do not use it until the development settings are chosen. Exported runs are immutable. Use a new run directory for changed code, settings, prompts, samples, or generation replicates.

## Code grouping and context

The earlier frozen experiment used Python AST rules, with no model calls. Short functions/classes stay together; long scopes are split between direct statements using a soft limit of 24 visible nonblank targets. Loops, branches, and multiline statements stay intact. Separate scopes are not joined across intervening targets. That experiment had 53 groups covering all 559 target lines exactly once. These IDs belong only to the earlier run; new C answers use c-selected-v1 IDs.

For each group, include its enclosing function, class header/attributes, and named imports/definitions found by two static dependency hops. Resolve `self.method` within its class. Large dependency bodies (over 40 lines, or exceeding a soft 240-line context budget) contribute signatures with explicit omission metadata. Target enclosing functions are retained even over the budget. This is conservative static context selection, not a proof that every runtime dependency is found; dynamic dispatch, external library bodies, and deeper dependencies may be absent. Do not infer missing implementations.

`shared/code_context/<group>.json` records exact included line numbers, reasons, and omitted bodies. Generator and judge prompts use this frozen context. `shared/source.txt` and `prepared.json` retain the full file locally for provenance, source matching, and rebuilding; they are not instructions to paste the full file into the model. All A/B/C prompts use identical code context. Group-specific prefixes change caching behavior; actual cache savings must be measured.

The current pilot has 90 prompts with 3–162 source-context lines per group. Review `GROUP_REVIEW.md` for group coherence and the context JSON for omissions. These groups use structural rules, not semantic topic recognition.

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
