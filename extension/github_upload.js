// Direct extension uploads. Only api.github.com receives the saved GitHub token.
(() => {
  "use strict";
  const encoder = new TextEncoder();
  const branchDefault = "codex/panopto-transcripts";

  function config(value) {
    const repository = String(value?.repository || "").trim();
    const branch = String(value?.branch || branchDefault).trim();
    if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repository)) throw new Error("Repository must be owner/name.");
    if (!branch.startsWith("codex/") || !/^codex\/[A-Za-z0-9_./-]+$/.test(branch) ||
        branch.includes("..") || branch.includes("//") || branch.endsWith("/") ||
        branch.split("/").some(p => p.startsWith(".") || p.endsWith(".") || p.endsWith(".lock"))) {
      throw new Error("Use a dedicated codex/ branch, such as codex/panopto-transcripts.");
    }
    return { repository, branch };
  }

  async function hash(content, algorithm = "SHA-256") {
    const bytes = typeof content === "string" ? encoder.encode(content) : content;
    return [...new Uint8Array(await crypto.subtle.digest(algorithm, bytes))].map(b => b.toString(16).padStart(2, "0")).join("");
  }

  async function blobHash(content) {
    const body = encoder.encode(content), header = encoder.encode(`blob ${body.length}\0`);
    const bytes = new Uint8Array(header.length + body.length);
    bytes.set(header); bytes.set(body, header.length);
    return hash(bytes, "SHA-1");
  }

  function lectureName(value) {
    if (typeof value !== "string" || !/^[a-z0-9]+(?:_[a-z0-9]+)*$/.test(value)) throw new Error("Enter a lecture name such as function_approximation (lowercase words separated by underscores).");
    return value;
  }

  async function payload(bundle, lecture) {
    lecture = lectureName(lecture);
    if (bundle?.schema !== "cs221.panopto-captions.v1" || bundle.method !== "logged_in_viewer_dom" ||
        !/^[0-9a-f-]{36}$/i.test(bundle.session_id || "") || !Array.isArray(bundle.captions) ||
        !bundle.captions.length || bundle.caption_count !== bundle.captions.length ||
        bundle.completeness?.stable !== true || !Number.isInteger(bundle.completeness.passes) || bundle.completeness.passes < 2) {
      throw new Error("Capture is incomplete or not a Panopto viewer export.");
    }
    const url = new URL(bundle.recording_url);
    if (url.protocol !== "https:" || !/\.hosted\.panopto\.(com|eu)$/i.test(url.hostname) ||
        url.searchParams.get("id") !== bundle.session_id || url.username || url.password) {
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
    const digest = await hash(JSON.stringify(bundle, null, 2) + "\n");
    const metadata = { recording_url: bundle.recording_url, session_id: bundle.session_id,
      method: bundle.method, captured_at_utc: bundle.captured_at_utc ?? null, capture_sha256: digest,
      capture_caption_count: bundle.captions.length, selected_caption_count: bundle.captions.length,
      start_inclusive_seconds: 0, end_exclusive_seconds: null,
      timestamp_basis: "original recording time; no offset subtracted", timestamp_precision: "displayed whole seconds",
      completeness: bundle.completeness, transcript_sha256: await hash(transcript) };
    const prefix = `alignment/data/${lecture}`;
    return [{ path: `${prefix}/transcript.txt`, content: transcript },
      { path: `${prefix}/transcript.panopto.metadata.json`, content: JSON.stringify(metadata, null, 2) + "\n" }];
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

  async function check(value, token, fetcher) {
    const settings = config(value), api = client(token, fetcher);
    const repo = await api(`/repos/${settings.repository}`);
    return { ...settings, visibility: repo.private ? "private" : "public" };
  }

  async function upload(bundle, value, token, fetcher) {
    const settings = config(value), files = await payload(bundle, value.lecture), api = client(token, fetcher);
    const base = `/repos/${settings.repository}`;
    const repo = await api(base);
    const branchPath = settings.branch.split("/").map(encodeURIComponent).join("/");
    for (let attempt = 0; attempt < 3; attempt++) {
      const branch = await api(`${base}/git/ref/heads/${branchPath}`, "GET", null, true);
      const defaultHead = await api(`${base}/git/ref/heads/${repo.default_branch.split('/').map(encodeURIComponent).join('/')}`);
      const head = (branch || defaultHead).object.sha;
      const folder = `alignment/data/${lectureName(value.lecture)}`;
      // Check both branches: an older upload branch may lack lectures now on main.
      for (const ref of new Set([defaultHead.object.sha, head])) {
        const existing = await api(`${base}/contents/${folder}?ref=${encodeURIComponent(ref)}`, "GET", null, true);
        if (existing !== null) return { skipped: true, branch: settings.branch,
          message: `Skipped: ${folder} already exists. No files were uploaded.`,
          url: `https://github.com/${settings.repository}/tree/${ref}/${folder}` };
      }
      const commit = await api(`${base}/git/commits/${head}`);
      const changes = files.map(file => ({ ...file, mode: "100644", type: "blob" }));
      const link = sha => `https://github.com/${settings.repository}/blob/${sha}/${files[0].path}`;
      const tree = await api(`${base}/git/trees`, "POST", { base_tree: commit.tree.sha, tree: changes });
      const created = await api(`${base}/git/commits`, "POST", { message: `Import Panopto transcript ${bundle.session_id}`, tree: tree.sha, parents: [head] });
      try {
        if (branch) await api(`${base}/git/refs/heads/${branchPath}`, "PATCH", { sha: created.sha, force: false });
        else await api(`${base}/git/refs`, "POST", { ref: `refs/heads/${settings.branch}`, sha: created.sha });
        return { url: link(created.sha), branch: settings.branch, reused: false };
      } catch (error) {
        if (![409, 422].includes(error.status) || attempt === 2) throw error;
      }
    }
  }

  const exports = { lectureName, config, hash, blobHash, payload, check, upload };
  if (typeof module !== "undefined" && module.exports) module.exports = exports;
  else globalThis.GitHubTranscriptUpload = exports;
})();
