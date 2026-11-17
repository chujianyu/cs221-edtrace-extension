# Lecture explanation pipeline — five steps to delivery

> Update 2026-11-12: C selected by the user. New C-only full-lecture export: `explanations/exchange/c-selected-v1/`. Eight larger structural groups cover 559 RL targets. Per-line explanations now request function, optional exact concept, and expected outcome with interpretation. The original experiment below remains historical; see explanations/README.md for current instructions. Selection is not benchmark certification.

**Goal — turn the lecture’s Python code and timestamped speech into cached, evidence-backed explanations indexed by source line.**

**First delivery works without API access.** Export self-contained prompts, run them externally, and import returned JSON. The same prepared requests can later run through an API adapter. No learned mapping or transcript summarization is required for this experiment.

## Design decisions after review

- All three arms receive identical full lecture source, supporting trace context, target group, schema, and bullet instructions. Only transcript evidence and the timestamp hint vary.
- **B versus C is the primary comparison** for the effect of timestamp hints. **A_adapted versus B is secondary** and measures the effect of restricting available speech to timestamp windows.
- A_adapted is a controlled local-window baseline. The existing extension's prose prompt is a separate historical diagnostic, A_legacy, excluded from the three-arm decision.
- Structural validity confirms that a quotation exists. A separate judge checks whether it supports the claim and concerns the specific line.
- Small samples can yield an inconclusive result. Automatic checks and sampled judging do not certify every explanation as correct.
- Course methods already used here include HMM/Viterbi alignment, LCS dynamic programming, and memoization. Their presence is engineering context. The research question is whether timestamp hints improve grounded explanation generation.

## 1. Prepare and freeze groups, identities, and windows

**Inputs**

- `alignment/data/<lecture>/trace.json` — recorded Python source, steps, full stacks, environments, renderings, hidden-line table.
- `alignment/data/<lecture>/transcript.txt` — original captions.
- Existing `alignment/align.py` default predictions.
- `alignment/experiments/proposals/<lecture>.json` — optional diagnostic reference only.

**Outputs to create**

- `explanations/.cache/<lecture>/prepared.json` — source, captions, groups, execution visits, windows, and content hashes.
- `explanations/config.json` — preparation settings and recording relationships.
- `explanations/experiments/plan.json` — sample IDs, split, settings, costs, decision rules, and plan hash frozen before generation.

**Function and reuse**

Implement `prepare_lecture(lecture, config)` in `explanations/prepare.py`. Reuse `align.load_transcript()`, `parse_time()`, and `build_output()`. Load raw trace JSON once in a shared preparation adapter and derive full-stack context and canonical line records from it. Use the existing aligner to obtain baseline timestamps rather than introducing a second alignment algorithm.

Group statements with Python AST structure. The implemented grouping keeps short functions/classes together and uses a soft 24-target limit for longer scopes, preserving direct compound statements. Deterministic context selection follows scoped definitions/imports for two hops, retains enclosing functions, and explicitly marks large omitted helper bodies. See `explanations/README.md` for precise limits. A group should implement one operation, maintain local control-flow context, and have enough definitions to explain its targets. Split at statement boundaries when a group crosses a function/section boundary, contains unrelated operations, or exceeds output capacity. Record the reason for each boundary. Freeze groups identically across arms. Inspect approximately five initial groups before freezing the sample.

**Identity and coverage**

Canonical identity is `(lecture, source SHA-256, path, 1-based line number)`. Proposal keys refer to 0-based trace steps. Validate each join against the recorded line text using the same outer-whitespace normalization as the trace. Preserve all visits with their step IDs. Give every arm identical observed-value context, explicitly labeled by visit. Explanations describe the general operation and qualify visit-specific examples. Do not claim an observed value came from the first visit unless the trace proves it.

Targets are nonblank visible source lines, including unvisited statements and multiline continuations. Hidden lines remain context and are an optional separately reported audit stratum. Reconcile all nonblank lines into visible targets and hidden context. Reconcile target lines separately into visited/direct-anchor, visited/inherited-anchor, and unvisited categories. Each target has exactly one primary group and one required output.

**Authoritative timing reference**

Use the current default `align.build_output(..., desc_hide=True)` as the frozen reference, recording code/input hashes. A direct anchor is a visited source line's predicted first-visit time. The reference window is that time minus 20 seconds through plus 90 seconds, inclusive, clipped to available captions. Its purpose is controlled evidence restriction and diagnostics. Later-visit speech outside it is legitimate disagreement.

For unmatched lines, use the union of the directly anchored lines' windows in their group. Keep disjoint intervals rather than filling their gaps. Cap unique caption text at 6,000 characters, retaining captions nearest an anchor with deterministic timestamp tie-breaking. Record truncation and the retained intervals. If there are no anchors, A_adapted has no speech and C has no hint. Report these cases separately. C receives the exact caption-ID set available to A as its hint.

The proposals and earlier Viterbi predictions stay diagnostic references. They do not silently replace the frozen source. Existing labels have AI provenance. The timing model has been explored on existing lectures, so this study evaluates explanation behavior conditional on that reference, rather than claiming fresh timestamp accuracy.

Backpropagation and linear regression share a recording. Verify that the split transcripts concatenate to the combined `(timestamp, text)` sequence with exact equality after parser whitespace normalization. Keep them in the same split. Use reinforcement learning for development and games for the final run-once recording, subject to source/transcript overlap checks. Flag common boilerplate separately from duplicated substantive passages before freezing the holdout.

**Check** — joins, target reconciliation, group boundaries, visit provenance, missing anchors, window caps, and shared-recording identity.

## 2. Export self-contained prompts for external execution

**Inputs** — `prepared.json`, frozen `plan.json`, and the arm templates in `explanations/prompts/`.

**Outputs to create**

```text
explanations/exchange/runs/
  manifest.json
  shared/source.txt
  shared/transcript.txt
  prompts/A_adapted/<group_id>.txt
  prompts/B/<group_id>.txt
  prompts/C/<group_id>.txt
  returned/A_adapted/<group_id>.json
  returned/B/<group_id>.json
  returned/C/<group_id>.json
  raw/                            preserved original returned text
  validated/                      importer output
```

Implement `export_run(prepared, plan, output_dir)` in `explanations/export.py`. Every exported prompt contains selected, source-numbered relevant code, target lines, allowed evidence, instructions, request ID, and exact return schema. Shared files are retained once for provenance, while exported prompts remain self-contained for copy/paste. Reject unresolved template placeholders.

| Arm | Shared code inputs | Transcript input | Comparison |
|---|---|---|---|
| A_adapted | Deterministic relevant source context, target AST group, identical supporting trace context | Frozen window captions only | Local restriction versus B |
| B | Identical | Full original transcript, no line-to-time hints | Full-evidence baseline |
| C | Identical | Full original transcript plus tentative window hint | Hint effect versus B |

Caption timestamps remain in B because citations need recording times. B excludes predicted alignments, reference-window tags, and proposal confidence. C's fixed hint is “These captions are a tentative timing hint. Check the whole transcript and cite outside the hint whenever the evidence warrants it.”

Keep generator model snapshot, temperature, top_p, seed where supported, schema, and output limits identical. An external UI may not expose those settings. Record unknown values honestly and label such runs exploratory. Use a fresh conversation for each request to prevent cross-arm leakage. Do not reveal other arms' outputs to the generator.

Measure context size before export. If full input exceeds the selected model's capacity, mark that configuration infeasible. Do not truncate B/C's transcript. Oversized output groups are split structurally for all arms before sampling. Code context is group-specific; do not assume cross-group prefix cache hits. Measure actual cache usage. No whole Python file is embedded in generator or judge prompts.

**Baseline reuse** — use the existing window behavior and `background.js` prompt as references. A_adapted uses the new shared schema instructions. For A_legacy, a separate Node harness can run the existing `buildPrompt()`/SYSTEM behavior per line with the same generator, then collect results by group. Judge legacy correctness, specificity, and completeness only. Citation criteria are unavailable, and legacy prose is excluded from pairwise headline tests.

**Already saved** — `explanations/prompts/{A_adapted,B,C}.template.md` provide the prompt skeletons. `explanations/exchange/README.md` and `return-example.json` document the return contract. Actual populated group prompts require the preparation/export implementation described here.

**Check** — identical code/schema across arms, B contains no hints, C differs from B only by the hint, deterministic IDs, and no truncated inputs or unresolved placeholders.

## 3. Import and validate per-line outputs

**Input files** — returned JSON plus exact exported manifest/request files. API generation can later feed the same importer.

**Output files** — archived raw responses, validation reports, normalized per-arm results, and failed-request records.

Implement `import_response(path, manifest)` in `explanations/import_outputs.py` and checks in `explanations/validate.py`. The generator returns one record per target line with a nonempty `what` array. A short primary bullet is expected, with extra bullets only when needed. `lecture` may be empty and is explicitly encouraged when no relevant speech is identified. The prompt requires a `code_only` state when `lecture` is empty.

```json
{
  "request_id": "run001.B.cg001.r0",
  "lines": {
    "reinforcement_learning.py:595": {
      "what": ["Explain this exact line from its code and context."],
      "lecture": [],
      "support_state": "code_only"
    }
  }
}
```

A nonempty `lecture` item has `text`, `caption_ids`, `t`, and `quote`. `support_state` then equals `lecture_supported`. This is a generator assertion pending independent assessment. Importer derives separate `search_basis` and `citation_scope` from actual request/citations, avoiding a tag with different meanings across arms.

Require existing, consecutive caption IDs in transcript order for multi-caption quotes. A quote must match a contiguous span in the original caption or the captions joined by single spaces. Normalize whitespace only. Preserve case, punctuation, numbers, and ASR wording. Require at least three words unless the entire cited caption is shorter. Validate `t` against the first cited caption's start. A citations must belong to A's supplied captions. Judge evidence must concern the target line, beyond merely matching the transcript.

Record coverage and citation validity on **raw first-pass output** and after repair. Count missing targets, invented IDs, unrelated context-line outputs, empty `what`, and failures by arm. Truncation is a failed attempt. Preserve failures in intention-to-evaluate results and also report comparisons on surviving groups. Repairs retain separate request IDs, prompts, costs, and statuses.

**Caching** — implement canonical fingerprints and atomic writes in `explanations/store.py`. Key requests by upstream prepared hash, actual system/user prompt hashes, grouping/config/plan hashes, schema-content hash, provider/model snapshot, temperature, top_p, seed, output limit, and replicate index. Revalidation uses validator/tagger code versions. Raw responses remain immutable. Repair requests include their prompt and parent response hash. Revalidate at publication even when generation results are reused. Redact credentials from logs and artifacts.

**Check** — fake-provider end-to-end runs, partial failures, strict quote validation, code-only records, invalid A citations, exact target reconciliation, and upstream cache invalidation.

## 4. Evaluate with a blind judge and allow inconclusive outcomes

**Inputs** — frozen relevant code context/full transcript, normalized arm outputs, and frozen experiment plan.

**Outputs** — `explanations/experiments/results/<run_id>.json`, decision record, and a short experiment log.

`run_id` identifies a frozen plan plus a recorded execution run. Results include plan/request hashes, generator and judge snapshots/settings, judge prompt hash, randomization seed, permutation, replicate index, and raw attempt IDs.

**Sample and replication** — start with about 15 development groups, roughly 40–60 visible target lines, stratified by group type and anchor/visit status. This is a feasibility pilot. Run two generator replicates for all sampled groups when possible. Repeat judge comparisons with reversed answer order. API-free runs with missing settings or a single replicate remain exploratory. Keep the games recording untouched until final settings are selected.

**Judge** — use a different model family when available, fixed across arms. Supply the frozen relevant code context (including omission metadata), full transcript, target IDs, and only normalized bullet content/citations. Remove arm labels, provenance tags, windows, model names, and generation metadata. Randomize order and use the same presentation format. Record output length and check verbosity/position bias. Verify judge citation IDs and quotes before scoring omissions.

Score 1–5 for code correctness, faithfulness to cited speech, relevance of the cited speech to this exact line, line specificity, and completeness against the full transcript. Anchors are 1 for serious error/mostly absent, 3 for mixed with meaningful defects, and 5 for correct and complete. Empty lecture output has no claim-level faithfulness score. Score abstention appropriateness and completeness instead. Report citation rates and spurious attribution on unvisited, unmatched, and optional hidden-line strata.

Use full-transcript completeness consistently because recovering omitted speech is part of the intended benefit. Also report completeness within A's available evidence to distinguish generation quality from limited access. Report group-level rates of supported and relevant lecture claims, appropriate code-only answers, missed relevant speech, and failures so abstention cannot improve the gate simply by dropping difficult lines.

Primary analysis is paired B–C quality and preference. Secondary analysis is A_adapted–B. A–C is supporting analysis. All pairs are evaluated, even if B fails. Aggregate lines within groups and use paired group bootstrap intervals, retaining replicate pairing. Intervals describe sampled groups, not population generalization from one recording.

A provisional non-inferiority margin is 0.3 points on the five-point scale. Validate this margin on a small human-scored rubric set and freeze it before scoring experimental outputs. Include low-scoring, code-only, and critical-error examples in approximately ten human-reviewed cases, record reviewer/date/disagreements, and revise the judge if it misses errors. Check answer-order consistency and arm-guessing behavior separately. If review or judge reliability checks are unavailable, label conclusions provisional.

**Decision gate**

A candidate must have a lower 95% paired interval bound above −0.3 versus A on correctness, faithfulness/relevance where applicable, specificity, and completeness, with supported-answer coverage and appropriate abstention reported on the full target set. Require no known critical errors left unresolved. Critical errors include incorrect code behavior, invented runtime values, a quote falsely attributed to a line, or a citation that does not entail the claimed lecture point. Comparable samples too small to evaluate an axis yield an inconclusive result.

Evaluate B and C independently against A, then use the primary B–C comparison to choose between qualifying candidates. Cost is a gate as well as a tiebreaker. Freeze the maximum acceptable per-lecture cost before running. The suggested initial ceiling is twice A's total measured cost, subject to user preference. Missing price/token data makes cost qualification unresolved. Quality-qualified but expensive configurations can remain experimental. If neither qualifies, retain A provisionally or collect more data. A failing correctness checks is not automatically releasable.

**Window diagnostics** — only B gives independent window agreement. Count unique `(line, caption)` citations inside the frozen reference window, with unmatched/group-window cases separate. Empty citation sets have undefined agreement. Low agreement flags inspection. Compare B versus A on outside-window cases, but do not infer causality from preferences alone. For A and C, have the judge identify omitted relevant points without seeing windows, then classify verified omission citations by window membership afterward.

**Cost** — report calls, retries, input/cached/output tokens, observed latency, and dated pricing if known. External UI runs may provide only calls and elapsed time. Store unavailable counters as null. Identifier overlap is a gaming-prone diagnostic and remains separate from quality metrics.

## 5. Publish validated bundles and monitor later lectures

**Inputs** — selected outputs, frozen plan, validation report, and decision record.

**Outputs** — `extension/data/explanations/<lecture>.json` plus an optional reference in the existing lecture data.

Modify `extension/tools/build_data.py` to export only the arm/artifact authorized by the decision record. Verify plan hash, source/transcript hashes, artifact ID, schema version, 100% completed target coverage, and zero invalid citations after revalidation. Require resolved known critical errors and a recorded quality/cost decision. Exploratory outputs may be inspected locally but do not count as a passed experiment.

Each bundle carries schema version, plan/artifact/source hashes, arm, group/context hashes, and numeric-string line keys. Each line retains group ID, visited/anchor status, hidden flag, support state, `what`, `lecture` with quote/caption/timestamp, and `review_status` (`unreviewed`, `judge_reviewed`, or `human_reviewed`). Show AI-generated status in the UI and make review status inspectable. Most lines remain unreviewed, even when sampled lecture checks pass.

Reuse `lectureData()` in `background.js`, adding lazy per-lecture bundle loading and caching. Bundled valid output takes precedence over any API key. Preserve optional live prose as a visibly labeled separate response shape, disabled by default. Reject unknown bundle versions. In `content.js`, render bullets and quotes with `textContent`, never HTML. Use a per-click request ID, stale-response suppression, and cancellation for optional live calls. That UI request ID is distinct from saved generation request IDs.

The main video button uses the existing alignment time and says so. Each cited lecture bullet may link to its own caption time. Empty lecture output reads “No lecture discussion identified,” or “No discussion found in the searched section” for A.

**Source identity** — initial implementation serves exact-line explanations only when the full live source hash matches the recorded source. On mismatch or fetch failure, show a clear stale/unverified state and allow explicitly labeled historical viewing with its original quotes. A later reuse optimization may validate entire group and dependency-context hashes using an equivalent runtime representation. LCS line matches alone never certify explanation identity. Keep existing LCS mapping for timestamp navigation with its warnings.

Before bundling transcript-derived quotes, require `--private-demo` for the current workflow and document that it restricts intended distribution. Wider distribution requires a recorded course-material permission review. The flag itself does not establish legal permission.

**Scale-up** — after the held-out run, evaluate approximately five groups per new lecture with automatic structural checks on every target. Suggested drift triggers are any invalid citation or missing target, any detected critical error, or a sampled quality decrease exceeding the frozen 0.3 margin. These are operational flags, not reliable error-rate bounds. B window agreement is monitored only for B outputs or separately costed B probes. Flag lectures for targeted investigation and retain unreviewed labels. Do not claim all 20 lectures have been quality-certified.

## Files and implementation order

1. Add `prepare.py`, `config.json`, and preparation fixtures.
2. Add `export.py`, frozen plan, shared prompt instructions, and exact external-return schemas. Export the first small group in all three arms for inspection before the full pilot.
3. Add `import_outputs.py`, `validate.py`, and `store.py`. Use a fake provider and manually returned files first.
4. Add experiment judging/export/import and decision tests, including ties, inconclusive intervals, C evaluated after B fails, shuffled payloads, and reverse-order checks.
5. Integrate `build_data.py`, `background.js`, `content.js`, and settings. Test markup, rapid clicks, stale sources, and unknown versions. Run `python -m pytest alignment/tests -q`, which uses `alignment/tests/thresholds.json`, plus explanation and extension tests.

Existing fallback distinction remains important when testing backward compatibility. `align.py --no-desc-hide` selects original Viterbi. The extension builder's equivalent flag selects an HMM without descriptions/hidden-step skipping. Replacing one with the other changes generated timestamps and invalidates the baseline comparison.

API access is optional for preparation, exporting, importing, and structural validation. Automated generation and judging adapters can be added after their credentials and model choices become available.
