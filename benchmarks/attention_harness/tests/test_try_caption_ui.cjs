const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const block=source.slice(source.indexOf('  function agentTimelineTries('),source.indexOf('  function agentPlainHelpReason('));
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/try-caption-multi-scene.json')));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll("'",'&#39;').replaceAll('"','&quot;');
const api=vm.runInNewContext(block+'\n({agentActivityMarks,looseTries})',{
  esc,stored:()=>null,tryLabel:t=>`Try ${t.number}`,agentActivityCaption:()=>''
});
const snapshot=()=>structuredClone(fixture);
function render(s){
  const model={attempts:s.dev_session.versions.map(v=>({index:v.version-1})),left:200,step:150,baseline:64};
  return {html:api.agentActivityMarks(s,model),model};
}
function interval(html,n){return html.split(`<g data-agent-interval="${n}">`)[1]?.split('<g data-agent-interval=')[0]||'';}
function chipRows(html){return JSON.parse(html.match(/data-try-chip='([^']+)'/)[1].replaceAll('&quot;','"').replaceAll('&#39;',"'").replaceAll('&amp;','&'));}

test('Tries 18–19: real request snapshot counts the multi-scene Try once between Attempts 5 and 6',()=>{
  // devexp-f422...: e19 and e20 are one run request. e20's public files survived its registration error.
  // The GET projection strips result.scenes; only the primary execution appears in agent.timeline.
  const s=snapshot(),before=structuredClone(s),{html,model}=render(s),gap=interval(html,6);
  assert.equal(s.agent.tries.filter(t=>!t.submitted).length,15);
  assert.equal(s.dev_session.versions.reduce((n,v)=>n+v.before_attempt.trials.length,0),14);
  assert.match(gap,/>Tries 18–19<\/text>/);
  assert.equal((gap.match(/class="op-try-mark /g)||[]).length,2);
  for(const n of [18,19])assert.match(gap,new RegExp(`data-try-number="${n}"`));
  assert.doesNotMatch(html,/data-try-number="20"|Tries 18–20/);
  assert.equal(model.tryX.has(20),false);
  for(const range of ['1–4','6–8','10–13'])assert.ok(html.includes(`Tries ${range}`));
  assert.deepEqual(s,before,'execution numbering and the source snapshot stay unchanged');
});

test('multi-scene loose Try counts once whether the extra execution has a story row or not',()=>{
  for(const extra of [true,false]){
    const s=snapshot();
    s.agent.tries=s.agent.tries.filter(t=>t.number<=19||(extra&&t.number===20));
    s.dev_session.versions=s.dev_session.versions.filter(v=>v.version<=5);
    assert.equal(api.looseTries(s).length,2);
    const model={attempts:Array.from({length:6},(_,index)=>({index})),left:200,step:150,baseline:64};
    const gap=interval(api.agentActivityMarks(s,model),6);
    assert.match(gap,/>Tries 18–19<\/text>/);
    assert.equal((gap.match(/class="op-try-mark /g)||[]).length,2);
  }
});

test('unmatched groups retain known caption numbers and match circle links by execution identity',()=>{
  const s=snapshot();
  // A missing story row breaks both the global count and the local count.
  s.agent.tries=s.agent.tries.filter(t=>t.number!==19);
  let gap=interval(render(s).html,6);
  assert.match(gap,/>Try 18<\/text>/);
  assert.match(gap,/data-try-number="18"/);
  assert.doesNotMatch(gap,/data-try-number="19"/);
  // Legacy activity without execution IDs can still establish its group's caption.
  s.dev_session.versions[5].before_attempt.trials.forEach(t=>delete t.execution_id);
  assert.match(interval(render(s).html,6),/>Try 18<\/text>/);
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

test('chips retain partial numbers, leave unknown rows unlinked, and fall back only with no numbers',()=>{
  const s=snapshot(),trials=s.dev_session.versions[5].before_attempt.trials;
  trials.push(...Array.from({length:3},(_,i)=>({execution_id:`missing-${i}`,color:'grey',cause:'trial completed'})));
  let gap=interval(render(s).html,6),rows=chipRows(gap);
  assert.match(gap,/>5 tries ▾<\/text>/);
  assert.match(gap,/>Tries 18–19<\/text>/);
  assert.deepEqual(rows.map(r=>r.n),[18,19,null,null,null]);
  s.agent.tries=s.agent.tries.filter(t=>![18,19].includes(t.number));
  gap=interval(render(s).html,6);rows=chipRows(gap);
  assert.match(gap,/>5 tries ▾<\/text>/);assert.doesNotMatch(gap,/op-try-caption/);  // no numbers known: the chip says "5 tries", no caption repeats it
  assert.ok(rows.every(r=>r.n===null));
});

test('a complete multi-scene chip keeps five request rows and their original execution numbers',()=>{
  const s=snapshot();
  s.agent.tries=[{number:17,execution_id:'e000017',submitted:true,attempt:5},
    ...[18,19,20,23,24,25].map(number=>({number,execution_id:`e${String(number).padStart(6,'0')}`,submitted:false,ok:false})),
    {number:26,execution_id:'e000026',submitted:true,attempt:6}];
  const trials=[18,19,23,24,25].map(number=>({execution_id:`e${String(number).padStart(6,'0')}`,color:'red',cause:'fatal SDK fault'}));
  s.agent.timeline=trials.map(t=>({kind:'no_eval_execution',execution_id:t.execution_id}));
  s.dev_session.versions=[{version:5,before_attempt:{trials:[]}},{version:6,before_attempt:{trials}}];
  const gap=interval(render(s).html,6);
  assert.match(gap,/>5 tries ▾<\/text>/);
  assert.match(gap,/>Tries 18–25<\/text>/);
  assert.deepEqual(chipRows(gap).map(r=>r.n),[18,19,23,24,25]);
});
