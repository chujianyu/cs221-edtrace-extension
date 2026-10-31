// Content script for the CS221 EdTrace viewer: clicking a line number opens a card with the Panopto
// timestamp where that line is explained and an LLM explanation grounded in the transcript.
(() => {
  const lecture = new URLSearchParams(location.search).get("trace");
  if (!lecture) return;

  let DATA = null, SETTINGS = null, LINEMAP = null, loading = null;
  function load() {
    if (!loading) {
      loading = chrome.runtime.sendMessage({ type: "data", lecture }).then(async r => {
        DATA = r.data; SETTINGS = r.settings;
        if (DATA) LINEMAP = await buildLineMap();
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
      const live = (trace.files?.[`${lecture}.py`] ?? "").split("\n").map(s => s.trimEnd());
      const old = DATA.source.split("\n").map(s => s.trimEnd());
      if (!live.length) return null;
      return diffLines(live, old);
    } catch (e) {
      return null; // fall back to assuming line numbers are unchanged
    }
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
  function closeCard() { card?.remove(); card = null; }
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeCard(); });

  function panoptoUrl(t) {
    const id = SETTINGS.sessions[lecture];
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

    if (!DATA) {
      card.append(el("div", "cs221ll-note", "No lecture recording has been aligned for this trace yet."));
      document.body.append(card);
      return;
    }
    const r = resolve(lineNo);
    if (!r) {
      card.append(el("div", "cs221ll-note", "This line isn't stepped through in the lecture, and no nearby line is either."));
      document.body.append(card);
      return;
    }
    const entry = DATA.lines[r.key];
    const notes = {
      same: "",
      edited: "This line was edited after the lecture; showing where its earlier version was explained.",
      added: "This line was added after the lecture; showing where the surrounding code was explained.",
      nearest: `This line isn't stepped through on its own; showing the nearest line that is: ${entry.code.slice(0, 60)}`
    };

    const when = el("div", "cs221ll-when");
    when.append(el("div", "cs221ll-label", "Explained in the lecture at"));
    when.append(el("div", "cs221ll-time", fmt(entry.t)));
    card.append(when);
    if (notes[r.how]) card.append(el("div", "cs221ll-note", notes[r.how]));

    const url = panoptoUrl(entry.t);
    const btn = el("a", "cs221ll-watch", `▶  Watch from ${fmt(entry.t)}`);
    if (url) { btn.href = url; btn.target = "_blank"; btn.rel = "noopener"; }
    else {
      btn.classList.add("cs221ll-disabled");
      btn.textContent = "Add this lecture's Panopto session in Settings";
      btn.onclick = e => { e.preventDefault(); chrome.runtime.sendMessage({ type: "options" }); };
    }
    card.append(btn);

    const exp = el("div", "cs221ll-section");
    exp.append(el("div", "cs221ll-label", "Explanation"));
    const body = el("div", "cs221ll-exp cs221ll-loading", "Asking Claude, grounded in what the professor said…");
    exp.append(body);
    card.append(exp);

    const ex = excerpt(entry.t, 6, 40);
    const det = el("details", "cs221ll-section");
    det.append(el("summary", "cs221ll-label", "What he says at this moment"));
    ex.forEach(([t, s]) => {
      const row = el("div", "cs221ll-cap");
      row.append(el("span", "cs221ll-capt", fmt(t)), el("span", "", s));
      det.append(row);
    });
    card.append(det);

    const foot = el("div", "cs221ll-foot");
    foot.append(el("span", "", "Timestamp: offline HMM aligner · Explanation: Claude, may be wrong · "));
    const set = el("a", "", "Settings");
    set.href = "#";
    set.onclick = e => { e.preventDefault(); chrome.runtime.sendMessage({ type: "options" }); };
    foot.append(set);
    card.append(foot);
    document.body.append(card);

    chrome.runtime.sendMessage({
      type: "explain",
      payload: {
        lecture, line: r.key, code: entry.code, t: entry.t,
        slide: entry.slide ? cleanSlide(entry.slide) : "",
        context: context(r.key),
        excerpt: excerpt(entry.t)
      }
    }).then(res => {
      if (!card || !body.isConnected) return;
      body.classList.remove("cs221ll-loading");
      if (res.text) body.textContent = res.text;
      else if (res.error === "no_key") {
        body.textContent = "Add a Claude API key in Settings to see explanations. The timestamp above works without one.";
        body.classList.add("cs221ll-muted");
      } else {
        body.textContent = `Couldn't get an explanation (${res.detail || res.error}).`;
        body.classList.add("cs221ll-muted");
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
    await load();
    show(lineNo, code, lineEl);
  }, true);

  load();
})();
