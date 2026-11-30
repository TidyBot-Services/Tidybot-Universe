// 11-29 (owner: "robot plan常驻在最上面 然后 need you用这种样式 其他的和现在的live的保持一致先就行，然后 robot plan 我觉得 你的文字
// 正常人难以听懂"): the Conversation column is the live one, plus the robot's plan pinned at the top in plain words and, while the
// robot asks, the NEEDS YOU card (with the reply box and the DIY hint pen) ending the conversation.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window,Date});
const J=x=>JSON.parse(JSON.stringify(x));  // values from the page's own context
const {Chat02}=window,live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8'),css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');

// The code outline of a real Franka drawer policy (11-29 screenshot), one row per line, with its robot calls.
const outline=[
  {text:'obs = sensors.get_observation()',calls:['sensors.get_observation']},
  {text:"result = yolo.segment_camera_3d('drawer handle, drawer door', obs['wrist_rgb'])",calls:['yolo.segment_camera_3d']},
  {text:"bp = sensors.get_base_pose()['position']",calls:['sensors.get_base_pose']},
  {text:'set dx, dy  (3 lines)',calls:[]},
  {text:'checked(base.move_delta(amount * (ox - bp[0])))',calls:['base.move_delta']},
  {text:'checked(base.move_delta(scale * (dx * fx)))',calls:['base.move_delta']},
  {text:'checked(arm.move_to_pose(handle, quat))',calls:['arm.move_to_pose']},
  {text:'gripper.close()',calls:['gripper.close']},
  {text:'checked(arm.move_to_pose(back, quat))',calls:['arm.move_to_pose']}];
const rows=(stats=[])=>outline.map((r,i)=>({row:i,text:r.text,calls:r.calls,pseudo:false,depth:1,kind:'call',n:stats[i]?.[0]||0,fail:stats[i]?.[1]||0,first:stats[i]?i:null}));

test('the plan reads as plain steps, not code: a fixed mapping from robot calls, object names from the call, same kinds merged',()=>{
  const steps=Chat02.planSteps(rows(),{lined:false});
  assert.deepEqual(J(steps.map(s=>s.text)),['Look at the scene','Find the drawer handle','Move the base closer','Reach to the handle','Grip the handle','Pull the drawer open']);
  assert.ok(steps.every(s=>s.state==='plain'),'no marks without line records');
  assert.equal(steps[2].row,4,'a step opens the replay at its first line');
  const html=Chat02.planList({tryNo:9,source:'Practice 9',rows:steps});
  assert.doesNotMatch(html,/sensors\.|yolo\.|checked\(|older run|no ticks|more in the replay/);
  assert.match(html,/<details class="c2-plan" data-c2-plan><summary><b class="c2-plan-k">Plan<\/b><span class="c2-plan-now" data-state="ok">6 steps<\/span><small>Practice 9<\/small><i class="c2-plan-chev" aria-hidden="true">▾<\/i><\/summary>/,'one line, closed unless opened');
  assert.match(html,/<li data-state="plain"><button type="button" class="c2-plan-row" data-plan-try="9" data-plan-row="1" title="Watch when this ran"><i aria-hidden="true">2<\/i><span>Find the drawer handle<\/span><\/button><\/li>/,'unmarked steps are numbered');
});

test('with line records: ✓ for steps that worked, "failed N of M" where it got stuck, later steps not reached',()=>{
  const steps=Chat02.planSteps(rows([[1,0],[1,0],[2,0],,[3,0],[2,0],[4,3]]),{lined:true});
  assert.deepEqual(J(steps.map(s=>[s.text,s.state])),[['Look at the scene','ok'],['Find the drawer handle','ok'],['Move the base closer','ok'],['Reach to the handle','stuck'],['Grip the handle','todo'],['Pull the drawer open','todo']]);
  assert.equal(steps[3].fail,3);assert.equal(steps[3].n,4);
  const html=Chat02.planList({tryNo:9,source:'Practice 9',rows:steps});
  assert.match(html,/<i aria-hidden="true">✓<\/i><span>Look at the scene<\/span>/);
  assert.match(html,/<i aria-hidden="true">✗<\/i><span>Reach to the handle<\/span><em>failed 3 of 4<\/em><b class="c2-plan-watch">Watch ▶<\/b>/);
  assert.match(html,/<li data-state="todo"><button type="button" class="c2-plan-row"[^>]*disabled>/);
  assert.match(html,/<span class="c2-plan-now" data-state="stuck">stuck at step 4: Reach to the handle<\/span>/,'the one line says where it is stuck');
});

// 11-29 (owner: "robot plan … 违和感太足 … 一行的东西，固定在上边栏，然后可以按键展开"; the [stove] brackets).
test('the plan is one line in the top bar, opened only on request, with object names in plain words',()=>{
  const own=[{row:0,text:'detect the [stove] and [knobs] with 3 cameras:',pseudo:true,depth:1,kind:'call',calls:['yolo.segment_camera_3d'],n:0,fail:0,first:null}];
  const html=Chat02.planList({tryNo:5,source:'Practice 5',rows:Chat02.planSteps(own,{lined:false}),closed:true});
  assert.match(html,/detect the stove and knobs with 3 cameras/);assert.doesNotMatch(html,/\[stove\]|\[knobs\]/);
  assert.match(html,/^<details class="c2-plan" data-c2-plan><summary>/,'closed by default');
  assert.match(live,/stored\('attention\.c2\.plan',e\.target\.open\?'open':null\)/);assert.match(live,/closed:stored\('attention\.c2\.plan'\)!=='open'/);
});

test('unknown calls fall back to a plain verb; a long plan keeps 7 steps around where it is stuck',()=>{
  assert.deepEqual(J(Chat02.planSteps([{row:0,text:'head.tilt_down()',calls:['head.tilt_down']},{row:1,text:'torso.set_height(0.3)',calls:['torso.set_height']},{row:2,text:'sensors.get_observation()',calls:['sensors.get_observation']},{row:3,text:'robot.wave_hello()',calls:['robot.wave_hello']}],{}).map(s=>s.text)),['Look at the scene','Move the arm','Wave hello'],'a second look folds into the step before it');
  const many=Array.from({length:12},(_,i)=>({row:i,text:`thing_${i}()`,calls:[`robot.step_${i}`],n:1,fail:i===9?1:0,first:i}));
  const steps=Chat02.planSteps(many,{lined:true,max:7});
  assert.equal(steps.length,7);assert.ok(steps.some(s=>s.state==='stuck'));
});

test('the plan is pinned above the conversation; the conversation itself is the live one (no Now bar, no "What happened")',()=>{
  assert.match(live,/<div class="c2-pane" data-pane="chat">\$\{plan\?`<div class="c2-plan-pin" data-c2-plan-pin>\$\{plan\}<\/div>`:''\}<div class="c2-feed" data-c2-feed>\$\{html\}<\/div>\$\{composer\}<\/div>/);
  assert.match(css,/\.c2-plan-pin\{flex:none;/);
  assert.equal(Chat02.nowLine,undefined,'no Now bar');
  assert.match(live,/const steps=Chat02\.planSteps\(/);assert.doesNotMatch(live,/older run, no ticks/);
  const m={helps:[],attempts:[],current:{tries:[{number:1,ok:false,why:'Stopped'}],start:0},status:{kind:'running'},activity:{items:[]}};
  assert.doesNotMatch(Chat02.feed(m,{}),/What happened|c2-hrow|c2-section/);
});

// 11-29 (owner: "这个tell it框有点生硬，应该是一个常驻栏 放在最底下 more like claude"): the NEEDS YOU card ends the conversation and
// points down; the reply (pen "Mark up", Send, let the Advisor decide) is the bottom bar of the column, as in every other state.
test('while the robot asks, the NEEDS YOU card ends the conversation and the reply is the bar at the bottom',()=>{
  const frames={e000006:{url:'/r/e000006.mp4',at:31,why:'safe motion refusal',tryNo:6,name:'Practice 6'}};
  const m={helps:[],attempts:[],current:{tries:[{number:6,ok:false,why:'safe motion refusal'}],start:0},status:{kind:'running'},activity:{items:[]},
    wait:{execution_id:'e000006',question:'How do I grip the upper drawer handle?',deadline_at:1795400100}};
  const html=Chat02.feed(m,{helpFrame:eid=>frames[eid]||null,lookOnly:false,needsInner:''});
  assert.ok(html.trimEnd().endsWith('<p class="c2-needs-reply">Reply in the box at the bottom ↓</p></section>'),'the card is the last thing and points to the bar');
  assert.match(html,/<section class="c2-needs" data-feed-wait aria-label="The robot needs you"><div class="c2-needs-head"><span class="c2-needs-tag">NEEDS YOU<\/span><div class="c2-av dev"[^]*?<\/div><b>Dev asks<\/b><span class="c2-count" data-c2-deadline="1795400100"><\/span><\/div><p>How do I grip the upper drawer handle\?<\/p>/);
  assert.match(html,/<button type="button" class="c2-link" data-c2-try="6">Watch ▶<\/button><\/span>/);
  assert.match(html,/<button type="button" class="c2-frame-pic c2-frame-edit" data-hint-open="e000006" data-hint-mode="edit"[^>]*>[^]*?✎ Mark up/,'the picture opens the editor');assert.doesNotMatch(html,/Open to mark up/,'the pen is the one way in');
  assert.match(live,/const replyDock=wait\?`<div class="c2-composer live c2-hint c2-dock c2-needs-form"><div class="c2-hint-head"><b>Reply to Dev<\/b><\/div>\$\{agentReplyForm\(wait\)\.replace\('<button class="op-reply-send"',pen\+'<button class="op-reply-send"'\)\}<\/div>`/);
  assert.match(live,/const composer=wait\|\|m\.wait\?\.demo\?replyDock:/,'the bar replaces the idle box');
  assert.match(live,/html=html\.replace\(\/<span class="c2-count" data-c2-deadline="\(\[\^"\]\*\)"><\\\/span>\/,`<b class="c2-count" data-agent-reply-countdown/,'the real countdown');
  assert.match(css,/\.c2-dock :is\(\.c2-hint-box,\.op-reply-compose\)\{flex-wrap:wrap;[^}]*border-radius:18px/,'one rounded box, words on top, tools underneath');
  assert.match(live,/\.c2-dock \[data-hint-open="\$\{execution\}"\]/,'a typed reply is still pinned to the card\'s moment (the pen in the bar carries it)');
  const demo=Chat02.demoComposer({attempts:[]});
  assert.match(demo,/class="c2-composer live c2-hint c2-dock"[^]*<textarea[^>]*data-c2-demo-input><\/textarea><button type="button" class="c2-hint-send c2-send" data-c2-demo-send/);
});

// 11-29 (owner: "应该有4个icon，Dev，Eval，Advisor，Human，eval也要单独说话 同时四个icon的颜色要所有差别 图标要足够清晰").
test('four speakers, each with its own icon, name and colour; Eval speaks in its own message after each submission',()=>{
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:false,agree:true};
  const m=LiteModel.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v],help_intervals:[
      {execution_id:'e000001',question:'Where is the handle?',result:{status:'completed',delivered:true,provider:'advisor',content:'Below the counter.'}}]},
    agent:{tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[]}},exp:{selection:{human_reply_seconds:120}},now:1e9});
  const html=Chat02.feed(m,{});
  const dev=html.indexOf('<div class="c2-msg" data-feed-attempt="1"><div class="c2-av dev"'),ev=html.indexOf('<div class="c2-msg c2-evalmsg" data-feed-eval="1"><div class="c2-av eval"');
  assert.ok(dev>=0,'Dev sends the submission');assert.ok(ev>dev,'Eval answers it in its own message, right after');
  assert.match(html.slice(ev),/<b>Eval · Submission 1<\/b>/);
  assert.doesNotMatch(html.slice(dev,ev),/c2-tag/,'the verdict is Eval\'s, not on Dev\'s card');
  for(const [kind,name] of [['dev','Dev'],['eval','Eval']]) assert.match(html,new RegExp(`class="c2-av ${kind}"[^>]*><svg[^]*?</svg><span class="c2-av-name">${name}</span>`));
  assert.match(Chat02.youBubble({hintNo:1,at:1,hint:false},1,'<p>Go left.</p>'),/class="c2-av you"[^>]*><svg[^]*?<span class="c2-av-name">Human<\/span>/);
  assert.doesNotMatch(html,/class="c2-av[^"]*">(R|Y|AI)</,'no bare letters');
  const colours=['dev','eval','adv','you'].map(k=>css.match(new RegExp(`#attentionbench-clear\\{[^}]*--c2-${k}:(#[0-9a-f]{6})`))?.[1]);
  assert.equal(new Set(colours).size,4,'four different colours: '+colours);
  for(const k of ['dev','eval','adv','you']) assert.match(css,new RegExp(`html\\[data-theme="dark"\\] #attentionbench-clear\\{[^}]*--c2-${k}:#`),`dark value for ${k}`);
});

// 11-29 (owner: "这一大段话太多了 … 你得取精华，且能让人一眼就懂"): the per-scene result is one short line, causes grouped;
// the full text is behind "Details per scene".
test('a failed submission reads as one short line per cause, the full per-scene text folded away',()=>{
  const scenes=[
    {scene:1,native:'failed',failed_step:114,operation:'move_to_pose',reason:'The motion planner could not find a successful path.',eval:'failed',eval_reason:'Motion-planner rejection before grasping.'},
    {scene:2,native:'failed',failed_step:106,operation:'move_to_pose',reason:'The motion planner could not find a successful path.',eval:'failed',eval_reason:'Planning failed before grasp closure.'},
    {scene:3,native:'failed',failed_step:25,operation:'move_delta',reason:'The base move was rejected: its path is blocked (part of the robot would come too close to something in the scene).',eval:'failed',eval_reason:'The left drawer was not opened.'}];
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:false,agree:true,scenes_total:3,scenes_passed:0,cross_seed:{scenes}};
  const m=LiteModel.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[]}},exp:{selection:{}},now:1e9});
  assert.equal(m.attempts[0].crossShort,'0 of 3 scenes passed · Scenes 1, 2: the arm found no path · Scene 3: the base path was blocked');
  const html=Chat02.feed(m,{});
  assert.match(html,/<p class="c2-cross-short">0 of 3 scenes passed · Scenes 1, 2: the arm found no path · Scene 3: the base path was blocked<\/p><details class="c2-cross-more"><summary>Details per scene<\/summary><p>Scene 1: failed at step 114/);
  assert.equal((html.match(/motion planner could not find/g)||[]).length,2,'the long text only inside Details');
});

// 11-29 (owner: "不允许出现 ValueError: resource source drift: [host path] 这种不明所以的描述，你都需要加一层翻译成人话").
test('system errors never reach the conversation raw: scenes, practices and the robot\'s words are in plain words',()=>{
  assert.equal(LiteModel.plainErrors('ValueError: resource source drift: [host path]'),'a system file changed during the run, so it could not be checked (a system problem, not the robot\'s)');
  assert.equal(LiteModel.plainErrors('and the program raised a RuntimeError. It stopped.'),'and the program stopped. It stopped.');
  assert.equal(LiteModel.plainErrors('The same source ran as e000017 before.'),'The same source ran as practice 17 before.');
  const scenes=[
    {scene:1,native:'failed',failed_step:121,operation:'move_to_pose',reason:'The motion planner could not find a successful path.',eval:'failed',eval_reason:'The planner rejected the final insertion motion and the program raised a RuntimeError.'},
    {scene:2,native:'unverified',eval:'unavailable',eval_reason:'ValueError: resource source drift: [host path]'},
    {scene:3,native:'unverified',eval:'unavailable',eval_reason:'ValueError: resource source drift: [host path]'}];
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:false,agree:true,scenes_total:3,scenes_passed:0,cross_seed:{scenes}};
  const m=LiteModel.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{tries:[{number:1,execution_id:'e000001',submitted:true,ok:false,why:'execution_error: ValueError: [artifact withheld by public screening]'}],timeline:[]}},exp:{selection:{}},now:1e9});
  assert.equal(m.attempts[0].crossShort,'0 of 3 scenes passed · Scene 1: the arm found no path · Scenes 2, 3: not checked (a system problem)');
  const text=Chat02.feed(m,{all:true}).replace(/<[^>]+>/g,' ');
  assert.match(text,/Scene 2: not checked — a system file changed during the run/);
  assert.doesNotMatch(text,/\b\w+(?:Error|Exception)\b|\[host path\]|source drift|unverified|Eval: unavailable|execution_error/);
});

// 11-29 (owner: "这里hover的时候 应该也可以显示video … 所有的hover，你都需要确保在它identify的fail的时间点的前后10frame").
test('hover previews play 10 recorded frames either side of the failure, and scene chips preview too',()=>{
  const start=live.indexOf('  const PEEK_FRAMES=10;'),end=live.indexOf('  function peekSourceOf(');
  assert.ok(start>0&&end>start);
  const {peekWindow,PEEK_FRAMES}=vm.runInNewContext(`(()=>{${live.slice(start,end)};return {peekWindow,PEEK_FRAMES}})()`);
  assert.equal(PEEK_FRAMES,10);
  const times=Array.from({length:100},(_,i)=>i*0.25);           // one frame every 0.25 s
  assert.deepEqual(J(peekWindow(times,12.3,25)),{from:9.75,to:15},'frame 49 ± 10 frames: frames 39–59, until frame 60 starts');
  assert.deepEqual(J(peekWindow(times,0.1,25)),{from:0,to:2.75},'clamped at the start');
  assert.deepEqual(J(peekWindow(times,null,25)),{from:19.75,to:25},'no failure moment: the last 20 frames');
  assert.deepEqual(J(peekWindow(null,10,60)),{from:8,to:12.2},'no frame times: the recorder\'s 5 fps');
  assert.match(live,/const chip=e\.target\.closest\?\.\('\[data-c2-try\],\[data-c2-scene\]'\);/,'scene chips open the preview on hover');
  assert.doesNotMatch(live,/src\.fail-3|d-4\)/,'no fixed 3 s / 4 s windows left');
});

// 11-29 (owner: "在没有收到下一个步的消息的时候 默认他在进行中"): while a practice runs, finished steps are ticked and the next one is
// running until its own result arrives; a refused call stops the plan there.
test('a running practice ticks finished steps and shows the next one as running',()=>{
  const lines=[{row:0,text:'look at the scene',pseudo:true,depth:1,kind:'call',calls:[]},{row:1,text:'find the handle',pseudo:true,depth:1,kind:'call',calls:[]},{row:2,text:'reach the handle',pseudo:true,depth:1,kind:'call',calls:[]},{row:3,text:'pull the drawer',pseudo:true,depth:1,kind:'call',calls:[]}];
  const at=(k,fail)=>lines.map((l,i)=>({...l,n:i<=k?1:0,fail:fail&&i===k?1:0,first:i<=k?i:null}));
  const runPlan=(k,fail)=>{const steps=Chat02.planSteps(at(k,fail),{lined:true});if(!steps.some(s=>s.state==='stuck')){const n=steps.find(s=>s.state==='todo');if(n)n.state='running';}return Chat02.planList({tryNo:12,source:'Practice 12 · now',rows:steps,live:true,closed:true});};
  const h=runPlan(1,false);
  assert.match(h,/data-c2-plan data-live><summary><b class="c2-plan-k">Plan<\/b><span class="c2-plan-now" data-state="running">step 3 of 4: reach the handle<\/span>/);
  assert.match(h,/<li data-state="ok">[^]*?<i aria-hidden="true">✓<\/i><span>look at the scene/);
  assert.match(h,/<li data-state="running"><button[^>]*title="Running now" disabled><i aria-hidden="true">●<\/i><span>reach the handle/);
  assert.match(h,/<li data-state="todo"><button[^>]*title="Not reached yet" disabled><i aria-hidden="true">4<\/i><span>pull the drawer/);
  assert.match(runPlan(-1,false),/step 1 of 4: look at the scene/,'nothing finished yet: the first step is running');
  const f=runPlan(2,true);assert.match(f,/data-state="stuck">stuck at step 3: reach the handle/);assert.doesNotMatch(f,/data-state="running"/,'a refusal stops the plan there');
  assert.match(live,/function livePlanFor\(snap\)/);assert.match(live,/const live=livePlanFor\(snapshot\);\n    if\(live\)\{lastLivePlan=/);
  assert.match(live,/if\(\/\^e\\d\{6\}\$\/\.test\(String\(meta\.execution_id\|\|''\)\)\)/,'the frame stream feeds it');
});

// 11-29 (owner: "Yes, fix it" — between practices the plan showed an older practice, e.g. Practice 2 after Practice 7 ran).
test('between practices the plan keeps the practice that just ran until a newer finished one has its full result',()=>{
  const start=live.indexOf('  let lastLivePlan=null;'),end=live.indexOf('  function planFromFinished(');
  assert.ok(start>0&&end>start);
  const ctx={liveNow:null,finished:null,stored:()=>null};
  const planFor=vm.runInNewContext(`(()=>{const livePlanFor=()=>liveNow,planFromFinished=()=>finished;${live.slice(start,end)};return planFor})()`,ctx);
  const snap={run:{run_id:'r1'}};
  const running={tryNo:7,source:'running now',live:true,rows:[{text:'a',state:'ok'},{text:'b',state:'running'},{text:'c',state:'todo'}]};
  ctx.liveNow=running;ctx.finished={tryNo:2,source:'Practice 2',rows:[]};
  assert.equal(planFor(snap,{}),running,'while it runs: the live plan');
  ctx.liveNow=null;
  const kept=planFor(snap,{});
  assert.equal(kept.tryNo,7);assert.equal(kept.source,'just ran');assert.equal(kept.live,false);
  assert.deepEqual(J(kept.rows.map(r=>r.state)),['ok','todo','todo'],'a step still running when it ended reads as not reached');
  ctx.finished={tryNo:7,source:'Practice 7',rows:[{text:'a',state:'ok'}]};
  assert.equal(planFor(snap,{}),ctx.finished,'the full result takes over once it is in');
  ctx.finished={tryNo:2,source:'Practice 2',rows:[]};
  assert.equal(planFor({run:{run_id:'other'}},{}),ctx.finished,'another run never shows this run\'s practice');
});

test('the plan names a practice the way the conversation does, with no number while it runs',()=>{
  assert.match(live,/source:`Practice \$\{t\.tryNo\|\|t\.number\}\$\{t\.of>1\?` · scene \$\{t\.scene\}`:''\}`/);
  assert.match(live,/source:'running now',rows:steps,live:true/);
});
