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

test('a try with no replay opens the no-replay panel; any other replay ends it',()=>{
  assert.match(live,/const playTry=n=>\{const id=recordingOfTry\(n\);if\(!id\)\{noReplayNote\(n\);showNoReplay\(n\);return false;\}if\(noReplayFor\.shown\)\{noReplayFor\.shown=null;render\(currentSnapshot\);\}/);
  assert.match(fn('showNoReplay'),/closeInlineFreeView\(\);[\s\S]*pause\(\)[\s\S]*render\(currentSnapshot\)/,'the 3D view closes and the old video stops');
  assert.match(live,/if\(noReplayFor\.shown&&e\.target\.closest\?\.\('\[data-history-select\],\[data-attn-watch\],\[data-c2-attempt\],\[data-c2-scene\],\[data-operator-attempt\],\[data-try-watch\],\[data-feed-attempt\]'\)\)noReplayFor\.shown=null;/);
});
test('the viewer draws the panel instead of any replay, and 3D cannot open over it',()=>{
  assert.match(fn('operatorExecution'),/if\(data\.noReplay\)return noReplayViewer\(snapshot,data\.noReplay,views\);/);
  assert.match(live,/cameraSuite,cameraLabel,noReplay:noReplayFor\(snapshot\)\}\)/);
  const panel=fn('noReplayViewer');
  assert.match(panel,/<figure class="op-video op-noreplay" data-op-stage="noreplay" role="status"><div class="op-noreplay-box"><b>No replay for this try<\/b>/);
  assert.doesNotMatch(panel,/<video|<img/,'nothing from another try');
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
  assert.equal(why(1),'','a try with a replay has no reason');
  const generic=vm.runInNewContext(`(${body.trim().replace(/^function noReplayWhy\(n\)/,'function(n)')})`,{
    view:{querySelector:()=>({dataset:{c2Why:'No replay was saved for this try'}})},currentSnapshot:{}});
  assert.equal(generic(9),'','the generic sentence repeats the title, so no line');
});
test('Franka: the placeholder seed 0 is never shown; the chips have no number, the details say it was not recorded',()=>{
  assert.equal(fixture.view.seed,0);
  const m=build(fixture.view);
  assert.ok(tries(m).length>=12);
  assert.ok(tries(m).every(t=>t.seed===null));
  assert.equal(m.runSeed,null);
  const html=window.Chat02.feed(m,{});
  const chips=[...html.matchAll(/class="c2-try[^"]*" data-c2-try="(\d+)"[^>]*>([^<]*)</g)];
  assert.ok(chips.length>=12);
  assert.ok(chips.every(c=>c[2]===''),'no number in any circle');
  assert.doesNotMatch(html,/seed 0|circles show/);
  assert.ok(m.setup.some(([k,v])=>k==='Scene'&&v==='seed not recorded'));
});
test('Franka with a drawn seed shows it; OpenArm seed 0 is a real seed and stays',()=>{
  const m=build({...fixture.view,seed:2718281828});
  assert.ok(tries(m).every(t=>t.seed===2718281828));
  assert.match(window.Chat02.feed(m,{}),/data-c2-try="1"[^>]*>2718281828</);
  const openarm=LiteModel.build({view:fixture.view,exp:{selection:{...fixture.exp_selection,embodiment:'openarm'}},now:Date.now()/1000});
  assert.equal(openarm.runSeed,0);
  assert.match(live,/r\.seed!=null&&!\(r\.franka&&Number\(r\.seed\)===0\)\?`Seed \$\{r\.seed\}`/,'run list card');
  assert.match(live,/rec\.seed!=null&&!\(rec\.franka&&Number\(rec\.seed\)===0\)\?`Seed \$\{rec\.seed\}`/,'run switch popup');
  assert.match(live,/franka:cfg\.embodiment==='franka'\|\|session\.execution_profile==='franka',run_id/,'run records know they are Franka');
  assert.match(live,/baseSeed=franka&&Number\(runSeed\)===0\?null:runSeed;/,'timeline hover');
  assert.match(live,/frankaRun&&Number\(snapshot\.run\.seed\)===0\?'not recorded'/,'flow start');
});
