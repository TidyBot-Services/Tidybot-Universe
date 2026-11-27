// 11-25 (owner): with 3D view on, every switch briefly showed OVERVIEW pressed (black). The camera row was drawn with
// Overview pressed and corrected after the render, which ran the buttons' background transition. The row is now drawn
// with the tab that ends up pressed.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const harness=fs.readFileSync(path.join(__dirname,'test_dev_workspace.cjs'),'utf8');
const piece=harness.slice(harness.indexOf('function rendererAPI('),harness.indexOf("test('Current view keeps its tab selected"));
const {rendererAPI,rendererSnapshot}=vm.runInNewContext(piece+'\n({rendererAPI,rendererSnapshot})',{source,vm,Map,Set,Date,URL,URLSearchParams,console,LiteModel:require('../ui/lite_model.js')});
const cell=`/api/dev-v2/experiments/devexp-${'a'.repeat(24)}/cells/${'b'.repeat(64)}`;
function replayRun() {
  const s=rendererSnapshot('dev2');
  s.run.suite='robocasa365';s.run.status='running';
  s.agent={tries:[]};
  s.traces.t1.recording={views:{external:{name:'Overview'},side:{name:'Side'}}};
  s.traces.t1.evidence=[{kind:'advisor_replay',media_url:`${cell}/agent/files/replays/e000001/${'c'.repeat(64)}/advisor_replay.mp4`,mime_type:'video/mp4'}];
  s.station={camera_views:{external:{name:'Overview',preview_url:cell+'/live/frame',state_url:cell+'/live'}}};
  return s;
}
function row(snapshot){
  const values=new Map([[`attention.history:${snapshot.run.run_id}`,'a1']]);
  const api=rendererAPI(snapshot,false,{inlineFree:null,replay3dAuto:true,free3dFailed:new Set(),heldFrames:new Map(),sessionStorage:{getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}});
  const html=api.executionViewer(snapshot);
  const views=/<div class="ab-camera-views"[\s\S]*?<\/div>/.exec(html)?.[0]||'';
  return {pressed:[...views.matchAll(/<button[^>]*aria-pressed="true"[^>]*>([^<]*)</g)].map(m=>m[1])};
}

test('a replay that opens on 3D is first drawn with 3D pressed, not Overview',()=>{
  assert.deepEqual(row(replayRun()).pressed,['3D view']);
});

test('which tab ends up pressed: open 3D, default 3D, camera chosen by hand, failed 3D',()=>{
  const start=source.indexOf('  const free3dFailed=new Set();'),end=source.indexOf('  function openDefaultFreeView(',start);
  const ctx=vm.createContext({});vm.runInContext(source.slice(start,end)+'\nthis.f=freeViewWillShow;',ctx);
  const base=`${cell}/agent/files/free-view/e000002`,button=`<button type="button" data-free-view="${base}" aria-pressed="false">3D view</button>`;
  const state={open:false,auto:true,chosen:false,failed:new Set()};
  assert.equal(ctx.f(button,state),base);
  assert.equal(ctx.f(button,{...state,auto:false,open:true}),base,'an open 3D box stays pressed on the next try');
  assert.equal(ctx.f(button,{...state,chosen:true}),null,'a camera picked by hand stays pressed');
  assert.equal(ctx.f(button,{...state,failed:new Set([base])}),null);
  // 11-26 (owner): a running try opens on its live 3D too, like a replay.
  assert.equal(ctx.f(button.replace('e000002','live'),state),base.replace('e000002','live'),'live 3D is the default too');
  assert.equal(ctx.f('',{...state,open:true}),null,'no 3D button: the camera tab');
});

test('a 3D view that cannot load gives the press back to the chosen camera',()=>{
  assert.match(source,/aria-label="Camera view" data-chosen-view="\$\{esc\(chosenView\)\}">/);
  assert.match(source,/b\.dataset\.cameraView===b\.parentElement\?\.dataset\.chosenView/);
});
