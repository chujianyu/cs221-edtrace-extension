// Content script for the CS221 EdTrace viewer: clicking a line number opens a card with the moment in the lecture
// recording where that line is explained, and the line's explanation notes when it has some.
// Both come from the ingest pipeline's mapping file (data/panopto/<lecture>.json), matched to the current notes by
// exact line text (mapping_match.js; rule in docs/panopto-mapping.md): times from its recordings, notes from its
// "explanations" table. A line can have notes without a time, or a time without notes.
(() => {
  const lecture = new URLSearchParams(location.search).get("trace");
  if (!lecture) return;

  let MAPPING = null, LINKS = null, NOTES = null, LIVE_LINES = null, loading = null;
  // Async boundary catches both synchronous invalidated-context throws and rejections.
  async function send(message) {
    return await chrome.runtime.sendMessage(message);
  }
  function connectionNotice() {
    if (document.getElementById?.("cs221ll-reload-notice")) return;
    const notice = document.createElement("div");
    notice.id = "cs221ll-reload-notice";
    notice.className = "cs221ll-card";
    notice.textContent = "The extension connection is unavailable, usually after reloading it. Refresh this lecture page to reconnect.";
    document.body.append(notice);
  }
  function openSettings(e) {
    e.preventDefault();
    send({type: "options"}).catch(connectionNotice);
  }

  // The notes as they are now: the source embedded in the trace file the viewer itself loads.
  async function liveSource() {
    const base = location.pathname.match(/^(.*\/lectures)(\/|$)/)?.[1] ?? "";
    try {
      const trace = await (await fetch(`${base}/var/traces/${lecture}.json`)).json();
      const source = trace.files?.[`${lecture}.py`];
      return typeof source === "string" ? source : null;
    } catch (e) {
      return null;
    }
  }

  function load() {
    if (!loading) {
      loading = send({ type: "mapping", lecture }).then(async r => {
        MAPPING = r?.mapping?.format === 1 ? r.mapping : null;
        const live = await liveSource();
        if (live === null) return;
        LIVE_LINES = live.split("\n");
        if (MAPPING) {
          LINKS = matchLines(live, MAPPING);
          NOTES = matchExplanations(live, MAPPING);
        }
      });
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

  // The clicked line's own entry, or (the spec's one optional fallback) the nearest linked line within 12 lines,
  // below first since function bodies follow their headers.
  function resolve(lineNo) {
    const n = Number(lineNo);
    if (LINKS[n]) return { line: n, how: "same" };
    for (let d = 1; d <= 12; d++) if (LINKS[n + d]) return { line: n + d, how: "nearest" };
    for (let d = 1; d <= 12; d++) if (LINKS[n - d]) return { line: n - d, how: "nearest" };
    return null;
  }

  // ---------------------------------------------------------------- card
  let card = null;
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function closeCard() {
    card?.remove();
    card = null;
  }
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeCard(); });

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

    const stop = text => {
      card.append(el("div", "cs221ll-note", text));
      document.body.append(card);
    };
    if (!MAPPING) return stop("No lecture recording has been linked to these notes yet.");
    if (!LINKS) return stop("Couldn't read the current notes to match this line.");

    const r = resolve(lineNo);
    if (r) {
      const hit = LINKS[r.line];
      const recording = MAPPING.recordings[hit.recording];
      const linkedCode = (LIVE_LINES[r.line - 1] || "").trim();
      const { host, session } = recording.panopto;
      const url = `${host}/Panopto/Pages/Viewer.aspx?id=${encodeURIComponent(session)}&start=${Math.max(0, Math.round(hit.t) - 2)}`;
      const when = el("div", "cs221ll-when");
      when.append(el("div", "cs221ll-label", "Explained in the lecture at"));
      when.append(el("div", "cs221ll-time", fmt(hit.t)));
      card.append(when);
      if (r.how === "nearest") {
        card.append(el("div", "cs221ll-note", `This line has no moment of its own; showing the nearest line that does: ${linkedCode.slice(0, 60)}`));
      }
      if (hit.recording > 0) {
        card.append(el("div", "cs221ll-note", `From an earlier recording (${recording.term}, ${recording.date}); the newest one doesn't cover this line.`));
      }
      const btn = el("a", "cs221ll-watch", `▶  Watch from ${fmt(hit.t)}`);
      btn.href = url; btn.target = "_blank"; btn.rel = "noopener";
      card.append(btn);
    } else {
      card.append(el("div", "cs221ll-note", "This line isn't stepped through in the lecture, and no nearby line is either."));
    }

    // Explanation notes belong to the clicked line itself (never the nearest timestamped line).
    const exp = el("div", "cs221ll-section");
    exp.append(el("div", "cs221ll-label", "Explanation"));
    const notes = NOTES?.[Number(lineNo)];
    if (notes) {
      const list = el("ul", "cs221ll-bullets");
      notes.forEach(text => list.append(el("li", "", String(text))));
      exp.append(list);
      exp.append(el("div", "cs221ll-note", "AI-generated · unreviewed"));
    } else {
      exp.append(el("div", "cs221ll-exp cs221ll-muted", "No explanation is available for this line yet."));
    }
    card.append(exp);

    const foot = el("div", "cs221ll-foot");
    foot.append(el("span", "", "Timestamp: offline aligner · Explanations are AI-generated · "));
    const set = el("a", "", "Settings");
    set.href = "#";
    set.onclick = openSettings;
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
    try {
      await load();
      show(lineNo, code);
    } catch (error) {
      connectionNotice();
    }
  }, true);

  load().catch(connectionNotice);
})();
