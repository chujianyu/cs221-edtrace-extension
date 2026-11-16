// Content script for the CS221 EdTrace viewer: clicking a line number opens a card with the moment in the
// lecture recording where that line is explained, and an explanation when the mapping file has one.
// Lines are matched to the mapping by exact text (mapping_match.js; rule in docs/panopto-mapping.md).
(() => {
  const lecture = new URLSearchParams(location.search).get("trace");
  if (!lecture) return;

  let MAPPING = null, LINKS = null, SOURCE = null, loading = null;

  // The notes as they are now: the source embedded in the trace file the viewer itself loads.
  async function liveSource() {
    const base = location.pathname.match(/^(.*\/lectures)(\/|$)/)?.[1] ?? "";
    try {
      const trace = await (await fetch(`${base}/var/traces/${lecture}.json`)).json();
      return trace.files?.[`${lecture}.py`] ?? null;
    } catch (e) {
      return null;
    }
  }

  function load() {
    if (!loading) {
      loading = (async () => {
        MAPPING = (await chrome.runtime.sendMessage({ type: "mapping", lecture }))?.mapping ?? null;
        if (!MAPPING || MAPPING.format !== 1) { MAPPING = null; return; }
        SOURCE = await liveSource();
        if (SOURCE !== null) LINKS = matchLines(SOURCE, MAPPING);
      })();
    }
    return loading;
  }

  // ---------------------------------------------------------------- helpers
  const fmt = t => {
    t = Math.round(t);
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  };

  function lineCode(lineEl) {
    const clone = lineEl.cloneNode(true);
    clone.querySelectorAll(".line-number, .line-env").forEach(e => e.remove());
    return clone.textContent.trim();
  }

  // The clicked line's own link, or (optional fallback from the spec) the nearest linked line within 12 lines,
  // below first since function bodies follow their headers.
  function resolve(lineNo) {
    const n = Number(lineNo);
    if (LINKS[n]) return { line: n, how: "same" };
    for (let d = 1; d <= 12; d++) if (LINKS[n + d]) return { line: n + d, how: "nearest" };
    for (let d = 1; d <= 12; d++) if (LINKS[n - d]) return { line: n - d, how: "nearest" };
    return null;
  }

  function watchUrl(recording, t) {
    const { host, session } = recording.panopto;
    return `${host}/Panopto/Pages/Viewer.aspx?id=${encodeURIComponent(session)}&start=${Math.max(0, Math.round(t) - 2)}`;
  }

  // ---------------------------------------------------------------- card
  let card = null;
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function closeCard() { card?.remove(); card = null; }
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeCard(); });

  function note(text) {
    card.append(el("div", "cs221ll-note", text));
    document.body.append(card);
  }

  function show(lineNo, code) {
    closeCard();
    card = el("div", "cs221ll-card");
    const head = el("div", "cs221ll-head");
    head.append(el("span", "cs221ll-file", `${lecture}.py : ${lineNo}`));
    const x = el("button", "cs221ll-x", "×");
    x.title = "Close (Esc)";
    x.onclick = closeCard;
    head.append(x);
    card.append(head);
    card.append(el("div", "cs221ll-code", code || "(empty line)"));

    if (!MAPPING) return note("No lecture recording has been linked to these notes yet.");
    if (!LINKS) return note("Couldn't read the current notes, so this line can't be matched to the recording.");
    const r = resolve(lineNo);
    if (!r) return note("This line isn't in the lecture recording, and no line near it is either.");

    const hit = LINKS[r.line];
    const recording = MAPPING.recordings[hit.recording];
    const when = el("div", "cs221ll-when");
    when.append(el("div", "cs221ll-label", "Explained in the lecture at"));
    when.append(el("div", "cs221ll-time", fmt(hit.t)));
    card.append(when);
    if (r.how === "nearest") {
      const text = SOURCE.split("\n")[r.line - 1].trim();
      card.append(el("div", "cs221ll-note",
        `This line has no moment of its own in the recording (it may be new, edited, or not stepped through); ` +
        `showing the nearest line that has one: ${text.slice(0, 60)}`));
    }
    if (hit.recording > 0 && recording.term !== MAPPING.recordings[0].term) {
      card.append(el("div", "cs221ll-note", `From the ${recording.term} recording.`));
    }

    const btn = el("a", "cs221ll-watch", `▶  Watch from ${fmt(hit.t)}`);
    btn.href = watchUrl(recording, hit.t);
    btn.target = "_blank";
    btn.rel = "noopener";
    card.append(btn);

    // TODO: explanations ship once A's pre-written explanations are added to the mapping files.
    if (hit.explanation) {
      const exp = el("div", "cs221ll-section");
      exp.append(el("div", "cs221ll-label", "Explanation"));
      exp.append(el("div", "cs221ll-exp", hit.explanation));
      card.append(exp);
    }

    const foot = el("div", "cs221ll-foot");
    foot.append(el("span", "", `Times from the ${recording.term} recording, aligned automatically; they may be off. · `));
    const set = el("a", "", "Settings");
    set.href = "#";
    set.onclick = e => { e.preventDefault(); chrome.runtime.sendMessage({ type: "options" }); };
    foot.append(set);
    card.append(foot);
    document.body.append(card);
  }

  // Capture phase: show the card, but let the viewer's own click (jump to that step) still happen.
  document.addEventListener("click", async e => {
    const num = e.target.closest?.(".line-number");
    if (!num) return;
    const lineEl = num.closest(".line");
    const lineNo = num.textContent.trim();
    const code = lineEl ? lineCode(lineEl) : "";
    await load();
    show(lineNo, code);
  }, true);

  load();
})();
