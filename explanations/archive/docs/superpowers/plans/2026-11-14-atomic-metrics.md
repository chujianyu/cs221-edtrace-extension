# Atomic Metrics Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Evaluate the existing 559 RL explanations with six automatic atomic-fact metrics and document actual results in LaTeX.

**Architecture:** Preserve frozen generation artifacts. Add a resumable local extraction/verification pipeline and independent pure metric aggregation. Save source-only references before loading candidate explanations into extraction prompts.

**Tech Stack:** Python 3.12, MLX-LM instruction model, Transformers NLI, named tokenizer, unittest, LaTeX.

**Spec:** docs/superpowers/atomic-metrics-design.md (local backend approved in chat).

## Global Constraints

- Preserve validated responses and bundles; Games remains untouched.
- Source-only references never consume candidate explanations or retrieved-only evidence.
- Empty eligible sets are N/A; failed stages mark reports incomplete.
- Historical billed usage is unknown; named-tokenizer text counts are estimates.
- Save hashes, exact model revisions, per-fact comparisons, and extraction failures.

## Review Focus

- Unsupported claims may be absent from a reference yet supported by raw code: verify source context directly.
- A missed output must count as zero recall rather than disappear from the denominator.
- A failed extractor must not masquerade as an empty eligible fact set.
- Group prompt tokens are counted once, not once per target line.
- Caption citations must be validated before attribution scores count.

### Task 1: Pure aggregation and provenance checks

Files: create `explanations/atomic_metrics.py`, `explanations/tests/test_atomic_metrics.py`.

- [ ] Write and run failing unittest cases for empty/missing scores, citation validity, grouped token accounting, failure status, and source identity.
- [ ] Implement `aggregate(records, token_counts, expected_ids)` and `citation_valid(item, captions)` with explicit denominators, macro/micro summaries, unsupported/contradicted/unknown counts.
- [ ] Run the tests and confirm they pass.

### Task 2: Local backend and resumable CLI

Files: create `explanations/atomic_backend.py`, `explanations/atomic_evaluate.py`, `explanations/requirements-metrics.txt`.

- [ ] Install isolated dependencies and download local models into private workspace cache.
- [ ] Implement source-only code/lecture fact extraction, candidate atomization, code-aware verification, NLI scoring, provenance checks, and content-addressed cache.
- [ ] Add `python -m explanations.atomic_evaluate RUN --out OUT` with smoke/limit controls, frozen reference artifacts, full target coverage, and named tokenizer accounting.
- [ ] Run a real positive/negative-control smoke sample; inspect failures before a full run.

### Task 3: Full evaluation and documentation

Files: modify `explanations/README.md`, `explanations/docs/atomic_metrics.tex`; generate private JSON/Markdown reports and PDF.

- [ ] Evaluate all 559 target lines, retain per-fact diagnostics and failures, and report progress.
- [ ] Run relevant explanation tests and an independent read-only review.
- [ ] Insert actual measurements and an automatically evaluated worked example into the paper; compile and visually inspect PDF.
- [ ] Display aggregate results and link report, TeX, and PDF, with material limitations.

Execution: native in the current chat under the user's approved implementation request. No commits or integration operations are required.
