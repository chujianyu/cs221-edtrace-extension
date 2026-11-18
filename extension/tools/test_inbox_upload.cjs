const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createBundle,parseCaption}=require('../panopto_export.js');
const uploader=require('../inbox_upload.js');
const fs=require('node:fs'),vm=require('node:vm');
const session='f84d385a-47f1-4a23-8b87-b4c20169e8ef';
const capture=()=>createBundle([parseCaption('a','Speech π\n5:55')],`https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=${session}`,'CS221 on 10/20/2026 (Tue)',{passes:2,stable:true,server_total_verified:false});
const settings={repository:'owner/project',branch:'feature/release-integration'};
function fakeGitHub() {
 const calls=[],files=new Map();let head='initial',posted=[],counter=0,workflow=true,race=false;
 const response=(status,data)=>({ok:status<300,status,json:async()=>data});
 const fetcher=async(url,opts)=>{
  assert.ok(url.startsWith('https://api.github.com/repos/owner/project'));
  assert.equal(opts.headers.Authorization,'Bearer test-token');assert.equal(opts.redirect,'error');
  const path=url.slice('https://api.github.com/repos/owner/project'.length),body=opts.body&&JSON.parse(opts.body);
  calls.push({path,method:opts.method,body});
  if(!path)return response(200,{default_branch:'main',private:true});
  if(path==='/git/ref/heads/main')return response(200,{object:{sha:'main-head'}});
  if(path==='/git/ref/heads/feature/release-integration')return response(200,{object:{sha:head}});
  if(path.startsWith('/contents/')){
   const [name,query]=path.slice('/contents/'.length).split('?');
   if(name==='.github/workflows/process-recordings.yml')return workflow?response(200,{type:'file'}):response(404,{});
   const selected=new URLSearchParams(query).get('ref');
   const visible=[...files].filter(([key])=>selected!=='main-head'||key.startsWith('main:'));
   if(name==='release/inbox')return response(200,visible.filter(([key])=>key.replace(/^main:/,'').startsWith('release/inbox/')).map(([key])=>({type:'file',name:key.split('/').at(-1)})));
   const value=files.get((selected==='main-head'?'main:':'')+decodeURIComponent(name));
   if(value===undefined)return response(404,{});
   const content=Buffer.from(JSON.stringify(value)).toString('base64');
   return response(200,{type:'file',encoding:'base64',content,size:content.length});
  }
  if(path.startsWith('/git/commits/'))return response(200,{tree:{sha:'tree'}});
  if(path==='/git/trees'){posted=body.tree;return response(201,{sha:'new-tree'});}
  if(path==='/git/commits')return response(201,{sha:`commit-${++counter}`});
  if(path==='/git/refs/heads/feature/release-integration'){
   assert.equal(body.force,false);for(const f of posted)files.set(f.path,JSON.parse(f.content));head=body.sha;
   if(race){race=false;return response(422,{});}return response(200,{});
  }
  throw Error('Unexpected request '+path);
 };
 return {fetcher,calls,files,noWorkflow(){workflow=false;},race(){race=true;}};
}
test('uploads only deterministic inbox input and preserves whole capture',async()=>{
 const fake=fakeGitHub(),bundle=capture();assert.equal((await uploader.upload(bundle,settings,'test-token',fake.fetcher)).skipped,false);
 const tree=fake.calls.find(c=>c.path==='/git/trees').body.tree;
 assert.equal(tree.length,1);assert.equal(tree[0].path,`release/inbox/panopto-${session}.json`);
 assert.deepEqual(JSON.parse(tree[0].content).recordings[0].captions_capture,bundle);
});
test('repeated exports skip pending recording without writes',async()=>{
 const fake=fakeGitHub();await uploader.upload(capture(),settings,'test-token',fake.fetcher);fake.calls.length=0;
 const bundle=capture();bundle.captured_at_utc='new export';
 const result=await uploader.upload(bundle,settings,'test-token',fake.fetcher);
 assert.equal(result.skipped,true);assert.match(result.message,/already submitted/);assert.ok(fake.calls.every(c=>c.method==='GET'));
});
test('processed sessions on default branch skip older destination branch',async()=>{
 const fake=fakeGitHub();fake.files.set('main:release/recordings.json',{recordings:[{session}]});
 const result=await uploader.upload(capture(),settings,'test-token',fake.fetcher);
 assert.equal(result.skipped,true);assert.match(result.message,/already processed/);assert.ok(fake.calls.every(c=>c.method==='GET'));
});
test('batch inbox pending sessions are detected',async()=>{
 const fake=fakeGitHub();fake.files.set('release/inbox/batch.json',{recordings:[{recording_session_id:session}]});
 assert.equal((await uploader.upload(capture(),settings,'test-token',fake.fetcher)).skipped,true);
});
test('branch races retry fresh state without force and skip winning submission',async()=>{
 const fake=fakeGitHub();fake.race();assert.equal((await uploader.upload(capture(),settings,'test-token',fake.fetcher)).skipped,true);
 assert.equal(fake.calls.filter(c=>c.path==='/git/commits').length,1);
});
test('branch without release workflow is rejected before writes',async()=>{
 const fake=fakeGitHub();fake.noWorkflow();
 await assert.rejects(uploader.upload(capture(),settings,'test-token',fake.fetcher),/does not contain the release pipeline/);
 assert.ok(fake.calls.every(c=>c.method==='GET'));
});
test('invalid captures fail before network; auth error never echoes token',async()=>{
 for(const edit of [b=>b.transcript='tampered',b=>b.completeness.stable=false,b=>b.recording_url='https://evil.test',b=>b.captions[0].seconds=3]){
  const bundle=capture();edit(bundle);await assert.rejects(uploader.upload(bundle,settings,'test-token',()=>{throw Error('no API');}));
 }
 await assert.rejects(uploader.upload(capture(),settings,'secret-token',async()=>({ok:false,status:401})),e=>!e.message.includes('secret-token')&&/expired/.test(e.message));
});
test('worker hides tokens and restricts uploads to matching viewer in maintainer mode',async()=>{
 let listener,maintainer=true,uploaded=false;
 const chrome={storage:{local:{async get(){return {maintainer,githubBranch:settings.branch};}},session:{async get(){return {githubToken:'hidden'};}}},runtime:{onMessage:{addListener(fn){listener=fn;}}},action:{onClicked:{addListener(){}}}};
 vm.runInNewContext(fs.readFileSync(require.resolve('../background.js'),'utf8'),{chrome,URL,importScripts(){},MAINTAINER:{repo:settings.repository,branch:'main',panoptoHost:'https://stanford-pilot.hosted.panopto.com'},PanoptoInbox:{async upload(){uploaded=true;return {ok:true};}}});
 const send=(msg,sender={})=>new Promise(resolve=>listener(msg,sender,resolve));
 assert.ok(!JSON.stringify(await send({type:'github_status'})).includes('hidden'));
 const msg={type:'github_upload',bundle:capture(),repository:settings.repository,branch:settings.branch};
 assert.match((await send(msg,{tab:{id:1},url:'https://evil.test'})).error,/matching/);assert.equal(uploaded,false);
 assert.equal((await send(msg,{tab:{id:1},url:capture().recording_url})).ok,true);
 maintainer=false;assert.equal((await send({type:'github_status'})).configured,false);
});

test('settings Save grants API access and stores credentials only in trusted session storage',async()=>{
 const elements=new Map(),localWrites=[],sessionWrites=[],requests=[];let accessLevel;
 const element=id=>{if(!elements.has(id))elements.set(id,{value:'',style:{},checked:false,placeholder:''});return elements.get(id);};
 const chrome={runtime:{getURL:p=>p},storage:{local:{async get(){return {maintainer:true};},async set(v){localWrites.push(v);},async remove(){}},
 session:{async get(){return {};},async setAccessLevel(v){accessLevel=v.accessLevel;},async set(v){sessionWrites.push(v);},async remove(){}}},
 permissions:{async contains(){return true;},async request(v){requests.push(v);return true;}}};
 vm.runInNewContext(fs.readFileSync(require.resolve('../options.js'),'utf8'),{chrome,document:{getElementById:element},MAINTAINER:{repo:settings.repository,branch:settings.branch,inboxDir:'release/inbox',panoptoHost:'https://stanford-pilot.hosted.panopto.com'},fetch:async()=>({json:async()=>({lectures:[]})}),setTimeout(){}});
 await new Promise(resolve=>setImmediate(resolve));
 element('token').value='private-token';element('branch').value=settings.branch;
 await element('saveToken').onclick();
 assert.equal(accessLevel,'TRUSTED_CONTEXTS');assert.equal(sessionWrites[0].githubToken,'private-token');
 assert.ok(!JSON.stringify(localWrites).includes('private-token'));assert.equal(element('token').value,'');
 assert.ok(requests.some(v=>v.origins?.includes('https://api.github.com/*')));
});

test('large batch inboxes use blob API when Contents omits inline content',async()=>{
 const fake=fakeGitHub();fake.files.set('release/inbox/batch.json',{recordings:[{recording_session_id:session}]});
 let blobRead=false;
 const fetcher=async(url,opts)=>{
  if(url.includes('/contents/release/inbox/batch.json?'))return {ok:true,status:200,json:async()=>({type:'file',size:1500000,encoding:'none',sha:'a'.repeat(40)})};
  if(url.includes('/git/blobs/')){blobRead=true;return {ok:true,status:200,json:async()=>({size:1500000,encoding:'base64',content:Buffer.from(JSON.stringify({recordings:[{recording_session_id:session}]})).toString('base64')})};}
  return fake.fetcher(url,opts);
 };
 assert.equal((await uploader.upload(capture(),settings,'test-token',fetcher)).skipped,true);
 assert.equal(blobRead,true);
});
