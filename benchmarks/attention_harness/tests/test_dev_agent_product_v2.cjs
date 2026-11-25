const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/agent-workspace.json')));
const v2=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/agent-policy-v2-help.json')));
const harness=fs.readFileSync(path.join(__dirname,'test_dev_workspace.cjs'),'utf8');
const helper=harness.slice(harness.indexOf('function rendererAPI('),harness.indexOf("test('Current view keeps"))
  .replace('({runSettings,runOverview,executionViewer,requestPanel,resourceDetails,operatorHelpHistory,renderSidebar})',
    '({agentWorkspaceSnapshot,workspaceHTML,agentHelpCard,agentPolicyHelp,agentStory,agentPolicyCode,attentionLedger,attentionStripModel,agentFullStory,devPolicyChoices,agentLaunchSelection,policyShort})');
const {rendererAPI}=vm.runInNewContext(helper+'\n({rendererAPI})',{source:source.replace('  function render(snapshot) {','  function renderFullWorkspace(snapshot) {'),vm,URL,URLSearchParams,LiteModel:require('../ui/lite_model.js')});
// 11-18: the function extractor in test_dev_workspace.cjs also picks up a few module-level lines next to vsEnsure
// (the draggable replay split and the Conversation panel observers); these inert stubs let them run outside a browser.
const domStubs={MutationObserver:class{observe(){}},view:{addEventListener(){},querySelector:()=>null,querySelectorAll:()=>[]}};
function apiFor(snapshot=null){
  return rendererAPI(snapshot,false,{...domStubs,crypto:webcrypto,TextDecoder,Uint8Array,HumanReply:{blocks:parts=>Object.values(parts).join(''),skipButton:()=>'<button data-hr-skip></button>'},
    CAMERA_VIEW_VIDEO:/^advisor_replay(_[a-z_]+)?\.mp4$/,devEvidenceCache:new Map(),v2MonitorIdentities:new Map(),
    fetch:async url=>{const entry=fixture.files['agent-view/'+decodeURIComponent(url.split('/agent/files/')[1])];
      const bytes=entry&&Buffer.from(entry.base64,'base64');return {ok:!!entry,status:entry?200:404,arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};}});
}
async function snapshot(){
 const cell=structuredClone(fixture.view);
 Object.assign(cell.agent,{...v2});delete cell.agent.help_intervals;
 cell.dev_v2_compat.help_intervals=structuredClone(v2.help_intervals);
 const s={session_id:'v2-multiple-fixture',experiment_id:cell.experiment_id,key:cell.key,channel:'dev_v2',model:cell.agent.dev_model,
   locked:{config:{suite:'robocasa365',task_id:cell.task_id,seed:cell.seed,robot:'OpenArm365',execution_arm:'both',model_source:'codex'}}};
 return apiFor().agentWorkspaceSnapshot(s,cell,{state:cell.state,selection:{dev_mode:'agent'}});
}
test('v2 keeps multiple practice help requests, stable eid identities and charged failures',async()=>{
 const s=await snapshot(),api=apiFor(s),ledger=api.attentionLedger(s);
 assert.equal(s.requests.length,3);assert.equal(new Set(s.requests.map(r=>r.request_id)).size,3);
 assert.ok(s.requests[0].request_id.endsWith('help:e000001'));
 assert.equal(s.requests[0].attempt_id,undefined);assert.equal(s.requests[1].response_id,null);
 assert.equal(ledger.humanSeconds,69);assert.equal(ledger.rows.filter(r=>r.nextIndex===0).length,2);
 const strip=api.attentionStripModel(ledger);assert.equal(strip.requests.length,3);
 assert.equal(strip.requests.filter(r=>r.after===-1).length,2);
});
test('v2 help panel shows all required states and errors, including non-delivered actual fees',async()=>{
 const s=await snapshot(),api=apiFor(s),html=api.workspaceHTML(s,null);
 const visible=html.replace(/<[^>]*>/g,'');
 for(const text of ['Practice 1','Practice 2','Practice 3','Forced question','Agent initiated question','The agent asked for help','The submission failed its review','Delivered','Not delivered','23.0 s','Must ask before next submission','Submission held: ask first (no charge)','Asked automatically · before the next submission','Automatic ask skipped: time limit reached (no charge)','DriveError: synthetic visible failure'])assert.ok(visible.includes(text),text);
 for(const code of ['agent_requested','eval_failed','pending_ask','ask_required','forced_fallback · next_submit','forced_fallback_blocked: wall_stop']){
   assert.ok(!visible.includes(code),code);
   assert.ok(html.includes(`title="${code}"`),code);
 }
 assert.match(html,/<small>Practice 4<\/small>/);
 assert.doesNotMatch(html,/data-agent-policy-errors/);
 const story=api.agentFullStory(s);assert.equal((story.match(/data-agent-help-id=/g)||[]).length,3);
});
test('the policy dropdown lists the eight Agent policies and no matrix',()=>{
 const api=apiFor(),old=['autonomous','demo_first','reactive_help','retry_k_then_ask','budget_matched_random_escalation','trace_aware_hint_only','full_trace_aware_attention_planner'];
 const options={policies:old,agent_policies:{agent_policy_version:'agent-policy-v2',policies:[...old,'agent_initiated_help'].map(policy_id=>({policy_id,parameters:{}}))}};
 assert.deepEqual(Array.from(api.devPolicyChoices(options)),[...old,'agent_initiated_help']);
 const selection={tasks:['t'],seeds:[1],policies:['autonomous']};
 const created=api.agentLaunchSelection(selection,{channel:'dev_v2',tier:'dev'});
 assert.equal(created.dev_mode,'agent');assert.ok(!('agent_policy_version' in created)); // server supplies current default; no v1 UI entry.
});

test('v2 help reasons use readable text with original codes on hover',()=>{
 const api=apiFor(),reasons={
   stuck_within_version:'The same failure repeated in this version',
   same_failure_after_code_change:'The same failure continued after a code change',
   unchanged_repeated_failure:'Unchanged code repeated the previous failure',
   cause_unresolved:'The cause remains unresolved',
   request_after_each_failure:'Help is requested after each failed submission',
   retry_threshold_reached:'The retry limit was reached',
   budget_matched_random_slot:'This submission was selected for random help',
   trusted_memory_matches:'Saved guidance matches this situation',
   agent_requested:'The agent asked for help',
   eval_failed:'The submission failed its review'
 };
 for(const [code,text] of Object.entries(reasons)){
   for(const fields of [{reason:code},{decision:{reason:code}}]){
     // 11-10 run page: the help card shows only the reply; the reason stays readable where it is coded.
     const html=api.agentPolicyCode(fields.reason||fields.decision.reason);
     assert.ok(html.includes(`title="${code}">${text}</span>`),code);
     assert.ok(!html.replace(/<[^>]*>/g,'').includes(code),code);
     assert.ok(!api.agentHelpCard({agent_policy_version:'agent-policy-v2',...fields},1).includes('Reason:'),code);
   }
 }
 const html=api.agentPolicyCode('future_reason"<&');
 assert.ok(html.includes('title="future_reason&quot;&lt;&amp;">future_reason&quot;&lt;&amp;</span>'));
});
test('a waiting help request offers a reply form and a reply from a person is labelled',async()=>{
 const s=await snapshot(),api=apiFor(s);
 assert.ok(!api.agentPolicyHelp(s).includes('data-agent-reply'));
 s.agent.human_wait={execution_id:'e000005',cell:'c'.repeat(64),question:'What should <it> do?',deadline_at:Date.now()/1000+60,seconds:120};
 const html=api.agentPolicyHelp(s);
 assert.ok(html.includes('op-reply-live')&&html.includes('YOUR MOVE')&&html.includes('data-seconds="120"')&&!html.includes('HELP &amp; REPLIES'));
 assert.ok(html.includes('data-state="waiting"')&&html.includes('data-agent-reply')&&html.includes('data-execution-id="e000005"'));
 assert.ok(html.includes('What should &lt;it&gt; do?')&&html.includes('data-hr-skip'));
 assert.match(html, /type="checkbox" name="assisted"/);
 // 11-18 (user): no 代填 / Assisted tick in the reply form; the hidden field stays unchecked so replies count as a person's.
 assert.doesNotMatch(html, /Assisted \(not a person\)|代填/);
 assert.match(html, /type="checkbox" name="assisted" hidden>/);
 // 11-10 run page: a help card is the reply itself (no try, kind, delivery, fee or reason line).
 const card=api.agentHelpCard({agent_policy_version:'agent-policy-v2',delivered:true,provider:'human',ask_kind:'forced',execution_id:'e000004',reason:'request_after_each_failure',content:'Lift <slowly>',actual_cost_known:true,hint_human_seconds:356.1,actual_help_count:1},1);
 assert.ok(card.includes('aria-label="Help #1"')&&card.includes('<b>#1</b>')&&card.includes('Lift &lt;slowly&gt;'));
 for(const gone of ['Practice 4','Forced question','Delivered','Person replied','help charged','Reason:'])assert.ok(!card.includes(gone),gone);
 assert.ok(api.agentHelpCard({agent_policy_version:'agent-policy-v2',delivered:false},1).includes('Not delivered'));
});

test('assisted help stays separately counted with zero human attention',async()=>{
 const s=await snapshot(),api=apiFor(s);
 s.requests[0].agent_help.provider='human_assisted';
 const ledger=api.attentionLedger(s);
 assert.equal(ledger.rows[0].responder,'human_assisted');
 assert.equal(ledger.rows[0].seconds,0);
 assert.equal(ledger.assistedRows,1);
 assert.equal(ledger.humanSeconds,57);
});
// 11-10 run page: the story strip is no longer drawn in 02 (the attempt pills in 01 and the timeline replace it);
// agentStory itself is still used by the debug view, so its wording stays covered here.
test('a few practices are counted on their card, many keep the most common failure as its name',async()=>{
 const s=await snapshot(),api=apiFor(s),tries=n=>Array.from({length:n},(_,i)=>({execution_id:`e${i}`,number:i+1,submitted:false,ok:false,kind:'reach',why:'x'}));
 s.agent.tries=tries(3);assert.ok(api.agentStory(s.agent).includes('<b>3 practices'));
 s.agent.tries=tries(1);assert.ok(api.agentStory(s.agent).includes('<b>1 practice'));
 s.agent.tries=tries(9);assert.ok(api.agentStory(s.agent).includes("<b>Can't reach")||api.agentStory(s.agent).includes('<b>Can&#39;t reach'));
 assert.ok(!api.agentPolicyHelp(s).includes('data-agent-history'));
});
test('the history reads as chapters with plain names, never internal ids',async()=>{
 const s=await snapshot(),api=apiFor(s);
 s.agent.tries=[{execution_id:'e000001',number:1,submitted:false,ok:false,kind:'reach',why:'x'},{execution_id:'e000002',number:2,submitted:false,ok:false,kind:'reach',why:'x',help:{content:'y'}},{execution_id:'e000003',number:3,submitted:true,attempt:1,passed:false,ok:false,kind:'hold',why:'z'},{execution_id:'e000004',number:4,submitted:false,ok:false,kind:'hold',why:'z'}];
 const html=api.agentStory(s.agent);
 assert.ok(html.includes('data-agent-history')&&html.includes('Practice 1–2')&&html.includes('2 practices')&&html.includes('Help 1')&&html.includes('After Practice 2')&&html.includes('Submission 1')&&html.includes('Not passed'));
 assert.equal((html.match(/data-story-part/g)||[]).length,4);
 assert.ok(!html.includes('Technical details')&&!html.includes('Help replies'));
 assert.ok(!html.slice(html.indexOf('data-agent-history'),html.indexOf('data-story-caption')).includes('e00000'));
});
test('v2 automatic ask notices cover success, blocked limits and unknown codes',async()=>{
 const s=await snapshot(),api=apiFor(s);
 s.agent.pending_ask={execution_id:'e000005',reason:'stuck_within_version'};
 s.agent.forced_fallback={execution_id:'e000005',fallback_trigger:'next_submit'};
 let html=api.agentPolicyHelp(s);
 assert.ok(html.includes('title="stuck_within_version">The same failure repeated in this version'));
 assert.ok(html.includes('title="forced_fallback · next_submit">Asked automatically · before the next submission'));
 const blocked={
   wall_stop:'time limit reached',quota_stop:'quota limit reached',quota_unavailable:'quota unavailable',
   assistance_budget_exhausted:'help budget exhausted',public_view_unavailable:'the help context is unavailable',
   fatal:'a fatal error stopped the run',cancel:'the run was cancelled',pause:'the run was paused',
   future_limit:'future_limit'
 };
 for(const [code,text] of Object.entries(blocked)){
   s.agent.forced_fallback={execution_id:'e000005',forced_fallback_blocked:code};
   html=api.agentPolicyHelp(s);
   assert.ok(html.includes(`title="forced_fallback_blocked: ${code}">Automatic ask skipped: ${text} (no charge)`),code);
   const card=api.agentHelpCard({agent_policy_version:'agent-policy-v2',forced_fallback:true,forced_fallback_blocked:code},1);
   assert.ok(card.includes(`Automatic ask skipped: ${text} (no charge)`),code);
   assert.ok(!card.replace(/<[^>]*>/g,'').includes('Asked automatically'));
 }
 s.agent.pending_ask={execution_id:'e000005',reason:'future_reason'};
 assert.ok(api.agentPolicyHelp(s).includes('title="future_reason">future_reason</span>'));
});
test('policy cards have distinct short names for self-ask, hints and planner',()=>{
 const api=apiFor();
 for(const inPath of [false,true]){
   assert.equal(api.policyShort('agent_initiated_help',inPath),'Agent asks');
   assert.equal(api.policyShort('trace_aware_hint_only',inPath),'Hints');
   assert.equal(api.policyShort('full_trace_aware_attention_planner',inPath),'Planner');
 }
});
test('validation visibility override label is limited to marked arms',async()=>{
 const s=await snapshot(),api=apiFor(s);
 assert.ok(!api.workspaceHTML(s,null).includes('data-memory-visibility'));
 s.memory_visibility='validation_override';
 assert.match(api.workspaceHTML(s,null),/data-memory-visibility>Memory visibility override · validation/);
 const cell=structuredClone(fixture.view);
 cell.dev_v2_compat.memory_visibility='validation_override';
 const session={session_id:'validation',experiment_id:cell.experiment_id,key:cell.key,channel:'dev_v2',model:cell.agent.dev_model,locked:{config:{suite:'robocasa365',task_id:cell.task_id,seed:cell.seed,robot:'OpenArm365',execution_arm:'both',model_source:'codex'}}};
 assert.equal((await apiFor().agentWorkspaceSnapshot(session,cell,{state:cell.state,selection:{dev_mode:'agent'}})).memory_visibility,'validation_override');
});
