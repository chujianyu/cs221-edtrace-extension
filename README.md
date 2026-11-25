# cs221-edtrace-extension
CS221 Edtrace Extension

## Components

- [`alignment/`](alignment/): offline pipeline that maps each EdTrace lecture line to the Panopto timestamp where it's explained (HMM / Viterbi alignment of the trace to the transcript). See its README for method, results and failure modes.
- [`explanations/`](explanations/): generates local explanations for all 21 lectures using full or Qwen-selected lecture context, code, and bounded textbook evidence. The pipeline repairs notes, evaluates complete outputs with sentence-level diagnostics, and installs source-matched extension bundles. See its [README](explanations/README.md) for inputs, outputs, setup requirements, and token accounting. Retired pipelines are preserved locally in the Git-ignored `explanations/archive/`.

## Explanation commands

Run from the repository root using the prepared local environments and model caches:

```sh
# Generate selected notes for all lectures, repair, evaluate, install, and package.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --all-lectures --source live --method qwen_selected --install-method qwen_selected

# Generate selected notes for one lecture (replace the lecture name as needed).
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture reinforcement_learning --source live --method qwen_selected --install-method qwen_selected

# Compare full and selected context on RL; install selected notes.
HF_HUB_OFFLINE=1 explanations/.cache/local-expert-venv/bin/python -m explanations.run_lectures --lecture reinforcement_learning --source live --method both --install-method qwen_selected
```

Each invocation uses a new output directory unless `--out PATH` is specified.
The final ZIP is at the batch output root; the unpacked `extension/` is updated too.
Current explanation inputs, model/environment caches and outputs are intentionally
not Git-ignored. Only retired material in `explanations/archive/` is ignored;
current artifact visibility does not stage or commit files.

Switch the saved RL method without generating notes again:

```sh
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --method full
explanations/.cache/local-expert-venv/bin/python -m explanations.switch_explanations --method selected
```

Reload the unpacked extension in Chrome, then reload the lecture page. Currently
RL has both saved methods; the other 20 lectures have selected notes only. Use
`--list` to see availability or `--lecture NAME` to choose another lecture.

## Next steps

- **Hallucination metric for AI-generated explanations:** how often an explanation states something false or unsupported by the notes and lecture. The current NLI scores don't measure this.
