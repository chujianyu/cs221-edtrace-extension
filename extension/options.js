(async () => {
  const fields = ["apiKey", "model", "panoptoHost", "apiBase"];
  const stored = await chrome.storage.local.get([...fields, "sessions", "allowLiveExplanationFallback"]);
  const s = { ...DEFAULTS, ...stored, sessions: { ...DEFAULTS.sessions, ...(stored.sessions || {}) } };
  fields.forEach(f => { document.getElementById(f).value = s[f] || ""; });

  document.getElementById("allowLiveExplanationFallback").checked = Boolean(s.allowLiveExplanationFallback);

  const lectures = await (await fetch(chrome.runtime.getURL("data/lectures.json"))).json();
  const table = document.getElementById("sessions");
  lectures.forEach(lec => {
    const tr = document.createElement("tr");
    const td1 = document.createElement("td");
    td1.textContent = lec;
    const td2 = document.createElement("td");
    const input = document.createElement("input");
    input.dataset.lecture = lec;
    input.placeholder = "e.g. 81931d75-f5d1-4a79-a114-b4c20169e8d8";
    input.value = s.sessions[lec] || "";
    td2.append(input);
    tr.append(td1, td2);
    table.append(tr);
  });

  document.getElementById("save").onclick = async () => {
    const out = {};
    fields.forEach(f => { out[f] = document.getElementById(f).value.trim(); });
    out.allowLiveExplanationFallback = document.getElementById("allowLiveExplanationFallback").checked;
    out.sessions = {};
    table.querySelectorAll("input").forEach(i => {
      // accept a full Panopto URL too
      const v = i.value.trim();
      const m = v.match(/[?&]id=([0-9a-f-]{36})/i);
      if (v) out.sessions[i.dataset.lecture] = m ? m[1] : v;
    });
    await chrome.storage.local.set(out);
    const saved = document.getElementById("saved");
    saved.textContent = "Saved";
    setTimeout(() => { saved.textContent = ""; }, 1500);
  };
})();
