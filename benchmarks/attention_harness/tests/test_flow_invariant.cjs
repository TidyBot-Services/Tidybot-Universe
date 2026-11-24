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
const api=vm.runInNewContext(code+'\n({agentActivityMarks,layoutAgentGaps,attentionLedger,attentionStripModel})',{LiteModel,esc,stored:()=>null,tryLabel:t=>`Try ${t.number}`,agentActivityCaption:()=>'',attnFitWidth:0,flowShort:()=>'',isTerminal:()=>false,Date,Map,Set});
const id=n=>'e'+String(n).padStart(6,'0');
const run=(ns,{submit,ok=false}={})=>ns.map(n=>({execution_id:id(n),number:n,submitted:false,ok,why:'The try failed'}));
const requests=ns=>ns.map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n)}));
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/try-caption-multi-scene.json')));
const shapes={
  '8414: 3+3+3+1 scenes, the submit failed, no version recorded':()=>({tries:[...run([1,2,3,4,5,6,7,8,9,10]),{execution_id:id(11),number:11,submitted:true,attempt:1,ok:false}],timeline:requests([1,4,7,10]),versions:[]}),
  'Eval still running: version recorded without its interval':()=>({tries:[...run([1,2,3,4,5]),{execution_id:id(6),number:6,submitted:true,attempt:1,ok:true}],timeline:requests([1,2,3,4,5]),versions:[{version:1,version_id:'v0001',execution_id:id(6),before_attempt:{checks:0,previews:0,trials:[]}}]}),
  'multi-scene Try between attempts 5 and 6 (devexp-f422)':()=>({tries:fixture.agent.tries,timeline:fixture.agent.timeline,versions:fixture.dev_session.versions}),
  'a probe in the timeline (no execution of its own)':()=>({tries:[...run([1,2,3]),{execution_id:id(4),number:4,submitted:true,attempt:1,ok:true}],timeline:[...requests([1,2,3]),{id:'p1',kind:'probe',op:'probe',probe_id:'p0001'}],versions:[{version:1,version_id:'v0001',execution_id:id(4),before_attempt:{trials:[],version_id:'v0001'}}]}),
  'tries since the last attempt (attempt in progress)':()=>({tries:[...run([1,2]),{execution_id:id(3),number:3,submitted:true,attempt:1,ok:true},...run([4,5,6])],timeline:requests([1,2,4,5,6]),versions:[{version:1,version_id:'v0001',execution_id:id(3),before_attempt:{trials:[],version_id:'v0001'}}]}),
  'no timeline (legacy): every execution is its own Try':()=>({tries:[...run([1,2,3]),{execution_id:id(4),number:4,submitted:true,attempt:1,ok:false}],timeline:[],versions:[]}),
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
  const caption=n=>((html.split(`<g data-agent-interval="${n}">`)[1]||'').split('<g data-agent-interval=')[0].match(/<text[^>]*>(?:<title>[^<]*<\/title>)?([^<]*)/)||[])[1]||'';
  chat.attempts.forEach((attempt,i)=>{
    assert.equal(dots(i+1),attempt.practice.length,`${name}: Attempt ${i+1}: timeline dots == chat tries`);
    // The chat's chips are grouped under the same Try numbers as the timeline's caption (11-24).
    const numbers=[...new Set(attempt.practice.map(t=>t.tryNo))];
    if(numbers.length)assert.ok(caption(i+1).startsWith(numbers.length===1?`Try ${numbers[0]}`:`Tries ${Math.min(...numbers)}–${Math.max(...numbers)}`),`${name}: Attempt ${i+1}: chat Try numbers == timeline caption (${caption(i+1)})`);
    assert.ok(strip.attempts[i]&&strip.attempts[i].index===i,`${name}: Attempt ${i+1} is drawn on the timeline`);
  });
  // The tries since the last attempt sit in the gap of the next attempt.
  if(chat.current.tries.length||strip.attempts[chat.attempts.length])
    assert.equal(dots(chat.attempts.length+1),chat.current.tries.length,`${name}: tries of the attempt in progress`);
  assert.ok(strip.attempts.length>=chat.attempts.length,`${name}: no attempt is missing from the timeline`);
  return {chat,strip,dots};
}
for(const [name,make] of Object.entries(shapes))test(`invariant — ${name}`,()=>{check(name,make());});
test('invariant — the 8414 shape in numbers: 10 tries in 4 requests, the failed submit is Attempt 1 and not a dashed future circle',()=>{
  const {chat,strip,dots}=check('8414',shapes['8414: 3+3+3+1 scenes, the submit failed, no version recorded']());
  assert.equal(chat.attempts.length,1);assert.equal(chat.attempts[0].practice.length,10);assert.equal(dots(1),10);
  assert.equal(strip.attempts[0].state,'failed');
});
if(process.env.FLOW_VIEWS)for(const file of fs.readdirSync(process.env.FLOW_VIEWS).filter(f=>f.endsWith('.json')))
  test(`invariant — real run view ${file}`,()=>{
    const view=JSON.parse(fs.readFileSync(path.join(process.env.FLOW_VIEWS,file),'utf8'));
    check(file,{tries:view.agent?.tries||[],timeline:view.agent?.timeline||[],versions:view.dev_v2_compat?.versions||[]});
  });
