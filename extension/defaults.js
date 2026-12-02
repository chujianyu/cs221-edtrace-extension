// Maintainer mode ("Check for new recordings" / "Send to repo" on the options page).
// Keep in sync with release/course.json (recording_ingest_pipeline/tests/test_release.py checks this).
const MAINTAINER = {
  panoptoHost: "https://stanford-pilot.hosted.panopto.com",
  // the course's Panopto folder ("Fall 2026 - Artificial Intelligence: Principles and Techniques")
  panoptoFolder: "de5b1d5b-bdde-42e0-a5a7-b49d0157d713",
  // "Send to repo" writes a file here, on the repository connected in step 1 of maintainer mode
  inboxDir: "release/inbox",
  repository: "chujianyu/cs221-edtrace-extension",   // default for "GitHub repository" in step 1
  branch: "main"   // default branch for "Send to repo"; the pipeline starts by itself only on main
};
