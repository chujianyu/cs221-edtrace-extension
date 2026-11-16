// Default settings. Anything set on the options page overrides these.
const DEFAULTS = {
  apiKey: "",
  allowLiveExplanationFallback: false,
  model: "claude-sonnet-5-5",
  apiBase: "https://api.anthropic.com",
  panoptoHost: "https://stanford-pilot.hosted.panopto.com",
  // lecture (EdTrace trace name) -> Panopto session id
  sessions: {
    reinforcement_learning: "81931d75-f5d1-4a79-a114-b4c20169e8d8"
  }
};
