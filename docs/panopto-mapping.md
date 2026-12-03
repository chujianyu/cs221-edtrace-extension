# Panopto mapping files: format and matching rule (v1)

This spec lets the EdTrace viewer show, next to a line of the lecture notes, a link to the moment in the lecture recording where that line was explained, and optionally a short explanation of the line.

## Where the files live

There is one file per lecture at `var/recording_timestamps/<lecture>.json` in the lectures repo (with a `README.md` explaining the fields). `<lecture>` is the trace name, for example `games` for `?trace=games`.
- **Written once per recording.** Each recording is added when it's processed.
- **Never touched for notes edits.** Editing the notes later requires no change to these files.
- **No file means no links.** A lecture without a file shows no links.

## Format

```json
{
  "format": 1,
  "lecture": "games",
  "file": "games.py",
  "recordings": [
    {
      "term": "Autumn 2026",
      "date": "2026-10-27",
      "panopto": {"host": "https://stanford-pilot.hosted.panopto.com", "session": "3d2bc70a-3e58-4561-acef-b4c20169e91a"},
      "notes_commit": "9129d59…",
      "aligner": "desc+hide",
      "lines": [
        {"code": "text(\"**Game 1** 🎮:\")", "t": 259},
        {"code": "image(\"images/game-bins.svg\", width=450)", "t": 301},
        {"code": "image(\"images/game-bins.svg\", width=450)", "copy": 1, "t": 4210}
      ]
    }
  ],
  "explanations_version": "per-line notes, Qwen3.5-9B, unreviewed",
  "explanations": [
    {"code": "def minimax(state):", "notes": ["Minimax assumes the opponent plays to minimize your utility, so its value is a guaranteed lower bound."]},
    {"code": "text(\"What should your strategy be?\")", "notes": ["Sets up the comparison between expectimax and minimax that follows."]}
  ]
}
```

**File fields:**

| Field | Meaning |
|---|---|
| `format` | Always `1` for this version. A viewer that sees a number it doesn't know shows no links. |
| `lecture`, `file` | Trace name and the notes file the lines come from |
| `recordings` | Newest first |
| `explanations` | *Optional.* Short explanations by line, independent of the recordings, so a line can have one without a time (e.g. a `def` line that was never stepped through). See below. |
| `explanations_version` | *Optional.* What produced the explanations and whether they were reviewed |

**Recording fields:**

| Field | Meaning |
|---|---|
| `term`, `date` | When the recording was made |
| `panopto.host`, `panopto.session` | Where the video is. Link: `{host}/Panopto/Pages/Viewer.aspx?id={session}&start={t − 2}` |
| `notes_commit` | Provenance only: the commit of the notes as shown that day. Viewers don't need it. |
| `aligner` | Provenance only: which aligner produced the times |
| `lines` | Every line of the lecture-day file that has a time, in file order |

**Line fields:**

| Field | Meaning |
|---|---|
| `code` | The line's text in the lecture-day notes. Leading/trailing whitespace is not significant. |
| `t` | Seconds into the recording where the professor starts explaining it |
| `copy` | *Optional, default 0.* When the same text appears several times in the file, which copy this is (0-based) |
| `explanation` | *Superseded by the top-level `explanations` table; not produced.* |

**Explanation fields** (each entry of `explanations`):

| Field | Meaning |
|---|---|
| `code` | The line's text in the notes version the explanations were written for. Whitespace is not significant. |
| `copy` | *Optional, default 0.* Same meaning as for timed lines |
| `notes` | One or more short notes (plain text), shown as bullets |

The files contain no transcript text.

## Matching rule

To decide which current line of the notes gets which link:

1. Take the current notes file (the source embedded in the trace the viewer already loads).
2. For each line: trim leading/trailing whitespace and skip empty lines. Count how many earlier lines had the same trimmed text: this is the line's copy number *k* (0-based).
3. Go through `recordings` in order (newest first). The first recording that has an entry with the same `code` (trimmed) and the same `copy` (default 0) gives the line its link: that entry's `t`.
4. If no recording matches, the line gets no link.
5. **Explanations** use the same text and copy number, looked up in the top-level `explanations` table. This is independent of steps 3–4: a line can have a link, an explanation, both or neither, and explanations never change which time a line gets.

That's the whole rule: string equality, with no diffing.

**What happens in practice:**

| Situation | Result |
|---|---|
| Line unchanged, even if moved to another line number | Link |
| Line edited (even one character) | No link |
| Line added after the recording | No link |
| Line unchanged since an older term's recording, but not in the newest recording | Link to the older recording. Show the recording's `term`, e.g. "(Autumn 2025 recording)". |
| Same text appears several times | 1st copy ↔ 1st copy, 2nd ↔ 2nd, … |
| Line never stepped through in the lecture, but explained | Explanation, no link |
| Line edited after the explanations were written | No explanation (same as the time) |

**Optional fallback** (the Chrome extension does this; the viewer may skip it):
- **nearest:** a line with no link can point to the nearest linked line within 12 lines (below first, then above), with a note such as "this line has no moment of its own in the recording; showing the nearest line that has one".
- **Why one fallback covers all cases:** with exact matching, a line without a link may be new, edited, or never stepped through (`def` lines, comments). The viewer can't tell which, so the same fallback serves all three.

## Reference code and tests

- Python: `recording_ingest_pipeline/mapping_match.py`
- JavaScript (about 25 lines, dependency-free): `extension/mapping_match.js`
- Shared test cases both pass: `recording_ingest_pipeline/tests/fixtures/mapping_match_cases.json`. These include a real before/after edit of the games notes.
