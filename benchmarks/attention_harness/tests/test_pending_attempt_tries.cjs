// 11-23 live bug (devexp-62d069ae…): while a submitted attempt is still being evaluated its formal_version record does not
// exist yet, so the version has the empty default before_attempt. The practice tries before it must still be drawn before it.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const model=require('../ui/lite_model.js'),LiteModel=model;
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const block=source.slice(source.indexOf('  function agentFlowOf('),source.indexOf('  function agentPlainHelpReason('));
const layout=source.slice(source.indexOf('  function layoutAgentGaps('),source.indexOf('  function bindAttentionEfficiency('));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('"','&quot;');
const api=vm.runInNewContext(block+layout+'\n({agentActivityMarks,layoutAgentGaps})',{LiteModel,esc,stored:()=>null,tryLabel:t=>`Practice ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>''});
const id=n=>'e'+String(n).padStart(6,'0');
// Tries 1-5 practice (1 ran, 2-5 stopped), try 6 submitted = Attempt 1 with Eval and the 3 scenes still running.
function pending(){
  const tries=[1,2,3,4,5,6].map(n=>({execution_id:id(n),number:n,submitted:n===6,ok:n===1,why:n===1?'The code ran without errors':'The practice failed',...(n===6?{attempt:1}:{})}));
  const timeline=[1,2,3,4,5].map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n),at:1000+n,sequence:n}));
  timeline.splice(3,0,{id:'h1',kind:'help',op:'ask_help',execution_id:id(3),at:1003.5,sequence:3.5,result:{status:'delivered',content:'Practice the other handle.',provider:'advisor'}});
  const version={version:1,version_id:'v0001',execution_id:id(6),before_attempt:{checks:0,previews:0,trials:[]}};   // the backend default: no interval, no version_id
  return {tries,timeline,version};
}
test('pending submission: the five practice practices stay before Submission 1',()=>{
  const {tries,timeline,version}=pending();
  const m=model.build({view:{experiment_id:'x',key:'k',state:'running',agent:{tries,timeline},dev_v2_compat:{versions:[version]}},exp:{selection:{}},now:2000});
  assert.equal(m.attempts.length,1);
  assert.deepEqual(m.attempts[0].practice.map(t=>t.number),[1,2,3,4,5]);
  assert.equal(m.current.tries.length,0,'nothing is left to draw after the pending submission');
});
test('pending submission: five circles before Submission 1 and each practice has an x position for its help',()=>{
  const {tries,timeline,version}=pending();
  const s={run:{run_id:'run'},agent:{tries,timeline},dev_session:{versions:[version]}};
  const m={attempts:[{index:0}],requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(s,m);
  const html=api.agentActivityMarks(s,m);
  assert.match(html,/>Practices 1–5<\/text>/);
  assert.equal((html.match(/class="op-try-mark /g)||[]).length,5);
  for(const n of [1,2,3,4,5])assert.ok(m.tryX.has(n),`practice ${n} has a position`);
});
test('a finished submission (interval present) still hands out practices as before',()=>{
  const {tries,timeline,version}=pending();
  version.before_attempt={checks:0,previews:0,version_id:'v0001',trials:[1,2,3,4,5].map(n=>({execution_id:id(n),color:n===1?'grey':'red',cause:'x'}))};
  timeline.push({id:'f1',kind:'formal_version',op:'submit',execution_id:id(6),version_id:'v0001',at:1010,sequence:6});
  const m=model.build({view:{experiment_id:'x',key:'k',state:'running',agent:{tries,timeline},dev_v2_compat:{versions:[version]}},exp:{selection:{}},now:2000});
  assert.deepEqual(m.attempts[0].practice.map(t=>t.number),[1,2,3,4,5]);
  const s={run:{run_id:'run'},agent:{tries,timeline},dev_session:{versions:[version]}},mm={attempts:[{index:0}],requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(s,mm);
  assert.equal((api.agentActivityMarks(s,mm).match(/class="op-try-mark /g)||[]).length,5);
});
