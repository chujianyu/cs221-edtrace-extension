// Settings for maintainer mode. Keep in sync with release/course.json (a test checks this).
const MAINTAINER = {
  panoptoHost: "https://stanford-pilot.hosted.panopto.com",
  // the course's Panopto folder ("Fall 2026 - Artificial Intelligence: Principles and Techniques")
  panoptoFolder: "de5b1d5b-bdde-42e0-a5a7-b49d0157d713",
  // where "Send to repo" puts the file (the release pipeline watches this folder)
  repo: "chujianyu/cs221-edtrace-extension",
  branch: "main",   // default branch for "Send to repo"; a maintainer can override it in settings to test a branch
  inboxDir: "release/inbox"
};
