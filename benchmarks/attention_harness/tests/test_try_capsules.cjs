// 11-23 (user): devexp-8414…: three run requests ran 3 + 3 + 1 scenes (e1–e3, e4–e6, e7) and the timeline drew 3 dots under
// "Tries 1–7". Now: one dot per scene, the scenes of one Try in one capsule, Tries numbered by request.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const block=source.slice(source.indexOf('  function agentTimelineTries('),source.indexOf('  function agentPlainHelpReason('));
const layout=source.slice(source.indexOf('  function layoutAgentGaps('),source.indexOf('  function bindAttentionEfficiency('));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('"','&quot;');
const api=vm.runInNewContext(block+layout+'\n({agentActivityMarks,layoutAgentGaps})',{esc,stored:()=>null,tryLabel:t=>`Try ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>''});
const id=n=>'e'+String(n).padStart(6,'0');
function run({submitted=false}={}) {
  const tries=[1,2,3,4,5,6,7].map(n=>({execution_id:id(n),number:n,submitted:false,ok:n!==2,why:n===2?'The try failed':'The code ran without errors'}));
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
  assert.match(gap,/>Tries 1–3 · 7 scenes<\/text>/,'numbered by Try, with the scene count');
  assert.equal(dots.length,7,'one dot per scene');
  assert.deepEqual(dots.map(d=>d.number),[1,2,3,4,5,6,7],'each dot opens its own scene replay');
  assert.equal((gap.match(/class="op-try-capsule"/g)||[]).length,2,'the two three-scene Tries have a capsule, the single scene does not');
  const caps=[...gap.matchAll(/<rect class="op-try-capsule" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"/g)].map(m=>[+m[1],+m[1]+ +m[2]]);
  assert.ok(caps[1][0]-caps[0][1]>=8,'a clear gap between capsules');
  assert.match(dots[0].tip,/^Try 1 · scene 1\/3 · seed 77 · /);
  assert.match(dots[4].tip,/^Try 2 · scene 2\/3 · seed 88 · /);
  assert.match(dots[5].tip,/^Try 2 · scene 3\/3 · seed 99 · /);
  assert.match(dots[6].tip,/^Try 3 · seed 77 · /,'a single-scene Try has no scene part');
  assert.equal(new Set([...model.tryX.values()]).size,7,'each scene is its own help target');
}
test('3 + 3 + 1 scenes before the first attempt draw 7 dots in two capsules, labelled Tries 1–3 · 7 scenes',()=>{
  const s=run(),{html,model}=draw(s);
  // The attempt in progress has no version yet: the tries sit in the loose interval.
  assert.ok(html.includes('data-agent-interval="1"'));
  check(html,model,1);
  assert.ok(model.gaps[0].width>=64+7*20,'the gap grows for all the dots');
});
test('the same shape while Attempt 1 is submitted and still being evaluated (no formal_version record yet)',()=>{
  const s=run({submitted:true}),{html,model}=draw(s);
  check(html,model,1);
});
test('a run without multi-scene Tries looks as before: no capsules, no scene count',()=>{
  const s=run({submitted:true});
  s.agent.tries=s.agent.tries.filter(t=>[1,4,7,8].includes(t.number));
  const {html}=draw(s);
  assert.doesNotMatch(html,/op-try-capsule| scenes</);
  assert.match(html,/>Tries 1–7<\/text>/);
});
