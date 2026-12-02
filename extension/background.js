// Service worker: serves the mapping files (data/panopto/, with each line's time and explanation notes) to the
// content script, and handles the GitHub actions of the settings page and the Panopto exporter.
// It contacts no server except GitHub (maintainer mode only, after the user grants access) and Panopto pages.
importScripts("defaults.js", "github_upload.js");

async function githubMessage(msg, sender) {
  // The repository and token persist across browser sessions (chrome.storage.local) until "Disconnect GitHub".
  // Older versions kept the token in session storage only; it is still read from there until reconnected.
  const { githubUpload, githubToken: savedToken } = await chrome.storage.local.get(["githubUpload", "githubToken"]);
  const githubToken = savedToken || (await chrome.storage.session.get("githubToken")).githubToken;
  if (msg.type === "github_status") return { configured: !!githubUpload && !!githubToken, config: githubUpload || null };
  if (msg.type === "github_configure" || msg.type === "github_forget") {
    if (sender.url !== chrome.runtime.getURL("options.html")) throw new Error("Open the extension settings to configure GitHub.");
    if (msg.type === "github_forget") {
      await chrome.storage.local.remove("githubToken"); await chrome.storage.session.remove("githubToken");
      return { ok: true };
    }
    if (!await chrome.permissions.contains({ origins: ["https://api.github.com/*"] })) throw new Error("Allow GitHub API access from extension settings first.");
    const token = msg.token || githubToken;
    const checked = await GitHubTranscriptUpload.check(msg.config, token);
    await chrome.storage.local.set({ githubUpload: checked, githubToken: token });
    await chrome.storage.session.remove("githubToken");
    return { ok: true, config: checked };
  }
  if (msg.type === "github_inbox") {
    // Maintainer mode's "Send to repo": one inbox file on the connected repository; the release pipeline
    // (.github/workflows/process-recordings.yml) picks it up from there.
    if (sender.url !== chrome.runtime.getURL("options.html")) throw new Error("Send from the extension settings.");
    if (!githubUpload || !githubToken) throw new Error("Connect GitHub in step 1 first.");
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

// Mapping files written by the ingest pipeline: data/panopto/<lecture>.json, listed in data/panopto/index.json.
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

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (String(msg.type).startsWith("github_")) {
    githubMessage(msg, sender).then(reply).catch(error => reply({ error: error.message || "GitHub upload failed." }));
    return true;
  }
  (async () => {
    if (msg.type === "mapping") reply({ mapping: await mappingData(msg.lecture) });
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
