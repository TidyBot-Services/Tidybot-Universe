const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../ui/live.js'), 'utf8');
const model = require('../ui/lite_model.js');
const base = '/api/dev-v2/experiments/devexp-'+'a'.repeat(24)+'/cells/'+'b'.repeat(64);
const esc = value => String(value).replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;');
function install(context, name, next) {
  let start = source.indexOf(`function ${name}(`);
  const end = source.indexOf(`function ${next}(`, start);
  assert.ok(start >= 0 && end > start);
  if (source.slice(start-6,start) === 'async ') start -= 6;
  vm.runInContext(source.slice(start,end), context);
}
function context() {
  const ctx = vm.createContext({esc, LiteModel:model, Date, Map});
  install(ctx, 'isFrankaSession', 'newRunProfiles');
  install(ctx, 'freeViewButton', 'liveFreeViewButton');
  install(ctx, 'operatorSceneStrip', 'operatorAttemptPills');
  return ctx;
}

test('own scene keeps the execution bundle URL for original and trimmed replays', () => {
  const ctx = context();
  for (const filename of ['advisor_replay.mp4', 'trim/external.mp4']) {
    const html = ctx.freeViewButton({evidence:[{media_url:`${base}/agent/files/replays/e000003/${'c'.repeat(64)}/${filename}`}]});
    assert.match(html, new RegExp(`data-free-view="${base}/agent/files/free-view/e000003"`));
    assert.match(html, />3D view<\/button>/);
  }
});

for (const embodiment of ['openarm', 'franka'])
for (const [xid, number] of [['x0001-1',2], ['x0001-2',3]])
test(`${embodiment} scene strip selection offers scene ${number}'s 3D bundle in the camera group`, async () => {
  const ctx = context();
  Object.assign(ctx, {
    agentSceneReplays:new Map(), agentSceneFetches:new Map(), tryReplayDue:()=>true,
    devFile:(_,uri)=>`${base}/agent/files/${uri.replace(/^agent-view\//,'')}`,
    trimUsable:()=>false,
    fetch:async()=>({ok:true,json:async()=>({recording:{},views:embodiment==='franka'?{}:{external:{status:'saved',name:'Overview',video:'advisor_replay.mp4'}},
      replays:{'advisor_replay.mp4':{uri:`agent-view/replays/${xid}/${'c'.repeat(64)}/advisor_replay.mp4`,sha256:'c'.repeat(64)}},sdk_events:[]})})
  });
  // Exercise the same evidence projection and selected trace that the scene strip uses.
  install(ctx, 'addAgentScenes', 'devV2State');
  const snapshot = {run:{run_id:'run',status:'failed'},agent:{cross_seed:{extra:2,required:3}},rawCell:{seed:102},
    traces:{},dev_session:{execution_profile:embodiment,versions:[{version:1,scenes_total:3,cross_seed:{scenes:[{scene:1,native:'passed'}]}}]},station:{}};
  await ctx.addAgentScenes(snapshot,{key:'b'.repeat(64),agent:{scenes:{v0001:[{execution_id:xid,number:number-1,seed:118,video:'video',passed:true,label:`Other scene ${number-1}`} ]}}},{session_id:'session',execution_profile:embodiment});
  const attempt = snapshot.scene_attempts[0];
  const trace = Object.values(snapshot.traces).find(t=>t.attempt_id===attempt.attempt_id);
  assert.ok(trace.evidence[0].media_url.includes(`/replays/${xid}/`));
  Object.assign(ctx, {
    operatorLast:()=>attempt, operatorFailureTime:()=>null, trimMode:()=> 'original',
    isTerminal:()=>true, neverStarted:()=>false, cameraStation:()=>({}),
    operatorHeading:()=>'', operatorAttemptPills:()=>'', operatorEvents:()=>'', operatorStepsEmpty:()=>'',
    agentEvalStrip:()=>'', operatorLifecycleCopy:()=>null, attemptName:a=>a.scene_label, loadingOverlay:()=>''
  });
  install(ctx, 'operatorExecution', 'operatorStepsEmpty');
  const html = ctx.operatorExecution(snapshot,{attempt,attempts:[attempt],selected:attempt.attempt_id,currentReplay:false,
    trace,videos:trace.evidence,images:[],viewOptions:{external:{name:'Overview'},side:{name:'Side'}},chosenView:'external'});
  assert.match(html, /data-scene-strip/);
  assert.ok(html.includes('data-history-select="'+attempt.attempt_id+'" data-tone="ok" aria-pressed="true"'));
  const cameras = html.match(/<div class="ab-camera-views"[^>]*>([\s\S]*?)<\/div>/)[1];
  assert.match(cameras, /data-camera-view="external"/);
  assert.match(cameras, /data-camera-view="side"/);
  assert.ok(cameras.includes(`data-free-view="${base}/agent/files/free-view/v0001/scene-${number}"`));
  assert.equal((html.match(/data-free-view=/g)||[]).length,1);
});

test('unrelated or malformed replay evidence does not offer a 3D button', () => {
  const ctx = context();
  for (const evidence of [[],[{media_url:'/elsewhere/video.mp4'}],
    [{media_url:`${base}/agent/files/replays/x0001-0/hash/video.mp4`}],
    [{media_url:`${base}/agent/files/replays/x001-1/hash/video.mp4`}]])
    assert.equal(ctx.freeViewButton({evidence}), '');
  assert.equal(ctx.freeViewButton(null), '');
});
