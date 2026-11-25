// 11-24 (a run's page froze with an empty conversation column; nothing answered until a reload): one failing part must never blank the
// conversation or leave the rest of the page without its handlers.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const logged=[];
const window={LiteModel,console:{error:(...a)=>logged.push(a)}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window,console:window.console});
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const id=n=>'e'+String(n).padStart(6,'0');
function model(){
  const tries=[1,2].map(n=>({execution_id:id(n),number:n,submitted:false,ok:false,why:'it failed'}));
  return LiteModel.build({view:{experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',seed:3,agent:{tries,timeline:[{id:'r1',kind:'no_eval_execution',op:'run',execution_id:id(1)},{id:'r2',kind:'no_eval_execution',op:'run',execution_id:id(2)}],limits:{formal_versions:10}},dev_v2_compat:{versions:[]}},exp:{selection:{}},now:2000});
}
test('a message that cannot be drawn becomes a short line; the rest of the conversation still draws',()=>{
  logged.length=0;
  const m=model();
  const help={at:1,human:false,question:'q',content:'The cup slipped.',reasonText:'',get executionId(){return id(1);}};
  m.helps=[help];
  Object.defineProperty(m.current.tries[1],'why',{get(){throw new Error('boom in a practice');}});   // poisons the tries bubble only
  const html=window.Chat02.feed(m,{});
  assert.match(html,/data-render-failed="tries"/);
  assert.match(html,/This message could not be drawn\./);
  assert.match(html,/The cup slipped\./,'the help exchange next to it is still there');
  assert.ok(logged.some(a=>a[0]==='[attention] render failed'&&a[1]==='tries'&&/boom in a practice/.test(String(a[3]||a[2]))),'the cause and what was being drawn go to the console');
});
test('a failing conversation panel is replaced by a notice with the cause, not by an empty column',()=>{
  const a=live.indexOf('  function chatSection(snapshot,detailsHtml=\'\'){'),b=live.indexOf('  function chatSectionUnsafe(');
  assert.ok(a>0&&b>a);
  const errors=[];
  const ctx=vm.createContext({console:{error:(...x)=>errors.push(x)},esc:v=>String(v).replace(/[&<>"']/g,''),chatSectionUnsafe:()=>{throw new Error('feed exploded');}});
  vm.runInContext(live.slice(a,b)+'\nthis.chatSection=chatSection;',ctx);
  const html=ctx.chatSection({},'');
  assert.match(html,/data-render-failed="conversation"[^>]*>The conversation could not be drawn: feed exploded/);
  assert.match(html,/data-c2-feed/);
  assert.equal(errors[0][0],'[attention] render failed');
});
test('a bind step that fails is logged and noted, and the next steps still run (nothing is left unbound)',()=>{
  const a=live.indexOf('  const renderStepErrors=new Map();'),b=live.indexOf('  function render(snapshot) {');
  const notes=[];
  const view={querySelector:()=>notes[0]||null,append:n=>notes.push(n)};
  const ctx=vm.createContext({Map,String,view,console:{error(){}},document:{createElement:()=>({dataset:{},setAttribute(){}})}});
  vm.runInContext(live.slice(a,b)+'\nthis.step=step;',ctx);
  const ran=[];
  ctx.step('first',()=>{throw new Error('x');});ctx.step('second',()=>ran.push(2));ctx.step('third',()=>ran.push(3));
  assert.deepEqual(Array.from(ran),[2,3]);
  assert.match(notes[0].textContent,/Part of this page could not be drawn \(first\)/);
});
test('render() runs every bind/refresh call after the page HTML is set as a guarded step',()=>{
  const a=live.indexOf('    view.innerHTML = html;\n'),b=live.indexOf('    if(previousRun===run.run_id&&overviewFocus)view.querySelector(overviewFocus)',a);
  const tail=live.slice(a,b);
  for(const name of ['bindAttentionEfficiency','bindAgentStory','updateWaitCountdown','bindAttentionPanels','bindPlanner','bindTaskFlow','bindReplayTimeline','bindIndustrialReplayControls','bindOperatorPresentation','bindTrim','bindSelectedMomentControls','bindOperatorEnhancements','keepInlineFreeView','openDefaultFreeView','bindDevGuidance','bindAgentReply','bindAgentHistory','syncHelpAlert','refreshAttemptDag','refreshFlowDetail','refreshMoreDialog','bindHistorySelection','bindOverview'])
    assert.doesNotMatch(tail,new RegExp(`^    ${name}\\(`,'m'),`${name} must be a guarded step`);
  assert.ok((tail.match(/step\('/g)||[]).length>=24);
  assert.match(live,/function render\(snapshot\) \{\n    renderStepErrors\.clear\(\);/);
});

test('the flow refit stops itself when the layout never settles',()=>{
  const a=live.indexOf('  const attnRefits=[];'),b=live.indexOf('  new ResizeObserver(()=>{clearTimeout(attnFitTimer)');
  let width=300,renders=0,logged=[];
  const box={get clientWidth(){return width;}};
  const ctx=vm.createContext({Date,Math,console:{error:(...x)=>logged.push(x)},attnFitWidth:0,
    view:{querySelector:s=>s.includes('op-attn-scroll')&&!s.includes('data-attention')?box:{querySelector:()=>({scrollLeft:0}),set outerHTML(v){renders++;width=width===300?600:300;}}},
    currentSnapshot:{agent:{}},attentionEfficiency:()=>'<x>',bindAttentionEfficiency(){}});
  vm.runInContext(live.slice(a,b)+'\nthis.refit=attnRefit;',ctx);ctx.count=()=>renders;
  for(let i=0;i<40;i++)ctx.refit();                 // every refit flips the width by more than the 12 px tolerance
  assert.ok(ctx.count()<=8,`stopped after ${ctx.count()} redraws`);
  assert.ok(logged.some(x=>/refit loop/.test(String(x[1]))));
});

test('the real view of the run that froze (1 finished practice, a request in flight, no submission) draws its conversation',()=>{
  const real=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/frozen-run-view-franka.json'),'utf8'));   // read from qifei, devexp-68fc4b45…
  const view=JSON.parse(JSON.stringify(real.view));
  view.agent.tries=view.agent.tries.slice(0,1);view.agent.timeline=view.agent.timeline.filter(r=>r.kind!=='formal_version');view.agent.executing='e000002';
  const m=LiteModel.build({view,exp:{selection:real.exp_selection},now:Date.now()/1000});
  const html=window.Chat02.feed(m,{});
  assert.match(html,/Before Submission 1/);assert.match(html,/data-c2-try="1"/);assert.doesNotMatch(html,/data-render-failed/);
});

test('leaving one run for another reloads the page on the new run (fresh-load state); a first open or a repeat press does not',()=>{
  const a=live.indexOf('  function navigateRecord(id){'),b=live.indexOf('  // 11-11 (user): switching runs showed nothing');
  const mk=(selectedDev,currentSnapshot)=>{
    const calls=[],saved={};
    const ctx=vm.createContext({URL,history:{replaceState:(...x)=>calls.push(['replace',String(x[2])])},location:{href:'http://x/ui/franka?dev=old#exp=devexp-old',reload:()=>calls.push(['reload'])},
      devSessions:[{session_id:'old',experiment_id:'devexp-old'},{session_id:'new',experiment_id:'devexp-new'}],selectedDev,currentSnapshot,runSwitch:null,selectedRequest:'r',lastRendered:'x',
      rememberRunView(){},matchMedia:()=>({matches:false}),sidebarOpen:true,sidebarLayout(){},refresh:()=>calls.push(['refresh']),renderSidebar(){calls.push(['renderSidebar']);},openRunFast:()=>calls.push(['openRunFast']),navigateRun(){},saved,stored:(k,v)=>{saved[k]=v;},devNavigationRecord:d=>d,resolvedTask:d=>d.session_id==='new'?'Open drawer':''});
    vm.runInContext(live.slice(a,b)+'\nthis.go=navigateRecord;',ctx);
    return {calls,saved,go:ctx.go};
  };
  let t=mk('old',{run:{run_id:'old'}});t.go('new');
  // 11-25 (user): the reload is marked as a run switch, so the page shows a light "Opening run" screen, not the start screen
  const sw=JSON.parse(t.saved['attention.switching']);assert.equal(sw.id,'new');assert.equal(sw.name,'Open drawer');
  assert.deepEqual(t.calls.map(c=>c[0]),['replace','reload'],'a switch from a displayed run reloads on the new URL');
  assert.match(t.calls[0][1],/dev=new#exp=devexp-new/);
  t=mk(null,null);t.go('new');assert.deepEqual(t.calls.map(c=>c[0]),['replace','renderSidebar','openRunFast'],'the first open stays in the page');
  t=mk('new',{run:{run_id:'new'}});t.go('new');assert.deepEqual(t.calls.map(c=>c[0]),['replace','refresh'],'pressing the open run only refreshes');
});
