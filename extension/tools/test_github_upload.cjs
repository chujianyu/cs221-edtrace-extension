const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createBundle,parseCaption}=require('../panopto_export.js');
const uploader=require('../github_upload.js');
const fs=require('node:fs');
const vm=require('node:vm');
const session='f84d385a-47f1-4a23-8b87-b4c20169e8ef';
const capture=()=>createBundle([parseCaption('a','Speech with π\n5:55')],`https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=${session}`,'Lecture',{passes:2,stable:true,server_total_verified:false});
const settings={repository:'owner/project',branch:'codex/panopto-transcripts',lecture:'function_approximation'};

function fakeGitHub() {
  const calls=[];
  let head=null, committedFiles=new Map(),defaultFiles=new Map(),pendingFiles=[],counter=0;
  const respond=(status,data)=>({ok:status>=200&&status<300,status,json:async()=>data});
  const fetcher=async(url,options)=>{
    assert.ok(url.startsWith('https://api.github.com/repos/owner/project'));
    assert.equal(options.headers.Authorization,'Bearer test-token');
    assert.equal(options.redirect,'error');
    const path=url.slice('https://api.github.com/repos/owner/project'.length);
    const body=options.body?JSON.parse(options.body):null;
    calls.push({path,method:options.method,body});
    if(!path)return respond(200,{default_branch:'main',private:true});
    if(path==='/git/ref/heads/codex/panopto-transcripts')return head?respond(200,{object:{sha:head}}):respond(404,{});
    if(path==='/git/ref/heads/main')return respond(200,{object:{sha:'main-head'}});
    if(path.startsWith('/git/commits/'))return respond(200,{tree:{sha:'base-tree'}});
    if(path.startsWith('/contents/')) {
      const file=decodeURIComponent(path.slice('/contents/'.length).split('?')[0]);
      const files = path.endsWith('ref=main-head') ? defaultFiles : committedFiles;
      if ([...files.keys()].some(p => p === file || p.startsWith(file + '/'))) return respond(200,[]);
      return respond(404,{});
    }
    if(path==='/git/trees'){pendingFiles=body.tree;return respond(201,{sha:'new-tree'});}
    if(path==='/git/commits')return respond(201,{sha:`new-commit-${++counter}`});
    if(path==='/git/refs'||path==='/git/refs/heads/codex/panopto-transcripts') {
      assert.notEqual(body.force,true);
      head=body.sha;
      for(const file of pendingFiles)committedFiles.set(file.path,await uploader.blobHash(file.content));
      return respond(200,{object:{sha:head}});
    }
    throw Error('Unexpected API request '+path);
  };
  return {calls,fetcher,committedFiles,defaultFiles};
}

test('publishes exactly transcript and provenance in a dedicated branch',async()=>{
  const fake=fakeGitHub();
  const result=await uploader.upload(capture(),settings,'test-token',fake.fetcher);
  assert.match(result.url,/owner\/project\/blob\/new-commit-1\/alignment\/data\/function_approximation\//);
  const tree=fake.calls.find(c=>c.path==='/git/trees').body;
  assert.equal(tree.base_tree,'base-tree');
  assert.equal(tree.tree.length,2);
  assert.ok(tree.tree.some(f=>f.path.endsWith('/transcript.txt')));
  assert.ok(tree.tree.some(f=>f.path.endsWith('/transcript.panopto.metadata.json')));
  assert.equal(fake.calls.find(c=>c.path==='/git/refs').body.ref,'refs/heads/codex/panopto-transcripts');
});

test('existing lecture folder is skipped without another commit',async()=>{
  const fake=fakeGitHub(), bundle=capture();
  await uploader.upload(bundle,settings,'test-token',fake.fetcher);
  const result=await uploader.upload(bundle,settings,'test-token',fake.fetcher);
  assert.equal(result.skipped,true);
  assert.equal(fake.calls.filter(c=>c.path==='/git/commits').length,1);
});

test('different existing files are not overwritten',async()=>{
  const fake=fakeGitHub(), bundle=capture();
  await uploader.upload(bundle,settings,'test-token',fake.fetcher);
  fake.committedFiles.set([...fake.committedFiles.keys()][0],'conflicting-sha');
  const result=await uploader.upload(bundle,settings,'test-token',fake.fetcher);
  assert.equal(result.skipped,true);
  assert.match(result.message,/already exists/);
  assert.equal(fake.calls.filter(c=>c.path==='/git/commits').length,1);
});

test('capture validation rejects mismatched text, incomplete scans and non-Panopto URLs',async()=>{
  const a=capture();a.transcript='tampered';await assert.rejects(uploader.payload(a,settings.lecture),/does not match/);
  const b=capture();b.completeness.stable=false;await assert.rejects(uploader.payload(b,settings.lecture),/incomplete/);
  const c=capture();c.recording_url=`https://example.org/?id=${session}`;await assert.rejects(uploader.payload(c,settings.lecture),/recording identity/);
  assert.throws(()=>uploader.config({...settings,branch:'main'}),/dedicated/);
  assert.throws(()=>uploader.config({...settings,branch:'codex/../main'}),/dedicated/);
});

test('authentication failures are actionable and never echo the token',async()=>{
  await assert.rejects(uploader.check(settings,'secret-token',async()=>({ok:false,status:401})),error=>/expired or is invalid/.test(error.message)&&!error.message.includes('secret-token'));
  await assert.rejects(uploader.check(settings,'test-token',async()=>({ok:false,status:403})),/Contents access/);
});

test('existing branch updates are ordinary non-force updates',async()=>{
  const fake=fakeGitHub();
  await uploader.upload(capture(),settings,'test-token',fake.fetcher);
  const another=capture();another.captured_at_utc='a different export';
  await uploader.upload(another,{...settings,lecture:'policy_gradient'},'test-token',fake.fetcher);
  assert.equal(fake.calls.find(c=>c.method==='PATCH').body.force,false);
});

test('concurrent branch creation retries against the latest head',async()=>{
  const fake=fakeGitHub();let rejected=false;
  const fetcher=async(url,options)=>{
    if(!rejected&&url.endsWith('/git/refs')) {
      rejected=true;
      await fake.fetcher(url,options); // another uploader wins the same capture
      return {ok:false,status:422};
    }
    return fake.fetcher(url,options);
  };
  const result=await uploader.upload(capture(),settings,'test-token',fetcher);
  assert.equal(result.skipped,true);
});

test('background keeps tokens out of replies and rejects untrusted configuration',async()=>{
  let listener, removed=false, saved=null;
  const chrome={
    // An older version left the token in session storage; configuring moves it to local storage (persists).
    storage:{local:{async get(){return {githubUpload:settings};},async set(value){saved=value;},async remove(){removed=true;}},
      session:{async get(){return {githubToken:'private-session-token'};},async set(){},async remove(){}}},
    permissions:{async contains(){return true;}},
    action:{onClicked:{addListener(){}}},
    runtime:{getURL:p=>'chrome-extension://test/'+p,onMessage:{addListener(fn){listener=fn;}}}
  };
  vm.runInNewContext(fs.readFileSync(require.resolve('../background.js'),'utf8'),{chrome,URL,importScripts(){},
    GitHubTranscriptUpload:{async check(value){return {...value,visibility:'private'};}}});
  const send=(message,sender)=>new Promise(resolve=>listener(message,sender,resolve));
  const status=await send({type:'github_status'},{url:'https://example.org'});
  assert.equal(status.configured,true);
  assert.ok(!JSON.stringify(status).includes('private-session-token'));
  const rejected=await send({type:'github_forget'},{url:'https://example.org'});
  assert.match(rejected.error,/extension settings/);
  assert.equal(removed,false);
  const checked=await send({type:'github_configure',config:settings},{url:'chrome-extension://test/options.html'});
  assert.equal(checked.ok,true);
  assert.equal(saved.githubToken,'private-session-token');
  assert.deepEqual(saved.githubUpload.repository,settings.repository);
  assert.ok(!JSON.stringify(checked).includes('private-session-token'));
  const rejectedUpload=await send({type:'github_upload',bundle:capture(),repository:settings.repository,branch:settings.branch},{url:'https://example.org',tab:{id:1}});
  assert.match(rejectedUpload.error,/matching Panopto/);
});


test('existing default-branch lecture is skipped even when upload branch is older',async()=>{
  const fake=fakeGitHub();
  await uploader.upload(capture(),{...settings,lecture:'other_lecture'},'test-token',fake.fetcher);
  fake.defaultFiles.set('alignment/data/function_approximation/trace.json','notes');
  const writes=fake.calls.filter(c=>c.method!=='GET').length;
  const result=await uploader.upload(capture(),settings,'test-token',fake.fetcher);
  assert.equal(result.skipped,true);
  assert.match(result.message,/alignment\/data\/function_approximation already exists/);
  assert.equal(fake.calls.filter(c=>c.method!=='GET').length,writes);
});

test('missing or unsafe lecture name fails before contacting GitHub',async()=>{
  for(const lecture of [undefined,'','../main','lecture/name','Lecture name']) {
    await assert.rejects(uploader.upload(capture(),{...settings,lecture},'test-token',()=>{throw Error('API must not be called');}),/lecture name/);
  }
});
