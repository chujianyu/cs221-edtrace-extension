// Service worker: serves alignment data to the content script and calls Claude for explanations.
importScripts("defaults.js");

async function settings() {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULTS));
  const s = { ...DEFAULTS, ...stored };
  s.sessions = { ...DEFAULTS.sessions, ...(stored.sessions || {}) };
  return s;
}

const dataCache = {};
async function lectureData(lecture) {
  if (dataCache[lecture]) return dataCache[lecture];
  const list = await (await fetch(chrome.runtime.getURL("data/lectures.json"))).json();
  if (!list.includes(lecture)) return null;
  dataCache[lecture] = await (await fetch(chrome.runtime.getURL(`data/${lecture}.json`))).json();
  return dataCache[lecture];
}

function fmt(t) {
  t = Math.round(t);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const mm = String(m).padStart(h ? 2 : 1, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

const SYSTEM = `You are a teaching assistant for Stanford CS221 (Artificial Intelligence). A student is reading the
executable lecture notes and clicked one line. Explain that line for the student in 3-5 sentences of plain prose:
what the line does or says, and why it matters at this point in the lecture. Ground the explanation in the
professor's own words from the transcript excerpt (which comes from an automatic speech recognizer and may contain
errors such as "salsa" for SARSA); briefly quote or paraphrase him where it helps. If the excerpt is not about this
line, say so in one short clause and explain from the code and slide text instead. Do not invent details about the
lecture. No headings or bullet points.`;

function buildPrompt(p) {
  const captions = p.excerpt.map(([t, s]) => `[${fmt(t)}] ${s}`).join("\n");
  return `Lecture: ${p.lecture}
Clicked line ${p.line}:
${p.code}

Surrounding code:
${p.context}
${p.slide ? `\nText this line shows on screen:\n${p.slide}\n` : ""}
Transcript from the lecture recording around ${fmt(p.t)}, where the aligner says this line is explained:
${captions}`;
}

async function explain(p) {
  const s = await settings();
  if (!s.apiKey) return { error: "no_key" };
  const cacheKey = `exp:${p.lecture}:${p.line}:${p.t}:${s.model}`;
  const cached = (await chrome.storage.local.get(cacheKey))[cacheKey];
  if (cached) return { text: cached, cached: true };
  try {
    const res = await fetch(`${s.apiBase}/v1/messages`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-api-key": s.apiKey,
        "anthropic-version": "2023-06-01",
        "anthropic-dangerous-direct-browser-access": "true"
      },
      body: JSON.stringify({
        model: s.model,
        max_tokens: 500,
        system: SYSTEM,
        messages: [{ role: "user", content: buildPrompt(p) }]
      })
    });
    const body = await res.json();
    if (!res.ok) return { error: "api", detail: body?.error?.message || `HTTP ${res.status}` };
    const text = (body.content || []).filter(b => b.type === "text").map(b => b.text).join("\n").trim();
    await chrome.storage.local.set({ [cacheKey]: text });
    return { text };
  } catch (e) {
    return { error: "network", detail: String(e) };
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  (async () => {
    if (msg.type === "data") reply({ data: await lectureData(msg.lecture), settings: await settings() });
    else if (msg.type === "explain") reply(await explain(msg.payload));
    else if (msg.type === "options") { chrome.runtime.openOptionsPage(); reply({}); }
  })();
  return true; // async reply
});
