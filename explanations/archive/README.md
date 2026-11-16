# Archived explanation experiments

Archived on 2026-11-14 after confirmation of the C-only pipeline. These materials are preserved for provenance and reproduction, not current generation inputs (except the optional A/B templates).

| Location | Previous location | Purpose |
|---|---|---|
| `experiments/runs/` | `explanations/exchange/runs/` | Earlier A/B/C prompts, raw/validated responses, judgments, reports and prepared inputs |
| `experiments/returned/` | `explanations/exchange/returned/` | Earlier loose response inbox |
| `experiments/return-example.json` | `explanations/exchange/return-example.json` | Historical response example |
| `docs/2026-11-11-lecture-explanations.md` | `docs/superpowers/plans/2026-11-11-lecture-explanations.md` | Original five-step experiment/implementation plan |
| `docs/earlier-exchange-README.md` | `explanations/exchange/README.md` | Earlier exchange instructions |
| `docs/pre-archive-README.md` | Snapshot of `explanations/README.md` | Previous mixed current/historical guide |
| `prompts/A_adapted.template.md`, `prompts/B.template.md` | `explanations/prompts/` | Historical arms; exporter still supports explicit use |

Moved files were byte-verified. Frozen hashes and IDs remain unchanged. Paths mentioned inside archived historical documents describe their original layout; use the table above for their new locations. `experiments/` is Git-ignored because it contains private transcripts and outputs.

To inspect the old run, from the repository root:

```bash
python -m explanations.build status explanations/archive/experiments/runs
```

Current work stays in `explanations/exchange/c-selected-v1/`, `explanations/output/`, and the extension. Shared alignment resources, evaluation code, release checks, and regression tests stay in place because they serve other supported workflows.
