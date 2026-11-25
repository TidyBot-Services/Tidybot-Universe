// 11-24 (owner, many times): "Try 9" must mean the same thing wherever it is shown. devexp-8414 (real rows below) ran multi-scene requests,
// so execution numbers have gaps and the timeline named Tries by request ("Try 9" = e000013, which has no video) while the replay panel,
// pills, story and cards still said "Try 9" for e000009 (which has one). Now ONE label function (the flow's) names every Try; what a
// click acts on is always the execution (its number / id).
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const rows=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/devexp-8414-tries.json'),'utf8')).tries;   // read from qifei
const id=n=>'e'+String(n).padStart(6,'0');
// Run requests (hub, from the ledger): e1-3, e4-6, e7, e8, e9, e10, then the submit e11, e12, e13.
const timeline=[1,4,7,8,9,10,12,13].map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n)}));
const agent={tries:rows,timeline,limits:{formal_versions:10}};
function names(){
  const a=live.indexOf('  const flowByAgent='),b=live.indexOf('  function flowPartFor(');
  const c=live.indexOf('  function tryName(id) {'),d=live.indexOf('  function tryLabel(t)');
  const e=live.indexOf('  function attemptName(a)');
  const ctx=vm.createContext({LiteModel,WeakMap,currentSnapshot:{agent,dev_session:{versions:[]}}});
  vm.runInContext(live.slice(a,b)+live.slice(c,live.indexOf('}\n',live.indexOf('return found?',c))+2)+'\n'+live.slice(d,live.indexOf('\n',d))+'\n'+live.slice(e,live.indexOf('\n',e))+'\nthis.api={tryInfo,tryNo,tryTitle,tryName,tryLabel,attemptName};',ctx);
  return ctx.api;
}
test('8414: "Practice 9" is e000013 (no video) everywhere; e000009 (which has a video) is Practice 5 everywhere',()=>{
  const n=names();
  assert.equal(n.tryTitle(13),'Practice 9');assert.equal(n.tryTitle(9),'Practice 5');
  assert.equal(n.tryTitle(2),'Practice 1 · scene 2/3');assert.equal(n.tryTitle(6),'Practice 2 · scene 3/3');assert.equal(n.tryTitle(7),'Practice 3');
  // The same label from every route the page names a Try by.
  assert.equal(n.tryName(id(9)),'Practice 5');
  assert.equal(n.attemptName({try_number:9,index:8}),'Practice 5');
  assert.match(n.tryLabel({number:9,why:'The arm could not hold its target closely enough'}),/^Practice 5 · The arm could not hold/);
  assert.equal(n.tryLabel({number:11,submitted:true,attempt:1,why:'x'}),'Submission 1 · Practice 7 · x','the send counts as a Practice of the request numbering, like the timeline');
  assert.equal(n.tryNo(9),5);assert.equal(n.tryNo(13),9);
});
test('what a click acts on is the execution: the chat chip and the timeline dot of e000009 both carry 9, whatever they are called',()=>{
  const m=LiteModel.build({view:{experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',seed:3,agent,dev_v2_compat:{versions:[]}},exp:{selection:{}},now:2000});
  const items=[...m.attempts.flatMap(a=>a.practice),...m.current.tries];
  const e9=items.find(t=>t.number===9),e13=items.find(t=>t.number===13);
  assert.equal(e9.tryNo,5);assert.equal(e13.tryNo,9);assert.ok(e9.video&&!e13.video,'e9 has the video the chip opens; e13 really has none');
  assert.equal(e13.noVideo,null,'(the live rows predate the no_video reason)');
});
test('a run without multi-scene requests keeps naming Practices by their execution numbers everywhere',()=>{
  const single={tries:[1,2,3].map(x=>({execution_id:id(x),number:x,submitted:false,ok:false,why:'w'})),timeline:[1,2,3].map(x=>({id:'r'+x,kind:'no_eval_execution',op:'run',execution_id:id(x)}))};
  const info=LiteModel.agentFlow(single,[]).info;
  assert.deepEqual([1,2,3].map(x=>info.get(id(x)).tryNo),[1,2,3]);
});
