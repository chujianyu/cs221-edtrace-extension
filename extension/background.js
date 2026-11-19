// Service worker: serves alignment data to the content script and calls Claude for explanations.
importScripts("defaults.js", "github_upload.js");

async function githubMessage(msg, sender) {
  const { githubUpload } = await chrome.storage.local.get("githubUpload");
  const { githubToken } = await chrome.storage.session.get("githubToken");
  if (msg.type === "github_status") return { configured: !!githubUpload && !!githubToken, config: githubUpload || null };
  if (msg.type === "github_configure" || msg.type === "github_forget") {
    if (sender.url !== chrome.runtime.getURL("options.html")) throw new Error("Open the extension settings to configure GitHub.");
    if (msg.type === "github_forget") { await chrome.storage.session.remove("githubToken"); return { ok: true }; }
    if (!await chrome.permissions.contains({ origins: ["https://api.github.com/*"] })) throw new Error("Allow GitHub API access from extension settings first.");
    const token = msg.token || githubToken;
    const checked = await GitHubTranscriptUpload.check(msg.config, token);
    await chrome.storage.local.set({ githubUpload: checked });
    await chrome.storage.session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
    await chrome.storage.session.set({ githubToken: token });
    return { ok: true, config: checked };
  }
  if (msg.type === "github_inbox") {
    // Maintainer mode's "Send to repo": one inbox file on the connected repository; the release pipeline
    // (.github/workflows/process-recordings.yml) picks it up from there.
    if (sender.url !== chrome.runtime.getURL("options.html")) throw new Error("Send from the extension settings.");
    if (!githubUpload || !githubToken) throw new Error("Connect GitHub under “Panopto → GitHub” first.");
    return await sendInbox(githubUpload.repository, msg.branch, msg.inbox, githubToken);
  }
  if (msg.type === "github_upload") {
    const url = new URL(sender.url || "");
    if (!sender.tab || url.protocol !== "https:" || !/\.hosted\.panopto\.(com|eu)$/i.test(url.hostname) ||
        !/\/Panopto\/Pages\/Viewer\.aspx$/i.test(url.pathname) || url.searchParams.get("id") !== msg.bundle?.session_id) {
      throw new Error("Uploads must be started from the matching Panopto recording.");
    }
    if (!githubUpload || !githubToken) throw new Error("Connect GitHub in extension settings first.");
    if (msg.repository !== githubUpload.repository || msg.branch !== githubUpload.branch) throw new Error("GitHub destination changed. Reopen the exporter before uploading.");
    return await GitHubTranscriptUpload.upload(msg.bundle, { ...githubUpload, lecture: msg.lecture }, githubToken);
  }
  throw new Error("Unknown GitHub action.");
}

async function sendInbox(repository, branch, inbox, token) {
  branch = String(branch || MAINTAINER.branch).trim();
  if (!Array.isArray(inbox?.recordings) || !inbox.recordings.length) throw new Error("Nothing to send.");
  const bytes = new TextEncoder().encode(JSON.stringify(inbox, null, 1));
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  const path = `${MAINTAINER.inboxDir}/inbox-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`;
  const res = await fetch(`https://api.github.com/repos/${repository}/contents/${path}`, {
    method: "PUT", redirect: "error",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" },
    body: JSON.stringify({ message: `Add ${inbox.recordings.length} recording(s) from the maintainer button`, content: btoa(bin), branch })
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).message || "";
    throw new Error(`GitHub refused it (HTTP ${res.status})${detail ? ": " + detail : ""}`);
  }
  const commit = (await res.json()).commit?.html_url || null;
  return { ok: true, repository, branch, path, commit };
}

// Temporary activeTab access is granted by clicking the extension icon. No Panopto
// cookies, passwords, OAuth credentials, or persistent Panopto host access are used.
chrome.action.onClicked.addListener(async tab => {
  try {
    const url = new URL(tab.url || "");
    if (url.protocol !== "https:" || !/\.hosted\.panopto\.(com|eu)$/i.test(url.hostname) ||
        !/\/Panopto\/Pages\/Viewer\.aspx$/i.test(url.pathname)) {
      throw new Error("Open a logged-in Panopto recording, then click the extension again.");
    }
    await chrome.action.setBadgeText({ tabId: tab.id, text: "" });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["panopto_export.js"] });
  } catch (error) {
    await chrome.action.setBadgeText({ tabId: tab.id, text: "!" });
    await chrome.action.setTitle({ tabId: tab.id, title: String(error.message || error) });
  }
});

// Settings are the defaults plus the one user setting, useMappingFiles. Values older versions saved for the removed
// settings (API key, live generation, session IDs, model, hosts) are ignored, so live generation stays off.
async function settings() {
  const { useMappingFiles } = await chrome.storage.local.get("useMappingFiles");
  return { ...DEFAULTS, sessions: { ...DEFAULTS.sessions }, useMappingFiles: useMappingFiles ?? DEFAULTS.useMappingFiles };
}

const dataCache = {};
async function lectureData(lecture) {
  if (dataCache[lecture]) return dataCache[lecture];
  const list = await (await fetch(chrome.runtime.getURL("data/lectures.json"))).json();
  if (!list.includes(lecture)) return null;
  dataCache[lecture] = await (await fetch(chrome.runtime.getURL(`data/${lecture}.json`))).json();
  return dataCache[lecture];
}

// Mapping files from the release pipeline (see defaults.js, useMappingFiles).
const mappingCache = {};
async function mappingData(lecture) {
  if (!(lecture in mappingCache)) {
    try {
      const index = await (await fetch(chrome.runtime.getURL("data/panopto/index.json"))).json();
      mappingCache[lecture] = index?.lectures?.includes(lecture)
        ? await (await fetch(chrome.runtime.getURL(`data/panopto/${lecture}.json`))).json() : null;
    } catch {
      mappingCache[lecture] = null;
    }
  }
  return mappingCache[lecture];
}

function fmt(t) {
  t = Math.round(t);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const mm = String(m).padStart(h ? 2 : 1, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

const SYSTEM = `You are a teaching assistant for Stanford CS221 (Artificial Intelligence). A student is reading the
executable lecture notes and clicked one line. Explain that line for the student in 3-5 sentences of plain prose:
what the line does or says, and why it matters at this point in the lecture. Ground the explanation in the
professor's own words from the transcript excerpt (which comes from an automatic speech recognizer and may contain
errors such as "salsa" for SARSA); briefly quote or paraphrase him where it helps. If the excerpt does not directly
support a lecture-specific explanation of this line, explain from the code and slide text without adding any
message about missing lecture discussion or evidence. Missing quoted evidence does not mean the line was not
explained in the lecture, and does not amend the separately aligned lecture timestamp. Do not invent details
about the lecture. No headings or bullet points.`;

function buildPrompt(p) {
  const captions = p.excerpt.map(([t, s]) => `[${fmt(t)}] ${s}`).join("\n");
  return `Lecture: ${p.lecture}
Clicked line ${p.line}:
${p.code}

Surrounding code:
${p.context}
${p.slide ? `\nText this line shows on screen:\n${p.slide}\n` : ""}
Transcript from the lecture recording around ${fmt(p.t)}, where the aligner says this line is explained:
${captions}`;
}

const explanationCache = {};
const liveControllers = new Map();
async function explanationData(lecture, data) {
  if (!data?.explanations_file) return null;
  if (!explanationCache[lecture]) {
    let response;
    try {
      response = await fetch(chrome.runtime.getURL(data.explanations_file));
    } catch {
      // Private bundles are optional and may be absent from a fresh checkout.
      return null;
    }
    if (response.status === 404) return null;
    if (!response.ok) throw new Error("Explanation bundle could not be loaded");
    const bundle = await response.json();
    if (bundle.schema_version !== 1 || bundle.source_hash !== data.source_hash || !bundle.lines) {
      throw new Error("Unsupported or mismatched explanation bundle");
    }
    explanationCache[lecture] = bundle;
  }
  return explanationCache[lecture];
}

async function explain(p) {
  const controller = new AbortController();
  liveControllers.set(p.requestId, controller);
  try {
    const data = await lectureData(p.lecture);
    if (data?.source_hash && p.sourceHash !== data.source_hash && !(data.compatible_source_hashes || []).includes(p.sourceHash)) {
      return {error: "source_mismatch", requestId: p.requestId};
    }
    const bundle = await explanationData(p.lecture, data);
    const entry = bundle?.lines?.[p.line];
    if (entry) {
      if (!Array.isArray(entry.what) || !entry.what.length || !entry.what.every(x => typeof x === "string") || !Array.isArray(entry.lecture)) {
        return {error: "bundle_invalid", requestId: p.requestId};
      }
      return {...entry, origin: "precomputed", artifactId: bundle.artifact_id, requestId: p.requestId};
    }
    const config = await settings();
    if (!config.allowLiveExplanationFallback) return {error: "not_precomputed", requestId: p.requestId};
    if (controller.signal.aborted) return {error: "cancelled", requestId: p.requestId};
    const result = await explainLive(p, controller.signal);
    return {...result, origin: "live_unreviewed", requestId: p.requestId};
  } catch (error) {
    return {error: "bundle_invalid", detail: String(error), requestId: p.requestId};
  } finally {
    liveControllers.delete(p.requestId);
  }
}

async function explainLive(p, signal) {
  const s = await settings();
  const cacheInput = JSON.stringify(["live-v2", p.sourceHash, p.lecture, p.line, p.t, s.model, s.apiBase, SYSTEM, buildPrompt(p)]);
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(cacheInput));
  const cacheKey = "exp:v2:" + Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
  const cached = (await chrome.storage.local.get(cacheKey))[cacheKey];
  if (cached) return { text: cached, cached: true };
  if (!s.apiKey) return { error: "no_key" };
  if (signal.aborted) return {error: "cancelled"};
  try {
    const res = await fetch(`${s.apiBase}/v1/messages`, {
      signal,
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-api-key": s.apiKey,
        "anthropic-version": "2023-06-01",
        "anthropic-dangerous-direct-browser-access": "true"
      },
      body: JSON.stringify({
        model: s.model,
        max_tokens: 500,
        system: SYSTEM,
        messages: [{ role: "user", content: buildPrompt(p) }]
      })
    });
    const body = await res.json();
    if (!res.ok) return { error: "api", detail: body?.error?.message || `HTTP ${res.status}` };
    const text = (body.content || []).filter(b => b.type === "text").map(b => b.text).join("\n").trim();
    await chrome.storage.local.set({ [cacheKey]: text });
    return { text };
  } catch (e) {
    return { error: "network", detail: String(e) };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (String(msg.type).startsWith("github_")) {
    githubMessage(msg, sender).then(reply).catch(error => reply({ error: error.message || "GitHub upload failed." }));
    return true;
  }
  (async () => {
    if (msg.type === "data") {
      const s = await settings();
      // The mapping file is sent in both modes: with the flag off it only supplies the lecture's Panopto session.
      reply({ data: await lectureData(msg.lecture), settings: s, mapping: await mappingData(msg.lecture) });
    }
    else if (msg.type === "cancelExplanation") { liveControllers.get(msg.requestId)?.abort(); reply({cancelled: true}); }
    else if (msg.type === "explain") reply(await explain(msg.payload));
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
