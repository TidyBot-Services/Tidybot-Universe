// 11-24 (owner, devexp-916d864208853585e9cdd0bb): the run died right after its 2nd submit, so v0002 was never saved. Attempt 2 is
// still finished and not solved (its Eval said passed:false) and must be drawn like Attempt 1: a solid red circle, white ✕. Only a
// genuinely pending attempt (Eval still running, run not ended) is hollow/dashed; once the run has ended no attempt is pending.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const html=fs.readFileSync(path.join(__dirname,'../ui/index.html'),'utf8');
const slice=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
const stripStart=source.indexOf('  function attentionStripModel(');
const code=slice('  function agentFlowOf(','  function agentPlainHelpReason(')+slice('  function attentionLedger(','  function attentionTime(')
  +source.slice(stripStart,stripStart+source.slice(stripStart).indexOf('\n  }\n')+4);
const make=terminal=>vm.runInNewContext(code+'\n({attentionLedger,attentionStripModel})',{LiteModel,stored:()=>null,isTerminal:()=>terminal,Date,Map,Set});
const id=n=>'e'+String(n).padStart(6,'0');
function states(terminal,second) {
  const tries=[{execution_id:id(4),number:4,submitted:true,attempt:1,ok:false,passed:false},{execution_id:id(5),number:5,submitted:true,attempt:2,...second}];
  const snapshot={run:{run_id:'run',seed:0},agent:{tries,timeline:[],limits:{formal_versions:20}},attempts:[{attempt_id:'a1',index:0,status:'failed'}],
    requests:[],responses:{},dev_session:{versions:[{version:1,version_id:'v0001',execution_id:id(4),scenes_total:3,scenes_passed:0}]},eval:{},traces:{}};
  const api=make(terminal);
  return [...api.attentionStripModel(api.attentionLedger(snapshot)).attempts.map(a=>a.state)];
}
test('run ended, last attempt not saved (Eval passed:false) → failed, same as Attempt 1',()=>{
  assert.deepEqual(states(true,{ok:false,passed:false}),['failed','failed']);
  assert.deepEqual(states(false,{ok:true,passed:false}),['failed','failed'],'a known not-passed verdict is failed even while the run goes on');
});
test('run ended: an attempt with no verdict is not drawn pending; while running it still is',()=>{
  assert.deepEqual(states(true,{ok:true}),['failed','failed']);
  assert.deepEqual(states(false,{ok:true}),['failed','running']);
});
test('a failed attempt is solid red with a white ✕ whether or not it is selected',()=>{
  assert.match(html,/\.op-attn-attempt\.failed circle\{stroke:var\(--op-red,#a23f32\);fill:var\(--op-red,#a23f32\)\}\.op-attn-attempt\.failed text:not\(\[class\]\)\{fill:#ffffff\}/);
  assert.match(html,/html\[data-theme="dark"\] \.op-attn-attempt\.failed circle\{[^}]*fill:var\(--op-red,#e08670\)\}/);
});
