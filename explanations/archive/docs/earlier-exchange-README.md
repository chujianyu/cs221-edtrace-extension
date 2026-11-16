# API-free prompt and response exchange

The templates in `../prompts/` are populated by the exporter. Current ready-to-copy prompts are under `runs/prompts/`. Start with `runs/START_HERE.md`; review groups in `runs/GROUP_REVIEW.md`.

## Where returned answers go

Save JSON to `explanations/exchange/runs/returned/<arm>/<group>.r<replicate>.json`. Use the matching skeleton in `runs/response-templates/` and preserve its exact request ID and target keys. The current run replaced the earlier small-group/full-source prompts; do not use earlier copied prompts or IDs.

Import with `python -m explanations.build import explanations/exchange/runs RESPONSE.json`. The importer archives the response and validates it against the frozen request. `return-example.json` is illustrative only, not a model result.

## Running prompts externally

1. Use a fresh conversation for each populated prompt. Keep the model and settings identical across arms.
2. Copy the entire exported prompt, including relevant source context, captions, target group, and request ID.
3. Save the exact returned JSON without Markdown fences. Keep every target line even when no lecture evidence was found.
4. Optionally add the `execution` metadata object from the example. Use null when the interface does not expose a setting or usage count. Do not estimate token counts or invent a model snapshot.
5. Keep original responses if any formatting repair is needed, and record repaired output separately.

## Return fields

- `request_id` identifies the exported request.
- `lines` maps the exact target `path:line` keys to results.
- `what` is always a nonempty array of code-explanation bullets.
- `lecture` may be empty. Each populated item requires `text`, `caption_ids`, `t`, and `quote`.
- `support_state` is `code_only` for an empty lecture array and `lecture_supported` otherwise. This is an assertion to evaluate, not verified correctness.

Example lecture item shape:

```json
{
  "text": "A claim about this exact line supported by the quoted speech.",
  "caption_ids": ["c0410"],
  "t": 1234.5,
  "quote": "Exact words copied from the supplied caption."
}
```

The example IDs, time, and quote above are illustrative. Use actual supplied captions. Quotes must match verbatim except whitespace normalization. If no relevant speech supports the line, return an empty lecture array.

Structural validation is implemented; semantic evaluation still requires actual model outputs and independent judgments.
