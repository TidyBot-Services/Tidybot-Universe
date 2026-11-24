// 11-24 (user): in the chat's "Before Attempt N" block the scene chips of a failure reason are grouped by Try ("Try 1 [seed 4] [seed 7]
// [seed 9]"), numbered like the timeline's capsules (LiteModel.agentFlow), with the scenes' real seeds.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window});
const id=n=>'e'+String(n).padStart(6,'0');
// devexp-8414 shape: request 1 -> e1..e3, request 2 -> e4..e6, request 3 -> e7; all failed with the same error; no version yet.
function view(extra={}) {
  const tries=[1,2,3,4,5,6,7].map(n=>({execution_id:id(n),number:n,submitted:false,ok:false,why:"name 'isinstance' is not defined"}));
  const timeline=[1,4,7].map(n=>({id:'r'+n,kind:'no_eval_execution',op:'run',execution_id:id(n),
    result:n===7?{}:{scenes:[1,2,3].map((s,i)=>({scene:s,execution_id:id(n+i)}))}}));
  return {experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',seed:4,agent:{tries,timeline,limits:{formal_versions:10},...extra},dev_v2_compat:{versions:[]}};
}
const model=v=>LiteModel.build({view:v,exp:{selection:{}},now:2000});
function chat(v){
  const m=model(v);
  return {m,html:window.Chat02.feed(m,{})};
}
test('the model gives every try a Try number, its scene, how many scenes its request ran, and the scene seed',()=>{
  const m=model(view({scene_seeds:{1:4,2:7,3:9}}));
  const cur=m.current.tries;
  assert.deepEqual(cur.map(t=>[t.number,t.tryNo,t.scene,t.of,t.seed]),
    [[1,1,1,3,4],[2,1,2,3,7],[3,1,3,3,9],[4,2,1,3,4],[5,2,2,3,7],[6,2,3,3,9],[7,3,1,1,4]]);
});
test('chips are grouped by Try with the real seeds, one chip for a single-scene Try',()=>{
  const {html}=chat(view({scene_seeds:{1:4,2:7,3:9}}));
  const groups=[...html.matchAll(/<span class="c2-tryset"><b class="c2-tryname">Try (\d+)<\/b>(.*?)<\/span>/g)].map(m=>[m[1],[...m[2].matchAll(/data-c2-try="(\d+)"[^>]*>([^<]*)</g)].map(c=>[c[1],c[2]])]);
  assert.deepEqual(groups,[['1',[['1','seed 4'],['2','seed 7'],['3','seed 9']]],['2',[['4','seed 4'],['5','seed 7'],['6','seed 9']]],['3',[['7','seed 4']]]]);
  assert.match(html,/title="Try 2 · scene 2\/3 · seed 7/);
});
test('without distinct known seeds (Franka draws its scenes from one seed) a multi-scene chip names its scene, a single one its seed',()=>{
  const {html}=chat(view());   // no scene_seeds: scene 1 is the run seed, the others unknown
  assert.match(html,/<b class="c2-tryname">Try 1<\/b>[^]*?>scene 1<[^]*?>scene 2<[^]*?>scene 3</);
  assert.match(html,/<b class="c2-tryname">Try 3<\/b><button[^>]*data-c2-try="7"[^>]*>seed 4</);
});
test('the chat and the timeline number the same Tries (both read agentFlow)',()=>{
  const v=view({scene_seeds:{1:4,2:7,3:9}}),flow=LiteModel.agentFlow(v.agent,[]);
  assert.deepEqual(flow.current.requests.map(r=>r.ordinal),[1,2,3]);
  assert.deepEqual(model(v).current.tries.map(t=>t.tryNo),[1,1,1,2,2,2,3]);
});
