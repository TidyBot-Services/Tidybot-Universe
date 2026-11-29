// 11-28 (owner, "Conversation redesign", all six ideas with the big NEEDS YOU card): rounds fold to one line, submissions
// start with Changed / Result, each help keeps its answer, a pinned Now line, plan checklist and NEEDS YOU card; replay stays
// one click away (practice chips, Watch last, Watch →, plan lines).
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window,Date});
const {Chat02}=window,live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const tries=[{number:1,ok:false,why:'The arm touched something and stopped'},{number:2,ok:false,why:'The arm touched something and stopped'},{number:3,ok:false,why:'base_path_rejected'},{number:4,ok:true,why:''}];
const attempt={n:1,version:1,start:1000,end:1840,solved:false,partial:true,headline:'1/3',executionId:'e000005',practice:tries,notRun:false,
  sentence:'Scene 2 failed: the arm hit the door. Scene 3 failed too.',wrong:'The arm hit the cabinet door on the way in.',next:'Approach from the front.',notes:['Reading the scene.','Switched to a front approach so the elbow clears the door.']};
const help={at:1795400000,executionId:'e000009',question:'How do I reach the shelf?',content:'Back off first and come from the front.',provider:'advisor'};
const model=extra=>({helps:[help],attempts:[attempt],current:{tries:[],start:0},waitSeconds:120,status:{kind:'stopped',ended:true},used:1,limit:10,activity:{items:[]},humanHints:[],...extra});
const recs=new Map([[1,'a1'],[2,'a2'],[4,'a4']]);

// 11-29 (owner, C4-Clean): "What happened" is one quiet list: a dot, a short bold title, one grey line, ▶ for the replay;
// tapping the row opens its details in place; empty fields are hidden; no avatar or colour bar; one scroll for the column.
const rowHead=(tone,title,line,play)=>new RegExp(`<summary><i class="c2-dot" aria-hidden="true"></i><span class="c2-htext"><span class="c2-htitle">${title}</span>${line?`<span class="c2-hline">${line}</span>`:''}</span>${play||''}`);
test('a practice round is one row: grey dot, "Tried 4 times", the main reason, ▶ the newest replay; the P chips are inside',()=>{
  const m=model({attempts:[],current:{tries,start:0},status:{kind:'running',ended:false}});
  const html=Chat02.feed(m,{tryRecordings:recs});
  assert.match(html,/<details class="c2-hrow" data-tone="try" data-feed-try-1 data-feed-try-2 data-feed-try-3 data-feed-try-4 data-persist-detail="c2-round:Before Submission 1">/);
  assert.match(html,rowHead('try','Tried 4 times · <span class="c2-hnow">now</span>','mostly the arm touched something and stopped','<button type="button" class="c2-hplay" data-c2-try="4" aria-label="Watch Practice 4, the newest before Submission 1"'));
  assert.match(html,/<div class="c2-hbody"><div class="c2-meta">Before Submission 1 · in progress<\/div><div class="c2-trylog">/);
  assert.match(html,/class="c2-try no c2-norec" data-c2-try="3" data-c2-why="No replay for this practice"/,'no recording: the chip says why');
  const one=Chat02.feed({...m,current:{tries:tries.slice(0,2),start:0}},{tryRecordings:recs});
  assert.match(one,/<span class="c2-hline">the arm touched something and stopped<\/span>/);
});

test('a submission is one row: dot by outcome, "Submission 1 · 1 of 3", why in one grey line, ▶ its replay; inside: Changed, one line per scene, chips',()=>{
  const html=Chat02.feed(model(),{tryRecordings:recs,attemptIds:new Map([[1,'att1']])});
  assert.match(html,/<details class="c2-hrow" data-tone="mid" data-feed-attempt="1" data-outcome="mid" title="[^"]*" data-persist-detail="c2-att-card:1">/);
  assert.match(html,rowHead('mid','<b>Submission 1</b> · 1 of 3','The arm hit the cabinet door on the way in\\.','<button type="button" class="c2-hplay" data-c2-attempt="att1" aria-label="Watch Submission 1"'));
  // No per-scene record (older runs): Result is one line and the long per-scene text is folded.
  assert.match(html,/<div class="c2-hbody"><p class="c2-sum"><b>Changed:<\/b> Switched to a front approach so the elbow clears the door\.<\/p><p class="c2-sum"><b>Result:<\/b> 1 of 3 scenes · the arm hit the cabinet door on the way in\.<\/p>/);
  assert.match(html,/<div class="c2-att-tries"><small>Practices<\/small><span class="c2-pchips">[\s\S]*data-c2-try="1"/);
  assert.match(html,/<details class="c2-scn-note c2-next"><summary>checker's advice<\/summary>/);
  assert.doesNotMatch(html,/Scene 2 failed: the arm hit the door\. Scene 3/,'the long sentence is not repeated in the card');
  assert.doesNotMatch(Chat02.feed(model({helps:[]}),{tryRecordings:recs}),/c2-av|c2-card c2-attempt/,'no avatar and no card with a colour bar');
  const none=Chat02.feed(model({attempts:[{...attempt,notes:[]}]}),{});
  assert.doesNotMatch(none,/Changed:|c2-dim">not recorded/,'an empty field is hidden');
  assert.match(none,/data-feed-attempt="1"[\s\S]*<b>Result:<\/b>/);
});

test('11-29 (owner: "这个也太复杂了"): one short plain line per scene; the checker note and a system error sit behind ▸',()=>{
  const sceneList=[
    {n:1,native:'failed',step:121,op:'move_to_pose',reason:'The motion planner could not find a successful path.',evalState:'failed',evalReason:'The robot approached the right drawer, but the planner rejected the final move.'},
    {n:2,native:'unverified',step:null,op:'',reason:'',evalState:'unavailable',evalReason:'ValueError: resource source drift: [host path]'},
    {n:3,native:'passed',step:null,op:'',reason:'',evalState:'passed',evalReason:''},
    {n:4,native:'unverified',step:null,op:'',reason:'',evalState:'unavailable',evalReason:'The run was stopped before this scene finished recording.'}];
  const html=Chat02.feed(model({helps:[],attempts:[{...attempt,sceneList}]}),{attemptIds:new Map([[1,'att1']]),sceneIds:new Map([[1,[{id:'s2',of:'att1',ok:null},{id:'s3',of:'att1',ok:true}]]])});
  assert.match(html,/<li data-tone="fail"><span class="c2-scn-line"><b>Scene 1<\/b> <i aria-hidden="true">✗<\/i> couldn&#39;t plan the arm move<\/span><button type="button" class="c2-hplay" data-of="att1" data-label="scene 1" data-c2-scene="att1"[^>]*>▶<\/button><details class="c2-scn-note"><summary>checker's full note<\/summary><p>The robot approached/);
  assert.match(html,/<li data-tone="off"><details class="c2-scn-err"><summary><span class="c2-scn-line"><b>Scene 2<\/b> – not checked \(system error\)<\/span><\/summary><p role="alert">ValueError: resource source drift: \[host path\]<\/p><\/details><\/li>/,'a system error is shown, short, with the raw message behind ▸');
  assert.match(html,/<b>Scene 3<\/b> <i aria-hidden="true">✓<\/i> passed<\/span><button type="button" class="c2-hplay" data-of="att1" data-label="scene 3" data-c2-scene="s3"/);
  assert.match(html,/<b>Scene 4<\/b> – not checked \(the run was stopped\)/);
  assert.doesNotMatch(html,/<b>Result:|step 121|move_to_pose|Eval: /,'no step numbers, operation names or "Eval:" text in the lines');
  assert.match(live,/openScene\(id,base,sceneButton\.dataset\.label\|\|sceneButton\.textContent/,'the ▶ names the scene it opens');
});

test('one conversation in time order: practices, the help after them, the submission, then the next round; the end note last',()=>{
  const a2={...attempt,n:2,version:2,executionId:'e000008',practice:[{number:7,ok:false,why:'x'}],headline:'0/3',partial:false};
  const html=Chat02.feed(model({attempts:[attempt,a2],helps:[{...help,executionId:'e000001'}]}),{tryRecordings:recs,attemptIds:new Map([[1,'att1'],[2,'att2']])});
  assert.doesNotMatch(html,/What happened|c2-hist|c2-endnote/,'no separate section');
  const r1=html.indexOf('c2-round:Before Submission 1'),ih=html.indexOf('data-feed-help="1"'),i1=html.indexOf('data-feed-attempt="1"'),r2=html.indexOf('c2-round:Before Submission 2'),i2=html.indexOf('data-feed-attempt="2"'),iend=html.indexOf('You stopped this run.');
  assert.ok(r1>=0&&r1<ih&&ih<i1&&i1<r2&&r2<i2&&i2<iend,'oldest at the top, newest at the bottom');
  assert.match(html,/<section class="c2-qa" data-feed-help="1"/,'a help is the question with its answer, at its moment');
  assert.match(html,/data-tone="bad" data-feed-attempt="2"/);
  assert.ok(html.endsWith('<div class="c2-sys">You stopped this run.</div>'));
});

test('one scroll: the Now line pinned at the top, the plan, the stream, then the NEEDS YOU card at its moment; ▶ on a submission row opens its replay',()=>{
  assert.match(live,/<div class="c2-feed" data-c2-feed>\$\{top\?`<div class="c2-top" data-c2-top>\$\{top\}<\/div>`:''\}\$\{html\}\$\{needs\}<\/div>/);
  const css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');
  assert.match(css,/\.c2-feed>\.c2-top\{display:contents\}/);
  assert.match(css,/\.c2-feed>\.c2-top>\.c2-now\{position:sticky;top:-14px;/,'the Now line stays in view');
  assert.match(css,/\.c2-hline\{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;/,'the summary is one line');
  assert.match(live,/const attWatch=t\.closest\?\.\('\[data-c2-attempt\]'\);\s*if\(attWatch\)\{e\.preventDefault\(\);const row=attWatch\.closest\('\[data-feed-attempt\]'\);chatMarkAttempt\(attWatch\.dataset\.c2Attempt\);if\(row\)openAttempt\(row\.dataset\.feedAttempt\);return;\}/);
});

test('each help question is kept together with its answer: robot left (with Watch ▶), AI advisor right',()=>{
  const html=Chat02.feed(model({helps:[{...help,executionId:'e000002'}]}),{tryRecordings:recs});
  assert.match(html,/<section class="c2-qa" data-feed-help="1" aria-label="Help #1: question and answer"><div class="c2-msg"><div class="c2-av">R<\/div>[\s\S]*data-c2-try="2" title="Watch the practice before this question">Watch ▶<\/button>[\s\S]*<div class="c2-msg you"><div class="c2-bubble adv">[\s\S]*<\/section>/);
});

test('the Now bar (C3-Now STEP 1): ended, waiting for you (orange, Answer ↓, its own short clock)',()=>{
  assert.match(Chat02.nowLine(model()),/<div class="c2-now" data-kind="ended" role="status" aria-live="polite"><i class="c2-now-dot" aria-hidden="true"><\/i><b>Now<\/b><span class="c2-now-text">Ended · stopped<\/span><\/div>/);
  const w=model({status:{kind:'running',ended:false},wait:{execution_id:'e000003',question:'Q?',deadline_at:Date.now()/1000+107}});
  assert.match(Chat02.nowLine(w),/data-kind="ask"[\s\S]*<span class="c2-now-text">Waiting for your reply<\/span><span class="c2-count" data-c2-left="[\d.]+">1:4[67]<\/span><button type="button" class="c2-now-go" data-now-answer>Answer ↓<\/button>/);
  const q=model({status:{kind:'running',ended:false},activity:{phase:'waiting for a simulator',now:'Practice 9 is waiting for a simulator · 2 ahead',items:[]}});
  assert.match(Chat02.nowLine(q),/data-kind="queue"[\s\S]*Practice 9 is waiting for a simulator · 2 ahead/);
  const e=model({status:{kind:'running',ended:false},activity:{phase:'Eval',now:'The Eval agent is reviewing the submission',items:[]}});
  assert.match(Chat02.nowLine(e),/data-kind="check"/);
  assert.doesNotMatch(Chat02.nowLine(q)+Chat02.nowLine(e),/step \d of|scene \d of/,'no step or scene counts the page does not have');
});

test('the plan checklist ticks done steps, marks the stuck one with its failures, greys later ones; lines open the replay',()=>{
  const html=Chat02.planList({tryNo:9,source:'Practice 9',rows:[{row:0,text:'find both bowls',state:'ok',n:3,fail:0},{row:2,text:'put it on the shelf',state:'stuck',n:83,fail:8},{row:4,text:'stack it',state:'todo',n:0,fail:0}],more:2});
  assert.match(html,/<details class="c2-plan" data-c2-plan open><summary><span>Robot's plan<\/span><small>Practice 9<\/small><\/summary>/);
  assert.match(html,/data-state="ok"><button type="button" class="c2-plan-row" data-plan-try="9" data-plan-row="0"[^>]*><i aria-hidden="true">✓<\/i><span>find both bowls<\/span><small>×3<\/small>/);
  assert.match(html,/data-state="stuck">[^]*?<i aria-hidden="true">▶<\/i><span>put it on the shelf<\/span><em>failed 8 of 83<\/em><b class="c2-plan-watch">Watch a failure ▶<\/b>/);
  assert.match(html,/data-state="todo"><button[^>]*disabled><i aria-hidden="true">○<\/i>/);
  assert.match(html,/\+ 2 more in the replay's code panel/);
  assert.equal(Chat02.planList(null),'');
  assert.match(live,/const planRow=t\.closest\?\.\('\[data-plan-try\]'\);/);
  assert.match(live,/\.op-code-row\[data-row="\$\{row\}"\]\[role="button"\]`\);if\(el\)\{el\.click\(\);return;\}/,'the plan line seeks the replay through the code panel');
});

test('the NEEDS YOU card holds the question, the frame (▶ to watch) and one reply box with the pen; no bottom box while asking',()=>{
  assert.match(live,/agentReplyForm\(wait\)\.replace\('<button class="op-reply-send"',pen\+'<button class="op-reply-send"'\)/);
  assert.match(live,/const composer=wait\|\|m\.wait\?\.demo\?'':/);
  assert.match(live,/const top=Chat02\.nowLine\(m,\{closed:stored\('attention\.c2\.now'\)==='closed'\}\)\+Chat02\.planList\(planFor\(snapshot,m\)\);\s*let needs=Chat02\.needsYou\(m,needsInner\);/);
  assert.match(live,/for\(let d=el\.closest\('details'\);d&&feed\.contains\(d\);d=d\.parentElement\?\.closest\('details'\)\)d\.open=true;/,'a jump into a folded round opens it');
  assert.match(live,/if\(t\.closest\?\.\('\[data-now-live\]'\)\)/);assert.match(live,/if\(t\.closest\?\.\('\[data-now-answer\]'\)\)/);
  assert.match(live,/feedState=oldFeed\?\{top:oldFeed\.scrollTop,bottom:oldFeed\.scrollHeight-oldFeed\.scrollTop-oldFeed\.clientHeight<40\}:null;/,'time order: the column stays at the newest, the bottom');
  assert.match(live,/if\(waitId&&waitId!==chatShownWait&&panel\.dataset\.open==='true'\)\{chatShownWait=waitId;const feed=panel\.querySelector\('\[data-c2-feed\]'\);requestAnimationFrame\(\(\)=>\{feed\.scrollTop=feed\.scrollHeight;\}\);\}/,'a new question scrolls the column to its card');
});
