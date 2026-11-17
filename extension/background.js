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

async function settings() {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULTS));
  const s = { ...DEFAULTS, ...stored };
  s.sessions = { ...DEFAULTS.sessions, ...(stored.sessions || {}) };
  return s;
}

const dataCache = {};
async function lectureData(lecture) {
  if (dataCache[lecture]) return dataCache[lecture];
  const list = await (await fetch(chrome.runtime.getURL("data/lectures.json"))).json();
  if (!list.includes(lecture)) return null;
  dataCache[lecture] = await (await fetch(chrome.runtime.getURL(`data/${lecture}.json`))).json();
  return dataCache[lecture];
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
errors such as "salsa" for SARSA); briefly quote or paraphrase him where it helps. If the excerpt is not about this
line, say so in one short clause and explain from the code and slide text instead. Do not invent details about the
lecture. No headings or bullet points.`;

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

async function explain(p) {
  const s = await settings();
  if (!s.apiKey) return { error: "no_key" };
  const cacheKey = `exp:${p.lecture}:${p.line}:${p.t}:${s.model}`;
  const cached = (await chrome.storage.local.get(cacheKey))[cacheKey];
  if (cached) return { text: cached, cached: true };
  try {
    const res = await fetch(`${s.apiBase}/v1/messages`, {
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
    if (msg.type === "data") reply({ data: await lectureData(msg.lecture), settings: await settings() });
    else if (msg.type === "explain") reply(await explain(msg.payload));
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
