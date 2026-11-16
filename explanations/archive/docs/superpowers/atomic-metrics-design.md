# Atomic-fact evaluation design

## Scope and approval

The user selected six metrics and requested their implementation, application to
the saved reinforcement-learning explanations, and a concise LaTeX account with
real examples and appendix pseudocode. The backend choice below is proposed;
approval was requested in chat before implementation or model downloads.
The user approved local models and downloads in the subsequent chat reply.

## Inputs and outputs

Read the immutable `explanations/exchange/c-selected-v1` prepared artifact,
manifest, source context, prompts, and eight validated C responses. There are
559 target lines and 243 lecture bullets. No saved response contains execution
usage metadata. Preserve these inputs and the extension's explanation bundle.

Write separate, private evaluation artifacts: source-only reference facts,
response-derived atomic claims, semantic comparison records, model revisions,
configuration and input hashes, per-line metrics, and JSON/Markdown reports.
Create a concise TeX source and compiled PDF with formulas, actual line 538
and caption c0479 as a worked example, observed results, and pseudocode.

## Approaches

1. **Local learned evaluators (recommended).** Download a small instruction
   model for fact extraction and a pretrained NLI model for text entailment.
   Keep code and transcript inference local. This enables calculation now,
   but introduces model downloads, runtime cost, and imperfect automatic facts.
2. **External response exchange.** Export frozen source-only extraction and
   verification prompts, then import model responses through explicit schemas.
   This fits the existing workflow but cannot produce complete scores until
   responses return.
3. **Lexical matching alone (rejected).** Fast and dependency-light, but it
   cannot distinguish paraphrase from contradiction reliably enough for the
   requested semantic metrics. It must not be labeled entailment.

## Reference construction

Freeze the source-only extraction procedure before comparing outputs. Code
facts must concern the exact target line, using enclosing code and dependencies
to resolve semantics. Transcript facts must have original caption provenance
and an automatic line-relevance decision. The extractor never sees candidate
explanations when constructing references. Preserve uncertain/rejected facts
and report eligible-line and reference-fact counts.

Extract candidate code claims separately after references are frozen. A fixed
code-aware verifier checks candidate claims against source context; NLI over
source-derived natural-language facts is an explicitly limited fallback.

## Metric contracts

- Lecture attribution precision: mean entailment of each atomic lecture claim
  from its original quoted evidence. Invalid citation provenance scores zero.
  Empty lecture output gives an undefined precision, not perfect precision.
- Code-fact recall: mean semantic coverage of source-only code facts by the
  generated `what`; missing explanations score zero on eligible facts.
- Unsupported code-claim rate: proportion of atomic `what` claims not supported
  by the source-aware verification procedure. Report contradictions and
  uncertainty separately; absence from an incomplete reference is not proof
  of falsehood.
- Lecture-fact recall: mean coverage of source-only, line-relevant transcript
  facts by the generated `lecture`; empty output scores zero where facts exist.
- Evidence retrieval recall: proportion of reference lecture facts for which
  a supporting original passage was available in the request. In this C run,
  all captions were available: this is a full-context availability baseline,
  not evidence that a selective retriever works.
- Token efficiency: named-tokenizer counts for saved prompt and response text
  per target line, plus semantic coverage per thousand tokens. Historical
  billed usage and repairs remain unknown where no metadata was recorded.

Use explicit numerator/denominator counts, undefined values for empty eligible
sets, line-macro and fact-micro summaries, fixed thresholds, and sensitivity
results. Do not silently skip failed extraction or missing outputs. Separate
evaluation token use from explanation-generation token use.

## Integration and verification

Add commands alongside the existing export/import/report workflow. Persist
facts and comparison results with hashes for reproducible, resumable runs;
do not change old release gates or overwrite validated responses. Tests cover
denominators, missing data, invalid quotes, directional entailment, failed
extraction, source identity, partial run handling, token accounting, and a
negative example with negation or a changed update target. Render and inspect
the PDF before delivery. Games remains reserved and untouched.

## Limitations

All semantic conclusions are estimates from frozen models, not verified truth
or student learning outcomes. Automatic references can omit facts or attach
them to the wrong line. Record model identities and extraction failures; never
turn unknown results into zero-cost or perfect-quality claims.
