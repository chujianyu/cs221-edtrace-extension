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

async function harness(liveSource='x = 1\ny = 2\n', approved=[], lineEntry={t:30,code:'y = 2',slide:''}) {
  const body=new Element('body');body.root=true;
  const listeners={};
  let invalidated=false;
  const pending=[];
  const cancelled=[];
  const source='x = 1\ny = 2\n';
  const data={source,compatible_source_hashes:approved,lines:{'2':lineEntry},transcript:[[30,'The second assignment.']]};
  const context=vm.createContext({
    URLSearchParams, TextEncoder, crypto:webcrypto,
    location:{search:'?trace=test',pathname:'/lectures/'},
    document:{body,createElement:tag=>new Element(tag),addEventListener:(type,fn)=>listeners[type]=fn},
    fetch:async()=>({json:async()=>({files:{'test.py':liveSource}})}),
    chrome:{runtime:{sendMessage:message=>{
      if(invalidated)throw new Error('Extension context invalidated.');
      if(message.type==='data')return Promise.resolve({data,settings:{sessions:{test:'id'},panoptoHost:'https://example.com'}});
      if(message.type==='cancelExplanation'){cancelled.push(message.requestId);return Promise.resolve({});}
      return new Promise(resolve=>pending.push({message,resolve}));
    }}}
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../content.js'),'utf8'),context);
  async function click(number) {
    const line=new Element('div',number===1?'x = 1':'y = 2');
    const num={textContent:String(number),closest:()=>line};
    await listeners.click({target:{closest:()=>num}});
  }
  return {body,pending,cancelled,click,invalidate:()=>{invalidated=true;}};
}

async function runTests() {
  const evidence=await harness();
  await evidence.click(2);
  const request=evidence.pending[0];
  request.resolve({requestId:request.message.payload.requestId,origin:'precomputed',
    what:['Function: keep this explanation.'],review_status:'unreviewed',
    lecture:[
      {text:'DUPLICATE nearby claim',quote:'DUPLICATE nearby quote',t:30.4},
      {text:'KEEP missing caption',quote:'Evidence not in nearby rows',t:50},
      {text:'KEEP distant claim',quote:'Distant evidence',t:100}
    ]});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(!evidence.body.textContent.includes('DUPLICATE'));
  assert.ok(!evidence.body.textContent.includes('Lecture evidence at 0:30'));
  assert.ok(evidence.body.textContent.includes('The second assignment.'));
  assert.ok(evidence.body.textContent.includes('Function: keep this explanation.'));
  assert.ok(evidence.body.textContent.includes('AI-generated · unreviewed'));
  assert.ok(!evidence.body.textContent.includes('KEEP missing caption'));
  assert.ok(!evidence.body.textContent.includes('KEEP distant claim'));
  assert.ok(!evidence.body.textContent.includes('Evidence not in nearby rows'));
  assert.ok(!evidence.body.textContent.includes('Distant evidence'));
  assert.ok(!evidence.body.textContent.includes('Lecture evidence at'));
  const populatedBadges=[];
  function collectPopulatedBadges(node){
    if(node.text==='AI-generated · unreviewed')populatedBadges.push(node);
    node.children.forEach(collectPopulatedBadges);
  }
  collectPopulatedBadges(evidence.body);
  assert.equal(populatedBadges.length,1);
  assert.equal(populatedBadges[0].parent.children.at(-1),populatedBadges[0],
    'populated lecture evidence must render nothing after the review badge');
  assert.ok(!evidence.body.textContent.includes('No lecture discussion identified'));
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
  const missingCode=await harness(undefined,[],{t:30});
  await missingCode.click(1);
  assert.equal(missingCode.pending.length,1,'timestamp metadata without code must still allow explanation');
  assert.ok(missingCode.body.textContent.includes('nearest line'));
  const disconnected=await harness();
  await disconnected.click(1);
  disconnected.invalidate();
  const buttons=[];
  function collect(node){if(node.onclick)buttons.push(node);node.children.forEach(collect);}
  collect(disconnected.body);
  const settingsButton=buttons.find(node=>node.textContent.includes('Settings'));
  assert.ok(settingsButton);
  settingsButton.onclick({preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));
  assert.ok(disconnected.body.textContent.includes('Refresh this lecture page'));
  await disconnected.click(2); // Cancellation must also tolerate synchronous throws.
  await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));
  const h=await harness();
  await h.click(1);
  assert.equal(h.pending[0].message.payload.line,'1','nearest timestamp must not replace exact target');
  await h.click(2);
  assert.equal(h.cancelled.length,1);
  const first=h.pending[0], second=h.pending[1];
  first.resolve({requestId:first.message.payload.requestId,text:'STALE RESPONSE'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(!h.body.textContent.includes('STALE RESPONSE'));
  second.resolve({requestId:second.message.payload.requestId,origin:'precomputed',what:['<img onerror=alert(1)>'],lecture:[],review_status:'unreviewed',search_basis:'window'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(h.body.textContent.includes('<img onerror=alert(1)>'));
  assert.ok(!h.body.textContent.includes('No discussion found in the searched section'));
  const tags=[];
  function visit(node){tags.push(node.tagName);node.children.forEach(visit);}
  visit(h.body);assert.ok(!tags.includes('img'));
  const inspected='x = 1  \ny = 2\n';
  const hash=Buffer.from(await webcrypto.subtle.digest('SHA-256',new TextEncoder().encode(inspected))).toString('hex');
  const compatible=await harness(inspected,[hash]);await compatible.click(1);
  assert.equal(compatible.pending.length,1);
  assert.equal(compatible.pending[0].message.payload.sourceHash,hash);
  const stale=await harness('x = 99\ny = 2\n');await stale.click(2);
  assert.equal(stale.pending.length,0);
  assert.ok(stale.body.textContent.includes('Could not verify this source version'));
}
module.exports=runTests;
if(require.main===module)runTests().then(()=>console.log('content tests passed')).catch(e=>{console.error(e);process.exitCode=1;});
