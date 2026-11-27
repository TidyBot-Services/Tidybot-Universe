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
test('the model gives every practice a Practice number, its scene, how many scenes its request ran, and the scene seed',()=>{
  const m=model(view({scene_seeds:{1:4,2:7,3:9}}));
  const cur=m.current.tries;
  assert.deepEqual(cur.map(t=>[t.number,t.tryNo,t.scene,t.of,t.seed]),
    [[1,1,1,3,4],[2,1,2,3,7],[3,1,3,3,9],[4,2,1,3,4],[5,2,2,3,7],[6,2,3,3,9],[7,3,1,1,4]]);
});
const groupsOf=html=>[...html.matchAll(/<span class="c2-tryset"><b class="c2-tryname">P(\d+)<\/b>(.*?)<\/span>/g)].map(m=>[m[1],[...m[2].matchAll(/data-c2-try="(\d+)"[^>]*>([^<]*)</g)].map(c=>[c[1],c[2]])]);
test('each Practice is a capsule "P1" with one small circle per scene holding its seed, sorted by Practice number',()=>{
  const {html}=chat(view({scene_seeds:{1:4,2:7,3:9}}));
  assert.deepEqual(groupsOf(html),[['1',[['1','s4'],['2','s7'],['3','s9']]],['2',[['4','s4'],['5','s7'],['6','s9']]],['3',[['7','s4']]]]);
  assert.match(html,/title="Practice 2 · scene 2\/3 · scene seed 7/);
  assert.match(html,/ · s = scene seed</,'11-24 (owner): the header says once what \"s\" means');
  assert.doesNotMatch(html,/>seed \d|<b class="c2-tryname">Practice /,'no "seed" word on a chip and no big "Practice N" label');
});
test('the capsules come out in Practice order whatever order the practices arrive in, in one left-aligned run',()=>{
  const m=model(view({scene_seeds:{1:4,2:7,3:9}}));
  m.current.tries.reverse();
  const html=window.Chat02.feed(m,{});
  assert.deepEqual(groupsOf(html).map(g=>g[0]),['1','2','3']);
  assert.equal((html.match(/<span class="c2-nums">/g)||[]).length,1,'one line under the reason');
  const css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');
  assert.match(css,/\.c2-nums\{grid-column:2;[^}]*justify-content:flex-start/);
  assert.match(css,/\.c2-tryset\{display:inline-flex;flex-wrap:nowrap;/,'a capsule never wraps inside itself');
});
test('Franka: all three scenes carry the run\'s one base seed, so the circles name the scenes and the hover has the seed',()=>{
  const v=view();
  const m=LiteModel.build({view:v,exp:{selection:{embodiment:'franka'}},now:2000});
  assert.deepEqual(m.current.tries.map(t=>t.seed),[4,4,4,4,4,4,4]);
  const html=window.Chat02.feed(m,{});
  assert.deepEqual(groupsOf(html),[['1',[['1','1'],['2','2'],['3','3']]],['2',[['4','1'],['5','2'],['6','3']]],['3',[['7','s4']]]]);
  assert.match(html,/title="Practice 1 · scene 3\/3 · scene seed 4/);
  assert.match(html,/ · s = scene seed, a plain number is the scene</);
});
test('the chat and the timeline number the same Practices (both read agentFlow)',()=>{
  const v=view({scene_seeds:{1:4,2:7,3:9}}),flow=LiteModel.agentFlow(v.agent,[]);
  assert.deepEqual(flow.current.requests.map(r=>r.ordinal),[1,2,3]);
  assert.deepEqual(model(v).current.tries.map(t=>t.tryNo),[1,1,1,2,2,2,3]);
});

// ---- 11-24: clicking Try 9 of devexp-8414 ("The arm could not hold its target closely enough") only flickered and kept playing Try 8's
// replay: that try has no recording, so there was nothing to open and the click said nothing.
test('every chat chip resolves to a practice of the run; a practice without a replay says so on its chip and on click',()=>{
  const v=view({scene_seeds:{1:4,2:7,3:9}});
  const known=new Set(v.agent.tries.map(t=>String(t.number)));
  const withReplay=new Set([1,2,3,4,5,6,7].filter(n=>n!==7));   // try 7 never made a recording
  const html=window.Chat02.feed(model(v),{tryRecordings:new Map([...withReplay].map(n=>[n,'attempt:'+n]))});
  const chips=[...html.matchAll(/<button type="button" class="c2-try ([^"]*)" data-c2-try="(\d+)"(?: data-c2-why="[^"]*")? title="([^"]*)"/g)].map(m=>({cls:m[1],n:m[2],title:m[3]}));
  assert.equal(chips.length,7);
  chips.forEach(c=>assert.ok(known.has(c.n),`chip ${c.n} resolves to a practice`));
  assert.ok(chips.filter(c=>c.n!=='7').every(c=>!/c2-norec/.test(c.cls)&&/click to watch/.test(c.title)));
  const none=chips.find(c=>c.n==='7');
  assert.ok(/c2-norec/.test(none.cls)&&/no replay for this practice/i.test(none.title));
  const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/const playTry=n=>\{const id=recordingOfTry\(n\);if\(!id\)\{showNoReplay\(n\);return false;\}/,'11-24: and the viewer switches to the no-replay panel');
  assert.match(live,/No replay for this practice/);
});

// ---- 11-24 (owner): no workspace file citations in the chat.
const EXACT='See stdout.txt:11–15, trace.json:472–568, and frames/left_wrist-000087-sim-15.900000s.jpg.';
test('the chat drops file citations (the exact string from the report) and keeps the rest of the text',()=>{
  const S=window.Chat02.scrub;
  assert.equal(S(EXACT),'');
  assert.equal(S(`The arm lost the cup. ${EXACT}`),'The arm lost the cup.');
  assert.equal(S('The gripper stalled (stdout.txt:11) before the lift, see trace.json:5 for details.'),'The gripper stalled before the lift.');
  assert.equal(S('It worked. Check policy.py and summary.json for the cause. Then try again.'),'It worked. Then try again.');
  assert.equal(S('The grasp slipped; see stderr.txt:3–9, then retry from frames/right_wrist-000012.png.'),'The grasp slipped, then retry.');
  assert.equal(S('Nothing to hide here: version 2.0. Next go to 3.5 m.'),'Nothing to hide here: version 2.0. Next go to 3.5 m.');
});
test('an answer, question or submission sentence made only of citations leaves no empty bubble; the stored text is untouched',()=>{
  const h={at:1,human:false,question:EXACT,content:`The cup slipped. ${EXACT}`,reasonText:''};
  const m={helps:[h],attempts:[],current:{tries:[]},waitSeconds:0,status:{}};
  const html=window.Chat02.feed({...model(view()),helps:[h],attempts:[],current:{tries:[],start:0}},{});
  assert.doesNotMatch(html,/stdout\.txt|trace\.json|frames\/|\.jpg/);
  assert.match(html,/The cup slipped\./);
  assert.match(html,/The question text was not recorded/,'a question that was only citations falls back to the neutral line');
  assert.equal(h.content.includes('stdout.txt'),true,'the model text itself is not changed');
});

// ---- 11-24: "no replay" only when the execution has no video. A try whose story row has a video is playable even when its replay.json
// cannot be read; a try without one says why, on its chip and on click.
test('a practice with a video stays playable when its replay.json cannot be read; one without a video is not made playable',async()=>{
  const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
  const a=live.indexOf('  const agentTryReplays='),b=live.indexOf('  // Extra-scene runs of a submitted attempt');
  const ctx=vm.createContext({Map,Date,fetch:async()=>{throw new Error('offline');},isFrankaSession:()=>true,devFile:(s,u)=>'/files/'+u,tryReplayDue:()=>true,trimUsable:()=>false,attachTrim(){},tryLabel:t=>'Practice '+t.number});
  vm.runInContext(live.slice(a,b)+'\nthis.addAgentTries=addAgentTries;',ctx);
  const sha=n=>String(n).repeat(64).slice(0,64);
  const tries=[1,8,9,10,13].map(n=>({execution_id:id(n),number:n,submitted:false,ok:false,...([8,9,10].includes(n)?{video:`replays/${id(n)}/${sha(n)}/advisor_replay.mp4`}:{})}));
  const snapshot={agent:{files_base:'/f/'},traces:{}};
  await ctx.addAgentTries(snapshot,{key:'k',agent:{tries}},{session_id:'s'});
  assert.deepEqual(Array.from(snapshot.try_attempts,t=>t.try_number),[8,9,10],'e9 is playable, e1 and e13 (no video) are not');
  const trace=snapshot.traces['s:'+id(9)];
  assert.match(trace.evidence[0].media_url,/replays\/e000009\/9{64}\/advisor_replay\.mp4$/);
  assert.equal(trace.attempt_id,'try:k:9');
});
test('a chip of a practice without a video carries the reason, and the click shows it in the viewer (11-24: no note in the chip row)',()=>{
  const v=view();v.agent.tries[0].no_video='No replay: the code stopped before the robot moved';
  const html=window.Chat02.feed(model(v),{tryRecordings:new Map([[2,'a2']])});
  assert.match(html,/data-c2-try="1" data-c2-why="No replay: the code stopped before the robot moved" title="[^"]*No replay: the code stopped before the robot moved/);
  assert.match(html,/data-c2-try="3" data-c2-why="No replay for this practice"/,'any other practice without a replay gets the plain line');
  assert.doesNotMatch(html,/data-c2-try="2"[^>]*data-c2-why/);
  assert.match(fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8'),/const why=chip\?\.dataset\.c2Why\|\|/);
});
test('11-24 (owner): never an empty circle: Franka seed 0 (not shown) → scenes keep their number and say the seed was not recorded; a one-scene Practice is "P<n>" plus its scene circle',()=>{
  const m=LiteModel.build({view:{...view(),seed:0},exp:{selection:{embodiment:'franka'}},now:2000});
  const html=window.Chat02.feed(m,{});
  assert.deepEqual(groupsOf(html),[['1',[['1','1'],['2','2'],['3','3']]],['2',[['4','1'],['5','2'],['6','3']]],['3',[['7','1']]]]);
  assert.match(html,/title="Practice 1 · scene 2\/3 · seed not recorded/);
  // 11-27 (user): a one-scene practice is drawn like the others: "P3" then one circle with its scene number.
  assert.match(html,/<span class="c2-tryset"><b class="c2-tryname">P3<\/b><button type="button" class="c2-try no c2-norec" data-c2-try="7" [^>]*title="Practice 3 · scene 1 · seed not recorded · No replay[^"]*">1<\/button><\/span>/);
  assert.doesNotMatch(html,/data-c2-try="\d+"[^>]*><\/button>/,'no empty circle');
});
