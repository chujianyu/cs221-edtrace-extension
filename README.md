# cs221-edtrace-extension
CS221 Edtrace Extension

## Components

- [`alignment/`](alignment/): offline pipeline that maps each EdTrace lecture line to the Panopto timestamp where it's explained (HMM / Viterbi alignment of the trace to the transcript). See its README for method, results and failure modes.
- [`explanations/`](explanations/): generates transcript-grounded explanations for each source line, evaluates complete lecture outputs using atomic facts, and installs validated explanations into the extension. See its [README](explanations/README.md) for commands, inputs, and outputs; metric definitions and results are in its [LaTeX document](explanations/docs/atomic_metrics.tex). The [independent Qwen workflow](explanations/README.md#8-independent-qwen-generation) saves new pilot metrics separately and installs a complete precomputed RL bundle.

## Next steps

- **Hallucination metric for AI-generated explanations:** how often an explanation states something false or unsupported by the notes and lecture. The current NLI scores don't measure this.
