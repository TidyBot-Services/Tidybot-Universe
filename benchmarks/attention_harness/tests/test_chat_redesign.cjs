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

test('a round folds to one line; the reasons and practice chips are inside; "Watch last" opens the newest replay',()=>{
  const html=Chat02.feed(model(),{tryRecordings:recs,attemptIds:new Map([[1,'att1']])});
  assert.match(html,/<details class="c2-fold c2-round" data-persist-detail="c2-round:Before Submission 1"[^>]*><summary><span class="c2-fold-line"><small>Before Submission 1<\/small><b>Tried 4 times · 2 kinds of failure<\/b><\/span><button type="button" class="c2-watch c2-fold-watch" data-c2-try="4"/);
  assert.match(html,/<div class="c2-fold-body c2-trylog">[\s\S]*data-c2-try="1"[\s\S]*data-c2-try="2"/,'the chips (one click to the replay) are inside');
  const one=Chat02.feed(model({attempts:[{...attempt,practice:tries.slice(0,2)}]}),{tryRecordings:recs});
  assert.match(one,/<b>Tried 2 times · the arm touched something and stopped ×2<\/b>/);
});

test('a submission starts with Changed and Result; the long text, checker advice and notes are folded; Watch → stays',()=>{
  const html=Chat02.feed(model(),{tryRecordings:recs,attemptIds:new Map([[1,'att1']])});
  assert.match(html,/<p class="c2-sum"><b>Changed:<\/b> Switched to a front approach so the elbow clears the door\.<\/p><p class="c2-sum"><b>Result:<\/b> 1 of 3 scenes · the arm hit the cabinet door on the way in\.<\/p>/);
  assert.match(html,/<details class="c2-fold-in" data-persist-detail="c2-att:1"><summary>what happened · checker&#39;s advice · robot&#39;s notes<\/summary>/);
  assert.match(html,/data-c2-attempt="att1">Watch →/);
  const none=Chat02.feed(model({attempts:[{...attempt,notes:[]}]}),{});
  assert.match(none,/<b>Changed:<\/b> <span class="c2-dim">not recorded<\/span>/);
});

test('each help question is kept together with its answer: robot left, AI advisor right',()=>{
  const html=Chat02.feed(model(),{});
  assert.match(html,/<section class="c2-qa" data-feed-help="1"><div class="c2-qa-head">Help #1 · question and answer<\/div><div class="c2-msg"><div class="c2-av">R<\/div>[\s\S]*<div class="c2-msg you"><div class="c2-bubble adv">[\s\S]*<\/section>/);
});

test('the pinned Now line says what is happening; an ended run says it ended',()=>{
  assert.match(Chat02.nowLine(model()),/<div class="c2-now" role="status" aria-live="polite"><i class="c2-now-dot" data-state="ended" aria-hidden="true"><\/i><b>Ended<\/b><span>stopped<\/span><\/div>/);
  const w=model({status:{kind:'running',ended:false},wait:{execution_id:'e000003',question:'Q?',deadline_at:1}});
  assert.match(Chat02.nowLine(w),/data-state="ask"[^>]*><\/i><b>Now<\/b><span>The robot waits for your answer<\/span>/);
});

test('the plan checklist ticks done steps, marks the stuck one with its failures, greys later ones; lines open the replay',()=>{
  const html=Chat02.planList({tryNo:9,source:'Practice 9',rows:[{row:0,text:'find both bowls',state:'ok',n:3,fail:0},{row:2,text:'put it on the shelf',state:'stuck',n:83,fail:8},{row:4,text:'stack it',state:'todo',n:0,fail:0}],more:2});
  assert.match(html,/<details class="c2-plan" data-c2-plan open><summary><span>Robot's plan<\/span><small>Practice 9<\/small><\/summary>/);
  assert.match(html,/data-state="ok"><button type="button" class="c2-plan-row" data-plan-try="9" data-plan-row="0"[^>]*><i aria-hidden="true">✓<\/i><span>find both bowls<\/span><small>×3<\/small>/);
  assert.match(html,/data-state="stuck">[^]*?<i aria-hidden="true">▶<\/i><span>put it on the shelf<\/span><em>failed 8 of 83<\/em>/);
  assert.match(html,/data-state="todo"><button[^>]*disabled><i aria-hidden="true">○<\/i>/);
  assert.match(html,/\+ 2 more in the replay's code panel/);
  assert.equal(Chat02.planList(null),'');
  assert.match(live,/const planRow=t\.closest\?\.\('\[data-plan-try\]'\);/);
  assert.match(live,/\.op-code-row\[data-row="\$\{row\}"\]\[role="button"\]`\);if\(el\)\{el\.click\(\);return;\}/,'the plan line seeks the replay through the code panel');
});

test('the NEEDS YOU card holds the question, the picture and the reply box; the bottom box is gone while asking',()=>{
  assert.match(live,/const needsInner=wait\?`<div class="c2-hint live c2-needs-form">\$\{agentReplyForm\(wait\)\}<\/div>`/);
  assert.match(live,/const composer=wait\|\|m\.wait\?\.demo\?'':/);
  assert.match(live,/let top=Chat02\.nowLine\(m\)\+Chat02\.needsYou\(m,needsInner\)\+Chat02\.planList\(planFor\(snapshot,m\)\);/);
  assert.match(live,/for\(let d=el\.closest\('details'\);d&&feed\.contains\(d\);d=d\.parentElement\?\.closest\('details'\)\)d\.open=true;/,'a jump into a folded round opens it');
});
