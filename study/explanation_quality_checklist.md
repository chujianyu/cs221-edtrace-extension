# Explanation quality checklist

## Evaluation question

Does the explanation help a CS221 student understand the clicked lecture-note line without adding unsupported claims?

Score the explanation that the student actually sees. Use the clicked line, surrounding source, rendered slide text, and supplied transcript excerpt as evidence. Do not reward outside knowledge that is absent from those materials.

## Before scoring

Confirm all of the following:

- The explanation is present and complete.
- The explanation comes from the frozen version recorded in the score sheet.
- The clicked lecture and line match the explanation.
- The evidence packet contains the same transcript window and note context used by the product.

If any item fails, do not assign quality scores. Record `not_scorable` in `primary_failure` and explain why in `notes`.

## Scored dimensions

### 1. Faithfulness (0–2)

- **2:** Every material claim is supported by the clicked line, surrounding notes, slide text, or transcript. Any uncertainty is stated accurately.
- **1:** The main explanation is correct, but there is a minor imprecision, omission, or weakly supported detail that does not change the student's understanding.
- **0:** A central claim is contradicted by the evidence, invented, or materially misleading.

### 2. Line relevance (0–2)

- **2:** Directly explains what the clicked line does or says and connects it to the immediate lecture context.
- **1:** Discusses the right topic but only partially explains the clicked line, or spends substantial space on nearby material.
- **0:** Explains a different line/topic or is too generic to answer why this line is present.

### 3. Pedagogical value (0–2)

- **2:** Explains both what the line means and why it matters at this point in the lecture, using language appropriate for a CS221 student.
- **1:** Gives a correct paraphrase or partial intuition but does not make the significance clear.
- **0:** Merely repeats the line, adds no useful understanding, or makes the concept harder to understand.

### 4. Clarity and concision (0–2)

- **2:** Clear, well organized, and concise; unfamiliar notation or terminology is explained when needed.
- **1:** Understandable but contains avoidable jargon, repetition, an awkward sentence, or unnecessary length.
- **0:** Confusing, internally inconsistent, or difficult to follow.

## Unsupported-claim severity

Record one value:

- **none:** No unsupported factual or causal claim.
- **minor:** A peripheral unsupported detail that does not change the main interpretation.
- **major:** An unsupported or false claim that could change the student's understanding of the concept or code.

Do not treat a clearly labeled uncertainty or a reasonable paraphrase of the evidence as unsupported.

## Context quality (diagnostic, not part of the explanation score)

This field separates explanation failures from timestamp/alignment failures.

- **2:** The transcript excerpt clearly discusses the clicked line or its immediate concept.
- **1:** The excerpt is related but incomplete, indirect, or mixed with a tangent.
- **0:** The excerpt is unrelated, badly misaligned, or contains too little evidence to ground the explanation.

An explanation can be useful when context quality is 0, but it must not claim that the professor said something unsupported by the excerpt.

## Pass rule

Mark `overall_pass_yes_no` as **yes** only when all conditions hold:

- Faithfulness is at least 1.
- Line relevance is at least 1.
- Total of the four scored dimensions is at least 6 out of 8.
- Unsupported-claim severity is not `major`.

Otherwise mark it **no**.

## Primary failure code

For failed or unscorable rows, choose one:

- `faithfulness`
- `line_relevance`
- `pedagogical_value`
- `clarity`
- `alignment_context`
- `source_ambiguity`
- `not_scorable`

Choose the earliest cause that would need to be fixed. For example, use `alignment_context` when the explanation is off-topic because the supplied transcript excerpt is from the wrong moment; do not label the same row only as a writing failure.

## Rater procedure

1. Read the clicked line and its surrounding source before reading the explanation.
2. Read the transcript excerpt and assign context quality.
3. Read the explanation once without editing it.
4. Assign the four dimension scores and unsupported-claim severity.
5. Apply the pass rule mechanically.
6. Write a brief note only when a score is below 2, a claim is unsupported, or the evidence is ambiguous.

Raters must not rewrite the explanation while scoring it. Suggested rewrites belong in a separate feedback field or follow-up document.

