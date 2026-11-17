# CS221 Lecture Linker (prototype)

A Chrome extension for the CS221 lecture notes at `stanford-cs221.github.io/lectures/?trace=...`. Click any line number to open a card with:

- **When it's explained:** the moment in the lecture recording where the professor starts on that line, plus a **Watch from here** button that opens Panopto at that time.
- **An explanation** with Concept, Function, and Outcome bullets from the saved source/transcript-grounded output.
- **What he says at this moment:** the transcript right there, so you can check the explanation against it.

The viewer's own click behavior (jumping to that step) still works as before.

## Install (for a demo)

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose this `extension/` folder.
3. Open the extension's **Details → Extension options**, or use **Settings** at the bottom of any card. There:
   - install a private saved explanation bundle using the workflow below, or paste a Claude API key and enable live fallback; timestamps need no key;
   - check the Panopto session IDs. Only `reinforcement_learning` is filled in. You can paste the full Panopto URL; the ID is extracted automatically.
4. Go to https://stanford-cs221.github.io/lectures/?trace=reinforcement_learning and click a line number, for example 577.

## How it works

- **Timestamps** are computed offline by the recommended `alignment/` HMM with step descriptions, hidden-step filtering, and forward-backward decoding. Results are bundled in `data/<lecture>.json`; see [alignment](../alignment/README.md) for evaluation.
- **Live notes that changed after the lecture.** The extension fetches the viewer's own trace file, diffs its source against the source from lecture day (bundled), and maps each live line number to the line it was during the lecture. Lines edited or added since then are flagged on the card.
- **Lines that weren't stepped through** (imports, blank lines, `def` lines) show the nearest line that was, with a note saying so.
- **Explanations** load from the local bundle first. Optional live fallback makes one Claude API call per line from the background worker. The call includes:
  - the line;
  - ±6 lines of lecture-day source;
  - the slide text the line renders;
  - the transcript from 20s before to 90s after the aligned time.

  Live answers are cached per line.

## Lectures included

`reinforcement_learning`, `games`, `improved_policy_gradient`, `deep_learning`, `backpropagation`, `linear_regression`.
- **Shared recording.** The last two come from one recording, split at 1:03:30.
- **Experiment-only folder.** `backprop_linreg` holds both traces joined together for an experiment, and the build skips it.

To add a lecture:

1. Put its `trace.json` (the version from lecture day) and `transcript.txt` in `alignment/data/<lecture>/`.
2. Add `descriptions.json`: one spoken-style sentence per code or figure step, written by an LLM that sees the notes but not the transcript.
3. Run `python extension/tools/build_data.py`. It uses the recommended aligner by default; `--no-desc-hide` goes back to the previous one, and is needed if there are no descriptions.
4. Add its Panopto session ID in Settings.

## Prototype limitations

- **API key storage.** The key is stored in this browser's extension storage and sent straight to the Claude API. That's fine for a demo. A real release should call the API through a small backend so students don't need keys.
- **Bundled course material.** The data files include the lecture transcripts. Keep this repo and any packaged copies private.
- **Panopto session ID.** The `reinforcement_learning` ID is the one from our notes. Check that it opens the right recording.
- **Timestamp accuracy.** The known failure modes, such as Q&A tangents and quiet code lines, are in `alignment/experiments/EXPERIMENTS.md`.

## Saved explanations

Saved explanation bundles under `data/explanations/` are private local artifacts excluded from Git. A fresh clone does not include them. If a referenced bundle is unavailable, the extension uses live generation only when live fallback is enabled in Settings; otherwise it reports that no precomputed explanation is available. Loaded bundles with invalid structure or mismatched source hashes remain errors.

See [explanations/README.md](../explanations/README.md) for the generation, evaluation, and installation workflow. The locally generated RL bundle uses C: full transcript for all 559 target lines, with AI-generated/unreviewed labels. Additional lecture evidence below the badge is currently hidden; the evidence remains available to evaluation. Reload the extension and refresh the lecture page after installing a bundle.
