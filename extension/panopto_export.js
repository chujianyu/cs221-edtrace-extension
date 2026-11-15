// Runs only when the user clicks the extension action on a Panopto viewer.
// Reads rendered captions, including scroll-loaded rows. Never calls private APIs.
(() => {
  "use strict";
  const SCHEMA = "cs221.panopto-captions.v1";
  const PANEL_ID = "cs221-panopto-export";

  function parseCaption(id, raw) {
    const parts = raw.trim().split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    const time = parts.pop();
    if (!time || !/^(?:\d+:)?\d{1,2}:[0-5]\d$/.test(time)) throw new Error("A caption has no valid displayed timestamp.");
    const nums = time.split(":").map(Number);
    if (nums.length === 3 && nums[1] > 59) throw new Error("Invalid caption timestamp.");
    const text = parts.join(" ");
    if (!text) throw new Error("A caption has no text.");
    return { id, seconds: nums.reduce((a, b) => a * 60 + b, 0), time, text };
  }

  function createBundle(rows, recordingUrl, title, scan) {
    const url = new URL(recordingUrl), id = url.searchParams.get("id");
    if (!/^[0-9a-f-]{36}$/i.test(id || "")) throw new Error("Recording URL has no valid session ID.");
    const unique = new Map();
    for (const row of rows) {
      if (unique.has(row.id) && JSON.stringify(unique.get(row.id)) !== JSON.stringify(row)) {
        throw new Error("Captions changed during collection. Retry on a stable recording.");
      }
      unique.set(row.id, row);
    }
    const captions = [...unique.values()].sort((a, b) => a.seconds - b.seconds);
    if (!captions.length) throw new Error("No captions were collected.");
    url.search = "";
    url.hash = "";
    url.searchParams.set("id", id);
    return { schema: SCHEMA, session_id: id, recording_url: url.href, title,
      captured_at_utc: new Date().toISOString(), method: "logged_in_viewer_dom",
      timestamp_precision: "displayed whole seconds; original recording timeline",
      completeness: { method: "two full overlapping scroll passes; stable row count", ...scan },
      caption_count: captions.length, captions,
      transcript: captions.map(c => `${c.text}\n${c.time}\n`).join("") };
  }

  async function collect(doc, options = {}) {
    const pause = options.pause || (ms => new Promise(resolve => setTimeout(resolve, ms)));
    const cancelled = options.cancelled || (() => false);
    const progress = options.progress || (() => {});
    const started = Date.now(), rows = new Map();
    const session = new URL(doc.location.href).searchParams.get("id");
    const check = () => {
      if (cancelled()) throw new Error("Collection cancelled.");
      if (new URL(doc.location.href).searchParams.get("id") !== session) throw new Error("Recording changed during collection. Retry.");
      if (Date.now() - started > (options.timeout || 90000)) throw new Error("Caption scan timed out. Retry with the recording tab in the foreground.");
    };
    const tab = doc.getElementById("transcriptTabHeader");
    if (!tab) throw new Error("No Captions tab found. Sign in and open the full Panopto viewer first.");
    if (tab.getAttribute("aria-selected") !== "true") tab.click();
    let pane;
    for (let i = 0; i < 100; i++) {
      check();
      pane = doc.getElementById("transcriptTabPane");
      if (pane?.querySelector('[id^="UserCreatedTranscript-"]')) break;
      await pause(200);
    }
    const first = pane?.querySelector('[id^="UserCreatedTranscript-"]');
    if (!first) throw new Error("No captions loaded. This recording may have no captions, or your login may have expired.");
    let scroller = first.parentElement;
    while (scroller && scroller !== pane && scroller.scrollHeight <= scroller.clientHeight + 2) scroller = scroller.parentElement;
    if (!scroller || scroller.scrollHeight <= scroller.clientHeight + 2) scroller = pane;
    const originalTop = scroller.scrollTop;
    const read = () => {
      check();
      for (const node of pane.querySelectorAll('[id^="UserCreatedTranscript-"]')) {
        const row = parseCaption(node.id, node.innerText);
        const previous = rows.get(row.id);
        if (previous && JSON.stringify(previous) !== JSON.stringify(row)) throw new Error("Captions changed during collection. Retry.");
        rows.set(row.id, row);
      }
      progress(rows.size);
    };
    let previousCount = -1, passes = 0;
    try {
      for (; passes < 4; passes++) {
        scroller.scrollTop = 0;
        await pause(200);
        let atBottom = 0;
        while (atBottom < 3) {
          read();
          const bottom = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
          if (scroller.scrollTop >= bottom - 2) atBottom++;
          else {
            atBottom = 0;
            scroller.scrollTop = Math.min(bottom, scroller.scrollTop + Math.max(1, scroller.clientHeight * 0.75));
          }
          await pause(120);
        }
        if (passes >= 1 && previousCount === rows.size) {
          return { rows: [...rows.values()], scan: { passes: passes + 1, stable: true,
            server_total_verified: false, note: "Completeness is checked against the rendered list, not an API-reported total." } };
        }
        previousCount = rows.size;
      }
      throw new Error("Caption list did not stabilize. No completed export was created; retry.");
    } finally {
      scroller.scrollTop = originalTop;
    }
  }

  function start(doc = document) {
    const previous = doc.getElementById(PANEL_ID);
    if (previous) { previous.scrollIntoView({ block: "nearest" }); return; }
    const panel = doc.createElement("section");
    panel.id = PANEL_ID;
    panel.setAttribute("aria-label", "Panopto transcript exporter");
    panel.style.cssText = "position:fixed;top:75px;right:18px;width:360px;max-width:90vw;max-height:calc(100vh - 100px);overflow:auto;padding:20px;background:white;color:#23332d;border:2px solid #24563d;border-radius:12px;z-index:2147483647;box-shadow:0 8px 30px #0003;font:14px/1.5 system-ui,sans-serif";
    const add = (tag, text) => { const el = doc.createElement(tag); el.textContent = text; panel.append(el); return el; };
    add("h2", "Export lecture transcript").style.cssText = "font-size:19px;margin:0 0 10px";
    const status = add("p", "Opening captions…");
    status.setAttribute("role", "status");
    const detail = add("p", "Keep this tab open while the caption list is scanned. Uses your current login; no API key needed.");
    let closed = false;
    const close = add("button", "Cancel / close");
    close.onclick = () => { closed = true; panel.remove(); };
    doc.body.append(panel);
    collect(doc, { cancelled: () => closed, progress: count => { status.textContent = `Collecting captions: ${count} found…`; } })
      .then(async ({ rows, scan }) => {
        if (closed) return;
        const title = doc.getElementById("deliveryTitle")?.textContent.trim() || doc.title;
        const bundle = createBundle(rows, doc.location.href, title, scan);
        status.textContent = `Ready: ${bundle.caption_count} captions (${bundle.captions[0].time}–${bundle.captions.at(-1).time}).`;
        detail.textContent = "Both scroll passes completed with a stable caption count. This checks the displayed list, not a server total. Timestamps stay relative to the original video.";
        const download = (label, content, suffix, type) => {
          const button = add("button", label);
          button.style.cssText = "display:block;margin:10px 0;padding:9px 12px;background:#24563d;color:white;border:0;border-radius:6px;cursor:pointer";
          button.onclick = () => {
            const url = URL.createObjectURL(new Blob([content], { type }));
            const link = doc.createElement("a");
            link.href = url; link.download = `panopto-${bundle.session_id}.${suffix}`;
            doc.body.append(link); link.click(); link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 30000);
          };
        };
        download("Download transcript (.txt)", bundle.transcript, "transcript.txt", "text/plain;charset=utf-8");
        download("Download capture for import (.json)", JSON.stringify(bundle, null, 2) + "\n", "captions.json", "application/json");
        if (typeof chrome !== "undefined" && chrome.runtime?.sendMessage) {
          const settings = add("button", "GitHub settings");
          settings.onclick = () => chrome.runtime.sendMessage({ type: "options" });
          try {
            const connection = await chrome.runtime.sendMessage({ type: "github_status" });
            if (closed) return;
            if (connection.configured) {
              add("p", `Destination: ${connection.config.repository} (${connection.config.visibility}) → ${connection.config.branch}`);
              const label = add("label", "Lecture folder name (for example function_approximation)");
              const lecture = doc.createElement("input");
              lecture.type = "text"; lecture.placeholder = "function_approximation";
              lecture.setAttribute("aria-label", "Lecture folder name");
              lecture.style.cssText = "display:block;width:100%;box-sizing:border-box;margin:8px 0;padding:8px";
              label.append(lecture);
              const destination = add("p", "Saved under alignment/data/<lecture>/; an existing folder will be skipped.");
              lecture.oninput = () => { destination.textContent = `Destination folder: alignment/data/${lecture.value.trim() || "<lecture>"}/`; };
              const upload = add("button", "Upload transcript to GitHub");
              upload.style.cssText = "display:block;margin:10px 0;padding:9px 12px;background:#24563d;color:white;border:0;border-radius:6px;cursor:pointer";
              upload.onclick = async () => {
                upload.disabled = true;
                status.textContent = "Uploading transcript to GitHub… Keep this tab open.";
                try {
                  const result = await chrome.runtime.sendMessage({ type: "github_upload", bundle,
                    lecture: lecture.value.trim(), repository: connection.config.repository, branch: connection.config.branch });
                  if (result.error) throw new Error(result.error);
                  status.textContent = result.skipped ? result.message : "Transcript uploaded to GitHub.";
                  const link = add("a", result.skipped ? "Open existing lecture folder ↗" : "Open transcript on GitHub ↗");
                  link.href = result.url; link.target = "_blank"; link.rel = "noopener";
                } catch (error) {
                  status.textContent = `Upload failed: ${error.message} You can retry or download the capture.`;
                  upload.disabled = false;
                }
              };
            } else add("p", "Connect GitHub in settings, then close and reopen this exporter to upload without a terminal.");
          } catch (error) { add("p", "GitHub connection unavailable. Downloads still work."); }
        }
        close.textContent = "Close";
      }).catch(error => { if (!closed) { status.textContent = `Could not export: ${error.message}`; detail.textContent = "No completed export was created. Close this panel and try again after checking Captions."; } });
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { parseCaption, createBundle, collect, start };
  else start();
})();
