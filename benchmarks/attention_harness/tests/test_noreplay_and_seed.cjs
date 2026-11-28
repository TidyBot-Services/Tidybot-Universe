// 11-24 (owner, on staging): (1) clicking a try with no replay (chat chip or timeline dot) must switch the viewer to that try and show a
// black panel the size of the video stage, "No replay for this try" + the reason, on every view tab and in 3D; it must never keep
// showing another try's replay. (2) Franka chips showed seed "0" for every try: 0 is the gateway's placeholder, so it is never shown.
// The fixture is a real staging view (Franka GLM run, tries 2, 4 and 5 without a replay), read-only on qifei.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window});
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/stage-franka-noreplay-view.json'),'utf8'));
const build=view=>LiteModel.build({view,exp:{selection:fixture.exp_selection},now:Date.now()/1000});
const tries=m=>[...m.attempts.flatMap(a=>a.practice),...m.current.tries];
const fn=name=>{const i=live.indexOf(`  function ${name}(`);assert.ok(i>=0,name);return live.slice(i,live.indexOf('\n  }\n',i)+4);};

test('a practice with no replay opens the no-replay panel; any other replay ends it',()=>{
  assert.match(live,/const playTry=n=>\{const id=recordingOfTry\(n\);if\(!id\)\{showNoReplay\(n\);return false;\}if\(noReplayFor\.shown\)\{noReplayFor\.shown=null;render\(currentSnapshot\);\}/);
  assert.match(fn('showNoReplay'),/closeInlineFreeView\(\);[\s\S]*pause\(\)[\s\S]*render\(currentSnapshot\)/,'the 3D view closes and the old video stops');
  assert.match(live,/if\(noReplayFor\.shown&&e\.target\.closest\?\.\('\[data-history-select\],\[data-attn-watch\],\[data-c2-attempt\],\[data-c2-scene\],\[data-operator-attempt\],\[data-try-watch\],\[data-feed-attempt\]'\)\)noReplayFor\.shown=null;/);
});
test('the viewer draws the panel instead of any replay, and 3D cannot open over it',()=>{
  assert.match(fn('operatorExecution'),/if\(data\.noReplay\)return noReplayViewer\(snapshot,data\.noReplay,views\);/);
  assert.match(live,/cameraSuite,cameraLabel,noReplay:noReplayFor\(snapshot\)\}\)/);
  const panel=fn('noReplayViewer');
  assert.match(panel,/<figure class="op-video op-noreplay" data-op-stage="noreplay">\$\{backLive\}<div class="op-noreplay-box" role="status"><b>No replay for this \$\{esc\(gapNoun\(gap\.kind\)\)\}<\/b>/);
  assert.doesNotMatch(panel,/<video|<img/,'nothing from another practice');
  assert.match(panel,/\$\{views\}/,'the view tabs stay, so the panel shows on every tab');
  assert.match(fn('openInlineFreeView'),/^  function openInlineFreeView\(base,attempt\)\{\n    if\(noReplayFor\(currentSnapshot\)\)\{closeInlineFreeView\(\);return;\}/);
  assert.match(fn('openDefaultFreeView'),/if\(noReplayFor\(snapshot\)\)return;/);
  assert.match(css,/figure\.op-video\.op-noreplay\{[^}]*background:#000/);
});
test('the panel\'s line under the title is the reason only',()=>{
  const body=fn('noReplayWhy');
  const why=vm.runInNewContext(`(${body.trim().replace(/^function noReplayWhy\(n\)/,'function(n)')})`,{
    view:{querySelector:()=>null},currentSnapshot:{agent:fixture.view.agent}});
  assert.equal(why(2),'The code stopped before the robot moved');
  assert.equal(why(1),'','a practice with a replay has no reason');
  const generic=vm.runInNewContext(`(${body.trim().replace(/^function noReplayWhy\(n\)/,'function(n)')})`,{
    view:{querySelector:()=>({dataset:{c2Why:'No replay was saved for this practice'}})},currentSnapshot:{}});
  assert.equal(generic(9),'','the generic sentence repeats the title, so no line');
});
test('Franka: the placeholder seed 0 is never shown; no empty circle: every practice shows its scene number (11-27: a one-scene one too)',()=>{
  assert.equal(fixture.view.seed,0);
  const m=build(fixture.view);
  assert.ok(tries(m).length>=12);
  assert.ok(tries(m).every(t=>t.seed===null));
  assert.equal(m.runSeed,null);
  const html=window.Chat02.feed(m,{});
  const chips=[...html.matchAll(/class="c2-try[^"]*" data-c2-try="(\d+)"[^>]*>([^<]*)</g)];
  assert.ok(chips.length>=12);
  // 11-24 (owner): never an empty circle.
  assert.ok(chips.every(c=>c[2]!==''),'no empty circle');
  for(const c of chips)assert.match(c[2],/^[123]$/,`chip ${c[1]}: the scene number (11-27: a one-scene practice too, after its "P<n>" label)`);
  assert.ok(chips.filter(c=>/^[123]$/.test(c[2])).every(c=>/seed not recorded/.test(c[0])),'a scene number says the seed was not recorded');
  assert.doesNotMatch(html,/seed 0|s0<|scene seed/);
  assert.ok(m.setup.some(([k,v])=>k==='Scene'&&v==='seed not recorded'));
});
test('Franka with a drawn seed shows it; OpenArm seed 0 is a real seed and stays',()=>{
  const m=build({...fixture.view,seed:2718281828});
  assert.ok(tries(m).every(t=>t.seed===2718281828));
  assert.match(window.Chat02.feed(m,{}),/data-c2-try="1"[^>]*title="[^"]*scene seed 2718281828[^"]*">s2718281828</);
  const openarm=LiteModel.build({view:fixture.view,exp:{selection:{...fixture.exp_selection,embodiment:'openarm'}},now:Date.now()/1000});
  assert.equal(openarm.runSeed,0);
  assert.match(live,/r\.seed!=null&&!\(r\.franka&&Number\(r\.seed\)===0\)\?`Seed \$\{r\.seed\}`/,'run list card');
  assert.match(live,/rec\.seed!=null&&!\(rec\.franka&&Number\(rec\.seed\)===0\)\?`Seed \$\{rec\.seed\}`/,'run switch popup');
  assert.match(live,/franka:cfg\.embodiment==='franka'\|\|session\.execution_profile==='franka',run_id/,'run records know they are Franka');
  assert.match(live,/baseSeed=franka&&Number\(runSeed\)===0\?null:runSeed;/,'timeline hover');
  assert.match(live,/frankaRun&&Number\(snapshot\.run\.seed\)===0\?'not recorded'/,'flow start');
});

// ---- 11-24 (owner: the chat block jumped around, a "No replay: …" line was inserted inside a chip row): nothing is inserted into a
// chip row; a no-replay try is marked on the chip itself and on its timeline dot with the same dashed grey hollow circle.
const recordedOf=v=>new Map(v.agent.tries.filter(t=>t.video).map(t=>[t.number,'try:k:'+t.number]));
test('the chip rows are identical across refreshes and selections, apart from the selected class',()=>{
  const v=fixture.view,opts={tryRecordings:recordedOf(v)};
  const rows=html=>[...html.matchAll(/<span class="c2-nums">.*?<\/span><\/li>/g)].map(m=>m[0]);
  const first=rows(window.Chat02.feed(build(v),opts)),second=rows(window.Chat02.feed(build(JSON.parse(JSON.stringify(v))),opts));
  assert.ok(first.length>0);
  assert.deepEqual(second,first,'the same snapshot draws the same rows');
  // A selection only adds "selected" to the chosen chip / dot (chatMarkTry); the click inserts no text anywhere.
  const strip=s=>s.replace(/ selected/g,'');
  assert.equal(strip(first.join('').replace('class="c2-try no','class="c2-try no selected')),strip(first.join('')));
  assert.doesNotMatch(live,/noReplayNote|c2-noreplay|\.after\(note\)/);
  assert.doesNotMatch(first.join(''),/No replay:[^"]*</,'the reason is only in the tooltip');
  for(const n of [2,4,5]){
    const chip=first.join('').match(new RegExp(`<button[^>]*data-c2-try="${n}"[^>]*>`))[0];
    assert.match(chip,/c2-norec/);assert.match(chip,/title="[^"]*No replay: the code stopped before the robot moved/);
  }
  assert.doesNotMatch(first.join('').match(/<button[^>]*data-c2-try="1"[^>]*>/)[0],/c2-norec/);
});
test('a timeline dot of a no-replay practice is the same dashed grey hollow circle, with the reason in its hover and no glyph',()=>{
  const body=fn('agentCapsuleInterval');
  assert.match(body,/const norec=Array\.isArray\(snapshot\.try_attempts\)&&!recorded\.has\(String\(t\.number\)\);/);
  assert.match(body,/\$\{norec\?` · \$\{noReplayWhyOf\(t\)\}`:''\}/);
  assert.match(body,/const glyph=norec\?'':/);
  assert.match(body,/\$\{norec\?' norec':''\} op-try-link/);
  assert.match(css,/\.c2 \.c2-try\.c2-norec\{border-style:dashed!important;border-color:var\(--sh-mut\)!important;background:transparent!important/);
  assert.match(css,/\.op-try-mark\.norec circle,\.op-try-mark\.norec\.red circle\{fill:none;stroke:var\(--sh-mut\);stroke-dasharray/);
});

// ---- 11-24 (owner, on staging: no way back to live from the no-replay panel): while the run is live (running or paused), the panel
// carries the same "Back to live" pill as a replay; clicking it ends the panel and selects live. An ended run has no live: no pill.
test('the no-replay panel has "Back to live" while the run is live, none once it ended',()=>{
  const draw=status=>vm.runInNewContext(`${fn('isTerminal')}${fn('noReplayViewer')};noReplayViewer`,{
    esc:x=>String(x),gapNoun:k=>({try:'practice',attempt:'submission'})[k||'try']||k,operatorHeading:()=>'',tryTitle:n=>'Practice '+n})({run:{status,run_id:'r'}},{n:'2',kind:'try',why:'The code stopped before the robot moved'},'<div class="ab-camera-views">tabs</div>');
  for(const status of ['running','paused']){
    const html=draw(status);
    const pill=html.match(/<figure class="op-video op-noreplay"[^>]*>(<button[^>]*>)/);
    assert.ok(pill,`${status}: the pill is the first thing in the black stage, where a replay has it`);
    assert.match(pill[1],/class="op-back-live" data-history-select="live"/);
    assert.match(html,/Back to live<\/button><div class="op-noreplay-box" role="status"><b>No replay for this practice<\/b>/);
    assert.match(html,/tabs<\/div>/,'drawn under the view tabs, so it shows on every tab');
  }
  for(const status of ['completed','failed','stopped'])assert.doesNotMatch(draw(status),/op-back-live|Back to live/,`${status}: no live, no pill`);
  // The click: a [data-history-select] target ends the panel (capture listener) and the bound handler selects live and re-renders.
  assert.match(live,/if\(noReplayFor\.shown&&e\.target\.closest\?\.\('\[data-history-select\]/);
  assert.match(fn('bindHistorySelection'),/\[data-history-select\]:not\(\.op-attn-watch\)'\)\.forEach\(button => button\.addEventListener\('click', \(\) => \{\n      selectAgentAttempt\(snapshot,button\.dataset\.historySelect\);[\s\S]*render\(currentSnapshot\);/);
  const shown={};
  const capture=vm.runInNewContext(`(e=>{${live.match(/view\.addEventListener\('click',e=>\{(if\(noReplayFor\.shown[^}]*)\},true\);/)[1]}})`,{noReplayFor:{get shown(){return shown.v;},set shown(x){shown.v=x;}}});
  shown.v={runId:'r'};capture({target:{closest:sel=>/\[data-history-select\]/.test(sel)?{}:null}});
  assert.equal(shown.v,null,'clicking Back to live ends the no-replay panel, so the next render is the live stage');
  assert.match(css,/\.op-video \.op-back-live\{position:absolute;top:10px;right:10px/,'same top-right pill style (the panel figure is .op-video)');
});
