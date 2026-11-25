// Remote time-share on the page: open runs and the robot in the lobby, waiting for the robot in 02, the no-progress end.
// A lobby without robot.open (the 8769 demo lobby, an older gateway) must render as before.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const lobbySource=fs.readFileSync(path.join(__dirname,'../ui/lobby.js'),'utf8');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');

const card=(id,extra)=>({experiment_id:id,run_id:id,nickname:'Fox-'+id,mine:false,state:'running',attempt:{current:1,limit:3},queue_position:null,started_at:1,...extra});
const shared={demo:false,me:{nickname:'Fox-c'},clock:{speed:1},events:[],limits:{help_wait_seconds:120},recent:[],
  robot:{running:card('a',{robot:{state:'executing'}}),slots:3,waiting:1,
         open:[card('a',{robot:{state:'executing'}}),card('b',{robot:{state:'waiting',ahead:1}}),card('c',{mine:true,robot:{state:'thinking'}})]},
  queue:[card('d',{state:'queued',queue_position:1,robot:null})],counts:{running:3,queued:1,needs_you:0}};
const old={demo:false,me:null,clock:{speed:1},events:[],limits:{help_wait_seconds:120},recent:[],robot:{running:card('a')},queue:[card('d',{state:'queued',queue_position:1,eta_start_seconds:600})],counts:{}};

async function loadLobby(snap,documentOverrides={},storage={}){
  const root={dataset:{remote:'1'},insertAdjacentHTML(){}};
  const document={getElementById:()=>root,documentElement:{dataset:{}},querySelector:()=>null,querySelectorAll:()=>[],hidden:false,addEventListener(){},...documentOverrides};
  const window={document,localStorage:{getItem:k=>storage[k]??null,setItem(){}},fetch:async()=>({ok:true,json:async()=>snap}),setTimeout:()=>0,clearTimeout(){}};
  window.window=window;
  vm.runInNewContext(lobbySource,{window,Event:class{constructor(type){this.type=type;}},queueMicrotask,JSON,Map,Set,fetch:window.fetch,HumanReply:{}},{});
  window.Lobby.start({});
  for(let i=0;i<5&&!window.Lobby.enabled;i++)await new Promise(r=>setImmediate(r));
  return window.Lobby;
}

test('the lobby lists every open run and where it stands with the one robot',async()=>{
  const Lobby=await loadLobby(shared);
  const html=Lobby.pinnedHtml();
  assert.match(html,/One robot · 3 of 3 runs open/);
  assert.match(html,/Executing<\/span><b>Fox-a/);
  assert.match(html,/Waiting for a simulator · 1 ahead<\/span><b>Fox-b/);
  assert.match(html,/Writing code<\/span><b>You/);
  assert.equal(Lobby.card('b').robot.state,'waiting');  // Open runs are cards too, so their pages find them.
});

// 11-23 sim-tokens: a host with several simulators says how many are in use, and why a run waits.
const multi={...shared,robot:{...shared.robot,sim_slots:4,sim_in_use:2,sim_per_run:2,
  executing:[card('a',{robot:{state:'executing'}}),card('e',{robot:{state:'executing'}})],
  open:[card('a',{robot:{state:'executing'}}),card('e',{robot:{state:'executing'}}),card('b',{robot:{state:'waiting',ahead:0,reason:'gpu_memory'}}),card('f',{robot:{state:'waiting',ahead:0,reason:'run_cap'}})]}};
// 11-23 (user chose design B): green-bar panel, (i) for what it is, one dot per simulator from the host's count.
const five={...multi,robot:{...multi.robot,sim_slots:5,sim_in_use:3,executing:[card('a',{robot:{state:'executing'}}),card('e',{robot:{state:'executing'}}),card('g',{robot:{state:'executing'}})],
  open:[card('a',{robot:{state:'executing'}}),card('e',{robot:{state:'executing'}}),card('g',{mine:true,robot:{state:'executing'}}),card('b',{robot:{state:'waiting',ahead:0,reason:'gpu_memory'}})]}};
test('the simulators panel: one dot per simulator, lit ones named on hover, who waits',async()=>{
  const Lobby=await loadLobby(five);
  assert.equal(Lobby.pinnedHtml(),'');  // the old orange pin is gone on such a host
  const html=Lobby.simPanelHtml();
  assert.match(html,/^<section class="ab-simp" data-sim-panel aria-label="Shared simulators"><div class="ab-simp-head"><b>Simulators<\/b><span class="ab-simp-info" tabindex="0" role="note" title="Shared simulators\. Every run executes/);
  assert.match(html,/<span class="ab-simp-state">3 of 5 in use<\/span>/);
  assert.equal((html.match(/class="ab-simp-dot on"/g)||[]).length,3,'three lit dots');
  assert.equal((html.match(/class="ab-simp-dot"/g)||[]).length,2,'two free dots');
  for(const name of ['Fox-a','Fox-e','Fox-g \\(you\\)'])assert.match(html,new RegExp(`class="ab-simp-dot on" [^>]*title="${name} · executing"><span class="lb-av`),name+' is named on hover');
  assert.match(html,/data-lb-open="a"/,'a lit dot opens its run');
  assert.match(html,/<p class="ab-simp-wait">.*title="Fox-b · Waiting for GPU memory".*<span>1 waiting for a simulator<\/span><\/p>/);
  assert.doesNotMatch(html,/runs open|all simulators are free|ab-simp-cell|ab-simp-sub|data-variant/);
  assert.match(Lobby.outcomeHtml({lobby:Lobby.card('d')}),/Up to 3 runs are open at once; up to 5 of them execute at the same time\./);
});

test('idle panel says All 5 free; a simulator in use with no open run of ours is still lit, without a name',async()=>{
  const idle={...five,robot:{...five.robot,sim_in_use:0,executing:[],open:[]}};
  let html=(await loadLobby(idle)).simPanelHtml();
  assert.match(html,/<span class="ab-simp-state">All 5 free<\/span>/);
  assert.equal((html.match(/class="ab-simp-dot"/g)||[]).length,5);
  assert.doesNotMatch(html,/ab-simp-wait/);
  html=(await loadLobby({...idle,robot:{...idle.robot,sim_in_use:5}})).simPanelHtml();
  assert.match(html,/All 5 busy/);
  assert.equal((html.match(/class="ab-simp-dot on other" title="In use/g)||[]).length,5);
});

test('an older host without sim_slots keeps the old pin and shows no panel',async()=>{
  const Lobby=await loadLobby(shared);
  assert.equal(Lobby.simPanelHtml(),'');
  assert.match(Lobby.pinnedHtml(),/One robot · 3 of 3 runs open/);
});

test('a run in line waits for a slot, with no time estimate',async()=>{
  const Lobby=await loadLobby(shared);
  const html=Lobby.outcomeHtml({lobby:Lobby.card('d')});
  assert.match(html,/#1 in line for a run slot/);
  assert.match(html,/Up to 3 runs are open at once and take turns on the robot/);
  assert.doesNotMatch(html,/estimate/i);
  assert.match(Lobby.newRunHtml(),/You already have a run open or in line; finish or cancel it first\./);assert.doesNotMatch(Lobby.newRunHtml(),/does not count toward/);
});

// 11-24: a queued run says why it has not started; a running run says when it waits for a planner slot.
test('a queued run shows why it waits, and a planner wait is named',async()=>{
  const why={...five,queue:[card('d',{state:'queued',queue_position:1,robot:null,wait_reason:'gpu_memory'}),card('h',{state:'queued',queue_position:2,robot:null,wait_reason:'gpu_memory'})],
    robot:{...five.robot,open:[...five.robot.open,card('p',{robot:{state:'waiting',ahead:2,reason:'planner_slots'}})]}};
  const Lobby=await loadLobby(why,{},{'attention.lobby.mode':'queue'});
  assert.match(Lobby.outcomeHtml({lobby:Lobby.card('d')}),/#1 in line · waiting for GPU memory\./);
  assert.match(Lobby.pinnedHtml(),/<span class="lb-sub">#2 · waiting for GPU memory<\/span>/);
  assert.match(Lobby.pinnedHtml(),/Waiting for a planner slot<\/span><b>Fox-p/);
  for(const [code,word] of [['spacing','starting soon \\(spacing\\)'],['run_slot','waiting for a run slot']]){
    const L=await loadLobby({...why,queue:[card('d',{state:'queued',queue_position:1,robot:null,wait_reason:code})]});
    assert.match(L.outcomeHtml({lobby:L.card('d')}),new RegExp(`#1 in line · ${word}\\.`));
  }
});

test('a lobby without open runs renders as before',async()=>{
  const Lobby=await loadLobby(old);
  const html=Lobby.pinnedHtml();
  assert.match(html,/One robot · now &amp; next/);
  assert.doesNotMatch(html,/runs open/);
  assert.match(Lobby.outcomeHtml({lobby:Lobby.card('d')}),/The robot runs one task at a time/);
});

function extract(name,next){
  const start=live.indexOf(`function ${name}(`),end=live.indexOf(`function ${next}(`,start);
  assert.ok(start>0&&end>start,name);
  return live.slice(start,end);
}

test('a run that stopped for no progress says so, and never reads as a cancel',()=>{
  const devEndSummary=vm.runInNewContext(`(${extract('devEndSummary','mountPolicyController').trim()})`);
  const end=devEndSummary({reason:'no_progress',state:'failed'});
  assert.equal(end.key,'no_progress');
  assert.match(end.title,/Stopped automatically · No new practice, submission or help request for 2 hours/);
  assert.match(end.explanation,/Nobody cancelled it/);
  assert.equal(devEndSummary({reason:'operator_cancel',state:'cancelled'}).title,'Stopped · Session closed');
});

test('02 says a Practice is waiting for the robot and how many are ahead',()=>{
  assert.match(live,/robot_wait:\['○ WAITING FOR THE ROBOT',l\.robot_ahead>0\?`Waiting for the robot · \$\{l\.robot_ahead\} ahead`/);
  assert.match(live,/Waiting time doesn't count toward this run\./);
  assert.match(live,/\['model','advisor','approval','sdk','preparing','robot_wait'\]\.includes\(item\.lifecycle\.phase\)/);
});

test('the ended panel says a no-progress stop stopped itself, not a system problem or a cancel',()=>{
  const devEndSummary=vm.runInNewContext(`(${extract('devEndSummary','mountPolicyController').trim()})`);
  const operatorEndReason=vm.runInNewContext(`(()=>{const devEndSummary=${extract('devEndSummary','mountPolicyController').trim()};return ${extract('operatorEndReason','modelCallReview').trim()}})()`);
  const said=operatorEndReason({dev_session:{reason:'no_progress',state:'failed'},run:{status:'failed'},attempts:[]},10);
  assert.match(said,/stopped itself/);
  assert.doesNotMatch(said,/system problem \(not|someone stopped it/);
  assert.ok(devEndSummary);
});

test('viewing someone else\'s run: one bar says read-only and carries your own open run (user 11-09)',async()=>{
  const Lobby=await loadLobby(shared);
  const html=Lobby.banner({lobby:Lobby.card('a')},key=>key==='pick'?'Pick Place: Counter → Sink':key);
  // 11-18 (user): one slim line — small avatar, whose run, then the read-only chip
  assert.match(html,/<span class="lb-av p\d sm" aria-hidden="true">F<\/span><span class="lb-readonly-text"><b>Fox-a's run<\/b><small class="lb-readonly-chip">Read-only<\/small>/,'11-09: avatar, then whose run');
  assert.match(html,/lb-mine-label">Your run<\/span><b>Running<\/b>/);
  assert.match(html,/data-lb-back>Back to my run →/);
  const named=await loadLobby({...shared,robot:{...shared.robot,open:[...shared.robot.open.slice(0,2),card('c',{mine:true,task_key:'pick'})]}});
  assert.match(named.banner({lobby:named.card('a')},key=>key==='pick'?'Pick Place: Counter → Sink':key),/<span>Pick Place: Counter → Sink<\/span>/,'the task is named, not its key');
  // 11-14 (user): the sticky Running / Stop bar is gone altogether, so the read-only bar is the only one.
  assert.doesNotMatch(live,/runningStatus|renderRunningStatus/,'no separate Running bar is drawn');
});

test('who is who: one avatar per person, own runs first as My runs, Other people below (user 11-09)',async()=>{
  const Lobby=await loadLobby(shared);
  assert.equal(Lobby.personOf({nickname:'Fox-3 · run 2'}),'Fox-3','all of one person\'s runs share a name');
  assert.match(Lobby.avatar({nickname:'Fox-3'}),/class="lb-av p2"/,'colour by joining order');
  assert.match(Lobby.avatar({nickname:'Fox-11'}),/class="lb-av p2"/);
  assert.match(Lobby.avatar({nickname:'Fox-12'}),/class="lb-av p3"/,'Fox-1x neighbours differ');
  assert.match(Lobby.avatar({nickname:'Panda-2',mine:true}),/class="lb-av me"/,'you are always orange');
  // 11-10 (user): a chosen name has no join number; its colour comes from the name, so different names usually differ.
  const colour=name=>Lobby.avatar({nickname:name}).match(/lb-av (p\d)/)[1];
  assert.equal(colour('Ada'),colour('Ada'),'the same name keeps its colour');
  assert.ok(new Set(['Ada','Bob','Yifei','Qifei','Lin'].map(colour)).size>1,'chosen names do not all share one colour');
  assert.match(lobbySource,/c\.mine \? \['My runs', '0me'\]/);
  assert.match(lobbySource,/data-lb-divider>Other people/);
  assert.match(lobbySource,/<span class="lb-me-k">You<\/span>/,'the header names you');
});

// 11-22 (user): the header badge follows the session, including when manager power is lost.
test('paintMe shows Administrator only for an administrator session',async()=>{
  let chip=null;
  const bar={querySelector:()=>null,insertBefore(node){chip=node;}};
  const snap={...shared,me:{nickname:'Ada <Admin>',manager:true}};
  const Lobby=await loadLobby(snap,{
    querySelector:selector=>selector==='.op-top-actions'?bar:selector==='[data-lb-me]'?chip:null,
    createElement:()=>({dataset:{},innerHTML:'',remove(){chip=null;}})
  });
  assert.equal(Lobby.enabled,true);
  assert.match(chip.innerHTML,/<span class="lb-me-admin" data-lb-admin>Administrator<\/span>/);
  assert.match(chip.innerHTML,/Ada &lt;Admin&gt;/);
  snap.me.manager=false;
  await Lobby.refresh();
  assert.doesNotMatch(chip.innerHTML,/data-lb-admin|Administrator/);
  const css=fs.readFileSync(path.join(__dirname,'../ui/index.html'),'utf8');
  assert.match(css,/#attentionbench-clear \.lb-me-admin\{[^}]*font:700 11px var\(--body,inherit\)/,'same type as the You label, no monospace');
  assert.match(css,/#attentionbench-clear\[data-theme="dark"\] \.lb-me-admin\{/);
});

test('11-25: a run stopped on repeated rejections says so in plain words, with the screened last rejection',()=>{
  const devEndSummary=vm.runInNewContext(`(${extract('devEndSummary','mountPolicyController').trim()})`);
  const same=devEndSummary({reason:'repeated_rejection',state:'failed',agent:{stop_detail:'Stopped automatically: the same rejection came back on 5 consecutive requests (invalid_entry).'}});
  assert.equal(same.key,'repeated_rejection');
  assert.match(same.title,/提交连续被拒，已停止/);
  assert.match(same.explanation,/invalid_entry/);
  const quiet=devEndSummary({reason:'no_progress_turns',state:'failed'});
  assert.equal(quiet.key,'no_progress_turns');
  assert.match(quiet.title,/连续 10 轮没有执行也没有新版本，已停止/);
  const operatorEndReason=vm.runInNewContext(`(()=>{const devEndSummary=${extract('devEndSummary','mountPolicyController').trim()};return ${extract('operatorEndReason','modelCallReview').trim()}})()`);
  const said=operatorEndReason({dev_session:{reason:'no_progress_turns',state:'failed'},run:{status:'failed'},attempts:[]},10);
  assert.match(said,/stopped itself: 连续 10 轮/);
  assert.doesNotMatch(said,/system problem|someone stopped it/);
});

test('11-25: a run stopped by a token cap says which one, and not "ran out of AI budget"',()=>{
  const devEndSummary=vm.runInNewContext(`(${extract('devEndSummary','mountPolicyController').trim()})`);
  const a=devEndSummary({reason:'tokens_without_version',state:'failed',agent:{stop_detail:'Stopped automatically: 50M tokens without a new version. Used 120M tokens in total.'}});
  assert.equal(a.key,'tokens_without_version');
  assert.match(a.title,/50M tokens without a new version/);
  assert.match(a.explanation,/120M/);
  assert.match(a.title,/5000 万 tokens 没有新版本，已停止/);
  const first=devEndSummary({reason:'tokens_before_first_version',state:'failed'});
  assert.equal(first.key,'tokens_before_first_version');
  assert.match(first.title,/100M tokens before the first version/);
  assert.match(first.title,/第一个版本前用满 1 亿 tokens，已停止/);
  assert.doesNotMatch(first.title,/50M/);
  const b=devEndSummary({reason:'token_total_cap',state:'failed'});
  assert.equal(b.key,'token_total_cap');
  assert.match(b.title,/200M tokens used \(run limit\)/);
  const operatorEndReason=vm.runInNewContext(`(()=>{const devEndSummary=${extract('devEndSummary','mountPolicyController').trim()};return ${extract('operatorEndReason','modelCallReview').trim()}})()`);
  const said=operatorEndReason({dev_session:{reason:'tokens_without_version',state:'failed'},run:{status:'failed'},attempts:[]},10);
  assert.match(said,/stopped itself: 50M tokens without a new version/);
  assert.doesNotMatch(said,/ran out of AI budget/);
  const early=operatorEndReason({dev_session:{reason:'tokens_before_first_version',state:'failed'},run:{status:'failed'},attempts:[]},10);
  assert.match(early,/stopped itself: 100M tokens before the first version/);
});
