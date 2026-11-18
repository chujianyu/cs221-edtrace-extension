importScripts("defaults.js", "inbox_upload.js");

// Service worker: serves the bundled mapping files (data/panopto/<lecture>.json) to the content script.
// No network calls and no API keys: times and explanations are computed offline by the release pipeline.

const cache = {};
async function json(path) {
  try {
    const res = await fetch(chrome.runtime.getURL(path));
    return res.ok ? await res.json() : null;
  } catch (e) {
    return null;
  }
}

async function mapping(lecture) {
  if (!(lecture in cache)) {
    const index = await json("data/panopto/index.json");
    cache[lecture] = index?.lectures?.includes(lecture) ? await json(`data/panopto/${lecture}.json`) : null;
  }
  return cache[lecture];
}

async function githubMessage(msg, sender) {
  const local = await chrome.storage.local.get(["githubBranch", "maintainer"]);
  const {githubToken} = await chrome.storage.session.get("githubToken");
  const config = {repository:MAINTAINER.repo, branch:local.githubBranch || MAINTAINER.branch, visibility:"private"};
  if (msg.type === "github_status") return {configured:!!githubToken && !!local.maintainer, config};
  const url = new URL(sender.url || "");
  if (!local.maintainer || !sender.tab || url.origin !== MAINTAINER.panoptoHost ||
      url.pathname.toLowerCase() !== "/panopto/pages/viewer.aspx" || url.searchParams.get("id") !== msg.bundle?.session_id) throw new Error("Open the matching Panopto viewer with maintainer mode enabled.");
  if (!githubToken) throw new Error("Save a GitHub token in extension settings first.");
  if (msg.repository !== config.repository || msg.branch !== config.branch) throw new Error("Destination changed. Reopen the exporter.");
  return PanoptoInbox.upload(msg.bundle, config, githubToken);
}

chrome.action.onClicked.addListener(async tab => {
  try {
    const {maintainer} = await chrome.storage.local.get("maintainer");
    const url = new URL(tab.url || "");
    if (!maintainer || !await chrome.permissions.contains({permissions:["scripting"]})) throw new Error("Enable maintainer mode in extension settings first.");
    if (url.origin !== MAINTAINER.panoptoHost || url.pathname.toLowerCase() !== "/panopto/pages/viewer.aspx") throw new Error("Open a signed-in Panopto recording first.");
    await chrome.action.setBadgeText({tabId:tab.id, text:""});
    await chrome.scripting.executeScript({target:{tabId:tab.id}, files:["panopto_export.js"]});
  } catch (error) {
    await chrome.action.setBadgeText({tabId:tab.id, text:"!"});
    await chrome.action.setTitle({tabId:tab.id, title:error.message});
  }
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === "github_status" || msg.type === "github_upload") {
    githubMessage(msg, sender).then(reply).catch(error => reply({error:error.message}));
    return true;
  }
  (async () => {
    if (msg.type === "mapping") reply({ mapping: await mapping(msg.lecture) });
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
