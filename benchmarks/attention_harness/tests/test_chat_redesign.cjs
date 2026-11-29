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

test('the round in progress folds to one line with its P chips in the line; the reasons are inside',()=>{
  const m=model({attempts:[],current:{tries,start:0},status:{kind:'running',ended:false}});
  const html=Chat02.feed(m,{tryRecordings:recs});
  assert.match(html,/<details class="c2-fold c2-round" data-persist-detail="c2-round:Before Submission 1 · in progress"[^>]*><summary><span class="c2-fold-line"><small>Before Submission 1 · in progress<\/small><b>Tried 4 times · 2 kinds of failure<\/b><\/span><span class="c2-pchips">/);
  assert.match(html,/<button type="button" class="c2-pchip no" data-c2-try="1"[^>]*>P1<i aria-hidden="true"><\/i><\/button>/,'a chip opens the replay');
  assert.match(html,/class="c2-pchip ok" data-c2-try="4"/);
  assert.match(html,/class="c2-pchip no c2-norec" data-c2-try="3" data-c2-why="No replay for this practice"/,'no recording: the chip says why');
  const one=Chat02.feed({...m,current:{tries:tries.slice(0,2),start:0}},{tryRecordings:recs});
  assert.match(one,/<b>Tried 2 times · the arm touched something and stopped ×2<\/b>/);
});

test('a submission starts with Changed and Result, its practices as P chips, the rest folded; Watch ▶ on the line',()=>{
  const html=Chat02.feed(model(),{tryRecordings:recs,attemptIds:new Map([[1,'att1']])});
  assert.match(html,/<div class="c2-meta" title="[^"]*"><b class="c2-att-label">Submission 1<\/b> · <span class="c2-att-res">1 of 3 scenes<\/span><\/div><button type="button" class="c2-watch" data-c2-attempt="att1">Watch ▶<\/button>/);
  assert.match(html,/<p class="c2-sum"><b>Changed:<\/b> Switched to a front approach so the elbow clears the door\.<\/p><p class="c2-sum"><b>Result:<\/b> 1 of 3 scenes · the arm hit the cabinet door on the way in\.<\/p>/);
  assert.match(html,/<div class="c2-att-tries"><span class="c2-pchips">[\s\S]*data-c2-try="1"[\s\S]*<\/span><\/div><details class="c2-fold-in" data-persist-detail="c2-att:1"><summary>tried 4 times · what happened · checker&#39;s advice · robot&#39;s notes<\/summary><div class="c2-trylog">/);
  const none=Chat02.feed(model({attempts:[{...attempt,notes:[]}]}),{});
  assert.match(none,/<b>Changed:<\/b> <span class="c2-dim">not recorded<\/span>/);
});

test('"What happened" lists the newest first; only the newest submission is open, older ones are one line',()=>{
  const a2={...attempt,n:2,version:2,executionId:'e000008',practice:[{number:7,ok:false,why:'x'}],headline:'2/3',partial:true};
  const html=Chat02.feed(model({attempts:[attempt,a2],helps:[{...help,executionId:'e000001'}]}),{tryRecordings:recs,attemptIds:new Map([[1,'att1'],[2,'att2']])});
  assert.ok(html.startsWith('<div class="c2-section">What happened</div>'));
  const i2=html.indexOf('data-feed-attempt="2"'),i1=html.indexOf('data-feed-attempt="1"'),ih=html.indexOf('data-feed-help="1"'),iend=html.indexOf('You stopped this run');
  assert.ok(iend<i2&&i2<i1&&i1<ih,'end note, Submission 2, Submission 1, then the help asked before Submission 1');
  assert.match(html,/data-feed-attempt="2"><div class="c2-av">R<\/div><div class="c2-card c2-attempt"/);
  assert.match(html,/data-feed-attempt="1"><div class="c2-av">R<\/div><details class="c2-card c2-attempt c2-att-fold" data-outcome="mid" data-persist-detail="c2-att-card:1"><summary class="c2-head">/);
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
  assert.match(live,/let top=Chat02\.nowLine\(m,\{closed:stored\('attention\.c2\.now'\)==='closed'\}\)\+Chat02\.planList\(planFor\(snapshot,m\)\)\+Chat02\.needsYou\(m,needsInner\);/);
  assert.match(live,/for\(let d=el\.closest\('details'\);d&&feed\.contains\(d\);d=d\.parentElement\?\.closest\('details'\)\)d\.open=true;/,'a jump into a folded round opens it');
  assert.match(live,/if\(t\.closest\?\.\('\[data-now-live\]'\)\)/);assert.match(live,/if\(t\.closest\?\.\('\[data-now-answer\]'\)\)/);
  assert.match(live,/feedState=oldFeed\?\{top:oldFeed\.scrollTop,atTop:oldFeed\.scrollTop<40\}:null;/,'newest first: the feed stays at its top');
});
