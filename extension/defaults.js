// Default settings. Only useMappingFiles can be changed on the options page; the rest are fixed here.
// apiKey / allowLiveExplanationFallback / model / apiBase belong to the live-generation fallback, which has no
// settings any more and so stays off. Panopto session IDs come from the mapping files; `sessions` below is only
// a fallback for the original per-lecture files.
const DEFAULTS = {
  apiKey: "",
  allowLiveExplanationFallback: false,
  model: "claude-sonnet-5-5",
  apiBase: "https://api.anthropic.com",
  panoptoHost: "https://stanford-pilot.hosted.panopto.com",
  // lecture (EdTrace trace name) -> Panopto session id
  sessions: {
    reinforcement_learning: "81931d75-f5d1-4a79-a114-b4c20169e8d8"
  },
  // Where timestamps come from.
  //   false: the original per-lecture files, data/<lecture>.json (line numbers, transcript, source; session IDs above).
  //   true:  the mapping files written by the release pipeline, data/panopto/<lecture>.json (exact-text matching,
  //          Panopto session inside the file; format in docs/panopto-mapping.md).
  // TODO: consolidate on the mapping files (move explanations and the nearby-speech view over), then remove this
  // flag, data/<lecture>.json, data/lectures.json and tools/build_data.py.
  useMappingFiles: false
};

// Maintainer mode ("Check for new recordings" / "Send to repo" on the options page).
// Keep in sync with release/course.json (recording_ingest_pipeline/tests/test_release.py checks this).
const MAINTAINER = {
  panoptoHost: "https://stanford-pilot.hosted.panopto.com",
  // the course's Panopto folder ("Fall 2026 - Artificial Intelligence: Principles and Techniques")
  panoptoFolder: "de5b1d5b-bdde-42e0-a5a7-b49d0157d713",
  // "Send to repo" writes a file here, on the repository connected under "Panopto → GitHub"
  inboxDir: "release/inbox",
  branch: "main"   // default branch for "Send to repo"; change it on the options page to test an unmerged branch
};
