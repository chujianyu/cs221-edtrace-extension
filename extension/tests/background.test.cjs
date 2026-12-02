const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

// The worker serves the mapping files and nothing else to the lecture page; it has no explanation endpoint and
// fetches only files inside the extension.
async function runTests() {
  const source = fs.readFileSync(path.join(__dirname, '../background.js'), 'utf8');
  const files = {'data/panopto/index.json': {lectures: ['test']}, 'data/panopto/test.json': {format: 1, lecture: 'test'}};
  const calls = [];
  let onMessage = null;
  const context = vm.createContext({
    importScripts(){}, URL,
    chrome: {action:{onClicked:{addListener(){}}}, runtime:{getURL:x=>`chrome-extension://id/${x}`, openOptionsPage(){}, onMessage:{addListener:fn=>onMessage=fn}}},
    fetch: async url => {
      calls.push(url);
      const name = url.replace('chrome-extension://id/', '');
      if (!(name in files)) throw new TypeError('Failed to fetch');
      return {ok: true, json: async () => files[name]};
    }
  });
  vm.runInContext(source, context);
  const ask = message => new Promise(resolve => onMessage(message, {}, resolve));
  assert.deepEqual((await ask({type: 'mapping', lecture: 'test'})).mapping, files['data/panopto/test.json']);
  assert.equal((await ask({type: 'mapping', lecture: 'other'})).mapping, null);
  assert.ok(calls.every(url => url.startsWith('chrome-extension://id/data/panopto/')), calls.join(' '));
  assert.ok(!/anthropic|explainLive|data\/explanations/.test(source), 'no live generation or bundle reading left');
  const manifest = JSON.parse(fs.readFileSync(path.join(__dirname, '../manifest.json'), 'utf8'));
  assert.equal(manifest.host_permissions, undefined, 'no host access beyond the optional GitHub/Panopto grants');
  console.log('background contract tests passed');
}
module.exports = runTests;
if (require.main === module) runTests().catch(error=>{console.error(error);process.exitCode=1;});
