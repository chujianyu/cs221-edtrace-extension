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

// A mapping file (docs/panopto-mapping.md) for notes "x = 1\ny = 2\n": only line 2 has a moment; the explanations
// table has notes for line 2 and for a line no recording covers.
const MAPPING = {format:1, lecture:'test', file:'test.py', recordings:[
  {term:'Autumn 2026', date:'2026-10-15', panopto:{host:'https://example.com', session:'sess-new'}, lines:[{code:'y = 2', t:30}]},
  {term:'Autumn 2025', date:'2025-10-16', panopto:{host:'https://example.com', session:'sess-old'}, lines:[{code:'z = 3', t:99}]}],
  explanations:[{code:'y = 2', notes:['Function: keep this explanation.', 'Second note.']},
                {code:'w = 0', notes:['Notes without a time.']},
                {code:'dup', copy:1, notes:['Second copy only.']},
                {code:'html', notes:['<img onerror=alert(1)>']}]};

async function harness(liveSource='x = 1\ny = 2\n', mapping=MAPPING) {
  const body=new Element('body');body.root=true;
  const listeners={};
  let invalidated=false;
  const sent=[];
  const context=vm.createContext({
    URLSearchParams, TextEncoder, crypto:webcrypto,
    location:{search:'?trace=test',pathname:'/lectures/'},
    document:{body,createElement:tag=>new Element(tag),addEventListener:(type,fn)=>listeners[type]=fn},
    fetch:async()=>({json:async()=>({files:{'test.py':liveSource}})}),
    chrome:{runtime:{sendMessage:message=>{
      if(invalidated)throw new Error('Extension context invalidated.');
      if(message.type==='mapping')return Promise.resolve({mapping});
      sent.push(message);
      return Promise.resolve({});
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
  return {body,sent,click,invalidate:()=>{invalidated=true;}};
}

function find(node, test, out=[]) { if(test(node))out.push(node); node.children.forEach(c=>find(c,test,out)); return out; }
const tick = () => new Promise(resolve=>setImmediate(resolve));

async function runTests() {
  // Time, Watch link and notes all come from the mapping file, matched by exact text; nothing else is requested.
  const linked=await harness();
  await linked.click(2);
  let text=linked.body.textContent;
  assert.ok(text.includes('Explained in the lecture at'));
  assert.ok(text.includes('0:30'));
  assert.equal(find(linked.body,n=>n.tagName==='a'&&n.href)[0].href,'https://example.com/Panopto/Pages/Viewer.aspx?id=sess-new&start=28');
  assert.ok(text.includes('Function: keep this explanation.') && text.includes('Second note.'));
  assert.equal(find(linked.body,n=>n.tagName==='li').length,2);
  assert.ok(text.includes('AI-generated · unreviewed'));
  assert.deepEqual(linked.sent,[],'only the mapping is requested from the worker');

  // A line with notes but no time (and no timed line nearby): the notes still show.
  const untimed=await harness('w = 0\n',MAPPING);
  await untimed.click(1);
  text=untimed.body.textContent;
  assert.ok(text.includes("This line isn't stepped through in the lecture"));
  assert.ok(text.includes('Notes without a time.'));
  assert.ok(!find(untimed.body,n=>n.tagName==='a'&&n.href?.startsWith('http')).length,'no Watch link without a time');

  // The nearest timed line lends its time, never its notes.
  const nearest=await harness();
  await nearest.click(1);
  text=nearest.body.textContent;
  assert.ok(text.includes('nearest line') && text.includes('0:30'));
  assert.ok(!text.includes('Function: keep this explanation.'));
  assert.ok(text.includes('No explanation is available for this line yet.'));

  // Edited notes: the edited line loses its time and notes; an older recording can still cover a line.
  const edited=await harness('z = 3\ny = 22\n');
  await edited.click(2);
  assert.ok(edited.body.textContent.includes('From an earlier recording (Autumn 2025, 2025-10-16)'));
  assert.ok(edited.body.textContent.includes('No explanation is available for this line yet.'));
  const older=await harness('z = 3\ny = 2\n');
  await older.click(1);
  assert.equal(find(older.body,n=>n.tagName==='a'&&n.href)[0].href,'https://example.com/Panopto/Pages/Viewer.aspx?id=sess-old&start=97');
  await older.click(2);
  assert.ok(older.body.textContent.includes('Function: keep this explanation.'),'unedited lines keep their notes');

  // Repeated text: notes go to the matching copy only.
  const dup=await harness('dup\ndup\n');
  await dup.click(1);
  assert.ok(!dup.body.textContent.includes('Second copy only.'));
  await dup.click(2);
  assert.ok(dup.body.textContent.includes('Second copy only.'));

  // Notes are text, never parsed as HTML.
  const html=await harness('html\n');
  await html.click(1);
  assert.ok(html.body.textContent.includes('<img onerror=alert(1)>'));
  assert.ok(!find(html.body,n=>n.tagName==='img').length);

  // Notes with no mapping file: a clear message.
  const unlinked=await harness(undefined,null);
  await unlinked.click(2);
  assert.ok(unlinked.body.textContent.includes('No lecture recording has been linked to these notes yet.'));

  // A mapping file without an explanations table (older files) still gives times.
  const noTable=JSON.parse(JSON.stringify(MAPPING)); delete noTable.explanations;
  const plain=await harness(undefined,noTable);
  await plain.click(2);
  assert.ok(plain.body.textContent.includes('0:30'));
  assert.ok(plain.body.textContent.includes('No explanation is available for this line yet.'));

  // A reloaded extension: the Settings link explains how to reconnect.
  const disconnected=await harness();
  await disconnected.click(2);
  disconnected.invalidate();
  const settingsButton=find(disconnected.body,n=>n.onclick&&n.textContent.includes('Settings'))[0];
  assert.ok(settingsButton);
  settingsButton.onclick({preventDefault(){}});
  await tick();await tick();
  assert.ok(disconnected.body.textContent.includes('Refresh this lecture page'));
}
module.exports=runTests;
if(require.main===module)runTests().then(()=>console.log('content tests passed')).catch(e=>{console.error(e);process.exitCode=1;});
