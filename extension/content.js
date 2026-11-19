// Content script for the CS221 EdTrace viewer: clicking a line number opens a card with the Panopto
// timestamp where that line is explained and an LLM explanation grounded in the transcript.
(() => {
  const lecture = new URLSearchParams(location.search).get("trace");
  if (!lecture) return;

  let DATA = null, SETTINGS = null, LINEMAP = null, loading = null;
  // Set when settings.useMappingFiles is on (see defaults.js): timestamps then come from the release pipeline's
  // mapping file, matched by exact line text (mapping_match.js). DATA, when present, still supplies explanations
  // and the nearby-speech view.
  let MAPPING = null, LINKS = null, LIVE_LINES = null;
  let sourceVerified = false, sourceHash = null, activeRequestId = null, requestSequence = 0;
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
  function load() {
    if (!loading) {
      loading = send({ type: "data", lecture }).then(async r => {
        DATA = r.data; SETTINGS = r.settings;
        if (DATA) LINEMAP = await buildLineMap();
        if (r.mapping?.format === 1) MAPPING = r.mapping;
        if (SETTINGS?.useMappingFiles && MAPPING) {
          const live = await liveSource();
          if (live !== null) { LIVE_LINES = live.split("\n"); LINKS = matchLines(live, MAPPING); }
        }
      });
    }
    return loading;
  }

  // The live notes may have been edited since the lecture was recorded. Diff the live source (from the
  // viewer's own trace file) against the source the lecture was aligned on, so each live line number maps to
  // the line it was during the lecture. Returns liveLine -> {line, how: "same" | "edited"}.
  async function buildLineMap() {
    const base = location.pathname.match(/^(.*\/lectures)(\/|$)/)?.[1] ?? "";
    try {
      const trace = await (await fetch(`${base}/var/traces/${lecture}.json`)).json();
      const liveSource = trace.files?.[`${lecture}.py`];
      if (typeof liveSource !== "string") return null;
      const recordedHash = await hashSource(DATA.source);
      sourceHash = await hashSource(liveSource);
      // Only explicitly inspected whole-file versions may reuse these line keys.
      sourceVerified = sourceHash === recordedHash || (DATA.compatible_source_hashes || []).includes(sourceHash);
      const live = liveSource.split("\n").map(s => s.trimEnd());
      const old = DATA.source.split("\n").map(s => s.trimEnd());
      if (!live.length) return null;
      return diffLines(live, old);
    } catch (e) {
      return null; // fall back to assuming line numbers are unchanged
    }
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

  // Mapping-file mode: the clicked line's own entry, or (the spec's one optional fallback) the nearest linked
  // line within 12 lines, below first since function bodies follow their headers.
  function resolveMapped(lineNo) {
    const n = Number(lineNo);
    if (LINKS[n]) return { line: n, how: "same" };
    for (let d = 1; d <= 12; d++) if (LINKS[n + d]) return { line: n + d, how: "nearest" };
    for (let d = 1; d <= 12; d++) if (LINKS[n - d]) return { line: n - d, how: "nearest" };
    return null;
  }

  function diffLines(a, b) {
    const n = a.length, m = b.length, W = m + 1;
    const dp = new Int32Array((n + 1) * W);   // LCS lengths of suffixes
    for (let i = n - 1; i >= 0; i--)
      for (let j = m - 1; j >= 0; j--)
        dp[i * W + j] = a[i] === b[j] ? dp[(i + 1) * W + j + 1] + 1 : Math.max(dp[(i + 1) * W + j], dp[i * W + j + 1]);
    const map = {};
    let i = 0, j = 0, hunkA = [], hunkB = [];
    const flush = () => {   // a replaced block of equal size: map line by line as "edited"
      if (hunkA.length && hunkA.length === hunkB.length) hunkA.forEach((x, k) => { map[x + 1] = { line: hunkB[k] + 1, how: "edited" }; });
      hunkA = []; hunkB = [];
    };
    while (i < n && j < m) {
      if (a[i] === b[j]) { flush(); map[i + 1] = { line: j + 1, how: "same" }; i++; j++; }
      else if (dp[(i + 1) * W + j] >= dp[i * W + j + 1]) hunkA.push(i++);
      else hunkB.push(j++);
    }
    while (i < n) hunkA.push(i++);
    while (j < m) hunkB.push(j++);
    flush();
    return map;
  }

  // ---------------------------------------------------------------- helpers
  const fmt = t => {
    t = Math.round(t);
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  };
  const cleanSlide = s => s.replace(/\\text\{([^}]*)\}/g, "$1").replace(/\\displaystyle|\\hat ?/g, "")
    .replace(/[$*`]/g, "").replace(/\\[a-zA-Z]+/g, "").replace(/[{}_^\\]/g, "").replace(/\s+/g, " ").trim();

  function lineCode(lineEl) {
    const clone = lineEl.cloneNode(true);
    clone.querySelectorAll(".line-number, .line-env").forEach(e => e.remove());
    return clone.textContent.trim();
  }

  // Map a clicked live line number to the aligned (lecture-time) line that has a timestamp.
  function resolve(liveNo) {
    const live = Number(liveNo);
    let line = live, how = "same";
    if (LINEMAP) {
      const m = LINEMAP[live];
      if (m) { line = m.line; how = m.how; }
      else {   // a line added after the lecture: use the nearest mapped line below it, else above
        let k = live + 1;
        while (k <= live + 12 && !LINEMAP[k]) k++;
        if (LINEMAP[k]) { line = LINEMAP[k].line; how = "added"; }
        else {
          k = live - 1;
          while (k >= live - 12 && !LINEMAP[k]) k--;
          if (!LINEMAP[k]) return null;
          line = LINEMAP[k].line; how = "added";
        }
      }
    }
    if (DATA.lines[line]) return { key: String(line), how };
    // not stepped through itself: the nearest line that is, below first (function bodies follow headers)
    const keys = Object.keys(DATA.lines).map(Number).sort((a, b) => a - b);
    const after = keys.find(k => k > line && k - line <= 12);
    const before = [...keys].reverse().find(k => k < line && line - k <= 12);
    const pick = after ?? before;
    return pick === undefined ? null : { key: String(pick), how: "nearest" };
  }

  // Source around the aligned line, as it was during the lecture (matches the transcript).
  function context(line, radius = 6) {
    const src = DATA.source.split("\n");
    const i = Number(line) - 1;
    return src.slice(Math.max(0, i - radius), i + radius + 1).map((s, k) => {
      const n = Math.max(0, i - radius) + k + 1;
      return `${String(n).padStart(4)}${n === i + 1 ? " >" : "  "} ${s}`;
    }).join("\n");
  }

  function excerpt(t, before = 20, after = 90) {
    return DATA.transcript.filter(([s]) => s >= t - before && s <= t + after);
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

  // Original-file mode: the session from settings defaults, else from this lecture's mapping file. Its oldest
  // recording is the one the original files were aligned on (recordings are listed newest first).
  function panoptoUrl(t) {
    const id = SETTINGS.sessions[lecture] || MAPPING?.recordings?.at(-1)?.panopto?.session;
    if (!id) return null;
    return `${SETTINGS.panoptoHost}/Panopto/Pages/Viewer.aspx?id=${encodeURIComponent(id)}&start=${Math.max(0, Math.round(t) - 2)}`;
  }

  function show(lineNo, code, lineEl) {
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
    const mapped = Boolean(SETTINGS?.useMappingFiles);
    let r, entry, url, olderNote = "";
    if (mapped) {
      // Timestamps from the mapping file (data/panopto/<lecture>.json).
      if (!MAPPING) return stop("No lecture recording has been linked to these notes yet.");
      if (!LINKS) return stop("Couldn't read the current notes to match this line.");
      r = resolveMapped(lineNo);
      if (!r) return stop("This line isn't stepped through in the lecture, and no nearby line is either.");
      const hit = LINKS[r.line];
      const recording = MAPPING.recordings[hit.recording];
      const aligned = sourceVerified ? DATA?.lines?.[String(lineNo)] : null;   // slide text for live explanations
      entry = { t: hit.t, code: (LIVE_LINES[r.line - 1] || "").trim(), slide: typeof aligned?.slide === "string" ? aligned.slide : "" };
      const { host, session } = recording.panopto;
      url = `${host}/Panopto/Pages/Viewer.aspx?id=${encodeURIComponent(session)}&start=${Math.max(0, Math.round(hit.t) - 2)}`;
      if (hit.recording > 0) olderNote = `From an earlier recording (${recording.term}, ${recording.date}); the newest one doesn't cover this line.`;
    } else {
      if (!DATA) return stop("No lecture recording has been aligned for this trace yet.");
      r = resolve(lineNo);
      if (!r && !sourceVerified) return stop("This line isn't stepped through in the lecture, and no nearby line is either.");
      const aligned = r ? DATA.lines[r.key] : null;
      const recordedCode = r ? DATA.source?.split("\n")[Number(r.key) - 1] : code;
      entry = {
        t: Number.isFinite(aligned?.t) ? aligned.t : null,
        code: typeof aligned?.code === "string" ? aligned.code : (recordedCode || code || ""),
        slide: typeof aligned?.slide === "string" ? aligned.slide : ""
      };
      url = entry.t === null ? null : panoptoUrl(entry.t);
    }
    const explanationLine = sourceVerified ? String(lineNo) : null;
    const notes = {
      same: "",
      edited: "This line was edited after the lecture; showing where its earlier version was explained.",
      added: "This line was added after the lecture; showing where the surrounding code was explained.",
      nearest: `This line isn't stepped through on its own; showing the nearest line that is: ${entry.code.slice(0, 60)}`
    };

    const when = el("div", "cs221ll-when");
    when.append(el("div", "cs221ll-label", "Explained in the lecture at"));
    when.append(el("div", "cs221ll-time", entry.t === null ? "No aligned timestamp" : fmt(entry.t)));
    card.append(when);
    if (r && notes[r.how]) card.append(el("div", "cs221ll-note", notes[r.how]));
    if (olderNote) card.append(el("div", "cs221ll-note", olderNote));

    const btn = el("a", "cs221ll-watch", `▶  Watch from ${fmt(entry.t)}`);
    if (url) { btn.href = url; btn.target = "_blank"; btn.rel = "noopener"; }
    else {
      btn.classList.add("cs221ll-disabled");
      btn.textContent = entry.t === null ? "No aligned video timestamp" : "No recording is linked to this lecture yet";
    }
    card.append(btn);

    const exp = el("div", "cs221ll-section");
    exp.append(el("div", "cs221ll-label", "Explanation"));
    const body = el("div", "cs221ll-exp cs221ll-loading", "Loading explanation…");
    exp.append(body);
    card.append(exp);

    // Needs the original per-lecture file (its transcript); mapping files carry no transcript.
    if (DATA) {
      const ex = entry.t === null ? [] : excerpt(entry.t, 6, 40);
      const det = el("details", "cs221ll-section");
      det.append(el("summary", "cs221ll-label", "Nearby speech (alignment reference)"));
      ex.forEach(([t, s]) => {
        const row = el("div", "cs221ll-cap");
        row.append(el("span", "cs221ll-capt", fmt(t)), el("span", "", s));
        det.append(row);
      });
      card.append(det);
    }

    const foot = el("div", "cs221ll-foot");
    foot.append(el("span", "", "Timestamp: offline aligner · Explanations are AI-generated · "));
    const set = el("a", "", "Settings");
    set.href = "#";
    set.onclick = openSettings;
    foot.append(set);
    card.append(foot);
    document.body.append(card);

    if (!DATA) {   // mapping-file mode, lecture without an original per-lecture file: no explanations yet
      body.classList.remove("cs221ll-loading");
      body.classList.add("cs221ll-muted");
      body.textContent = "No explanation is available for this lecture yet.";
      return;
    }
    if (!sourceVerified) {
      body.classList.remove("cs221ll-loading");
      body.textContent = "Could not verify this source version. Historical explanations are withheld because the code may have changed.";
      return;
    }
    const requestId = `${clientId}:${++requestSequence}`;
    activeRequestId = requestId;
    send({
      type: "explain",
      payload: {
        lecture, line: explanationLine, code, t: entry.t, requestId, sourceHash,
        slide: entry.slide ? cleanSlide(entry.slide) : "",
        context: context(explanationLine),
        excerpt: entry.t === null ? [] : excerpt(entry.t)
      }
    }).then(res => {
      if (!card || !body.isConnected || activeRequestId !== requestId || res?.requestId !== requestId) return;
      body.classList.remove("cs221ll-loading");
      if (res.origin === "precomputed") {
        body.textContent = "";
        const what = el("ul", "cs221ll-bullets");
        res.what.forEach(text => what.append(el("li", "", text)));
        body.append(what);
        body.append(el("div", "cs221ll-note", `AI-generated · ${res.review_status || "unreviewed"}`));
        // Keep the review badge last; additional lecture evidence is hidden for now.
      } else if (res.text) {
        body.textContent = `Live AI explanation · unreviewed\n${res.text}`;
      } else {
        const messages = {
          no_key: "Optional live generation needs an API key in Settings.",
          not_precomputed: "No precomputed explanation is available yet. Returned model outputs must be validated and bundled first.",
          source_mismatch: "This explanation belongs to a different source version.",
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
      show(lineNo, code, lineEl);
    } catch (error) {
      connectionNotice();
    }
  }, true);

  load().catch(connectionNotice);
})();
