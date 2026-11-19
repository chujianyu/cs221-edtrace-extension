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
  // Only setting left for regular users. The API key, live generation, per-lecture session IDs, model and hosts were
  // removed: session IDs come from the mapping files (recordings[].panopto.session), filled in by the release pipeline.
  const { useMappingFiles } = await chrome.storage.local.get("useMappingFiles");
  document.getElementById("useMappingFiles").checked = Boolean(useMappingFiles ?? DEFAULTS.useMappingFiles);

  document.getElementById("save").onclick = async () => {
    await chrome.storage.local.set({ useMappingFiles: document.getElementById("useMappingFiles").checked });
    // Clear values the removed settings may have saved in an earlier version.
    await chrome.storage.local.remove(["apiKey", "allowLiveExplanationFallback", "model", "apiBase", "panoptoHost", "sessions"]);
    const saved = document.getElementById("saved");
    saved.textContent = "Saved";
    setTimeout(() => { saved.textContent = ""; }, 1500);
  };
})();
