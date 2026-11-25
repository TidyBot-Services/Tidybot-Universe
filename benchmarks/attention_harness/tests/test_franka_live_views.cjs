const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../ui/live.js'),'utf8');
const base='/api/dev-v2/experiments/devexp-'+'a'.repeat(24)+'/cells/'+'b'.repeat(64);
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('"','&quot;');
const plain=value=>JSON.parse(JSON.stringify(value));
function install(ctx,name,end){
  let start=source.indexOf(`function ${name}(`);
  if(source.slice(start-6,start)==='async ')start-=6;
  vm.runInContext(source.slice(start,source.indexOf(end,start)),ctx);
}
function context(){
  const ctx=vm.createContext({esc,Map});
  install(ctx,'isFrankaSession','  function newRunProfiles(');
  install(ctx,'liveFreeViewButton','  // 11-20');
  install(ctx,'freeViewButton','  function liveFreeViewButton(');
  return ctx;
}
function snapshot(){return {run:{run_id:'run',status:'running'},dev_session:{versions:[]},attempts:[],eval:{},traces:{},task_plan:{},station:{},attention_control:{}};}

for(const franka of [false,true])test(`${franka?'Franka':'OpenArm'} running try uses shared live camera URLs and 3D`,async()=>{
  const snap=snapshot(),ctx=context();
  Object.assign(ctx,{devV2WorkspaceSnapshot:async()=>snap,devEvidenceCache:new Map(),
    addAgentTries:async()=>{},addAgentScenes:async()=>{}});
  install(ctx,'agentWorkspaceSnapshot','  // A try that was never submitted');
  const cell={key:'b'.repeat(64),experiment_id:'devexp-'+'a'.repeat(24),dev_v2_compat:{help_intervals:[]},
    agent:{executing:'e000002',limits:{formal_versions:10}}};
  const s={locked:{config:franka?{embodiment:'franka'}:{}}};
  await ctx.agentWorkspaceSnapshot(s,cell,{});
  const station=snap.station;
  assert.equal(station.camera_monitor_v2,true);
  assert.equal(station.camera_combined,true);
  assert.equal(station.camera_monitor_terminal,false);
  assert.equal(station.camera_state_url,base+'/live');
  assert.equal(station.camera_url,base+'/live/frame');
  const names=franka?['Overview','Side','Top-down','Wrist']:['Overview','Side','Top-down','Left wrist','Right wrist'];
  assert.deepEqual(Object.values(station.camera_views).map(v=>v.name),names);
  for(const [key,row] of Object.entries(station.camera_views)){
    assert.equal(row.state_url,base+'/live'+(key==='external'?'':'?view='+key));
    assert.equal(row.preview_url,base+'/live/frame'+(key==='external'?'':'?view='+key));
  }
  ctx.cameraStation=()=>station;
  assert.match(ctx.liveFreeViewButton(snap),/agent\/files\/free-view\/live/);
  cell.agent.executing=null;
  await ctx.agentWorkspaceSnapshot(s,cell,{});
  assert.equal(station.camera_monitor_v2,false);
  assert.equal(station.camera_combined,false);
  assert.equal(station.camera_views,null);
});

test('Franka live bridge exposes four views even with bridge schema; OpenArm defaults stay intact',()=>{
  const code=source.slice(source.indexOf('    const liveViews=terminal?'),source.indexOf('    snapshot.requests=[];snapshot.responses={};',source.indexOf('    const liveViews=terminal?')));
  for(const franka of [false,true])for(const terminal of [false,true])for(const bridge of [false,true]){
    const ctx=context(),snap=snapshot();
    Object.assign(ctx,{s:{execution_profile:franka?'franka':'openarm'},snapshot:snap,terminal,
      launchOptions:{dev_v2:{bridge_schema:bridge}},monitorBase:base+'/live',cell:{key:'key'},episode:'episode',version:2,lifecycle:{phase:'sdk'}});
    vm.runInContext(code,ctx);
    assert.equal(snap.station.camera_monitor_v2,!terminal);
    assert.equal(snap.station.camera_monitor_terminal,terminal);
    if(terminal){assert.equal(snap.station.camera_state_url,null);assert.equal(snap.station.camera_views,null);continue;}
    assert.equal(snap.station.camera_state_url,base+'/live');
    assert.deepEqual(Object.keys(snap.station.camera_views),franka?['external','side','top','left_wrist']:bridge?['external']:['external','side','top','left_wrist','right_wrist']);
    if(franka)assert.equal(snap.station.camera_views.left_wrist.name,'Wrist');
  }
});

test('Franka live and recording tabs reuse the existing camera viewer, including inline 3D',()=>{
  const ctx=context(),snap=snapshot();
  snap.agent={executing:'e000001'};snap.dev_session.execution_profile='franka';
  snap.station={camera_url:base+'/live/frame',camera_preview_url:base+'/live/frame',camera_state_url:base+'/live',camera_monitor_v2:true};
  Object.assign(ctx,{operatorLast:()=>null,operatorFailureTime:()=>null,trimMode:()=> 'original',
    isTerminal:()=>false,neverStarted:()=>false,cameraStation:s=>s.station,previewKey:()=> 'key',
    operatorHeading:()=>'',operatorAttemptPills:()=>'',operatorSceneStrip:()=>'',operatorEvents:()=>'',operatorStepsEmpty:()=>'',
    operatorLifecycleCopy:()=>null,attemptName:()=> 'Try 1',loadingOverlay:()=>'',freeViewStateNow:()=>({}),freeViewWillShow:()=>null});
  install(ctx,'operatorExecution','  // 11-12 user:');
  const views={external:{name:'Overview'},side:{name:'Side'},top:{name:'Top-down'},left_wrist:{name:'Wrist'}};
  const data={attempts:[],images:[],videos:[],viewOptions:views,chosenView:'external',streaming:true,active:true};
  const live=ctx.operatorExecution(snap,data);
  assert.match(live,/id="ab-camera-frame"/);
  assert.match(live,/data-live-stream-key=/);
  assert.doesNotMatch(live,/recorded camera appears when|FRANKA RECORDING/i);
  for(const key of Object.keys(views))assert.ok(live.includes(`data-camera-view="${key}"`));
  assert.ok(live.includes(`data-free-view="${base}/agent/files/free-view/live"`));
  const video={media_url:base+'/agent/files/replays/e000001/hash/advisor_replay.mp4'};
  const replay=ctx.operatorExecution(snap,{...data,attempt:{attempt_id:'try:1',try_number:1,status:'succeeded'},
    trace:{evidence:[video]},videos:[video],currentReplay:false});
  assert.match(replay,/<video data-history-replay/);
  assert.ok(replay.includes(`data-free-view="${base}/agent/files/free-view/e000001"`));
  assert.doesNotMatch(replay,/data-live-stream-key=/);
});

test('Franka replay manifest preserves Side and Top tabs on a finished try',async()=>{
  const ctx=context(),snap=snapshot();snap.agent={files_base:base+'/agent/files/'};
  const views=Object.fromEntries([['external','Overview'],['side','Side'],['top','Top-down'],['left_wrist','Wrist']]
    .map(([key,label])=>[key,{label,status:'saved',video:key==='external'?'advisor_replay.mp4':`advisor_replay_${key}.mp4`}]));
  const replays=Object.fromEntries(Object.values(views).map(v=>[v.video,{uri:'agent-view/replays/e000001/hash/'+v.video,sha256:'hash'}]));
  Object.assign(ctx,{agentTryReplays:new Map(),agentTryFetches:new Map(),tryReplayDue:()=>true,Date,
    fetch:async()=>({ok:true,json:async()=>({views,replays})}),devFile:(_,uri)=>uri,
    tryLabel:()=> 'Try 1',trimUsable:()=>false});
  install(ctx,'addAgentTries','  // Extra-scene runs');
  await ctx.addAgentTries(snap,{key:'key',agent:{tries:[{number:1,execution_id:'e000001',video:'video',ok:true}]}},{session_id:'session',execution_profile:'franka'});
  assert.deepEqual(plain(Object.values(snap.traces)[0].recording.views),{
    external:{name:'Overview'},side:{name:'Side'},top:{name:'Top-down'},left_wrist:{name:'Wrist'}});
});
