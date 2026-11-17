# Complete RL comparison metric run

User authorized running all metrics for both completed explanation methods.

1. Validate all 16 imported returns, same source/transcript, 559 targets per arm.
2. Freeze fresh source-only transcript and per-line references, without supplying
   generated answers or generation guidance. Same extractor family means correlated
   errors remain possible; this is a fresh reference pass, not an unbiased gold set.
3. Qwen atomizes each bullet, preserving source provenance in Python. Batch/cache
   independent calls; Concept is routed to transcript scoring, remaining `what`
   bullets to code scoring. All separate lecture claims are included even when Concept is present.
4. Score and save all 559 lines per arm. Aggregate fact/claim micro scores over the
   entire lecture, alongside line macro scores and exact denominators.
5. Verify report reconstruction and publish concise side-by-side table with limits.

## Progress

- Preflight passed: C=559 and fact_guided=559, all 16 requests validated.
- Evaluator smoke/contract suites: 19 passed.
- Fresh reference run started; log `explanations/output/concept-reference-progress.log`.
- Ruling: use fresh source-only model extraction, retaining same model family and
  extraction schema, rather than relabeling the existing guidance as independent.
- Ruling: skip unused lecture-bullet atomization when Concept exists, because the
  specified metric scores the student-facing Concept summary and uses lecture quotes
  as evidence, not duplicate claim units. This saves inference without changing scores.
- Existing explanations, old evaluation artifacts, and alignment inputs remain unchanged.

- Review ruling: supersede the unused-lecture shortcut above. Complete-explanation metrics include all emitted Concept and lecture assertions, including repeats. Added regression for extra lecture content.
- Review fix: per-line cache identity now binds source/transcript and request hash/evidence IDs, preventing stale evidence recall across runs. Targeted tests: 21 passed.
- All explanation tests passed: 48 passed, 4 subtests. Snapshot saved under output/concept-comparison-v1/implementation.
- Reconstructed generation tokens: C308415 (551.7263/line); fact_guided176025 (314.8927/line), same tokenizer. Selection/evaluation overhead excluded.
- Qwen atomization retries invalid JSON/empty/overlength hypotheses up to three times using distinct cached prompts; no sentence-split fallback.
- Runtime ruling after review: full re-extraction repeated code facts never exposed to generation (185s/3 batches). Stopped that redundant stage, preserved inventory82 facts. Reuse original923 source-only code facts, checking source hashes and exact559targets; recompute ALL lecture relevance mappings with Qwen from fresh82-fact inventory. No old lecture IDs/mappings reused. Reviewer confirmed fairness of common unexposed code references.
- New reference output: output/concept-scoring-references-v1; local GPU session24328; log concept-lecture-selection-progress.log. Original slow run and cache preserved separately.
- Reference validation exposed Qwen extra targets and cross-line candidate IDs. Added isolated-target repair with the same per-line candidate sets; no unsupported IDs accepted. Regression test passes.
- Performance ruling: use the cached first batch answer, then directly repair invalid target selections in wider short-request batches; avoid two redundant whole-batch retries. Source-only nearby context is retained, and candidate lists/validation criteria are unchanged. Current session19553; previous attempts preserved in log/cache.
- Reference set complete559/559:923 unchanged unexposed source code facts;82 fresh lecture inventory facts;1032 selected line/fact instances.
- Both NLI controls behaved as expected (identity.993459;opposite.000044989), not an accuracy calibration.
- Atomic extraction initial batch24 averaged141input+42outputtokens/request; increased short-request GPU batch to96/prefill16 to reduce overhead, preserving prompts/cachekeys. Current scoring session30228; log concept-comparison-progress.log. Snapshot updated before line scoring.
- Continuous batching ruling: installed BatchGenerator.insert queues all requests; next() replenishes active slots. Switched short jobs to continuous queue96active/prefill16, avoiding fixed-batch long-tail idle time. Prompts, cachekeys, model, and scoring unchanged; saved responses retained. Session2457. Fresh review requested. Snapshot updated before any scored lines.
