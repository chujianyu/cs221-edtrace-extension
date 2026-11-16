const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

async function runTests() {
  const source = fs.readFileSync(path.join(__dirname, '../background.js'), 'utf8');
  const data = {source_hash:'abc', compatible_source_hashes:['inspected'], explanations_file:'data/explanations/test.json'};
  let bundle = {schema_version:1, source_hash:'abc', artifact_id:'v1', lines:{'10':{what:['<img src=x onerror=alert(1)>'], lecture:[], support_state:'code_only'}}};
  const calls = [];
  const context = vm.createContext({
    AbortController, importScripts(){}, DEFAULTS:{apiKey:'',allowLiveExplanationFallback:false},
    chrome:{runtime:{getURL:x=>x,onMessage:{addListener(){} }},storage:{local:{get:async()=>({}),set:async()=>{}}}},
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
  console.log('background contract tests passed');
}
module.exports = runTests;
if (require.main === module) runTests().catch(error=>{console.error(error);process.exitCode=1;});
