// 11-23 invariant: the chat ("Before Attempt N · K tries") and the top timeline read ONE structure (LiteModel.agentFlow). For every run
// shape below, per attempt: timeline dots == chat tries, and every attempt the chat shows has a circle on the timeline. It broke twice
// when the timeline had its own bookkeeping (Eval still running; a submit with no recorded version). Set FLOW_VIEWS=<dir of view .json
// files> to run the same check over real run views read from a live harness.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const slice=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
const code=slice('  function agentFlowOf(','  function agentPlainHelpReason(')+slice('  function layoutAgentGaps(','  function bindAttentionEfficiency(')
  +slice('  function attentionLedger(','  function attentionTime(')+source.slice(source.indexOf('  function attentionStripModel('),source.indexOf('  function attentionStripModel(')+source.slice(source.indexOf('  function attentionStripModel(')).indexOf('\n  }\n')+4);
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('"','&quot;');
const api=vm.runInNewContext(code+'\n({agentActivityMarks,layoutAgentGaps,attentionLedger,attentionStripModel})',{LiteModel,esc,stored:()=>null,tryLabel:t=>`Practice ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>'',isTerminal:()=>false,Date,Map,Set});
const id=n=>'e'+String(n).padStart(6,'0');
const run=(ns,{submit,ok=false}={})=>ns.map(n=>({execution_id:id(n),number:n,submitted:false,ok,why:'The practice failed'}));
const requests=ns=>ns.map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n)}));
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/try-caption-multi-scene.json')));
const shapes={
  '8414: 3+3+3+1 scenes, the send failed, no version recorded':()=>({tries:[...run([1,2,3,4,5,6,7,8,9,10]),{execution_id:id(11),number:11,submitted:true,attempt:1,ok:false}],timeline:requests([1,4,7,10]),versions:[]}),
  'Eval still running: version recorded without its interval':()=>({tries:[...run([1,2,3,4,5]),{execution_id:id(6),number:6,submitted:true,attempt:1,ok:true}],timeline:requests([1,2,3,4,5]),versions:[{version:1,version_id:'v0001',execution_id:id(6),before_attempt:{checks:0,previews:0,trials:[]}}]}),
  'multi-scene Practice between submissions 5 and 6 (devexp-f422)':()=>({tries:fixture.agent.tries,timeline:fixture.agent.timeline,versions:fixture.dev_session.versions}),
  'a probe in the timeline (no execution of its own)':()=>({tries:[...run([1,2,3]),{execution_id:id(4),number:4,submitted:true,attempt:1,ok:true}],timeline:[...requests([1,2,3]),{id:'p1',kind:'probe',op:'probe',probe_id:'p0001'}],versions:[{version:1,version_id:'v0001',execution_id:id(4),before_attempt:{trials:[],version_id:'v0001'}}]}),
  'practices since the last submission (submission in progress)':()=>({tries:[...run([1,2]),{execution_id:id(3),number:3,submitted:true,attempt:1,ok:true},...run([4,5,6])],timeline:requests([1,2,4,5,6]),versions:[{version:1,version_id:'v0001',execution_id:id(3),before_attempt:{trials:[],version_id:'v0001'}}]}),
  'no timeline (legacy): every execution is its own Practice':()=>({tries:[...run([1,2,3]),{execution_id:id(4),number:4,submitted:true,attempt:1,ok:false}],timeline:[],versions:[]}),
  'nothing yet':()=>({tries:[],timeline:[],versions:[]}),
};
function check(name,{tries,timeline,versions}) {
  const chat=LiteModel.build({view:{experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',agent:{tries,timeline,limits:{formal_versions:10}},dev_v2_compat:{versions}},exp:{selection:{}},now:2000});
  const snapshot={run:{run_id:'run',seed:1},agent:{tries,timeline,limits:{formal_versions:10}},attempts:[],requests:[],responses:{},dev_session:{versions},eval:{},traces:{}};
  const strip=api.attentionStripModel(api.attentionLedger(snapshot));
  const model={attempts:strip.attempts.map(a=>({index:a.index})),requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(snapshot,model);
  const html=api.agentActivityMarks(snapshot,model);
  const dots=n=>((html.split(`<g data-agent-interval="${n}">`)[1]||'').split('<g data-agent-interval=')[0].match(/class="op-try-mark /g)||[]).length;
  const caption=n=>((html.split(`<g data-agent-interval="${n}">`)[1]||'').split('<g data-agent-interval=')[0].replace(/<text class="op-try-pick-label"[^>]*>[^<]*<\/text>/g,'').match(/<text[^>]*>(?:<title>[^<]*<\/title>)?([^<]*)/)||[])[1]||'';
  chat.attempts.forEach((attempt,i)=>{
    assert.equal(dots(i+1),attempt.practice.length,`${name}: Submission ${i+1}: timeline dots == chat practices`);
    // The chat's chips are grouped under the same Try numbers as the timeline's caption (11-24).
    const numbers=[...new Set(attempt.practice.map(t=>t.tryNo))];
    if(numbers.length)assert.ok(caption(i+1).startsWith(numbers.length===1?`Practice ${numbers[0]}`:`Practices ${Math.min(...numbers)}–${Math.max(...numbers)}`),`${name}: Submission ${i+1}: chat Practice numbers == timeline caption (${caption(i+1)})`);
    assert.ok(strip.attempts[i]&&strip.attempts[i].index===i,`${name}: Submission ${i+1} is drawn on the timeline`);
  });
  // The tries since the last attempt sit in the gap of the next attempt.
  if(chat.current.tries.length||strip.attempts[chat.attempts.length])
    assert.equal(dots(chat.attempts.length+1),chat.current.tries.length,`${name}: practices of the submission in progress`);
  assert.ok(strip.attempts.length>=chat.attempts.length,`${name}: no submission is missing from the timeline`);
  return {chat,strip,dots};
}
for(const [name,make] of Object.entries(shapes))test(`invariant — ${name}`,()=>{check(name,make());});
test('invariant — the 8414 shape in numbers: 10 practices in 4 requests, the failed send is Submission 1 and not a dashed future circle',()=>{
  const {chat,strip,dots}=check('8414',shapes['8414: 3+3+3+1 scenes, the send failed, no version recorded']());
  assert.equal(chat.attempts.length,1);assert.equal(chat.attempts[0].practice.length,10);assert.equal(dots(1),10);
  assert.equal(strip.attempts[0].state,'failed');
});
if(process.env.FLOW_VIEWS)for(const file of fs.readdirSync(process.env.FLOW_VIEWS).filter(f=>f.endsWith('.json')))
  test(`invariant — real run view ${file}`,()=>{
    const view=JSON.parse(fs.readFileSync(path.join(process.env.FLOW_VIEWS,file),'utf8'));
    check(file,{tries:view.agent?.tries||[],timeline:view.agent?.timeline||[],versions:view.dev_v2_compat?.versions||[]});
  });

// ---- devexp-8414, read from the live harness (tries() on qifei): executions 1-13; e1-e3 have no recording (the policy crashed before
// the robot moved), e4-e12 have one, e13 completed without one. Run requests: e1-3, e4-6, e7, e8, e9, e10, e11, e12, e13.
test('8414: every chat chip and every timeline dot is ONE execution; "no replay" only where that execution has no video',()=>{
  const hasVideo=n=>n>=4&&n<=12;
  const tries=Array.from({length:13},(_,i)=>i+1).map(n=>({execution_id:id(n),number:n,submitted:false,ok:n===13,kind:n===9?'reach':'other',
    why:n===9?'The arm could not hold its target closely enough':"name 'isinstance' is not defined",
    ...(hasVideo(n)?{video:`replays/${id(n)}/${String(n%10).repeat(64)}/advisor_replay.mp4`}:{no_video:n<=3?'No replay: the code stopped before the robot moved':'No replay was saved for this practice'})}));
  const timeline=requests([1,4,7,8,9,10,11,12,13]);
  const view={experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',seed:3,agent:{tries,timeline,limits:{formal_versions:10}},dev_v2_compat:{versions:[]}};
  const chat=LiteModel.build({view,exp:{selection:{}},now:2000});
  const recordings=new Map(tries.filter(t=>t.video).map(t=>[t.number,'try:k:'+t.number]));   // what the page's playable map holds
  const chatHtml=require('node:vm').runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8')+';window.Chat02',{window:{LiteModel}});
  const html=chatHtml.feed(chat,{tryRecordings:recordings});
  const chips=[...html.matchAll(/class="c2-try ([^"]*)" data-c2-try="(\d+)"(?: data-c2-why="([^"]*)")? title="([^"]*)"/g)].map(m=>({cls:m[1],n:Number(m[2]),why:m[3],title:m[4]}));
  assert.deepEqual(chips.map(c=>c.n).sort((a,b)=>a-b),tries.map(t=>t.number),'one chip per execution, keyed by its execution number');
  for(const c of chips){
    assert.equal(/c2-norec/.test(c.cls),!hasVideo(c.n),`chip e${c.n}: dimmed exactly when the execution has no video`);
    if(!hasVideo(c.n))assert.ok(c.why,`e${c.n} says why`);
  }
  assert.equal(chips.find(c=>c.n===1).why,'No replay: the code stopped before the robot moved');
  // The timeline: one dot per execution, the same keys; its "Try N" label is a display ordinal only (e9 is Try 5, e13 is Try 9).
  const snapshot={run:{run_id:'run',seed:3},agent:view.agent,attempts:[],requests:[],responses:{},dev_session:{versions:[]},eval:{},traces:{}};
  const strip=api.attentionStripModel(api.attentionLedger(snapshot));
  const model={attempts:strip.attempts.map(a=>({index:a.index})),requests:[],left:200,step:150,baseline:64};
  api.layoutAgentGaps(snapshot,model);
  const dots=[...api.agentActivityMarks(snapshot,model).matchAll(/data-try-number="(\d+)"[^>]*aria-label="([^"]*)"/g)].map(m=>({n:Number(m[1]),tip:m[2]}));
  assert.deepEqual(dots.map(d=>d.n).sort((a,b)=>a-b),tries.map(t=>t.number),'one dot per execution, the same keys as the chips');
  assert.match(dots.find(d=>d.n===9).tip,/^Practice 5 · /);assert.match(dots.find(d=>d.n===13).tip,/^Practice 9 · /);
  assert.ok(recordings.has(9)&&!recordings.has(13),'clicking Practice 5 (e9) has a replay to open; Practice 9 (e13) really has none');
});
