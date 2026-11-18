// Settings page: lists bundled lectures, and runs maintainer mode (fetch new recordings' captions from Panopto).
const $ = id => document.getElementById(id);
const PANOPTO = { permissions: ["scripting"], origins: [`${MAINTAINER.panoptoHost}/*`] };
const GITHUB = { origins: ["https://api.github.com/*"] };
let output = null;

function status(text, cls = "") { $("status").textContent = text; $("status").className = cls; }

(async () => {
  const index = await (await fetch(chrome.runtime.getURL("data/panopto/index.json"))).json().catch(() => null);
  $("lectures").textContent = index?.lectures?.join(", ") || "none";
  $("inbox").textContent = MAINTAINER.inboxDir + "/";
  $("repo").textContent = $("repo3").textContent = MAINTAINER.repo;
  const { maintainer, githubBranch } = await chrome.storage.local.get(["maintainer", "githubBranch"]);
  const {githubToken} = await chrome.storage.session.get("githubToken");
  await chrome.storage.local.remove("githubToken"); // remove legacy persistent credentials; reconnect for this session
  $("branch").value = githubBranch || MAINTAINER.branch;
  const granted = await chrome.permissions.contains(PANOPTO);
  $("enable").checked = Boolean(maintainer && granted);
  $("maint").style.display = $("enable").checked ? "block" : "none";
  if (githubToken) $("token").placeholder = "(saved)";
})();

$("enable").onchange = async () => {
  if ($("enable").checked) {
    const ok = await chrome.permissions.request(PANOPTO);   // asked only here, never for regular users
    $("enable").checked = ok;
  } else {
    await chrome.permissions.remove(PANOPTO);
  }
  await chrome.storage.local.set({ maintainer: $("enable").checked });
  $("maint").style.display = $("enable").checked ? "block" : "none";
};

$("saveToken").onclick = async () => {
  // Request the optional API permission directly from the Save user gesture.
  if (!await chrome.permissions.request(GITHUB)) {
    $("tokenSaved").textContent = "GitHub access was not granted";
    return;
  }
  const update = { githubBranch: $("branch").value.trim() || MAINTAINER.branch };
  if ($("token").value.trim()) {
    await chrome.storage.session.setAccessLevel({accessLevel:"TRUSTED_CONTEXTS"});
    await chrome.storage.session.set({githubToken:$("token").value.trim()});
    $("token").placeholder = "(saved for this session)";
  }
  await chrome.storage.local.set(update);
  $("branch").value = update.githubBranch;
  $("token").value = "";

  $("tokenSaved").textContent = "Saved";
  setTimeout(() => { $("tokenSaved").textContent = ""; }, 1500);
};

$("forgetToken").onclick = async () => {
  await chrome.storage.session.remove("githubToken");
  $("token").value = ""; $("token").placeholder = "github_pat_...";
  $("tokenSaved").textContent = "Disconnected";
};

// Runs inside a Panopto tab, so requests carry the user's Panopto sign-in. Must be self-contained.
async function fetchRecordings(folder, known) {
  const query = { query: null, sortColumn: 1, sortAscending: true, maxResults: 200, page: 0, startDate: null,
    endDate: null, folderID: folder, bookmarked: false, getFolderData: true, isSharedWithMe: false,
    isSubscriptionsPage: false, includeArchived: true, includeArchivedStateCount: true,
    sessionListOnlyArchived: false, includePlaylists: true };
  let list;
  try {
    const res = await fetch("/Panopto/Services/Data.svc/GetSessions", { method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ queryParameters: query }) });
    list = (await res.json()).d.Results;
  } catch (e) {
    return { error: "signin" };
  }
  const recordings = [], skipped = [];
  for (const s of list) {
    if (known.includes(s.DeliveryID)) continue;
    const srt = await (await fetch(`/Panopto/Pages/Transcription/GenerateSRT.ashx?id=${s.DeliveryID}&language=0`,
      { credentials: "include" })).text();
    if (!srt.includes("-->")) { skipped.push(`${s.SessionName}: no captions yet`); continue; }
    recordings.push({ recording_title: s.SessionName, recording_session_id: s.DeliveryID,
      recording_url: `${location.origin}/Panopto/Pages/Viewer.aspx?id=${s.DeliveryID}`,
      panopto_start_time: s.StartTime, captions_srt: srt,
      captions_origin: "GenerateSRT.ashx language=0 via the maintainer button" });
  }
  return { total: list.length, recordings, skipped };
}

function waitForLoad(tabId) {
  return new Promise(resolve => {
    const done = (id, info) => { if (id === tabId && info.status === "complete") { chrome.tabs.onUpdated.removeListener(done); resolve(); } };
    chrome.tabs.onUpdated.addListener(done);
  });
}

$("check").onclick = async () => {
  $("check").disabled = true;
  $("result").style.display = "none";
  status("Looking for a Panopto tab…");
  let opened = null;
  try {
    let [tab] = await chrome.tabs.query({ url: `${MAINTAINER.panoptoHost}/*` });
    if (!tab) {
      opened = tab = await chrome.tabs.create({ url: `${MAINTAINER.panoptoHost}/Panopto/Pages/Home.aspx`, active: false });
      await waitForLoad(tab.id);
    }
    status("Listing the course's recordings and fetching captions…");
    const index = await (await fetch(chrome.runtime.getURL("data/panopto/index.json"))).json().catch(() => ({}));
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: fetchRecordings,
      args: [MAINTAINER.panoptoFolder, index.sessions || []] });
    if (result.error === "signin") {
      if (tab) await chrome.tabs.update(tab.id, { active: true });
      opened = null;   // keep the tab open so the user can sign in
      return status("Sign in to Panopto in the tab that just opened, then click “Check for new recordings” again.", "error");
    }
    const lines = [`${result.total} recordings in the folder; ${result.recordings.length} new with captions.`];
    result.skipped.forEach(s => lines.push(`Skipped ${s}`));
    status(lines.join("\n"), "ok");
    if (!result.recordings.length) return;
    output = { recordings: result.recordings };
    $("list").replaceChildren(...result.recordings.map(r => {
      const li = document.createElement("li");
      li.textContent = `${r.recording_title} (${(r.captions_srt.match(/-->/g) || []).length} captions)`;
      return li;
    }));
    $("result").style.display = "block";
  } catch (e) {
    status(`Something went wrong: ${e.message || e}`, "error");
  } finally {
    if (opened) chrome.tabs.remove(opened.id);
    $("check").disabled = false;
  }
};

function fileName() { return `inbox-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`; }

$("download").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(output, null, 1)], { type: "application/json" }));
  a.download = fileName();
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};

$("send").onclick = async () => {
  const { githubBranch } = await chrome.storage.local.get("githubBranch");
  const { githubToken } = await chrome.storage.session.get("githubToken");
  const branch = githubBranch || MAINTAINER.branch;
  if (!githubToken) return status("Save a GitHub token first (below), or use Download file.", "error");
  if (!(await chrome.permissions.request(GITHUB))) return status("GitHub access wasn't allowed.", "error");
  const bytes = new TextEncoder().encode(JSON.stringify(output, null, 1));
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  const path = `${MAINTAINER.inboxDir}/${fileName()}`;
  const res = await fetch(`https://api.github.com/repos/${MAINTAINER.repo}/contents/${path}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${githubToken}`, Accept: "application/vnd.github+json" },
    body: JSON.stringify({ message: `Add ${output.recordings.length} recording(s) from the maintainer button`, content: btoa(bin), branch })
  });
  if (res.ok) status(`Sent to ${MAINTAINER.repo}/${path} on ${branch}. The release pipeline will pick it up.`, "ok");
  else status(`GitHub refused it (HTTP ${res.status}): ${(await res.json().catch(() => ({}))).message || ""}`, "error");
};
