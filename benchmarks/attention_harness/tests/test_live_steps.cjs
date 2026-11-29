// 11-25 (user): while the robot side works, the chat shows live steps (what is happening now, the Dev agent's latest words
// and kinds of action in its running turn); when that turn ends they fold into one line that fades, and the conversation stays.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js');
const window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window,Date});
const Chat02=window.Chat02;
const live=(items,turn='t000003')=>({turn,started_at:Date.now()/1000-75,items,total:items.length});
function view(agent={}) {
  return {experiment_id:'devexp-'+'a'.repeat(24),key:'k',state:'running',seed:4,
    agent:{phase:'turn running',tries:[],timeline:[],limits:{formal_versions:10},...agent},dev_v2_compat:{versions:[]}};
}
const feed=v=>Chat02.feed(LiteModel.build({view:v,exp:{selection:{}},now:Date.now()/1000}),{});
// 11-28 (owner, conversation redesign): the live steps moved from the end of the feed into the pinned "Now" line, which opens
// to the same list; the "✓ N steps done" fold-away stays.
const now=v=>Chat02.nowLine(LiteModel.build({view:v,exp:{selection:{}},now:Date.now()/1000}));

test('the now line names the simulator queue, a running practice run or submission, the review and a check',()=>{
  const now=a=>LiteModel.activityOf(view(a)).now;
  assert.equal(now({phase:'waiting for a simulator',executing:'e000004',robot:{state:'waiting',ahead:2}}),'Practice 4 is waiting for a simulator · 2 ahead');
  assert.equal(now({phase:'waiting on execution',executing:'e000004'}),'Practice 4 is running in the simulator');
  assert.equal(now({phase:'waiting on execution',executing:'e000005',timeline:[{kind:'formal_version',op:'submit',status:'running',execution_id:'e000005'}]}),
    'The submission is running in the simulator');
  assert.equal(now({phase:'Eval'}),'The Eval agent is reviewing the submission');
  assert.equal(now({phase:'turn running',timeline:[{kind:'probe',op:'ik_check',status:'running'}]}),'Checking the arm can reach');
  assert.equal(now({phase:'turn running'}),'The Dev agent is working');
  assert.equal(now({phase:'planned'}),'Getting the simulator and the scene ready');
  assert.equal(now({phase:'stopped'}),'');
});

test('the chat shows the agent\'s words and actions while its turn runs, newest last, with the turn\'s clock',()=>{
  const html=now(view({live:live([{kind:'say',text:'I will read the task first.'},{kind:'act',label:'Looked at files',state:'done',n:3},
    {kind:'act',label:'Started a practice',state:'running',n:1}])}));
  // C3-Now (blue): the Dev agent works; its steps are open under the bar and can be folded.
  assert.match(html,/<details class="c2-now" data-kind="dev" data-c2-now open><summary role="status" aria-live="polite"><i class="c2-now-dot" aria-hidden="true"><\/i><b>Now<\/b><span class="c2-now-text">The Dev agent is working<\/span><span class="c2-live-time" data-c2-since="[\d.]+">1:1[45]<\/span><\/summary>/);
  assert.match(html,/<div class="c2-now-fold" aria-hidden="true">5 steps · fold<\/div>/,"3 file looks + 1 practice started + 1 sentence");
  assert.doesNotMatch(feed(view({live:live([{kind:'say',text:'x'}],'t000004')})),/c2-live/,'the feed itself no longer carries them');
  assert.match(html,/<li class="c2-live-say">I will read the task first\.<\/li>/);
  assert.match(html,/data-state="done"><i aria-hidden="true"><\/i>Looked at files <small>×3<\/small>/);
  assert.match(html,/data-state="running"><i aria-hidden="true"><\/i>Started a practice<\/li>/);
  assert.doesNotMatch(html,/c2-working/);
});

test('the agent\'s words are escaped',()=>{
  const html=now(view({live:live([{kind:'say',text:'<img src=x onerror=alert(1)>'}],'t000010')}));
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;') && !html.includes('<img src=x'));
});

test('when the turn ends the steps fold into one fading line, then only the conversation stays',()=>{
  now(view({live:live([{kind:'say',text:'Trying a higher grasp.'},{kind:'act',label:'Ran a script',state:'done',n:2}],'t000020')}));
  const after=now(view({phase:'waiting on execution',executing:'e000002'}));
  assert.match(after,/class="c2-live-folded"[^>]*>✓ 3 steps done</);
  assert.match(after,/<div class="c2-now" data-kind="sim"[^>]*><i class="c2-now-dot" aria-hidden="true"><\/i><b>Now<\/b><span class="c2-now-text">Practice 2 is running in the simulator<\/span><button type="button" class="c2-now-go" data-now-live>Watch live ▶<\/button>/);
  assert.doesNotMatch(after,/c2-live-say/);
  const realNow=Date.now;
  try{Date.now=()=>realNow()+7000;assert.doesNotMatch(now(view({phase:'waiting on execution',executing:'e000002'})),/c2-live-folded/);}
  finally{Date.now=realNow;}
});

test('an ended run shows no live steps',()=>{
  const html=now({...view({phase:'stopped',live:live([{kind:'say',text:'x'}],'t000030')}),state:'completed',reason:'solved'});
  assert.doesNotMatch(html,/c2-live-steps|c2-live-say/);assert.match(html,/data-kind="ended"[\s\S]*<span class="c2-now-text">Ended · /);
});

test('a solved run says which scenes the submission passed, never "its own scene" (11-25 user: fix all places)',()=>{
  const v3={...view({phase:'stopped',cross_seed:{visibility:'scenes-v3',extra:2,required:3}}),state:'failed',reason:'budget_exhausted',first_success:{version:2},best_scene:{passed_of:3,total:3}};
  const html=feed(v3);
  assert.match(html,/The run counts as solved: a submission passed all 3 scenes\./);
  assert.doesNotMatch(html,/own scene/);
  const old={...view({phase:'stopped'}),state:'failed',reason:'budget_exhausted',first_success:{version:2},best_scene:{passed_of:1,total:3}};
  assert.match(feed(old),/a submission passed the run(?:'|&#39;)s main scene \(best 1\/3 scenes\)/);
});
