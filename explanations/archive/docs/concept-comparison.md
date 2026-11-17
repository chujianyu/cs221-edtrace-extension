# Deferred Concept-first comparison

The user authorized execution after both methods returned complete responses.
Existing explanations and prior reports are preserved.

## Arms

- Revised C: full transcript, Concept summary first, Function/Outcome after it.
- Fact-guided: identical output instructions and code context; existing source-only
  Qwen selections supply lecture facts and their original caption spans instead of
  the full transcript. This exporter consumes frozen selections; it does not call Qwen.

Use the same generation model/settings and all target lines in both arms. The
fact-guided arm has a smaller evidence set and may omit useful lecture material.

## Future commands (not executed)

Export a fresh pair using the existing frozen source-only selections:

```sh
python -m explanations.compare_concept export --directory explanations/exchange/concept-comparison-v1 --selection-references explanations/output/atomic-rl-v3
```

Run each exported prompt externally and save its returned JSON. Import returns
using the existing importer, separately for each arm:

```sh
python -m explanations.build import explanations/exchange/concept-comparison-v1/C PATH_TO_C_RETURN.json
python -m explanations.build import explanations/exchange/concept-comparison-v1/fact_guided PATH_TO_FACT_GUIDED_RETURN.json
```

Both directories internally use the existing C response schema and arm identifier;
the comparison manifest distinguishes their experimental methods.

Before evaluation, independently freeze a complete source-only reference inventory
and per-line references for the same source/transcript, without candidate returns or
generation selections as input. Do not reuse the selection references as the scoring
reference. A different artifact hash is enforced, but independence still depends on
how the references were constructed; copying or relabeling them does not establish it.

```sh
python -m explanations.compare_concept evaluate --directory explanations/exchange/concept-comparison-v1 --evaluation-references PATH_TO_INDEPENDENT_REFERENCES --out explanations/output/concept-comparison-v1
```

The evaluator checks both complete, validated return sets before loading any model.
Missing returns, old C prompts, incomplete coverage, or source mismatches stop the
run. There is no watcher or automatic scheduled evaluation.

## Claim routing and metrics

Qwen splits one bullet at a time. Python attaches the line/bullet identity; Qwen
never generates these indices. Invalid claim lists fail rather than silently use
the sentence splitter. Schema validation does not prove every assertion survived.

Concept bullets are transcript claims regardless of their position, not code claims.
Function/Outcome and other non-Concept `what` bullets are code claims. All separate `lecture` claims are also evaluated, whether or not Concept exists.
Repeated assertions count as emitted claim units, preserving complete output coverage.

- Code-fact recall: joined code claims entail each independently frozen code fact.
- Unsupported code-claim rate: fraction of code claims with reference-fact support
  below 0.5; unknown is not false, and this is not verification against raw code.
- Lecture-fact recall: joined Concept claims entail each relevant lecture reference.
- Lecture attribution precision: each Concept claim takes its maximum entailment
  score over valid quotes cited on the same line; no valid quote scores zero. With
  no Concept, each lecture claim uses only its own original bullet's quote.
- Evidence retrieval recall: required reference caption spans available in each
  generation request, including the reduced fact-guided evidence set.
- Token efficiency: reconstructed generation prompt/response tokens per target
  using the same Qwen tokenizer. Evaluation and selection overhead are excluded;
  report those separately for an end-to-end cost comparison. These are not bills.

Automatic semantic scores are uncalibrated proxies. Qwen extraction can still omit
or invent claims, and facts may be incomplete. Per-line records and model-call
caches preserve the evidence needed to inspect failures.

Tests are provided in `explanations/tests/test_compare_concept.py`; the user later
authorized running the completed comparison and associated checks.
