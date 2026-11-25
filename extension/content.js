// Content script for the CS221 EdTrace viewer: clicking a line number opens a card with the moment in the lecture
// recording where that line is explained, and a saved explanation when one exists.
// Timestamps come from the ingest pipeline's mapping file (data/panopto/<lecture>.json), matched to the current
// notes by exact line text (mapping_match.js; rule in docs/panopto-mapping.md). Explanations come from
// data/explanations/<lecture>.json, keyed by line number of one notes version (checked by its source hash).
(() => {
  const lecture = new URLSearchParams(location.search).get("trace");
  if (!lecture) return;

  let MAPPING = null, LINKS = null, LIVE_LINES = null, sourceHash = null, loading = null;
  let activeRequestId = null, requestSequence = 0;
  const clientId = crypto.randomUUID();
  async function hashSource(source) {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(source));
    return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
  }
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
        sourceHash = await hashSource(live);
        if (MAPPING) LINKS = matchLines(live, MAPPING);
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

  // Current source around a line, for the (disabled by default) live-generation fallback.
  function context(line, radius = 6) {
    if (!LIVE_LINES) return "";
    const i = Number(line) - 1;
    return LIVE_LINES.slice(Math.max(0, i - radius), i + radius + 1).map((s, k) => {
      const n = Math.max(0, i - radius) + k + 1;
      return `${String(n).padStart(4)}${n === i + 1 ? " >" : "  "} ${s}`;
    }).join("\n");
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
    if (activeRequestId) send({type: "cancelExplanation", requestId: activeRequestId}).catch(() => {});
    activeRequestId = null;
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
    if (!r) return stop("This line isn't stepped through in the lecture, and no nearby line is either.");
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

    const exp = el("div", "cs221ll-section");
    exp.append(el("div", "cs221ll-label", "Explanation"));
    const body = el("div", "cs221ll-exp cs221ll-loading", "Loading explanation…");
    exp.append(body);
    card.append(exp);

    const foot = el("div", "cs221ll-foot");
    foot.append(el("span", "", "Timestamp: offline aligner · Explanations are AI-generated · "));
    const set = el("a", "", "Settings");
    set.href = "#";
    set.onclick = openSettings;
    foot.append(set);
    card.append(foot);
    document.body.append(card);

    // Explanations are keyed by the clicked line itself (not the nearest timestamped line).
    const requestId = `${clientId}:${++requestSequence}`;
    activeRequestId = requestId;
    send({
      type: "explain",
      payload: { lecture, line: String(lineNo), code, t: hit.t, requestId, sourceHash, slide: "",
                 context: context(lineNo), excerpt: [] }
    }).then(res => {
      if (!card || !body.isConnected || activeRequestId !== requestId || res?.requestId !== requestId) return;
      body.classList.remove("cs221ll-loading");
      if (res.origin === "precomputed") {
        body.textContent = "";
        const what = el("ul", "cs221ll-bullets");
        const textbookSources = Array.isArray(res.external) ? res.external : [];
        const textbookByNote = new Map();
        const textbookLinks = new Map();
        (Array.isArray(res.evidence_map) ? res.evidence_map : []).forEach(row => {
          if (!Number.isInteger(row?.note) || row.note < 0 || row.note >= res.what.length) return;
          (Array.isArray(row.sources) ? row.sources : []).forEach(source => {
            if (source?.kind !== "external" || !Number.isInteger(source.index)) return;
            const ref = textbookSources[source.index];
            if (!ref || typeof ref.url !== "string" || !/^https?:\/\/[^\s]+$/.test(ref.url)) return;
            const page = Number.isInteger(ref.pdf_page) && ref.pdf_page > 0 ? ref.pdf_page : null;
            const href = page ? `${ref.url.split("#")[0]}#page=${page}` : ref.url;
            textbookByNote.set(row.note, true);
            textbookLinks.set(href, {href, title: ref.title || "Textbook source", page});
          });
        });
        res.what.forEach((text, index) => {
          const note = el("li", "", text);
          if (textbookByNote.has(index)) note.append(el("span", "cs221ll-muted", " · textbook"));
          what.append(note);
        });
        body.append(what);
        body.append(el("div", "cs221ll-note", `AI-generated · ${res.review_status || "unreviewed"}`));
        if (textbookLinks.size) {
          const references = el("details", "cs221ll-section");
          references.append(el("summary", "cs221ll-label", "Textbook references"));
          textbookLinks.forEach(ref => {
            const row = el("div", "cs221ll-section");
            const link = el("a", "cs221ll-capt", `${ref.title}${ref.page ? ` · PDF p. ${ref.page}` : ""}`);
            link.href = ref.href; link.target = "_blank"; link.rel = "noopener";
            row.append(link); references.append(row);
          });
          body.append(references);
        }
        // Suggestions refer to the explanation's original lecture recording;
        // they never replace the separately aligned primary timestamp.
        const evidenceRecording = res.explanationRecording && /^https:\/\//.test(res.explanationRecording.host || '') && typeof res.explanationRecording.session === 'string' ? res.explanationRecording : {host, session};
        const seen = new Set(Number.isFinite(hit.t) ? [Math.round(hit.t)] : []);
        const suggestions = (Array.isArray(res.lecture) ? res.lecture : []).filter(item => {
          if (!Number.isFinite(item?.t) || item.t < 0) return false;
          if (Number.isFinite(hit.t) && Math.abs(item.t - hit.t) <= 180) return false;
          const time = Math.round(item.t);
          if (seen.has(time)) return false;
          seen.add(time);
          return true;
        });
        if (suggestions.length) {
          const details = el("details", "cs221ll-section");
          details.append(el("summary", "cs221ll-label", "Additional lecture timestamps"));
          suggestions.forEach(item => {
            const row = el("div", "cs221ll-section");
            const link = el("a", "cs221ll-capt", `Lecture evidence at ${fmt(item.t)}`);
            const evidenceUrl = `${evidenceRecording.host}/Panopto/Pages/Viewer.aspx?id=${encodeURIComponent(evidenceRecording.session)}&start=${Math.max(0, Math.round(item.t) - 2)}`;
            if (evidenceUrl) { link.href = evidenceUrl; link.target = "_blank"; link.rel = "noopener"; }
            row.append(link);
            if (item.text) row.append(el("div", "", item.text));
            if (item.quote) row.append(el("div", "", `“${item.quote}”`));
            details.append(row);
          });
          body.append(details);
        }
      } else if (res.text) {
        body.textContent = `Live AI explanation · unreviewed\n${res.text}`;
      } else {
        const messages = {
          not_precomputed: "No explanation is available for this line yet.",
          source_mismatch: "The notes have changed since the explanations were written, so they're withheld for this version.",
          bundle_invalid: "The explanation bundle could not be validated."
        };
        body.textContent = messages[res.error] || "The explanation could not be loaded.";
        body.classList.add("cs221ll-muted");
      }
    }).catch(() => {
      if (body.isConnected && activeRequestId === requestId) {
        body.classList.remove("cs221ll-loading");
        body.textContent = "The extension could not load the explanation. Reload the page after reloading the extension.";
      }
    });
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
