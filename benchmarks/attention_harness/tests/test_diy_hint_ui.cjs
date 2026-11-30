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
const J=x=>JSON.parse(JSON.stringify(x));
const live=fs.readFileSync(path.join(UI,'live.js'),'utf8'),fv=fs.readFileSync(path.join(UI,'free_view.html'),'utf8'),index=fs.readFileSync(path.join(UI,'index.html'),'utf8');

const frames={e000006:{url:'/api/x/replays/e000006/overview.mp4',at:31.2,why:'safe motion refusal',tryNo:6,name:'Practice 6',executionId:'e000006'},
  e000002:{url:'/api/x/replays/e000002/overview.mp4',at:41,why:'the arm touched something and stopped',tryNo:2,name:'Practice 2',executionId:'e000002'}};
const opts=extra=>({attemptIds:new Map(),helpFrame:eid=>frames[eid]||null,hintPicture:p=>'/files/'+p,...extra});
function model(helps,wait){
  return {helps,attempts:[],current:{tries:[{number:2,ok:false,why:'the arm touched something and stopped'},{number:6,ok:false,why:'safe motion refusal'}],start:0},waitSeconds:120,
    status:{kind:'running',ended:false},wait:wait||null,activity:{items:[]},humanHints:helps.filter(h=>h.human)};
}
const ask={at:1795400000,executionId:'e000006',question:'How do I reach the handle?',content:'Try from the front.',provider:'advisor'};

test('a help request shows the frame where it went wrong, in plain words, with a button to look closer',()=>{
  const html=Chat02.feed(model([ask]),opts({lookOnly:true}));
  assert.match(html,/<button type="button" class="c2-frame" data-hint-open="e000006" data-hint-mode="look"/);
  assert.match(html,/<span class="c2-frame-tag">Practice 6 · at 31 s · safe motion refusal<\/span>/);
  assert.match(html,/src="\/api\/x\/replays\/e000006\/overview\.mp4#t=31\.2"/,'the card shows the stop moment of that practice');
  assert.match(html,/Look closer/);
});

// 11-29 (owner: the pen and "Open to mark up" overlapped): while the robot asks, the pen "Mark up" in the reply box is the one way
// into the editor; the card's picture row keeps Watch only.
test('while the robot asks, the pen in the reply box is the one way to mark up',()=>{
  const html=Chat02.feed(model([],{execution_id:'e000002',question:'Where now?',deadline_at:1795400100}),opts({lookOnly:false}));
  assert.doesNotMatch(html,/Open to mark up|Look closer/);
  const live=require('node:fs').readFileSync(require('node:path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/class="c2-pen" data-hint-open="\$\{esc\(m\.wait\?\.execution_id\|\|''\)\}" data-hint-mode="edit"[^`]*<span>Mark up<\/span><\/button>`/);
});

test('a help with no recording has no card, and nothing breaks',()=>{
  const html=Chat02.feed(model([{...ask,executionId:'e000009'}]),opts());
  assert.doesNotMatch(html,/c2-frame/);assert.match(html,/Help #1 · Dev asks/);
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
  const html=Chat02.feed(model([ask],{execution_id:'e000006',question:'Again?',deadline_at:1795400100}),opts({lookOnly:false}))+Chat02.pinChip('e000006');
  const keys=[...html.matchAll(/<video data-replay-key="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(keys,['hint-card:e000006:ask','hint-card:e000006:needs','hint-pin:e000006'],'11-29: the waiting question is the NEEDS YOU card');
  assert.equal((html.match(/<video /g)||[]).length,keys.length,'no video without a key');
});

// 11-29 (owner: "我有点不知所措 不知道能做些什么…3d里面能涂涂画画吗？…3d里面要标注出问题的大概时间范围（时间轴里）").
const editor=fs.readFileSync(path.join(UI,'hint_editor.js'),'utf8'),css=fs.readFileSync(path.join(UI,'shell.css'),'utf8');
test('the editor opens with a 1-2-3 strip, tools with icons and tips, an example hint, and says why Send hint waits',()=>{
  // 11-29 (owner, layout A): one compact step line in the head; each step's detail line is its tooltip.
  for(const s of ['<b>Moment</b>','<b>Mark</b>','<b>Say</b>'])assert.ok(editor.includes(s),s);
  assert.match(editor,/\$\{steps\}\$\{ctx\.deadline/);
  assert.match(editor,/li\.title = li\.querySelector\('small'\)\.textContent/);
  assert.match(editor,/\['draw3d', 'Draw', '<path[^']*', 'Drag over the scene to draw · the line sticks to the surfaces under it'\]/);
  assert.match(editor,/title="\$\{esc\(tip\)\}"><svg viewBox="0 0 18 18" aria-hidden="true">\$\{icon\}<\/svg>\$\{l\}<\/button>/,'each 3D tool: icon, name, tip');
  assert.match(editor,/class="he-tip" data-he-tip>/);
  assert.match(editor,/No marks yet\. Optional: a sentence alone is fine\./);
  assert.match(editor,/send\.disabled = !ready;[^\n]*'Type what to do, or add a mark'/);
  assert.match(css,/\.he-steps\{/);
});
test('a line drawn in 3D is a mark like the others: listed in words, its colour kept, sent as draw3d',()=>{
  assert.match(HintEditor.markText({kind:'draw3d',from_object:'handle',to_object:'counter'}),/<b>drawn<\/b> in 3D · from handle · to counter/);
  assert.match(HintEditor.markText({kind:'draw3d',object:'drawer'}),/over drawer/);
  assert.deepEqual(J(HintEditor.wire({kind:'draw3d',object:'drawer',points:[[1,2,3],[1,2,4]],colour:'#2f6fd6'},2)),{n:2,kind:'draw3d',object:'drawer',points:[[1,2,3],[1,2,4]],colour:'#2f6fd6'});
  const block=fv.slice(fv.indexOf('const HINT = '),fv.indexOf('/* ---------- timeline marks'));
  assert.match(block,/function strokeAdd\(cx, cy\)[\s\S]*hit = pickAt\(/,'every stroke point is picked on the scene surface');
  assert.match(block,/\{capture: true\}/,'the pen takes the left button before the orbit handlers');
  assert.doesNotMatch(block,/fetch\(|XMLHttpRequest|WebSocket|sendBeacon/);
});
// 11-29 round 2 (owner: "Keep-out box这个没用可以删了 / 然后图片栏改成和 前面常驻的底下对话框一样 / … 是不是不需要出现 p？是不是default
// 出现attempt的replay，而且应该是类似于一个控件去进行切换的…时间轴应该放在视频里，然后再下面标注关键错误的位置").
test('no keep-out box anywhere: not a tool, not drawn in 3D, not a mark kind',()=>{
  assert.doesNotMatch(editor,/box3d|Keep-out/);
  const block=fv.slice(fv.indexOf('const HINT = '),fv.indexOf('/* ---------- timeline marks'));
  assert.doesNotMatch(block,/'box3d'|kind: 'box3d'/);
  assert.doesNotMatch(fs.readFileSync(path.join(UI,'../dev_agent_hint.py'),'utf8'),/KINDS = \{[^}]*box3d/);
});
test('a recording switcher (newest first, the asked-about one by default) replaces the P1…Pn strip',()=>{
  assert.doesNotMatch(editor,/he-seg-p|data-he-track|'P' \+ p\.tryNo/);
  assert.match(editor,/practice: practices\.find\(p => p\.executionId === start\.executionId\)/,'opens on the recording the robot asks about');
  assert.match(editor,/const list = practices\.slice\(\)\.reverse\(\);/,'newest first');
  assert.match(editor,/<ul class="he-recmenu" role="listbox" aria-label="Recording" data-he-recmenu hidden>/);
  assert.match(editor,/the robot asks about this one/);
});
test('the time axis is the player\'s scrubber; the key errors are marked under it; a click on a mark or the shade picks that moment',()=>{
  assert.match(editor,/<div class="he-player" data-he-player>[\s\S]*?<div class="he-stage" data-he-stage><\/div><div class="he-scrub" data-he-scrub><\/div><\/div>/);
  // 11-29: the picture's own buttons (hide toolbar, full screen) and the practice picker sit on the player.
  assert.match(editor,/data-he-hidetools aria-pressed="false" aria-label="Hide toolbar"/);
  assert.match(editor,/data-he-full aria-label="Full screen"/);
  assert.match(editor,/player\.requestFullscreen \? player\.requestFullscreen\(\) : Promise\.reject\(\)/);
  assert.match(css,/\.he-notools \.he-tools,\.he-notools \.he-tips\{display:none\}/);
  assert.match(editor,/class="he-play" data-he-play aria-label="Play"/);
  assert.match(editor,/<div class="he-errs" aria-label="Where it went wrong">/);
  assert.match(editor,/\$\{e\.stop \? 'Stopped' : e\.refused \? 'Refused' : 'Failed'\} at \$\{secs\(e\.at\)\}/,'a short label for each mark');
  assert.match(editor,/const TROUBLE_BEFORE = 5, TROUBLE_AFTER = 1;/);
  assert.match(editor,/if \(e\.target\.closest\('\[data-he-trouble\]'\)\) \{ stop\(\); const \[a, b\] = trouble\(state\.practice\);/);
  assert.match(editor,/const err = e\.target\.closest\('\[data-he-errat\]'\);/);
  assert.match(live,/errors\.push\(\{at,refused:e\.status!=='failed',why:shortWhy\(codeWhy\(e\)\)\}\);if\(errors\.length>=8\)break;/,'each refused or failed call, at its replay time');
  assert.match(css,/\.he-errmark:hover \.he-errtip/);
});
test('the bottom bar is drawn like the conversation\'s dock: one rounded box, words on top, the moment chip and a round send arrow under them',()=>{
  assert.match(editor,/<div class="he-foot he-dock"><div class="he-dock-box/);
  assert.match(editor,/<textarea id="he-text" class="he-text" rows="1"/);
  assert.match(editor,/<div class="he-dock-row"><span class="he-chip" data-he-chip><\/span>/);
  assert.match(editor,/<button type="button" class="he-send" data-he-send aria-label="Send hint" title="Send hint">\$\{SEND_ICON\}<\/button>/);
  assert.match(css,/\.he-dock-box\{[^}]*border-radius:18px;/);
});
