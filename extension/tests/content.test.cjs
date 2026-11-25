const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');

class Element {
  constructor(tag, text = '') {
    this.tagName = tag;
    this.children = [];
    this.parent = null;
    this.text = text;
    this.classList = {add(){},remove(){}};
  }
  append(...nodes) { for (const node of nodes) { node.parent = this; this.children.push(node); } }
  get isConnected() { return this.root || Boolean(this.parent?.isConnected); }
  set textContent(value) { this.text = value; this.children.forEach(n => n.parent=null); this.children=[]; }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(' '); }
  remove() { if(this.parent) this.parent.children=this.parent.children.filter(n=>n!==this); this.parent=null; }
  cloneNode() { return new Element(this.tagName,this.textContent); }
  querySelectorAll() { return []; }
}

// A mapping file (docs/panopto-mapping.md) for notes "x = 1\ny = 2\n": only line 2 has a moment.
const MAPPING = {format:1, lecture:'test', file:'test.py', recordings:[
  {term:'Autumn 2026', date:'2026-10-15', panopto:{host:'https://example.com', session:'sess-new'}, lines:[{code:'y = 2', t:30}]},
  {term:'Autumn 2025', date:'2025-10-16', panopto:{host:'https://example.com', session:'sess-old'}, lines:[{code:'z = 3', t:99}]}]};

async function harness(liveSource='x = 1\ny = 2\n', mapping=MAPPING) {
  const body=new Element('body');body.root=true;
  const listeners={};
  let invalidated=false;
  const pending=[];
  const cancelled=[];
  const context=vm.createContext({
    URLSearchParams, TextEncoder, crypto:webcrypto,
    location:{search:'?trace=test',pathname:'/lectures/'},
    document:{body,createElement:tag=>new Element(tag),addEventListener:(type,fn)=>listeners[type]=fn},
    fetch:async()=>({json:async()=>({files:{'test.py':liveSource}})}),
    chrome:{runtime:{sendMessage:message=>{
      if(invalidated)throw new Error('Extension context invalidated.');
      if(message.type==='mapping')return Promise.resolve({mapping});
      if(message.type==='cancelExplanation'){cancelled.push(message.requestId);return Promise.resolve({});}
      return new Promise(resolve=>pending.push({message,resolve}));
    }}}
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../mapping_match.js'),'utf8'),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../content.js'),'utf8'),context);
  const lines=liveSource.split('\n');
  async function click(number) {
    const line=new Element('div',lines[number-1]);
    const num={textContent:String(number),closest:()=>line};
    await listeners.click({target:{closest:()=>num}});
  }
  return {body,pending,cancelled,click,invalidate:()=>{invalidated=true;}};
}

function find(node, test, out=[]) { if(test(node))out.push(node); node.children.forEach(c=>find(c,test,out)); return out; }
const tick = () => new Promise(resolve=>setImmediate(resolve));

async function runTests() {
  // Time and Watch link come from the mapping file, matched by exact text.
  const evidence=await harness();
  await evidence.click(2);
  assert.ok(evidence.body.textContent.includes('Explained in the lecture at'));
  assert.ok(evidence.body.textContent.includes('0:30'));
  const watch=find(evidence.body,n=>n.tagName==='a'&&n.href)[0];
  assert.equal(watch.href,'https://example.com/Panopto/Pages/Viewer.aspx?id=sess-new&start=28');
  assert.ok(!evidence.body.textContent.includes('Nearby speech'),'mapping files carry no transcript');
  const request=evidence.pending[0];
  assert.equal(request.message.payload.line,'2');
  request.resolve({requestId:request.message.payload.requestId,origin:'precomputed',
    what:['Function: keep this explanation.'],review_status:'unreviewed',
    lecture:[
      {text:'DUPLICATE nearby claim',quote:'DUPLICATE nearby quote',t:30.4},
      {text:'KEEP missing caption',quote:'Evidence not in nearby rows',t:211},
      {text:'KEEP distant claim',quote:'Distant evidence',t:300}
    ]});
  await tick();
  assert.ok(evidence.body.textContent.includes('Function: keep this explanation.'));
  assert.ok(evidence.body.textContent.includes('AI-generated · unreviewed'));
  assert.ok(evidence.body.textContent.includes('KEEP missing caption'));
  assert.ok(evidence.body.textContent.includes('KEEP distant claim'));
  assert.ok(evidence.body.textContent.includes('Evidence not in nearby rows'));
  assert.ok(evidence.body.textContent.includes('Distant evidence'));
  assert.ok(evidence.body.textContent.includes('Additional lecture timestamps'));
  assert.ok(evidence.body.textContent.includes('Lecture evidence at 3:31'));
  assert.ok(evidence.body.textContent.includes('Lecture evidence at 5:00'));
  const evidenceLinks=[];
  function collectEvidenceLinks(node){
    if(node.tagName==='a' && node.textContent.startsWith('Lecture evidence at'))evidenceLinks.push(node);
    node.children.forEach(collectEvidenceLinks);
  }
  collectEvidenceLinks(evidence.body);
  assert.equal(evidenceLinks.length,2);
  assert.ok(evidenceLinks[0].href.endsWith('&start=209'));
  assert.equal(evidenceLinks[0].rel,'noopener');
  const populatedBadges=[];
  function collectPopulatedBadges(node){
    if(node.text==='AI-generated · unreviewed')populatedBadges.push(node);
    node.children.forEach(collectPopulatedBadges);
  }
  collectPopulatedBadges(evidence.body);
  assert.equal(populatedBadges.length,1);
  assert.notEqual(populatedBadges[0].parent.children.at(-1),populatedBadges[0],
    'additional timestamp suggestions should be restored after the review badge');
  assert.ok(!evidence.body.textContent.includes('No lecture discussion identified'));
  const invalidEvidence = await harness();
  await invalidEvidence.click(2);
  const invalidRequest = invalidEvidence.pending[0];
  invalidRequest.resolve({requestId:invalidRequest.message.payload.requestId,origin:'precomputed',
    what:['Saved explanation'],lecture:[{t:null},{t:-1},{t:'50'},{t:30.1}],review_status:'unreviewed'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(!invalidEvidence.body.textContent.includes('Additional lecture timestamps'));
  assert.ok(invalidEvidence.body.textContent.includes('Explained in the lecture at'));
  const thresholdMapping=JSON.parse(JSON.stringify(MAPPING));
  thresholdMapping.recordings[0].lines[0].t=500;
  const threshold = await harness(undefined, thresholdMapping);
  await threshold.click(2);
  const thresholdRequest = threshold.pending[0];
  thresholdRequest.resolve({requestId:thresholdRequest.message.payload.requestId,origin:'precomputed',
    what:['Saved explanation'],review_status:'unreviewed',
    lecture:[319,320,321,679,680,681].map(t=>({t,text:`candidate-${t}`}))});
  await new Promise(resolve=>setImmediate(resolve));
  for(const t of [319,681])assert.ok(threshold.body.textContent.includes(`candidate-${t}`));
  for(const t of [320,321,679,680])assert.ok(!threshold.body.textContent.includes(`candidate-${t}`));
  for (const search_basis of ['full', 'window']) {
    const emptyLecture = await harness();
    await emptyLecture.click(2);
    const pending = emptyLecture.pending[0];
    pending.resolve({requestId:pending.message.payload.requestId,origin:'precomputed',
      what:['Function: keep the code explanation.'],lecture:[],
      review_status:'unreviewed',search_basis});
    await new Promise(resolve=>setImmediate(resolve));
    assert.ok(emptyLecture.body.textContent.includes('Explained in the lecture at'));
    assert.ok(emptyLecture.body.textContent.includes('Function: keep the code explanation.'));
    assert.ok(emptyLecture.body.textContent.includes('AI-generated · unreviewed'));
    assert.ok(!emptyLecture.body.textContent.includes('No lecture discussion identified'));
    assert.ok(!emptyLecture.body.textContent.includes('No discussion found in the searched section'));
    const badges=[];
    function collectBadges(node){
      if(node.text==='AI-generated · unreviewed')badges.push(node);
      node.children.forEach(collectBadges);
    }
    collectBadges(emptyLecture.body);
    assert.equal(badges.length,1);
    assert.equal(badges[0].parent.children.at(-1),badges[0],
      'empty lecture evidence must render nothing after the review badge');
  }
  // The live source hash goes with every explanation request; the worker checks it against the bundle.
  const hash=Buffer.from(await webcrypto.subtle.digest('SHA-256',new TextEncoder().encode('x = 1\ny = 2\n'))).toString('hex');
  assert.equal(request.message.payload.sourceHash,hash);

  // A line without its own moment uses the nearest linked line, but the explanation stays on the clicked line.
  const nearest=await harness();
  await nearest.click(1);
  assert.ok(nearest.body.textContent.includes('nearest line'));
  assert.ok(nearest.body.textContent.includes('0:30'));
  assert.equal(nearest.pending[0].message.payload.line,'1','nearest timestamp must not replace exact target');

  // Edited lines: an edited line has no own link; an older recording can still cover a line.
  const older=await harness('z = 3\ny = 2\n');
  await older.click(1);
  assert.ok(older.body.textContent.includes('From an earlier recording (Autumn 2025, 2025-10-16)'));
  assert.equal(find(older.body,n=>n.tagName==='a'&&n.href)[0].href,'https://example.com/Panopto/Pages/Viewer.aspx?id=sess-old&start=97');

  // Additional evidence belongs to the saved explanation recording, even when
  // the primary matched line links to an older recording.
  const separateRecording=await harness('z = 3\ny = 2\n');
  await separateRecording.click(1);
  const separateRequest=separateRecording.pending[0];
  separateRequest.resolve({requestId:separateRequest.message.payload.requestId,origin:'precomputed',
    what:['Concept: Saved note.'],review_status:'unreviewed',
    explanationRecording:{host:'https://example.com',session:'sess-new'},
    lecture:[{text:'Supplementary definition',quote:'Original evidence',t:400}]});
  await tick();
  const supplemental=find(separateRecording.body,n=>n.tagName==='a'&&n.textContent==='Lecture evidence at 6:40')[0];
  assert.ok(supplemental);assert.ok(supplemental.href.includes('id=sess-new&start=398'));

  // Notes with no mapping file: a clear message and no explanation request.
  const unlinked=await harness(undefined,null);
  await unlinked.click(2);
  assert.ok(unlinked.body.textContent.includes('No lecture recording has been linked to these notes yet.'));
  assert.equal(unlinked.pending.length,0);

  // Notes changed since the explanations were written.
  const stale=await harness('x = 99\ny = 2\n');
  await stale.click(2);
  stale.pending[0].resolve({requestId:stale.pending[0].message.payload.requestId,error:'source_mismatch'});
  await tick();
  assert.ok(stale.body.textContent.includes('The notes have changed since the explanations were written'));

  const disconnected=await harness();
  await disconnected.click(2);
  disconnected.invalidate();
  const settingsButton=find(disconnected.body,n=>n.onclick&&n.textContent.includes('Settings'))[0];
  assert.ok(settingsButton);
  settingsButton.onclick({preventDefault(){}});
  await tick();await tick();
  assert.ok(disconnected.body.textContent.includes('Refresh this lecture page'));
  await disconnected.click(1); // Cancellation must also tolerate synchronous throws.
  await tick();await tick();

  // Rapid clicks: the first request is cancelled and its late answer ignored; text is never parsed as HTML.
  const h=await harness();
  await h.click(1);
  await h.click(2);
  assert.equal(h.cancelled.length,1);
  const first=h.pending[0], second=h.pending[1];
  first.resolve({requestId:first.message.payload.requestId,text:'STALE RESPONSE'});
  await tick();
  assert.ok(!h.body.textContent.includes('STALE RESPONSE'));
  second.resolve({requestId:second.message.payload.requestId,origin:'precomputed',what:['<img onerror=alert(1)>'],lecture:[],review_status:'unreviewed'});
  await tick();
  assert.ok(h.body.textContent.includes('<img onerror=alert(1)>'));
  assert.ok(!find(h.body,n=>n.tagName==='img').length);

  const books=await harness();
  await books.click(2);
  books.pending[0].resolve({requestId:books.pending[0].message.payload.requestId,origin:'precomputed',
    what:['Concept: Compact factors reduce representation size.'],lecture:[],
    external:[{title:'Probabilistic Graphical Models',url:'https://pgm.stanford.edu/intro.pdf',pdf_page:4},
              {title:'Unsafe source',url:'javascript:alert(1)'}],
    evidence_map:[{note:0,sources:[{kind:'external',index:0},{kind:'external',index:1}]}]});
  await tick();
  assert.ok(books.body.textContent.includes('Textbook references'));
  assert.ok(books.body.textContent.includes('textbook'));
  const bookLinks=find(books.body,n=>n.tagName==='a'&&n.href?.startsWith('https://pgm.'));
  assert.equal(bookLinks.length,1);
  assert.equal(bookLinks[0].href,'https://pgm.stanford.edu/intro.pdf#page=4');
  assert.equal(bookLinks[0].rel,'noopener');
  assert.ok(!find(books.body,n=>n.tagName==='a'&&n.href?.startsWith('javascript:')).length);
}
module.exports=runTests;
if(require.main===module)runTests().then(()=>console.log('content tests passed')).catch(e=>{console.error(e);process.exitCode=1;});
