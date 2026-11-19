// Maintainer mode on the options page: fetch captions of every recording in the course's Panopto folder that the
// release pipeline hasn't processed yet, then download them or send them to release/inbox/ (which starts the
// process-recordings workflow). Sending reuses the "1. Connect GitHub" connection; the token stays in the
// background worker.
(() => {
  const $ = id => document.getElementById(id);
  const PANOPTO = { origins: [`${MAINTAINER.panoptoHost}/*`] };
  let output = null;

  function status(text) { $("maintStatus").textContent = text; }

  (async () => {
    $("inboxDir").textContent = $("inboxDir2").textContent = MAINTAINER.inboxDir + "/";
    const { maintainer, maintainerBranch } = await chrome.storage.local.get(["maintainer", "maintainerBranch"]);
    $("maintainerBranch").value = maintainerBranch || MAINTAINER.branch;
    $("maintainerEnable").checked = Boolean(maintainer && await chrome.permissions.contains(PANOPTO));
    $("maint").style.display = $("maintainerEnable").checked ? "block" : "none";
  })();

  $("maintainerEnable").onchange = async () => {
    if ($("maintainerEnable").checked) $("maintainerEnable").checked = await chrome.permissions.request(PANOPTO);
    else await chrome.permissions.remove(PANOPTO);
    await chrome.storage.local.set({ maintainer: $("maintainerEnable").checked });
    $("maint").style.display = $("maintainerEnable").checked ? "block" : "none";
  };

  $("maintainerBranch").onchange = () =>
    chrome.storage.local.set({ maintainerBranch: $("maintainerBranch").value.trim() || MAINTAINER.branch });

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
    $("maintResult").style.display = "none";
    status("Looking for a Panopto tab…");
    let opened = null;
    try {
      let [tab] = await chrome.tabs.query({ url: `${MAINTAINER.panoptoHost}/*` });
      if (!tab) {
        opened = tab = await chrome.tabs.create({ url: `${MAINTAINER.panoptoHost}/Panopto/Pages/Home.aspx`, active: false });
        await waitForLoad(tab.id);
      }
      status("Listing the course's recordings and fetching captions…");
      // Recordings already processed: the ones this copy of the extension has mapping files for.
      const index = await (await fetch(chrome.runtime.getURL("data/panopto/index.json"))).json().catch(() => ({}));
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: fetchRecordings,
        args: [MAINTAINER.panoptoFolder, index.sessions || []] });
      if (result.error === "signin") {
        await chrome.tabs.update(tab.id, { active: true });
        opened = null;   // keep the tab open so the user can sign in
        return status("Sign in to Panopto in the tab that just opened, then click “Check for new recordings” again.");
      }
      const lines = [`${result.total} recordings in the folder; ${result.recordings.length} new with captions.`];
      result.skipped.forEach(s => lines.push(`Skipped ${s}`));
      status(lines.join("\n"));
      if (!result.recordings.length) return;
      output = { recordings: result.recordings };
      $("maintList").replaceChildren(...result.recordings.map(r => {
        const li = document.createElement("li");
        li.textContent = `${r.recording_title} (${(r.captions_srt.match(/-->/g) || []).length} captions)`;
        return li;
      }));
      $("maintResult").style.display = "block";
    } catch (e) {
      status(`Something went wrong: ${e.message || e}`);
    } finally {
      if (opened) chrome.tabs.remove(opened.id);
      $("check").disabled = false;
    }
  };

  $("download").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(output, null, 1)], { type: "application/json" }));
    a.download = `inbox-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };

  $("send").onclick = async () => {
    $("send").disabled = true;
    try {
      const branch = $("maintainerBranch").value.trim() || MAINTAINER.branch;
      status(`Sending ${output.recordings.length} recording(s) to ${branch}…`);
      const res = await chrome.runtime.sendMessage({ type: "github_inbox", branch, inbox: output });
      if (res?.error) throw new Error(res.error);
      status(`Sent to ${res.repository}/${res.path} on ${res.branch}.\n` +
        `The process-recordings workflow starts within seconds and opens a pull request into ${res.branch} ` +
        `(or an issue if a recording fails its checks): https://github.com/${res.repository}/actions/workflows/process-recordings.yml`);
    } catch (e) {
      status(e.message || String(e));
    } finally {
      $("send").disabled = false;
    }
  };
})();
