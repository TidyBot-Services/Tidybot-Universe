// 11-24: a brand-new run (no executions, no versions, no messages yet) must render its whole page shell. Built from the agent workspace
// fixture with everything a new run does not have taken away.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/agent-workspace.json')));
const golden=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/one-call-workspace-golden.json')));
// Reuse the established renderer harness and its exact one-call fixture.
const harness=fs.readFileSync(path.join(__dirname,'test_dev_workspace.cjs'),'utf8');
const helper=harness.slice(harness.indexOf('function rendererAPI('),harness.indexOf("test('Current view keeps"))
  .replace('({runSettings,runOverview,executionViewer,requestPanel,resourceDetails,operatorHelpHistory,renderSidebar})',
    '({runSettings,runOverview,executionViewer,requestPanel,resourceDetails,operatorHelpHistory,renderSidebar,workspaceHTML,agentWorkspaceSnapshot,devFile,readDevEvidence,attentionLedger,attentionStripModel,attentionEfficiency,agentTimelineDetail,agentFullStory,bindAgentStory,bindAttentionEfficiency,bindHistorySelection,selectAgentAttempt,agentActivityCaption,devNavigationRecord,sidebarRunBadges,enterAgentWorkspace,agentReplayEvents,agentStripStages,operatorTitle,taskTitle,taskDisplayName,agentTrialLegend,sidebarRunCard,sidebarTaskSummary})');
const {rendererAPI}=vm.runInNewContext(helper+'\n({rendererAPI})',{source:source.replace('  function render(snapshot) {','  function renderFullWorkspace(snapshot) {'),vm,URL,URLSearchParams,LiteModel:require('../ui/lite_model.js')});
function apiFor(snapshot=null,overrides={}) {
  const calls=[];
  const fetch=async url=>{
    calls.push(url);
    const key='agent-view/'+decodeURIComponent(url.split('/agent/files/')[1]);
    const entry=fixture.files[key],bytes=entry&&Buffer.from(entry.base64,'base64');
    return {ok:!!entry,status:entry?200:404,json:async()=>JSON.parse(bytes),arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
  };
  // 11-18: the function extractor also picks up live.js's module-level wiring after vsEnsure (MutationObserver +
  // view listeners for the draggable video/step split); give it inert stand-ins so the renderer functions load.
  const view=overrides.view||{querySelector:()=>null,querySelectorAll:()=>[]};
  if(!view.addEventListener)view.addEventListener=()=>{};
  return {calls,api:rendererAPI(snapshot,false,{fetch,crypto:webcrypto,TextDecoder,Uint8Array,MutationObserver:class{observe(){}},
    // 11-18: module-level values the extractor does not copy (seek-bar stage names; b1 flow-row width, 0 = unmeasured).
    REPLAY_STAGES:JSON.parse(source.match(/const REPLAY_STAGES=(\[[^\]]*\])/)[1].replace(/'/g,'"')),attnFitWidth:0,
    CAMERA_VIEW_VIDEO:/^advisor_replay(_[a-z_]+)?\.mp4$/,devEvidenceCache:new Map(),v2MonitorIdentities:new Map(),...overrides,view})};
}
async function agentSnapshot() {
  const {api,calls}=apiFor();
  const cell=fixture.view;
  const s={session_id:'agent-fixture',experiment_id:cell.experiment_id,key:cell.key,channel:'dev_v2',
    model:cell.agent.dev_model,locked:{config:{suite:'robocasa365',task_id:cell.task_id,seed:cell.seed,robot:'OpenArm365',execution_arm:'both',model_source:'codex'}}};
  const snapshot=await api.agentWorkspaceSnapshot(s,cell,{state:cell.state,selection:{dev_mode:'agent'}});
  return {snapshot,calls};
}

async function newRunSnapshot() {
  const {snapshot}=await agentSnapshot();
  // Everything a run that has just started does not have yet.
  Object.assign(snapshot,{attempts:[],traces:{},requests:[],responses:{},try_attempts:[],scene_attempts:[],work_items:[],dev_evidence_gaps:[]});
  snapshot.dev_session=Object.assign(snapshot.dev_session||{},{versions:[],jobs:[],state:'running'});
  Object.assign(snapshot.agent,{tries:[],timeline:[],versions:[],counts:{},executing:null,human_wait:null,scenes:{},errors:[]});
  if(snapshot.rawCell){snapshot.rawCell=structuredClone(snapshot.rawCell);Object.assign(snapshot.rawCell.agent||{},{tries:[],timeline:[],scenes:{}});snapshot.rawCell.dev_v2_compat={versions:[],help_intervals:[]};}
  if(snapshot.dev_v2)snapshot.dev_v2.lifecycle={phase:'sdk'};
  snapshot.run.status='running';snapshot.eval={};
  return snapshot;
}
test('a brand-new run renders its page, not a blank shell',async()=>{
  const snapshot=await newRunSnapshot();
  const {api}=apiFor(snapshot,{Lobby:new Proxy({enabled:false,isActive:()=>false,outcomeHtml:()=>'',statusWord:()=>'',visible:()=>true},{get:(t,k)=>k in t?t[k]:()=>null}),preference:()=>null,reuseCache:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),LIFECYCLE_TONE:{}});
  let html;
  try { html=api.workspaceHTML(snapshot); } catch(error) { assert.fail('workspaceHTML threw on a new run: '+error.stack.split('\n').slice(0,5).join(' | ')); }
  assert.ok(html.length>500);
});

// The real thing: the view of a run that had just started (devexp-6bdbc5e0…, Franka, no executions), built by the live code on qifei.
const real=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/newrun-view-franka.json'),'utf8'));
test('the real view of a just-started Franka run goes through snapshot, page HTML, chat model and feed without an exception',async()=>{
  const cell=real.view;
  const {api}=apiFor(null,{Lobby:new Proxy({enabled:false,isActive:()=>false,outcomeHtml:()=>'',statusWord:()=>'',visible:()=>true},{get:(t,k)=>k in t?t[k]:()=>null}),preference:()=>null,reuseCache:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),heldFrames:new Map(),LIFECYCLE_TONE:{}});
  const s={session_id:'newrun',experiment_id:cell.experiment_id,key:cell.key,channel:'dev_v2',model:cell.agent.dev_model,
    locked:{config:{suite:'robocasa365',task_id:cell.task_id,seed:cell.seed,robot:'PandaOmron',execution_arm:'single',model_source:'codex',embodiment:'franka'}}};
  let snapshot;
  try { snapshot=await api.agentWorkspaceSnapshot(s,cell,{state:cell.state,selection:real.exp_selection}); }
  catch(error) { assert.fail('agentWorkspaceSnapshot threw: '+error.stack.split('\n').slice(0,4).join(' | ')); }
  const apiPage=apiFor(snapshot,{Lobby:new Proxy({enabled:false,isActive:()=>false,outcomeHtml:()=>'',statusWord:()=>'',visible:()=>true},{get:(t,k)=>k in t?t[k]:()=>null}),preference:()=>null,reuseCache:new Map(),heldFrames:new Map(),LIFECYCLE_TONE:{}}).api;
  try { assert.ok(apiPage.workspaceHTML(snapshot).length>500); } catch(error) { assert.fail('workspaceHTML threw: '+error.stack.split('\n').slice(0,5).join(' | ')); }
  const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window});
  let m;
  try { m=LiteModel.build({view:cell,exp:{selection:real.exp_selection},now:Date.now()/1000}); window.Chat02.feed(m,{}); }
  catch(error) { assert.fail('chat model/feed threw: '+error.stack.split('\n').slice(0,4).join(' | ')); }
});
