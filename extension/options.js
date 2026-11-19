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
  // Nothing for regular users to set: timestamps and sessions come from the mapping files.
  const index = await (await fetch(chrome.runtime.getURL("data/panopto/index.json"))).json().catch(() => null);
  document.getElementById("lectures").textContent = index?.lectures?.join(", ") || "none";
  // Clear values that earlier versions' settings may have saved.
  await chrome.storage.local.remove(["apiKey", "allowLiveExplanationFallback", "model", "apiBase", "panoptoHost", "sessions", "useMappingFiles"]);
})();
