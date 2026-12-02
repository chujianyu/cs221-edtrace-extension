"""The line-matching rule from docs/panopto-mapping.md (Python reference implementation).

A mapping file lists, for each recording, the lecture-day text of every timed line. To show links on today's
notes, match each current line to an entry by its exact text (leading/trailing whitespace ignored). When the
same text appears several times, the k-th copy today matches the entry with "copy": k (0-based, default 0).
Recordings are listed newest first; a line uses the first (newest) recording that has it.

Explanations live in a separate top-level table (`explanations`), so a line can have one without a time. They are
matched with the same text-and-copy rule by match_explanations(); match_lines() (the times) is unaffected by them.

extension/mapping_match.js implements the same rule; recording_ingest_pipeline/tests/fixtures/mapping_match_cases.json
holds the shared test cases both must pass.
"""


def entry_key(code: str, copy: int = 0) -> tuple[str, int]:
    return code.strip(), copy


def match_lines(source: str, mapping: dict) -> dict[int, dict]:
    """{current line number (1-based): {"t", "recording" (index into recordings), "explanation"?}}."""
    tables = []
    for rec in mapping.get("recordings", []):
        table = {}
        for line in rec.get("lines", []):
            table[entry_key(line["code"], line.get("copy", 0))] = line
        tables.append(table)
    out, seen = {}, {}
    for number, raw in enumerate(source.split("\n"), 1):
        text = raw.strip()
        if not text:
            continue
        copy = seen.get(text, 0)
        seen[text] = copy + 1
        for r, table in enumerate(tables):
            hit = table.get((text, copy))
            if hit is not None:
                result = {"t": hit["t"], "recording": r}
                if hit.get("explanation"):
                    result["explanation"] = hit["explanation"]
                out[number] = result
                break
    return out


def match_explanations(source: str, mapping: dict) -> dict[int, list[str]]:
    """{current line number (1-based): notes} from the top-level "explanations" table, by the same text+copy rule."""
    table = {entry_key(e["code"], e.get("copy", 0)): e["notes"] for e in mapping.get("explanations", [])}
    out, seen = {}, {}
    for number, raw in enumerate(source.split("\n"), 1):
        text = raw.strip()
        if not text:
            continue
        copy = seen.get(text, 0)
        seen[text] = copy + 1
        notes = table.get((text, copy))
        if notes:
            out[number] = notes
    return out
