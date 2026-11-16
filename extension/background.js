// Service worker: serves the bundled mapping files (data/panopto/<lecture>.json) to the content script.
// No network calls and no API keys: times and explanations are computed offline by the release pipeline.

const cache = {};
async function json(path) {
  try {
    const res = await fetch(chrome.runtime.getURL(path));
    return res.ok ? await res.json() : null;
  } catch (e) {
    return null;
  }
}

async function mapping(lecture) {
  if (!(lecture in cache)) {
    const index = await json("data/panopto/index.json");
    cache[lecture] = index?.lectures?.includes(lecture) ? await json(`data/panopto/${lecture}.json`) : null;
  }
  return cache[lecture];
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  (async () => {
    if (msg.type === "mapping") reply({ mapping: await mapping(msg.lecture) });
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
