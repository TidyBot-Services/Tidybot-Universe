// 11-23 (user): devexp-8414…: three run requests ran 3 + 3 + 1 scenes (e1–e3, e4–e6, e7) and the timeline drew 3 dots under
// "Tries 1–7". Now: one dot per scene, the scenes of one Try in one capsule, Tries numbered by request.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const block=source.slice(source.indexOf('  function agentFlowOf('),source.indexOf('  function agentPlainHelpReason('));
const layout=source.slice(source.indexOf('  function layoutAgentGaps('),source.indexOf('  function bindAttentionEfficiency('));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('"','&quot;');
const api=vm.runInNewContext(block+layout+'\n({agentActivityMarks,layoutAgentGaps})',{LiteModel,esc,stored:()=>null,tryLabel:t=>`Practice ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>''});
const id=n=>'e'+String(n).padStart(6,'0');
function run({submitted=false}={}) {
  const tries=[1,2,3,4,5,6,7].map(n=>({execution_id:id(n),number:n,submitted:false,ok:n!==2,why:n===2?'The practice failed':'The code ran without errors'}));
  const timeline=[1,4,7].map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n)}));
  const versions=[];
  if(submitted){tries.push({execution_id:id(8),number:8,submitted:true,attempt:1,ok:true});versions.push({version:1,version_id:'v0001',execution_id:id(8),before_attempt:{checks:0,previews:0,trials:[]}});}   // pending: no formal_version record yet
  return {run:{run_id:'run',seed:77},agent:{tries,timeline,scenes:{v0001:[{seed:88},{seed:99}]}},dev_session:{versions}};
}
function draw(s,count=1) {
  const model={attempts:Array.from({length:count},(_,index)=>({index})),requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(s,model);
  return {html:api.agentActivityMarks(s,model),model};
}
const marks=h=>[...h.matchAll(/<g class="op-try-mark [^"]*"[^>]*data-try-number="(\d+)"[^>]*aria-label="([^"]*)"/g)].map(m=>({number:Number(m[1]),tip:m[2]}));
function check(html,model,interval) {
  const gap=html.split(`<g data-agent-interval="${interval}">`)[1].split('<g data-agent-interval=')[0],dots=marks(gap);
  assert.match(gap,/>Practices 1–3 · 7 scenes<\/text>/,'numbered by Practice, with the scene count');
  assert.equal(dots.length,7,'one dot per scene');
  assert.deepEqual(dots.map(d=>d.number),[1,2,3,4,5,6,7],'each dot opens its own scene replay');
  assert.equal((gap.match(/class="op-try-capsule"/g)||[]).length,2,'the two three-scene Practices have a capsule, the single scene does not');
  const caps=[...gap.matchAll(/<rect class="op-try-capsule" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"/g)].map(m=>[+m[1],+m[1]+ +m[2]]);
  assert.ok(caps[1][0]-caps[0][1]>=8,'a clear gap between capsules');
  assert.match(dots[0].tip,/^Practice 1 · scene 1\/3 · scene seed 77 · /);
  assert.match(dots[4].tip,/^Practice 2 · scene 2\/3 · scene seed 88 · /);
  assert.match(dots[5].tip,/^Practice 2 · scene 3\/3 · scene seed 99 · /);
  assert.match(dots[6].tip,/^Practice 3 · scene seed 77 · /,'a single-scene Practice has no scene part');
  assert.equal(new Set([...model.tryX.values()]).size,7,'each scene is its own help target');
}
test('3 + 3 + 1 scenes before the first submission draw 7 dots in two capsules, labelled Practices 1–3 · 7 scenes',()=>{
  const s=run(),{html,model}=draw(s);
  // The attempt in progress has no version yet: the tries sit in the loose interval.
  assert.ok(html.includes('data-agent-interval="1"'));
  check(html,model,1);
  assert.ok(model.gaps[0].width>=64+7*20,'the gap grows for all the dots');
});
test('the same shape while Submission 1 is sent and still being evaluated (no formal_version record yet)',()=>{
  const s=run({submitted:true}),{html,model}=draw(s);
  check(html,model,1);
});
test('a run without multi-scene Practices looks as before: no capsules, no scene count',()=>{
  const s=run({submitted:true});
  s.agent.tries=s.agent.tries.filter(t=>[1,4,7,8].includes(t.number));
  const {html}=draw(s);
  assert.doesNotMatch(html,/op-try-capsule| scenes</);
  assert.match(html,/>Practices 1–7<\/text>/,'no multi-scene request: Practices keep their execution numbers (this fixture has gaps)');
});

// ---- devexp-8414…, screenshot of 11-23 23:41: the chat said "Before Attempt 1 · 10 tries · 10 stopped" and "ATTEMPT 1 · not solved ·
// The try failed", but the timeline showed only Start and a dashed Attempt 1 with no dots: the submit had run (a submitted try),
// but no version was recorded for it, so snapshot.attempts and the version list were empty.
const flowSource=source.slice(source.indexOf('  function agentFlowOf('),source.indexOf('  function flowPartFor('));
const ledgerSource=source.slice(source.indexOf('  function attentionLedger('),source.indexOf('  function attentionTime('));
const stripSource=source.slice(source.indexOf('  function attentionStripModel('),source.indexOf('  function attentionStripModel(')+source.slice(source.indexOf('  function attentionStripModel(')).indexOf('\n  }\n')+4);
function noVersionRun() {
  const ids=[1,2,3,4,5,6,7,8,9,10,11];
  const tries=ids.map(n=>({execution_id:id(n),number:n,submitted:n===11,...(n===11?{attempt:1}:{}),ok:false,why:'The practice failed'}));
  const timeline=[1,4,7,10].map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n)}));
  return {run:{run_id:'run',seed:77},agent:{tries,timeline,limits:{formal_versions:10}},attempts:[],requests:[],responses:{},dev_session:{versions:[]},eval:{},traces:{}};
}
test('no version recorded for a sent practice: the timeline keeps the practices before it as dots in capsules',()=>{
  const s=noVersionRun(),{html,model}=draw(s);
  const gap=html.split('<g data-agent-interval="1">')[1].split('<g data-agent-interval=')[0];
  assert.equal(marks(gap).length,10,'one dot per scene of the 10 practices');
  assert.match(gap,/>Practices 1–4 · 10 scenes<\/text>/);
  assert.equal((gap.match(/class="op-try-capsule"/g)||[]).length,3);
  assert.ok(model.gaps[0].width>=64+10*20,'the gap is wide enough for them');
});
test('no version recorded for a sent practice: its circle is the submission it is, not a dashed future one',()=>{
  const ctx=vm.createContext({isTerminal:()=>false,Date,Map,Set,LiteModel});
  vm.runInContext(flowSource+ledgerSource+stripSource+'\nthis.api={attentionLedger,attentionStripModel};',ctx);
  const ledger=ctx.api.attentionLedger(noVersionRun());
  assert.deepEqual(ledger.flow.attempts.map(x=>x.index),[0],'the flow knows Submission 1 from its sent practice');
  const failed=ctx.api.attentionStripModel(ledger).attempts;
  assert.equal(failed.length,2,'Submission 1 and the circle for the next submission');
  assert.equal(failed[0].state,'failed','the send failed, so the submission is shown as not solved');assert.equal(failed[1].state,'future');
  const running=noVersionRun();running.agent.tries.find(t=>t.submitted).ok=true;   // the submit ran and Eval is still going
  assert.equal(ctx.api.attentionStripModel(ctx.api.attentionLedger(running)).attempts[0].state,'running');
  const none=noVersionRun();none.agent.tries=none.agent.tries.filter(t=>!t.submitted);   // nothing submitted: the next attempt stays a future circle
  assert.equal(ctx.api.attentionStripModel(ctx.api.attentionLedger(none)).attempts.at(-1)?.state??'future','future');
});
