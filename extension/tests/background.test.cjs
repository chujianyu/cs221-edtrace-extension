const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const { webcrypto } = require('node:crypto');
const { TextEncoder } = require('node:util');

async function testUnavailableBundles(source) {
  for (const failure of ['not_found', 'fetch_rejected']) {
    for (const allowLiveExplanationFallback of [false, true]) {
      const apiCalls = [];
      const context = vm.createContext({
        AbortController, TextEncoder, crypto: webcrypto, importScripts(){},
        DEFAULTS: {apiKey:'test-key', apiBase:'https://api.anthropic.com', model:'test-model', allowLiveExplanationFallback},
        chrome: {action:{onClicked:{addListener(){}}},runtime:{getURL:x=>x,onMessage:{addListener(){}}},storage:{local:{get:async()=>({}),set:async()=>{}}}},
        fetch: async (url, options) => {
          if (url === 'data/lectures.json') return {ok:true,json:async()=>['test']};
          if (url === 'data/test.json') return {ok:true,json:async()=>({source_hash:'abc',explanations_file:'data/explanations/test.json'})};
          if (url === 'data/explanations/test.json') {
            if (failure === 'fetch_rejected') throw new TypeError('Failed to fetch');
            return {ok:false,status:404};
          }
          assert.equal(url, 'https://api.anthropic.com/v1/messages');
          apiCalls.push(JSON.parse(options.body));
          return {ok:true,json:async()=>({content:[{type:'text',text:'Live answer'}]})};
        }
      });
      vm.runInContext(source, context);
      const result = await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"abc",requestId:7,code:"x = 1",context:"x = 1",excerpt:[],t:0})', context);
      assert.equal(result.requestId, 7);
      if (allowLiveExplanationFallback) {
        assert.equal(result.text, 'Live answer', failure);
        assert.equal(result.origin, 'live_unreviewed');
        assert.equal(apiCalls.length, 1);
        assert.equal(apiCalls[0].model, 'test-model');
      } else {
        assert.equal(result.error, 'not_precomputed', failure);
        assert.equal(apiCalls.length, 0);
      }
    }
  }
}

async function runTests() {
  const source = fs.readFileSync(path.join(__dirname, '../background.js'), 'utf8');
  const data = {source_hash:'abc', compatible_source_hashes:['inspected'], explanations_file:'data/explanations/test.json'};
  let bundle = {schema_version:1, source_hash:'abc', artifact_id:'v1', lines:{'10':{what:['<img src=x onerror=alert(1)>'], lecture:[], support_state:'code_only'}}};
  const calls = [];
  const context = vm.createContext({
    AbortController, importScripts(){}, DEFAULTS:{apiKey:'',allowLiveExplanationFallback:false},
    chrome:{action:{onClicked:{addListener(){}}},runtime:{getURL:x=>x,onMessage:{addListener(){} }},storage:{local:{get:async()=>({}),set:async()=>{}}}},
    fetch:async url=>{calls.push(url);return {ok:true,json:async()=>url==='data/lectures.json'?['test']:url==='data/test.json'?data:bundle};}
  });
  vm.runInContext(source,context);
  const result=await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"abc",requestId:7})',context);
  assert.equal(result.origin,'precomputed');
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"inspected"})',context)).origin,'precomputed');
  assert.equal(result.what[0],'<img src=x onerror=alert(1)>');
  assert.equal(result.requestId,7);
  assert.equal(calls.some(x=>x.includes('anthropic')),false);
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"wrong"})',context)).error,'source_mismatch');
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"99",sourceHash:"abc"})',context)).error,'not_precomputed');
  vm.runInContext('delete explanationCache.test',context);
  bundle={...bundle,schema_version:99};
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"abc"})',context)).error,'bundle_invalid');
  vm.runInContext('DEFAULTS.allowLiveExplanationFallback = true', context);
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"abc"})',context)).error,'bundle_invalid');
  bundle={...bundle,schema_version:1,source_hash:'different'};
  assert.equal((await vm.runInContext('explain({lecture:"test",line:"10",sourceHash:"abc"})',context)).error,'bundle_invalid');
  assert.equal(calls.some(x=>x.includes('anthropic')),false);
  await testUnavailableBundles(source);
  console.log('background contract tests passed');
}
module.exports = runTests;
if (require.main === module) runTests().catch(error=>{console.error(error);process.exitCode=1;});
