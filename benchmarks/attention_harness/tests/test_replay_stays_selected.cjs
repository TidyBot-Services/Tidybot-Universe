// 11-23 (user): a PAUSED Agent run, 3D replay open, the page jumped to the waiting screen. A replay the user chose stays chosen:
// when one refresh does not list it, the last copy seen is used instead of falling back to the live / waiting stage.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
// The renderer harness and snapshot fixture of the Dev workspace tests, taken as written.
const harness=fs.readFileSync(path.join(__dirname,'test_dev_workspace.cjs'),'utf8');
const piece=harness.slice(harness.indexOf('function rendererAPI('),harness.indexOf("test('Current view keeps its tab selected"));
const {rendererAPI,rendererSnapshot}=vm.runInNewContext(piece+'\n({rendererAPI,rendererSnapshot})',{source,vm,Map,Set,Date,URL,URLSearchParams,console,LiteModel:require('../ui/lite_model.js')});
const cell=`/api/dev-v2/experiments/devexp-${'a'.repeat(24)}/cells/${'b'.repeat(64)}`;
function pausedAgentRun() {
  const s=rendererSnapshot('dev2');
  s.run.suite='robocasa365';s.run.status='running';
  s.agent={tries:[]};
  s.dev_v2.lifecycle={phase:'waiting'};   // paused: no longer the sdk phase, so a stage with nothing chosen is the waiting screen
  s.traces.t1.recording={views:{external:{name:'Overview'}}};
  s.traces.t1.evidence=[{kind:'advisor_replay',media_url:`${cell}/agent/files/replays/e000001/${'c'.repeat(64)}/advisor_replay.mp4`,mime_type:'video/mp4'}];
  s.station={camera_views:{external:{name:'Overview',preview_url:cell+'/live/frame',state_url:cell+'/live'}}};
  return s;
}
function page(snapshot,saved) {
  const values=new Map(Object.entries(saved));
  const api=rendererAPI(snapshot,false,{heldFrames:new Map(),sessionStorage:{getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}});
  return {values,html:()=>api.executionViewer(snapshot)};
}
const REPLAY=/data-history-replay/, WAITING=/data-op-held|op-idle|data-starting-scene/;
test('a chosen replay is shown, not the waiting screen',()=>{
  const snap=pausedAgentRun();
  const html=page(snap,{[`attention.history:${snap.run.run_id}`]:'a1'}).html();
  assert.match(html,REPLAY);
  assert.doesNotMatch(html,WAITING);
});
test('paused run: a refresh that drops the chosen attempt keeps the replay',()=>{
  const snap=pausedAgentRun();
  const {html}=page(snap,{[`attention.history:${snap.run.run_id}`]:'a1'});
  assert.match(html(),REPLAY);
  // The next snapshot does not list the attempt or its trace (list rebuilt, replay file not read yet).
  snap.attempts=[];snap.traces={};
  const after=html();
  assert.match(after,REPLAY,'still the replay');
  assert.doesNotMatch(after,WAITING,'not the waiting screen');
  // And it comes back with the data when the next snapshot lists it again.
  snap.attempts=[{attempt_id:'a1',index:0,status:'failed',execution_complete:true,started_at:100,ended_at:110,dev_version:1}];
  assert.match(html(),REPLAY);
});
test('an id never seen on this page gives the no-replay panel (11-25: never a jump to live); Current view gives the live / waiting stage',()=>{
  const snap=pausedAgentRun();
  const gone=page(snap,{[`attention.history:${snap.run.run_id}`]:'never-listed'}).html();
  assert.doesNotMatch(gone,REPLAY);
  assert.match(gone,/data-op-stage="noreplay"[\s\S]*data-history-select="live"/);
  assert.doesNotMatch(page(snap,{[`attention.history:${snap.run.run_id}`]:'live'}).html(),REPLAY);
});
