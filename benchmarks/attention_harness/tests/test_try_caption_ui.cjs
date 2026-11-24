const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const block=source.slice(source.indexOf('  function agentTimelineTries('),source.indexOf('  function agentPlainHelpReason('));
const layout=source.slice(source.indexOf('  function layoutAgentGaps('),source.indexOf('  function bindAttentionEfficiency('));
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/try-caption-multi-scene.json')));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll("'",'&#39;').replaceAll('"','&quot;');
const api=vm.runInNewContext(block+layout+'\n({agentActivityMarks,looseTries,layoutAgentGaps})',{
  esc,stored:()=>null,tryLabel:t=>`Try ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>''
});
const snapshot=()=>structuredClone(fixture);
function render(s){
  const model={attempts:s.dev_session.versions.map(v=>({index:v.version-1})),requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(s,model);
  return {html:api.agentActivityMarks(s,model),model};
}
function interval(html,n){return html.split(`<g data-agent-interval="${n}">`)[1]?.split('<g data-agent-interval=')[0]||'';}
function tryMarks(html){return [...html.matchAll(/<g class="op-try-mark ([^"]*)"([^>]*)>.*?<circle cx="([^"]+)" cy="([^"]+)" r="([^"]+)"\/>/g)];}

test('Tries 18–19 · 3 scenes: a multi-scene Try draws one dot per scene inside one capsule between Attempts 5 and 6',()=>{
  // devexp-f422...: e19 and e20 are one run request (two scenes). The GET projection strips result.scenes; only the primary
  // execution appears in agent.timeline, so e20 is the scene that follows e19 (11-23: owner design, one dot per scene).
  const s=snapshot(),before=structuredClone(s),{html,model}=render(s),gap=interval(html,6);
  assert.equal(s.agent.tries.filter(t=>!t.submitted).length,15);
  assert.equal(s.dev_session.versions.reduce((n,v)=>n+v.before_attempt.trials.length,0),14);
  assert.match(gap,/>Tries 18–19 · 3 scenes<\/text>/);
  assert.equal((gap.match(/class="op-try-mark /g)||[]).length,3,'one dot per scene');
  assert.equal((gap.match(/class="op-try-capsule"/g)||[]).length,1,'only the two-scene Try gets a capsule');
  for(const n of [18,19,20])assert.match(gap,new RegExp(`data-try-number="${n}"`));
  assert.match(gap,/Try 19 · scene 1\/2 · /);assert.match(gap,/Try 19 · scene 2\/2 · /);
  assert.doesNotMatch(gap,/Tries 18–20/);
  assert.equal(model.tryX.has(20),true,'a scene is a click and help target of its own');
  for(const range of ['1–4','6–8','10–13'])assert.ok(html.includes(`Tries ${range}`));
  assert.deepEqual(s,before,'execution numbering and the source snapshot stay unchanged');
});

test('multi-scene loose Try: its extra execution is a dot when it has a story row, and absent when it has none',()=>{
  for(const extra of [true,false]){
    const s=snapshot();
    s.agent.tries=s.agent.tries.filter(t=>t.number<=19||(extra&&t.number===20));
    s.dev_session.versions=s.dev_session.versions.filter(v=>v.version<=5);
    assert.equal(api.looseTries(s).length,2);
    const model={attempts:Array.from({length:6},(_,index)=>({index})),left:200,step:150,baseline:64};
    const gap=interval(api.agentActivityMarks(s,model),6);
    assert.match(gap,extra?/>Tries 18–19 · 3 scenes<\/text>/:/>Tries 18–19<\/text>/);
    assert.equal((gap.match(/class="op-try-mark /g)||[]).length,extra?3:2);
  }
});

test('unmatched groups retain known caption numbers and match circle links by execution identity',()=>{
  const s=snapshot();
  // A missing story row breaks both the global count and the local count.
  s.agent.tries=s.agent.tries.filter(t=>t.number!==19);
  let gap=interval(render(s).html,6);
  // e20 now follows e18 in the story, so the two are drawn as one Try's scenes; the numbers still link by execution.
  assert.match(gap,/>Try 18 · 2 scenes<\/text>/);
  assert.deepEqual([...gap.matchAll(/data-try-number="(\d+)"/g)].map(m=>m[1]),['18','20']);
  assert.doesNotMatch(gap,/data-try-number="19"/);
  // Legacy activity without execution IDs can still establish its group's caption.
  s.dev_session.versions[5].before_attempt.trials.forEach(t=>delete t.execution_id);
  assert.match(interval(render(s).html,6),/>Try 18 · 2 scenes<\/text>/);
  s.agent.tries=s.agent.tries.filter(t=>t.number!==18);
  gap=interval(render(s).html,6);
  assert.match(gap,/>2 tries<\/text>/);
  assert.doesNotMatch(gap,/data-try-number=/);
});

test('an unmatched three-row group still captions and links the two executions named by the activity',()=>{
  const s=snapshot();
  delete s.agent.timeline;  // Legacy/incomplete snapshot: the group still contains e18, e19 and e20.
  const gap=interval(render(s).html,6);
  assert.match(gap,/>Tries 18–19<\/text>/);
  for(const n of [18,19])assert.match(gap,new RegExp(`data-try-number="${n}"`));
  assert.doesNotMatch(gap,/data-try-number="20"/);
});

test('many circles retain partial numbers, leave unknown tries unlinked, and fall back only with no numbers',()=>{
  const s=snapshot(),trials=s.dev_session.versions[5].before_attempt.trials;
  trials.push(...Array.from({length:3},(_,i)=>({execution_id:`missing-${i}`,color:'grey',cause:'trial completed'})));
  let gap=interval(render(s).html,6),marks=tryMarks(gap);
  // 11-23: dots follow the story's Tries and scenes; activity entries the story does not know add no dot.
  assert.equal(marks.length,3);
  assert.deepEqual(marks.map(m=>m[2].match(/data-try-number="(\d+)"/)?.[1]??null),['18','19','20']);
  assert.doesNotMatch(gap,/data-try-chip/);
  assert.match(gap,/>Tries 18–19 · 3 scenes<\/text>/);
  s.agent.tries=s.agent.tries.filter(t=>![18,19].includes(t.number));
  gap=interval(render(s).html,6);marks=tryMarks(gap);
  assert.equal(marks.length,5);
  assert.match(gap,/>5 tries<\/text>/);
  assert.doesNotMatch(gap,/data-try-number=|op-try-link|data-try-chip/);
});

test('a complete multi-scene group renders one dot per scene, linked by execution number, in capsules per request',()=>{
  const s=snapshot();
  s.agent.tries=[{number:17,execution_id:'e000017',submitted:true,attempt:5},
    ...[18,19,20,23,24,25].map(number=>({number,execution_id:`e${String(number).padStart(6,'0')}`,submitted:false,ok:false})),
    {number:26,execution_id:'e000026',submitted:true,attempt:6}];
  const trials=[18,19,23,24,25].map(number=>({execution_id:`e${String(number).padStart(6,'0')}`,color:'red',cause:'fatal SDK fault'}));
  s.agent.timeline=trials.map(t=>({kind:'no_eval_execution',execution_id:t.execution_id}));
  s.dev_session.versions=Array.from({length:6},(_,i)=>({version:i+1,before_attempt:{trials:i===5?trials:[]}}));
  const gap=interval(render(s).html,6),marks=tryMarks(gap);
  assert.equal(marks.length,6);
  assert.match(gap,/· 6 scenes<\/text>/);
  assert.equal((gap.match(/class="op-try-capsule"/g)||[]).length,1);
  assert.deepEqual(marks.map(m=>Number(m[2].match(/data-try-number="(\d+)"/)[1])),[18,19,20,23,24,25]);
  assert.doesNotMatch(gap,/data-try-chip/);
});

test('large groups grow the gap and keep full-size, clickable circles with distinct help targets',()=>{
  for(const count of [5,12,40]){
    const s=snapshot(),trials=Array.from({length:count},(_,i)=>({execution_id:`try-${i+1}`,color:i%2?'grey':'red'}));
    s.agent.tries=trials.map((t,i)=>({number:i+1,execution_id:t.execution_id,submitted:false}));
    s.agent.timeline=trials.map(t=>({kind:'no_eval_execution',execution_id:t.execution_id}));
    s.dev_session.versions=[{version:1,before_attempt:{trials}}];
    const {html,model}=render(s),gap=interval(html,1),marks=tryMarks(gap);
    assert.equal(marks.length,count);
    assert.equal(model.gaps[0].width,64+count*20);
    assert.equal(model.tryX.size,count);
    assert.equal(new Set(model.tryX.values()).size,count,'each help points at its own circle');
    assert.match(gap,new RegExp(`>Tries 1–${count}</text>`));
    assert.doesNotMatch(gap,/data-try-chip|aria-haspopup/);
    assert.equal((gap.match(/class="op-try-glyph"/g)||[]).length,Math.ceil(count/2));
    assert.equal((gap.match(/class="op-try-dot"/g)||[]).length,Math.floor(count/2));
    marks.forEach((m,i)=>{
      assert.match(m[1],/op-try-link/);
      assert.match(m[2],new RegExp(`data-try-number="${i+1}" role="button" tabindex="0"`));
      assert.equal(Number(m[5]),7);
      assert.equal(Number(m[3]),model.tryX.get(i+1));
      if(i)assert.equal(Number(m[3])-Number(marks[i-1][3]),18);
    });
    assert.ok(Number(marks[0][3])-7>model.startX+6);
    assert.ok(Number(marks.at(-1)[3])+7<model.xs[0]-24);
  }
});
