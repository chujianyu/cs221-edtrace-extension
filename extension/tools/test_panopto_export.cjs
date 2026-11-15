// Run: node --test extension/tools/test_panopto_export.cjs
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { parseCaption, createBundle, collect } = require('../panopto_export.js');
const session = 'f84d385a-47f1-4a23-8b87-b4c20169e8ef';
const url = `https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=${session}`;

test('caption parser preserves speech and whole-second recording time', () => {
  assert.deepEqual(parseCaption('row', 'Some speech.\nMore speech.\n1:02:03'),
    { id: 'row', seconds: 3723, time: '1:02:03', text: 'Some speech. More speech.' });
  for (const text of ['no timestamp', 'text\n1:99', 'text\n1:60:00', '5:55']) assert.throws(() => parseCaption('row', text));
});

test('bundle keeps equal-time distinct rows, sorts, and strips extra URL parameters', () => {
  const rows = [parseCaption('b', 'Second\n6:00'), parseCaption('a', 'First\n5:55'), parseCaption('c', 'Also first\n5:55')];
  const bundle = createBundle(rows, url + '&start=300&temporary=not-exported#fragment', 'Lecture', { passes: 2, stable: true });
  assert.equal(bundle.caption_count, 3);
  assert.equal(bundle.recording_url, url);
  assert.equal(bundle.transcript, 'First\n5:55\nAlso first\n5:55\nSecond\n6:00\n');
  assert.equal(bundle.session_id, session);
  assert.throws(() => createBundle([], url, 'Lecture', {}));
  assert.throws(() => createBundle(rows, 'https://example.org/', 'Lecture', {}));
});

test('edits to an already collected caption invalidate the capture', () => {
  assert.throws(() => createBundle([parseCaption('same', 'Old\n5:55'), parseCaption('same', 'Edited\n5:55')], url, 'Lecture', {}), /changed/);
});

function fixture() {
  const list = { scrollHeight: 800, clientHeight: 800 };
  const scroller = { scrollHeight: 800, clientHeight: 100, scrollTop: 125 };
  list.parentElement = scroller;
  const rows = Array.from({ length: 16 }, (_, i) => ({ id: `UserCreatedTranscript-${i}`, innerText: `Caption ${i}\n0:${String(i).padStart(2, '0')}`, parentElement: list }));
  const pane = { clientHeight: 100, scrollHeight: 100, scrollTop: 0,
    querySelector() { return this.querySelectorAll()[0]; },
    querySelectorAll() { const first = Math.floor(scroller.scrollTop / 50); return rows.slice(first, first + 3); } };
  scroller.parentElement = pane;
  const tab = { getAttribute() { return 'false'; }, click() { this.clicked = true; } };
  const doc = { location: { href: url }, getElementById(id) { return id === 'transcriptTabHeader' ? tab : pane; } };
  return { doc, rows, scroller, tab };
}

test('scroll scan collects virtualized rows and restores position after two passes', async () => {
  const f = fixture();
  const result = await collect(f.doc, { pause: async () => {} });
  assert.equal(result.rows.length, 16);
  assert.equal(result.scan.passes, 2);
  assert.equal(result.scan.stable, true);
  assert.equal(result.scan.server_total_verified, false);
  assert.equal(f.scroller.scrollTop, 125);
  assert.equal(f.tab.clicked, true);
});

test('cancel, recording change, and time limit stop collection', async () => {
  await assert.rejects(collect(fixture().doc, { cancelled: () => true }), /cancelled/);
  const f = fixture();
  await assert.rejects(collect(f.doc, { pause: async () => { f.doc.location.href = url.replace(session, 'a'.repeat(36)); } }), /changed/);
  await assert.rejects(collect(fixture().doc, { timeout: -1 }), /timed out/);
});

test('missing Captions tab reports login/viewer requirements', async () => {
  const doc = { location: { href: url }, getElementById() { return null; } };
  await assert.rejects(collect(doc), /Sign in/);
});

test('toolbar action only injects on supported Panopto viewers', async () => {
  let callback;
  const injections = [], badges = [];
  const chrome = { action: { onClicked: { addListener(fn) { callback = fn; } },
    async setBadgeText(x) { badges.push(x); }, async setTitle() {} },
    scripting: { async executeScript(x) { injections.push(x); } },
    runtime: { onMessage: { addListener() {} } } };
  vm.runInNewContext(fs.readFileSync(require.resolve('../background.js'), 'utf8'), { chrome, importScripts() {}, URL });
  await callback({ id: 7, url });
  assert.deepEqual(JSON.parse(JSON.stringify(injections)), [{ target: { tabId: 7 }, files: ['panopto_export.js'] }]);
  for (const bad of ['https://example.org/Panopto/Pages/Viewer.aspx', 'https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Auth/Login.aspx', 'chrome://extensions']) await callback({ id: 8, url: bad });
  assert.equal(injections.length, 1);
  assert.equal(badges.filter(x => x.text === '!').length, 3);
});
