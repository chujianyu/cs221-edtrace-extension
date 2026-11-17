(async () => {
  const github = await chrome.runtime.sendMessage({ type: "github_status" });
  document.getElementById("githubRepo").value = github.config?.repository || "";
  document.getElementById("githubBranch").value = github.config?.branch || "codex/panopto-transcripts";
  const connection = document.getElementById("githubStatus");
  connection.textContent = github.configured ? `Connected to ${github.config.repository} (${github.config.visibility}).` : "GitHub is not connected for this browser session.";
  document.getElementById("githubConnect").onclick = async () => {
    try {
      // Call directly from the user gesture, before asynchronous validation.
      const granted = await chrome.permissions.request({ origins: ["https://api.github.com/*"] });
      if (!granted) throw new Error("GitHub access was not granted.");
      connection.textContent = "Checking GitHub access…";
      const result = await chrome.runtime.sendMessage({ type: "github_configure",
        config: { repository: document.getElementById("githubRepo").value.trim(), branch: document.getElementById("githubBranch").value.trim() },
        token: document.getElementById("githubToken").value.trim() });
      if (result.error) throw new Error(result.error);
      document.getElementById("githubToken").value = "";
      connection.textContent = `Connected: ${result.config.repository} (${result.config.visibility}) → ${result.config.branch}. Uploads have this repository's visibility.`;
    } catch (error) { connection.textContent = error.message; }
  };
  document.getElementById("githubForget").onclick = async () => {
    await chrome.runtime.sendMessage({ type: "github_forget" });
    document.getElementById("githubToken").value = "";
    connection.textContent = "Disconnected. The session token was removed.";
  };
  const fields = ["apiKey", "model", "panoptoHost", "apiBase"];
  const stored = await chrome.storage.local.get([...fields, "sessions", "allowLiveExplanationFallback"]);
  const s = { ...DEFAULTS, ...stored, sessions: { ...DEFAULTS.sessions, ...(stored.sessions || {}) } };
  fields.forEach(f => { document.getElementById(f).value = s[f] || ""; });

  document.getElementById("allowLiveExplanationFallback").checked = Boolean(s.allowLiveExplanationFallback);

  const lectures = await (await fetch(chrome.runtime.getURL("data/lectures.json"))).json();
  const table = document.getElementById("sessions");
  lectures.forEach(lec => {
    const tr = document.createElement("tr");
    const td1 = document.createElement("td");
    td1.textContent = lec;
    const td2 = document.createElement("td");
    const input = document.createElement("input");
    input.dataset.lecture = lec;
    input.placeholder = "e.g. 81931d75-f5d1-4a79-a114-b4c20169e8d8";
    input.value = s.sessions[lec] || "";
    td2.append(input);
    tr.append(td1, td2);
    table.append(tr);
  });

  document.getElementById("save").onclick = async () => {
    const out = {};
    fields.forEach(f => { out[f] = document.getElementById(f).value.trim(); });
    out.allowLiveExplanationFallback = document.getElementById("allowLiveExplanationFallback").checked;
    out.sessions = {};
    table.querySelectorAll("input").forEach(i => {
      // accept a full Panopto URL too
      const v = i.value.trim();
      const m = v.match(/[?&]id=([0-9a-f-]{36})/i);
      if (v) out.sessions[i.dataset.lecture] = m ? m[1] : v;
    });
    await chrome.storage.local.set(out);
    const saved = document.getElementById("saved");
    saved.textContent = "Saved";
    setTimeout(() => { saved.textContent = ""; }, 1500);
  };
})();
