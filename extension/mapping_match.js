// The line-matching rule from docs/panopto-mapping.md (JavaScript implementation, used by the content script).
// Same rule as recording_ingest_pipeline/mapping_match.py; both must pass recording_ingest_pipeline/tests/fixtures/mapping_match_cases.json.
//
// Match each current line to a mapping entry by its exact text (leading/trailing whitespace ignored). When the
// same text appears several times, the k-th copy today matches the entry with "copy": k (0-based, default 0).
// Recordings are listed newest first; a line uses the first (newest) recording that has it.
function matchLines(source, mapping) {
  const tables = (mapping.recordings || []).map(rec => {
    const table = new Map();
    for (const line of rec.lines || []) table.set(`${line.copy || 0}\u0000${line.code.trim()}`, line);
    return table;
  });
  const out = {}, seen = new Map();
  source.split("\n").forEach((raw, i) => {
    const text = raw.trim();
    if (!text) return;
    const copy = seen.get(text) || 0;
    seen.set(text, copy + 1);
    for (let r = 0; r < tables.length; r++) {
      const hit = tables[r].get(`${copy}\u0000${text}`);
      if (hit) {
        out[i + 1] = { t: hit.t, recording: r };
        if (hit.explanation) out[i + 1].explanation = hit.explanation;
        break;
      }
    }
  });
  return out;
}

// Explanations: the top-level "explanations" table, matched by the same text+copy rule. A line can have notes
// without a time; matchLines (the times) ignores this table.
function matchExplanations(source, mapping) {
  const table = new Map();
  for (const e of mapping.explanations || []) table.set(`${e.copy || 0}\u0000${e.code.trim()}`, e.notes);
  const out = {}, seen = new Map();
  source.split("\n").forEach((raw, i) => {
    const text = raw.trim();
    if (!text) return;
    const copy = seen.get(text) || 0;
    seen.set(text, copy + 1);
    const notes = table.get(`${copy}\u0000${text}`);
    if (notes && notes.length) out[i + 1] = notes;
  });
  return out;
}

if (typeof module !== "undefined") module.exports = { matchLines, matchExplanations };
