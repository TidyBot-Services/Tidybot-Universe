// 11-25 (owner): "只有自己手按 back to live 才会回到 live，其他就保持原界面轮训播放就可以". A picked replay stays up, looping,
// through live updates and new practices; only the person's own Back to live returns to live.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const harness=fs.readFileSync(path.join(__dirname,'test_dev_workspace.cjs'),'utf8');
const piece=harness.slice(harness.indexOf('function rendererAPI('),harness.indexOf("test('Current view keeps its tab selected"));
const {rendererAPI,rendererSnapshot}=vm.runInNewContext(piece+'\n({rendererAPI,rendererSnapshot})',{source,vm,Map,Set,Date,URL,URLSearchParams,console,LiteModel:require('../ui/lite_model.js')});
const cell=`/api/dev-v2/experiments/devexp-${'a'.repeat(24)}/cells/${'b'.repeat(64)}`;
function liveRun() {
  const s=rendererSnapshot('dev2');
  s.run.suite='robocasa365';s.run.status='running';
  s.agent={tries:[]};
  s.traces.t1.recording={views:{external:{name:'Overview'},side:{name:'Side'}}};
  s.traces.t1.evidence=[{kind:'advisor_replay',media_url:`${cell}/agent/files/replays/e000001/${'c'.repeat(64)}/advisor_replay.mp4`,mime_type:'video/mp4'}];
  s.station={camera_url:cell+'/live/frame',camera_preview_url:cell+'/live/frame',camera_state_url:cell+'/live',camera_monitor_v2:true,
    camera_views:{external:{name:'Overview',preview_url:cell+'/live/frame',state_url:cell+'/live'}}};
  return s;
}
function page(snapshot){
  const values=new Map([[`attention.history:${snapshot.run.run_id}`,'a1']]);
  const inline={base:`${cell}/agent/files/free-view/e000001`};   // the 3D view of the picked replay is open
  const api=rendererAPI(snapshot,false,{inlineFree:inline,replay3dAuto:false,free3dFailed:new Set(),heldFrames:new Map(),
    sessionStorage:{getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}});
  return {values,html:s=>api.executionViewer(s)};
}
const pressed=html=>[...(/<div class="ab-camera-views"[\s\S]*?<\/div>/.exec(html)?.[0]||'').matchAll(/<button[^>]*aria-pressed="true"[^>]*>([^<]*)</g)].map(m=>m[1]);
const REPLAY=/<video data-history-replay[^>]*\bloop\b[^>]*src="[^"]*e000001/;

test('a live update and a new practice do not move a picked replay or its 3D tab',()=>{
  const snap=liveRun(),p=page(snap);
  const before=p.html(snap);
  assert.match(before,REPLAY);assert.deepEqual(pressed(before),['3D view']);
  // The next poll: the robot is moving in a new practice, new events and a new attempt row arrive.
  snap.attempts.push({attempt_id:'a2',index:1,status:'running',started_at:200,ended_at:null,execution_complete:false,dev_version:2});
  snap.agent={executing:'e000002',tries:[{number:2,execution_id:'e000002'}]};
  snap.station.camera_attempt_id='a2';
  const after=p.html(snap);
  assert.match(after,REPLAY,'still the picked replay, looping');
  assert.doesNotMatch(after,/data-op-stage="live"/,'not the live stage');
  assert.deepEqual(pressed(after),['3D view'],'3D VIEW stays the pressed tab');
  assert.equal(p.values.get(`attention.history:${snap.run.run_id}`),'a1');
});

test('Back to live, clicked by the person, still goes to live',()=>{
  const snap=liveRun(),p=page(snap);
  assert.match(p.html(snap),/class="op-back-live" data-history-select="live"/);
  p.values.set(`attention.history:${snap.run.run_id}`,'live');   // what the Back to live click stores
  const html=p.html(snap);
  assert.doesNotMatch(html,REPLAY);
  assert.match(html,/data-op-stage="live"/);
});

test('no timer or other automatic path presses Back to live',()=>{
  assert.doesNotMatch(source,/armBackLive|BACK_LIVE_MS/);
  assert.doesNotMatch(source,/data-history-select="live"[^\n]*\)\?\.click\(\)/);
});
