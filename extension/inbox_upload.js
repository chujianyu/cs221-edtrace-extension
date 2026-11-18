// Submit immutable capture inputs; the release pipeline owns generated lecture folders.
(() => {
  "use strict";
  const encoder = new TextEncoder();
  function validate(bundle) {
    if (bundle?.schema !== "cs221.panopto-captions.v1" || bundle.method !== "logged_in_viewer_dom" ||
        !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(bundle.session_id || "") || !Array.isArray(bundle.captions) ||
        !bundle.captions.length || bundle.caption_count !== bundle.captions.length ||
        bundle.completeness?.stable !== true || !Number.isInteger(bundle.completeness.passes) || bundle.completeness.passes < 2) {
      throw new Error("Capture is incomplete or not a Panopto viewer export.");
    }
    const url = new URL(bundle.recording_url);
    if (url.protocol !== "https:" || !/\.hosted\.panopto\.(com|eu)$/i.test(url.hostname) ||
        url.searchParams.get("id") !== bundle.session_id || url.pathname.toLowerCase() !== "/panopto/pages/viewer.aspx" || url.username || url.password) {
      throw new Error("Invalid recording identity in capture.");
    }
    let previous = -1;
    const seen = new Set();
    for (const row of bundle.captions) {
      const parts = typeof row.time === "string" && /^(?:\d+:)?\d{1,2}:[0-5]\d$/.test(row.time) ? row.time.split(":").map(Number) : [];
      const seconds = parts.reduce((a, b) => a * 60 + b, 0);
      if (!parts.length || (parts.length === 3 && parts[1] > 59) || !Number.isInteger(row.seconds) ||
          seconds !== row.seconds || seconds < previous || typeof row.id !== "string" || !row.id || seen.has(row.id) ||
          typeof row.text !== "string" || !row.text.trim() || /[\r\n]/.test(row.text)) throw new Error("Invalid or inconsistent caption rows.");
      seen.add(row.id); previous = seconds;
    }
    const transcript = bundle.captions.map(c => `${c.text}\n${c.time}\n`).join("");
    if (bundle.transcript !== transcript) throw new Error("Transcript does not match caption rows.");
    if (encoder.encode(transcript).length > 5 * 1024 * 1024) throw new Error("Transcript exceeds the 5 MB direct-upload limit.");

    if (typeof bundle.title !== "string" || !bundle.title.trim()) throw new Error("Recording title is required for lecture-date matching.");
    return bundle;
  }
  function client(token, fetcher = fetch) {
    if (typeof token !== "string" || !token.trim() || /\s/.test(token)) throw new Error("Enter a GitHub token in extension settings.");
    return async (path, method = "GET", body, missing = false) => {
      const response = await fetcher(`https://api.github.com${path}`, { method,
        headers: { Accept: "application/vnd.github+json", Authorization: `Bearer ${token}`,
          "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28" },
        ...(body ? { body: JSON.stringify(body) } : {}), redirect: "error", signal: AbortSignal.timeout(25000) });
      if (response.status === 404 && missing) return null;
      if (!response.ok) {
        const error = new Error(response.status === 401 ? "GitHub token expired or is invalid. Reconnect in extension settings."
          : response.status === 403 ? "GitHub denied this request. Check token Contents access, branch rules, or rate limits."
          : response.status === 404 ? "Repository is unavailable to this token. Check the repository and token selection."
          : `GitHub request failed (HTTP ${response.status}). Retry; no force update is used.`);
        error.status = response.status; throw error;
      }
      return response.json();
    };
  }


  function configuration(value) {
    const repository = value.repository, branch = value.branch;
    if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repository || "")) throw new Error("Repository must be owner/name.");
    if (!branch || !/^[A-Za-z0-9_./-]+$/.test(branch) || branch.includes("..") || branch.includes("//") ||
        branch.split("/").some(p => !p || p.startsWith(".") || p.endsWith(".") || p.endsWith(".lock"))) throw new Error("Invalid inbox branch.");
    return {repository, branch};
  }
  async function readJSON(api, base, path, head) {
    let item = await api(`${base}/contents/${path}?ref=${encodeURIComponent(head)}`, "GET", null, true);
    if (item === null) return null;
    if (item.type !== "file" || item.size > 20 * 1024 * 1024) throw new Error(`Cannot safely read pipeline input ${path}.`);
    // Contents omits inline data above 1 MB; large batch inboxes still need deduplication.
    if (item.encoding !== "base64" || !item.content) {
      if (!/^[a-f0-9]{40,64}$/.test(item.sha || "")) throw new Error(`Cannot read pipeline input ${path}.`);
      item = await api(`${base}/git/blobs/${item.sha}`);
    }
    if (item.encoding !== "base64" || !item.content || item.size > 20 * 1024 * 1024) throw new Error(`Cannot safely read pipeline input ${path}.`);
    return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(item.content.replace(/\s/g, "")), c => c.charCodeAt(0))));
  }

  function sessions(doc) {
    if (doc?.schema === "cs221.panopto-captions.v1") return [doc.session_id];
    if (!Array.isArray(doc?.recordings)) throw new Error("Invalid pipeline registry or inbox file.");
    return doc.recordings.map(r => r.session || r.recording_session_id);
  }
  async function pending(api, base, head, session) {
    const registry = await readJSON(api, base, "release/recordings.json", head);
    if (registry && sessions(registry).includes(session)) return {path:"release/recordings.json", reason:"already processed"};
    const files = await api(`${base}/contents/release/inbox?ref=${encodeURIComponent(head)}`, "GET", null, true);
    if (files === null) return null;
    if (!Array.isArray(files) || files.length >= 1000) throw new Error("Inbox listing is incomplete; check pending submissions manually.");
    for (const file of files) {
      if (file.type !== "file" || !/^[^/]+\.json$/.test(file.name)) continue;
      const path = `release/inbox/${encodeURIComponent(file.name)}`;
      const doc = await readJSON(api, base, path, head);
      if (doc && sessions(doc).includes(session)) return {path, reason:"already submitted and awaiting processing or review"};
    }
    return null;
  }
  async function upload(bundle, value, token, fetcher) {
    validate(bundle);
    const {repository, branch} = configuration(value), api = client(token, fetcher), base = `/repos/${repository}`;
    const repo = await api(base);
    const branchPath = branch.split("/").map(encodeURIComponent).join("/");
    const path = `release/inbox/panopto-${bundle.session_id}.json`;
    const recording = {recording_title:bundle.title, recording_session_id:bundle.session_id,
      recording_url:bundle.recording_url, captions_capture:bundle,
      captions_origin:"PR #2 logged-in viewer DOM capture; original displayed video times"};
    for (let attempt=0; attempt<3; attempt++) {
      const ref = await api(`${base}/git/ref/heads/${branchPath}`);
      const head = ref.object.sha;
      const defaultRef = await api(`${base}/git/ref/heads/${repo.default_branch.split("/").map(encodeURIComponent).join("/")}`);
      for (const checkHead of new Set([head, defaultRef.object.sha])) {
        const found = await pending(api, base, checkHead, bundle.session_id);
        if (found) return {skipped:true, message:`Skipped: recording ${found.reason}. No files were uploaded.`,
          url:`https://github.com/${repository}/blob/${checkHead}/${found.path}`};
      }
      if (await readJSON(api, base, path, head) !== null) throw new Error("The inbox path contains a different submission. Existing data was preserved.");
      const workflow = await api(`${base}/contents/.github/workflows/process-recordings.yml?ref=${encodeURIComponent(head)}`, "GET", null, true);
      if (!workflow) throw new Error("This branch does not contain the release pipeline. Select feature/release-integration in GitHub settings until the pipeline is merged.");
      const commit = await api(`${base}/git/commits/${head}`);
      const tree = await api(`${base}/git/trees`, "POST", {base_tree:commit.tree.sha,
        tree:[{path, mode:"100644", type:"blob", content:JSON.stringify({recordings:[recording]}, null, 2)+"\n"}]});
      const created = await api(`${base}/git/commits`, "POST", {message:`Submit Panopto recording ${bundle.session_id} to release pipeline`, tree:tree.sha, parents:[head]});
      try {
        await api(`${base}/git/refs/heads/${branchPath}`, "PATCH", {sha:created.sha, force:false});
        return {skipped:false, url:`https://github.com/${repository}/blob/${created.sha}/${path}`};
      } catch (error) { if (![409,422].includes(error.status) || attempt===2) throw error; }
    }
  }
  const exports = {validate, configuration, sessions, upload};
  if (typeof module !== "undefined" && module.exports) module.exports = exports;
  else globalThis.PanoptoInbox = exports;
})();
