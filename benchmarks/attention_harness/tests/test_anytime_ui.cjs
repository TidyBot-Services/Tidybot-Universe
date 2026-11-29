// 11-29 (owner, "You or the agent, anytime": "像和coding agent一样 随时能打断 在发送hint"): the New run card is open, the
// message box is always open on such a run (Send at the next step, Interrupt now), and each message shows queued / delivered
// / acknowledged next to the robot's replies.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window,Date});
const {Chat02}=window,live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');

const steer={open:true,count:3,compose_seconds:20,rows:[
  {kind:'person',id:'m000001',text:'The bowl is behind the board.',at:1000,state:'acknowledged',delivered_via:'step'},
  {kind:'dev',id:'d000001',text:'Turning left first. Move the board?',ask:true,at:1010,acknowledges:['m000001']},
  {kind:'person',id:'m000002',text:'Stop, wrong object.',at:1100,interrupt:true,state:'delivered',delivered_via:'interrupt'},
  {kind:'person',id:'m000003',text:'Lift <higher>.',at:1200,interrupt:false,state:'queued'}]};
const model=extra=>({anytime:true,steer,attempts:[],helps:[],status:{kind:'running',ended:false},activity:{phase:'turn running'},...extra});

test('the New run card is no longer under construction and has its own title and badge',()=>{
  assert.match(live,/\['shared_help','Like Claude Code: you can step in at any moment, and the agent can ask whenever it wants\.',\{title:'You or the agent, anytime'\}\]\]/);
  assert.doesNotMatch(live,/shared_help[^\]]*soon:true/);
  assert.match(live,/function policyTitle\(id\)\{return \(\{shared_help:'You or the agent, anytime'/);
  assert.equal(LiteModel.build?typeof LiteModel.build:'function','function');
});

test('picking Anytime leaves "AI only"; picking AI only moves an Anytime run back to Agent asks',()=>{
  assert.match(live,/if\(event\.target\.value==='shared_help'\)pickHelp\('human_first'\);/);
  assert.match(live,/event\.target\.value==='ai'&&form\.v2_policy\.value==='shared_help'[\s\S]{0,140}form\.v2_policy\.value='agent_initiated_help'/);
});

test('the message box is always open, says when the robot reads it, and offers Interrupt now',()=>{
  const html=Chat02.anytimeComposer(model());
  assert.match(html,/data-c2-steer/);assert.match(html,/<b>Message the robot<\/b>/);
  assert.match(html,/The robot reads it at its next step/);
  assert.match(html,/<textarea[^>]*data-c2-steer-input/);assert.doesNotMatch(html,/disabled aria-label/);
  assert.match(html,/data-c2-steer-send/);assert.match(html,/data-c2-steer-interrupt[^>]*>Interrupt now</);
  assert.match(Chat02.anytimeComposer(model({activity:{phase:'waiting on execution'}})),/Arrives when this practice ends[\s\S]*A running practice is never stopped/);
  assert.match(Chat02.anytimeComposer(model({status:{kind:'paused',ended:false}})),/The robot reads it when the run resumes/);
  assert.match(Chat02.anytimeComposer(model({status:{kind:'stopped',ended:true}})),/messages are closed/);
  assert.match(Chat02.anytimeComposer(model(),{draft:'half <typed>'}),/>half &lt;typed&gt;<\/textarea>/);
});

test('the thread shows each message with its state and the robot replies, newest last',()=>{
  const html=Chat02.steerThread(model());
  assert.match(html,/Talking with the robot · 3 messages from you/);
  const order=['The bowl is behind','Turning left first','Stop, wrong object','Lift &lt;higher&gt;'].map(t=>html.indexOf(t));
  assert.ok(order.every((x,i)=>x>0&&(i===0||x>order[i-1])),order.join(','));
  assert.match(html,/data-state="acknowledged"[^>]*>Acknowledged · at its next step</);
  assert.match(html,/data-state="delivered"[^>]*>Delivered · you interrupted</);
  assert.match(html,/data-state="queued"[^>]*>Queued</);
  assert.match(html,/The robot asks you back/);
  assert.equal(Chat02.steerThread(model({anytime:false})),'');
  assert.equal(Chat02.steerThread(model({steer:{rows:[],count:0}})),'');
  const many={...steer,rows:Array.from({length:9},(_,i)=>({kind:'person',id:'m'+i,text:'note '+i,at:i,state:'queued'}))};
  assert.match(Chat02.steerThread(model({steer:many})),/Show 3 earlier/);
  assert.doesNotMatch(Chat02.steerThread(model({steer:many}),{all:true}),/Show \d+ earlier/);
});

test('in the conversation the thread comes after the history and before a NEEDS YOU card',()=>{
  const m=model({wait:{execution_id:'e000003',question:'Which handle?',deadline_at:Date.now()/1000+60},current:{tries:[]},used:0,limit:10});
  const html=Chat02.feed(m,{needsInner:'<form>reply</form>'});
  const thread=html.indexOf('data-c2-thread'),needs=html.indexOf('data-feed-wait');
  assert.ok(thread>0&&needs>thread,`${thread} ${needs}`);
  assert.doesNotMatch(Chat02.feed(model({current:{tries:[]},used:0,limit:10,anytime:false}),{}),/data-c2-thread/);
});

test('the page sends to /message with the compose time and keeps the draft, and the box replaces the dimmed one',()=>{
  assert.match(live,/\/message`,\{method:'POST'[\s\S]{0,200}content,interrupt,\.\.\.\(seconds!==null\?\{compose_seconds:/);
  assert.match(live,/needsInner,steerAll,/);
  assert.match(live,/m\.anytime\?Chat02\.anytimeComposer\(m,\{draft:stored\(steerKey\(\)\)\|\|''\}\):Chat02\.idleComposer\(m\)/);
  assert.match(live,/Only \$\{esc\(ownerName\)\} can \$\{m\.anytime\?'write to':'answer'\} the robot on this run\./);
});
