// Owner 11-28 ("DIY hint"): each help request in the conversation shows the frame where it went wrong with a button to mark it
// up; a typed hint is pinned to that moment (plain words, no codes); a sent drawn hint shows the time chip, the mark count, the
// person's words and the marked-up picture. The editor (hint_editor.js) sends only the fields the server takes.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const UI=path.join(__dirname,'../ui');
const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(UI,'chat02.js'),'utf8'),{window});
vm.runInNewContext(fs.readFileSync(path.join(UI,'hint_editor.js'),'utf8'),{window});
const {Chat02,HintEditor}=window;
const live=fs.readFileSync(path.join(UI,'live.js'),'utf8'),fv=fs.readFileSync(path.join(UI,'free_view.html'),'utf8'),index=fs.readFileSync(path.join(UI,'index.html'),'utf8');

const frames={e000006:{url:'/api/x/replays/e000006/overview.mp4',at:31.2,why:'safe motion refusal',tryNo:6,name:'Practice 6',executionId:'e000006'},
  e000002:{url:'/api/x/replays/e000002/overview.mp4',at:41,why:'the arm touched something and stopped',tryNo:2,name:'Practice 2',executionId:'e000002'}};
const opts=extra=>({attemptIds:new Map(),helpFrame:eid=>frames[eid]||null,hintPicture:p=>'/files/'+p,...extra});
function model(helps,wait){
  return {helps,attempts:[],current:{tries:[{number:2,ok:false,why:'the arm touched something and stopped'},{number:6,ok:false,why:'safe motion refusal'}],start:0},waitSeconds:120,
    status:{kind:'running',ended:false},wait:wait||null,activity:{items:[]},humanHints:helps.filter(h=>h.human)};
}
const ask={at:1795400000,executionId:'e000006',question:'How do I reach the handle?',content:'Try from the front.',provider:'advisor'};

// 11-28 (owner, C2-Final): a past help request carries a Watch ▶ to the practice before it; the picture of where it went wrong
// is in the NEEDS YOU card while the robot asks.
test('a past help request has a Watch ▶ to the practice before it; the NEEDS YOU card shows the frame in plain words',()=>{
  const html=Chat02.feed(model([ask]),opts({lookOnly:true,tryRecordings:new Map([[6,'a6']])}));
  assert.match(html,/Help #1 · the robot asks<\/b> · [^<]* <button type="button" class="c2-watch inline" data-c2-try="6"/);
  const m=model([],{execution_id:'e000006',question:'Again?',deadline_at:1795400100});Chat02.feed(m,opts({lookOnly:false}));
  const card=Chat02.needsYou(m,'');
  assert.match(card,/<small>Practice 6 · at 31 s · safe motion refusal<\/small>/);
  assert.match(card,/src="\/api\/x\/replays\/e000006\/overview\.mp4#t=31\.2"/,'the frame shows the stop moment of that practice');
  assert.match(card,/data-c2-try="6">Watch ▶<\/button><button type="button" class="c2-link" data-hint-open="e000006" data-hint-mode="edit">Open to mark up →/);
});

test('while the robot asks, its card opens the editor to mark up',()=>{
  const m=model([],{execution_id:'e000002',question:'Where now?',deadline_at:1795400100});Chat02.feed(m,opts({lookOnly:false}));
  // 11-28 (conversation redesign): the request sits in the pinned NEEDS YOU card, with its picture beside its words.
  assert.match(Chat02.needsYou(m,'<form></form>'),/<section class="c2-needs" data-feed-wait[\s\S]*NEEDS YOU[\s\S]*data-hint-open="e000002" data-hint-mode="edit"[\s\S]*Open to mark up →[\s\S]*<form><\/form><\/section>/);
});

test('a help with no recording has no card, and nothing breaks',()=>{
  const html=Chat02.feed(model([{...ask,executionId:'e000009'}]),opts());
  assert.doesNotMatch(html,/c2-frame/);assert.match(html,/Help #1 · the robot asks/);
});

test('the typed hint is pinned to the moment: thumbnail and plain words, never a code like "@ P2 0:41"',()=>{
  Chat02.feed(model([]),opts());
  const chip=Chat02.pinChip('e000002');
  assert.match(chip,/data-hint-pinned="e000002"/);
  assert.match(chip,/<b>Practice 2 · at 41 s<\/b><em>the arm touched something and stopped<\/em>/);
  assert.match(chip,/class="c2-pen" data-hint-open="e000002" data-hint-mode="edit" aria-label="Open the picture editor"/);
  assert.doesNotMatch(chip,/[@＠]|\bP2\b|0:41/);
  assert.equal(Chat02.pinChip('e000777'),'','no moment, no chip');
});

test('a sent drawn hint shows the time chip, the mark count, the words and the picture; Dev\'s extra lines stay out of the bubble',()=>{
  const sent={...ask,executionId:'e000002',human:true,provider:'human',hintNo:1,typed:'Lift ① by the near rim.',
    content:'Lift ① by the near rim.\n\nThis hint is about Practice 2 (execution e000002), at 38–44 s into its replay.',
    hint:{anchor:{practice:2,name:'Practice 2',execution_id:'e000002',start:38,end:44,mode:'3d'},picture:'executions/e000002/human-hint.jpg',marks:[{n:1,kind:'pick'},{n:2,kind:'path3d'},{n:3,kind:'box3d'}]}};
  const html=Chat02.feed(model([sent]),opts());
  assert.match(html,/You · hint 1/);
  assert.match(html,/<button type="button" class="c2-pin" data-hint-jump="1"[^>]*><img src="\/files\/executions\/e000002\/human-hint\.jpg" alt=""><b>Practice 2 · 38–44 s<\/b><\/button>/);
  assert.match(html,/<span class="c2-marks">3 marks<\/span>/);
  assert.match(html,/Lift ① by the near rim\./);
  assert.doesNotMatch(html,/This hint is about/);
  assert.match(html,/class="c2-hintpic" data-hint-view="1"/);
  // A hint that only pins words to a moment: chip and words, no picture.
  const words={...sent,hint:{...sent.hint,picture:null,marks:[]}};
  const plain=Chat02.feed(model([words]),opts());
  assert.match(plain,/data-hint-jump="1"/);assert.doesNotMatch(plain,/c2-hintpic|c2-marks/);
});

test('a reply without a drawn hint looks as before',()=>{
  const html=Chat02.feed(model([{...ask,human:true,provider:'human',hintNo:1,content:'Go left.'}]),opts());
  assert.match(html,/<div class="c2-bubble"><div class="c2-meta">You · hint 1 · [^<]*<\/div><p>Go left\.<\/p><\/div>/);
});

test('LiteModel carries a person\'s drawn hint and typed words onto the help',()=>{
  assert.match(fs.readFileSync(path.join(UI,'lite_model.js'),'utf8'),/hint: human && answer\.hint && typeof answer\.hint === 'object' \? answer\.hint : null, typed: human && typeof answer\.typed === 'string'/);
});

test('the editor sends only the fields the server takes; drawing helpers stay in the page',()=>{
  const m=HintEditor.wire({kind:'pick',object:'bowl',side:'front',points:[[1,2,3]],box:[[0,0,0],[1,1,1]],ground:[[1,2,2]],label:'',colour:'#f5b800'},1);
  assert.deepEqual(JSON.parse(JSON.stringify(m)),{n:1,kind:'pick',object:'bowl',side:'front',points:[[1,2,3]],colour:'#f5b800'});
  assert.match(HintEditor.markText({kind:'path3d',from_object:'bowl',to_object:'shelf',direction:['up']}),/<b>path<\/b> · from bowl · to shelf · up/);
  assert.match(HintEditor.markText({kind:'pick'}),/unnamed part/);
});

test('the page loads the editor and wires card, pen, chip, picture and timeline mark',()=>{
  assert.match(index,/<script src="\.\/chat02\.js" defer><\/script><script src="\.\/hint_editor\.js" defer><\/script>/);
  for(const sel of ['[data-hint-open]','[data-hint-view]','[data-hint-jump]'])assert.ok(live.includes(`t.closest?.('${sel}')`),sel);
  assert.match(live,/body:JSON\.stringify\(\{cell:wait\.cell,execution_id:eid,content:payload\.text,hint:payload\.hint\}\)/,'a drawn hint goes to the existing reply route');
  assert.match(live,/send\(\{content:input\.value,assisted:form\.elements\.assisted\.checked,\.\.\.\(hint\?\{hint\}:\{\}\)\}\)/,'a typed hint carries its moment');
  assert.match(live,/class="op-attn-hintmark" role="button" tabindex="0" data-hint-jump=/,'the run timeline marks a drawn hint');
});

test('the 3D view stays look only: the hint tools exist only with ?hint=1 and add no network request',()=>{
  const block=fv.slice(fv.indexOf('const HINT = '),fv.indexOf('/* ---------- timeline marks'));
  assert.ok(block.length>1000);
  assert.match(block,/const HINT = QS\.get\('hint'\) === '1';/);
  assert.doesNotMatch(block,/fetch\(|XMLHttpRequest|WebSocket|sendBeacon/);
  assert.match(block,/postMessage\(\{source: 'attentionbench-free-view', type: 'hint-marks'/);
  assert.match(fv,/if \(HINT\) hintFrame\(vp\);/);
});

test('every hint video has its own replay key, so the page\'s video keeper never merges them',()=>{
  const m=model([ask],{execution_id:'e000006',question:'Again?',deadline_at:1795400100});
  const html=Chat02.feed(m,opts({lookOnly:false}))+Chat02.needsYou(m,'')+Chat02.pinChip('e000006');
  const keys=[...html.matchAll(/<video data-replay-key="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(keys,['hint-card:e000006:needs','hint-pin:e000006']);
  assert.equal((html.match(/<video /g)||[]).length,keys.length,'no video without a key');
});
