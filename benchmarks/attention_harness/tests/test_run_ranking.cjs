// 11-25 (user): in each task the runs are ranked by who did best: a money score (token cost at list prices + the owner's
// time on their own run's page at $30/h); 11-28: the run's total, no longer divided by scenes; every row has the
// owner's avatar, and "All runs | Mine" shows only your runs with your place in the task.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const L=require('../ui/lite_model.js');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const glm=(over={})=>({model:'parcc/GLM',token_usage:{dev:{input:2e6,cached_input:1e6,output:1e5},calls:0},owner_active_seconds:0,created_at:10,...over});

// 11-29 (owner, paper eq. 1): the score is the cost per solve J(w) = (C_DE + w·T_adv) / S.
test('the score is the cost per solve: Dev + Eval tokens plus the owner\'s active time, over the task solved (11-29 paper)',()=>{
  const tokens=(1e6*0.07+1e6*0.0689+1e5*1.40)/1e6;
  L.setWage(30);const two=L.runScore(glm({owner_active_seconds:600,best_scene:{passed_of:2,total:3}}));
  const three=L.runScore(glm({owner_active_seconds:600,best_scene:{passed_of:3,total:3}}));L.setWage(L.DEFAULT_WAGE);
  assert.ok(Math.abs(two.tokens-tokens)<1e-9);
  assert.equal(two.help,5);assert.equal(two.scenes,2);assert.equal(two.solved,0);
  assert.equal(two.score,null,'2 of 3 scenes is not a solve: no cost per solve');
  assert.ok(Math.abs(two.total-(tokens+5))<1e-9,'its total is still known');
  assert.equal(three.solved,1);assert.ok(Math.abs(three.score-(tokens+5))<1e-9,'one solve: J = the total');
  assert.equal(L.runScore(glm()).score,null,'no scene solved: no J');
  const old=L.runScore(glm({first_success:{version:1}}));
  assert.equal(old.scenes,1);assert.equal(old.solved,1,'a run from before 3 scenes is solved when its task check passed');
  assert.equal(L.runScore({model:'unknown/model',token_usage:{dev:{input:5}}}).score,null,'no list price: no score');
  assert.equal(L.runScore(glm({token_usage:{dev:{input:0,cached_input:0,output:0,unsplit:0}}})).score,null,'no tokens used yet: no score, not first place');
  assert.equal(L.money(0.4167),'$0.42');assert.equal(L.money(null),'—');
});

test('runs are ranked by cost per solve; unsolved runs after, by scenes passed then lower total; unpriced runs last, newest first',()=>{
  const rows=[glm({id:'slow',owner_active_seconds:3600}),glm({id:'cheap'}),{id:'old',model:'x',created_at:1},{id:'new',model:'x',created_at:5},
    glm({id:'solved',owner_active_seconds:600,best_scene:{passed_of:3,total:3}})];
  assert.deepEqual(L.rankRuns(rows).map(x=>x.place),[1,2,3,4,5]);
  assert.deepEqual(L.rankRuns(rows).map(x=>x.row.id),['solved','cheap','slow','new','old']);
  const c=(id,tokens,scenes,solved,created_at=0)=>({id,created_at,cost:{tokens,helpSeconds:0,scenes,solved}});
  // a solve is ahead of any run without one, even a cheaper one; among solves the lower J wins
  assert.deepEqual(L.rankRuns([c('cheap0',1,0,0),c('pricey3',27,3,1),c('unpriced3',null,3,1),c('cheap3',5,3,1),c('two',2,2,0)]).map(x=>x.row.id),['cheap3','pricey3','two','cheap0','unpriced3']);
  assert.deepEqual(L.rankRuns([c('a',3,0,0),c('b',1,0,0)]).map(x=>x.row.id),['b','a'],'a run list record carries its cost parts (scored at the current wage)');
});

test('the run list is one ranked list per task with place, avatar and score, and a Mine toggle with your place',()=>{
  assert.match(live,/const ranked=LiteModel\.rankRuns\(list\),ranks=new Map/);
  assert.doesNotMatch(live,/class="ab-tr-person"/,'no grouping by person any more');
  assert.match(live,/<span class="ab-tr-rank"[^`]*\$\{rank\.place\}<\/span>\$\{c\?window\.Lobby\.avatar\(c,'sm'\):''\}/);
  assert.match(live,/<span class="ab-tr-score" data-scored=/);
  assert.match(live,/data-tree-mine="0" aria-pressed="\$\{!treeMine\}">All runs<\/button><button type="button" data-tree-mine="1" aria-pressed="\$\{treeMine\}">Mine<\/button>/);
  assert.match(live,/Your place: <b>#\$\{best\.place\}<\/b> of \$\{list\.length\}/);
  assert.match(live,/localStorage\.setItem\('attention\.runs\.mine'/);
  assert.match(live,/cost:typeof LiteModel!=='undefined'&&LiteModel\.runScore\?LiteModel\.runScore\(session\):null/);
});

test('the Analysis page uses the same prices (no second copy)',()=>{
  const an=fs.readFileSync(path.join(__dirname,'../ui/analysis.js'),'utf8'),html=fs.readFileSync(path.join(__dirname,'../ui/analysis.html'),'utf8');
  assert.match(an,/const PRICES = global\.LiteModel\.PRICES/);assert.match(an,/const tokenCost = global\.LiteModel\.tokenCost/);
  assert.doesNotMatch(an,/'parcc\/GLM'/);
  assert.ok(html.indexOf('./lite_model.js')>-1&&html.indexOf('./lite_model.js')<html.indexOf('./analysis.js'));
});

test('every run is priced at the OpenRouter price the server sends; the built-in table only until then (11-25 user)',()=>{
  const run={model:'nvidia/nemotron-3.5-super-vl',token_usage:{dev:{input:1e6,cached_input:0,output:1e6,unsplit:0},calls:0}};
  assert.equal(L.tokenCost(run),null,'not in the built-in table: no price yet');
  L.setPrices({'nvidia/nemotron-3.5-super-vl':[0.15,0.02,0.47],'parcc/GLM':[1,1,1]});
  try{
    assert.ok(Math.abs(L.tokenCost(run)-0.62)<1e-9);
    assert.deepEqual(L.priceOf('parcc/GLM').p,[1,1,1],'the server price wins over the built-in copy');
  }finally{L.setPrices({});}
  assert.deepEqual(L.priceOf('parcc/GLM').p,L.PRICES['parcc/GLM'].p);
});

test('the viewer\'s wage re-ranks: at $0/h help is free, at $30/h an hour of active time costs $30 (user 11-25)',()=>{
  // helper: $1 of tokens and an hour of active time; agent alone: $10 of tokens and no help; both solved
  const helper={created_at:1,cost:{tokens:1,helpSeconds:3600,scenes:3,solved:1}},alone={created_at:2,cost:{tokens:10,helpSeconds:0,scenes:3,solved:1}};
  try{
    assert.equal(L.setWage(30),30);assert.equal(L.WAGE,30);
    assert.deepEqual(L.rankRuns([helper,alone]).map(x=>[x.row===helper?'helper':'alone',x.score]),[['alone',10],['helper',31]]);
    L.setWage(0);
    assert.deepEqual(L.rankRuns([helper,alone]).map(x=>[x.row===helper?'helper':'alone',x.score]),[['helper',1],['alone',10]]);
    L.setWage(9);  // the crossover: $1 + $9 = $10
    assert.equal(L.rankRuns([helper])[0].score,10);
    assert.equal(L.atWage(helper.cost,0).score,1,'a wage can be given');
    // bad values keep the wage in use; very large ones are capped
    assert.equal(L.setWage(-5),9);assert.equal(L.setWage('x'),9);assert.equal(L.setWage(1e9),L.MAX_WAGE);
  }finally{L.setWage(L.DEFAULT_WAGE);}
});
test('the wage box sits in the run page top bar, is kept in this browser, and redraws the run list',()=>{
  assert.match(live,/actions\.append\(wageBox\);\}actions\.append\(alertsButton,themeButton\);/);
  const box=live.slice(live.indexOf('  function wageControl(){'),live.indexOf('  let noticeController=null;'));
  assert.match(box,/localStorage\.getItem\(WAGE_KEY\)/);
  assert.match(box,/localStorage\.setItem\(WAGE_KEY,String\(w\)\)/);
  assert.match(box,/renderSidebar\(\);/);
  assert.match(box,/changes only your own view of the rankings/);
});

test('standard wages are one click in the wage box; $24.51 (US median hourly wage) is the starting wage (11-29 paper III-C)',()=>{
  assert.deepEqual([...L.STANDARD_WAGES],[15,24.51,50,100]);assert.equal(L.DEFAULT_WAGE,24.51);assert.equal(L.WAGE,24.51);
  const html=fs.readFileSync(path.join(__dirname,'../ui/analysis.html'),'utf8');
  assert.match(html,/id="an-wage" type="number" min="0" step="0.01" inputmode="decimal" value="24.51"/,'the Analysis page starts at the same wage');
  const box=live.slice(live.indexOf('  function wageControl(){'),live.indexOf('  let noticeController=null;'));
  assert.match(box,/LiteModel\.STANDARD_WAGES\.map\(w=>`<button type="button" data-wage-preset="\$\{w\}"/);
  assert.match(box,/input\.value=b\.dataset\.wagePreset;apply\(b\.dataset\.wagePreset\);/);
  assert.match(box,/Number\(b\.dataset\.wagePreset\)===LiteModel\.WAGE/);  // the chosen standard is pressed; a custom wage presses none
});

test('a Zero shot run counts no human time in its score, and its page has no clock (user 11-25)',()=>{
  const watched={...glm({owner_active_seconds:3600}),policy_segments:['autonomous']};
  assert.equal(L.zeroShot(watched),true);assert.equal(L.runScore(watched).helpSeconds,0);assert.equal(L.runScore(watched).help,0);
  const switched={...watched,policy_segments:['autonomous','reactive_help']};
  assert.equal(L.zeroShot(switched),false);assert.equal(L.runScore(switched).helpSeconds,3600);
  assert.equal(L.zeroShot({policy_ids:['autonomous']}),true);assert.equal(L.zeroShot({policy_id:'autonomous'}),true);
  assert.equal(L.zeroShot({policy_id:'reactive_help'}),false);assert.equal(L.zeroShot({}),false);
  assert.match(live,/&& !globalThis\.LiteModel\?\.zeroShot\?\.\(record\) \? attnClockHtml\(\) : ''/);
});

test('a run costs its Dev session plus its Eval calls at their own split; the Advisor is not counted (11-26 user)',()=>{
  const roles={dev:{model:'gpt-6.2-sol'},eval:{model:'gpt-6.2-sol'},advisor:{model:'gpt-6.2-astra'}};
  const base={model:'gpt-6.2-sol',locked:{config:{agent_provider:{roles}}}};
  const run={...base,token_usage:{dev:{input:11e6,cached_input:10e6,output:5e5,unsplit:0},calls:16e6,eval:{input:7e6,cached_input:5e6,output:15e4}}};
  assert.ok(Math.abs(L.tokenCost(run)-(8+6))<1e-9,'$8 Dev + $6 Eval; the Advisor tokens in calls do not count');
  const old={...base,token_usage:{dev:{input:0,cached_input:0,output:0,unsplit:0},calls:13e6}};
  assert.ok(Math.abs(L.tokenCost(old)-26)<1e-9,'no split sent yet: the call total as new Eval input');
});

test('a submission card folds in what the AI said while working on it (11-27 user)',()=>{
  const src=require('fs').readFileSync(require('path').join(__dirname,'../ui/chat02.js'),'utf8');
  assert.match(src,/function devNotes\(a\)/);assert.match(src,/\$\{devNotes\(a\)\}<\/div><\/div>`;/);
  assert.match(src,/What the AI said while working on it/);
  const lm=require('fs').readFileSync(require('path').join(__dirname,'../ui/lite_model.js'),'utf8');
  assert.match(lm,/notes: notesFor\(ver\.version \|\| fa\.n\)/);
});

test('the picked practice on the timeline names itself above its breathing mark, "P15" (11-27 user)',()=>{
  const fs=require('fs'),p=require('path');
  assert.match(fs.readFileSync(p.join(__dirname,'../ui/live.js'),'utf8'),/<text class="op-try-pick-label"[^`]*\$\{esc\(`P\$\{ord\}/);
  assert.match(fs.readFileSync(p.join(__dirname,'../ui/shell.css'),'utf8'),/\.op-try-mark\.selected \.op-try-pick-label\{display:inline\}/);
});

test('11-27 (user): Franka scene chips are numbered 1-3 like Conversation, the rule says seeds, a clean run reads "Execution completed", a pick scrolls the timeline',()=>{
  const fs=require('fs'),p=require('path'),live=fs.readFileSync(p.join(__dirname,'../ui/live.js'),'utf8'),chat=fs.readFileSync(p.join(__dirname,'../ui/chat02.js'),'utf8');
  assert.match(live,/franka\?'scene 1':`seed /);assert.match(live,/franka\?`scene \$\{i\+2\}`:`seed /);  // 11-30 (user): Franka says scene everywhere
  assert.match(live,/Each submission runs on all \$\{esc\(cs\.extra\+1\)\} \$\{franka\?'scenes':'seeds'\} of the task/);
  assert.match(chat,/'Execution completed'/);assert.doesNotMatch(chat+live,/not a task check/);
  assert.match(live,/classList\.add\('selected'\);revealSoon\(sel\);\}/);assert.match(live,/function revealSoon\(sel\)/);
});

test('11-27 (user): a run that stopped itself says why, in its list row and next to its title',()=>{
  const live=require('fs').readFileSync(require('path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/if\(reason==='dollar_cap'\)return `\$\{cap\|\|'\$35'\} limit`;/);
  assert.match(live,/if\(tone==='failed'&&why\)return `<span class="ab-tr-out" data-o="no" title=/);
  assert.match(live,/\$\{esc\(endWhy \? `\$\{word\} · \$\{endWhy\}` : word\)\}/);
  assert.match(live,/<div class="ab-sidebar-pin" data-sidebar-pin><header class="ab-sidebar-header">/);
});

test('11-27 (user): Details says "Advisor time" (not "Human attention") and splits it into AI and human',()=>{
  const live=require('fs').readFileSync(require('path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/`Advisor time · AI \$\{g\.aiSeconds\?helpMin\(g\.aiSeconds\):'0 min'\} · human \$\{g\.personSeconds\?helpMin\(g\.personSeconds\):'0 min'\}`/);
  assert.match(live,/personSeconds=rows\.filter\(r=>r\.responder==='human'\)/);
});

test('the AI Advisor\'s tokens are priced apart (C_adv), at the Advisor model\'s price; no split means not separable (11-29 paper III-B)',()=>{
  const roles={dev:{model:'gpt-6.2-sol'},eval:{model:'gpt-6.2-sol'},advisor:{model:'gpt-6.2-astra'}};
  const base={model:'gpt-6.2-sol',locked:{config:{agent_provider:{roles}}},token_usage:{dev:{input:1e6,cached_input:0,output:0,unsplit:0},calls:5e6,eval:{input:0,cached_input:0,output:0}}};
  const adv=a=>({...base,token_usage:{...base.token_usage,advisor:a}});
  const one=L.advisorCost(adv({input:2e6,cached_input:1e6,output:1e5,answers:2,cached:0,unsplit:0,models:{'gpt-6.2-astra':{input:2e6,cached_input:1e6,output:1e5}}}));
  assert.equal(one.status,'ok');assert.ok(Math.abs(one.cost-(8+0.4+4))<1e-9,'$8 new + $0.40 cached + $4 output at the astra price');
  assert.ok(Math.abs(L.tokenCost(base)-2)<1e-9,'Dev + Eval unchanged: the Advisor is not in C_DE');
  assert.deepEqual(L.advisorCost(base),{cost:null,status:'unsplit'},'an older run without a split: not separable, never guessed');
  assert.deepEqual(L.advisorCost(adv({answers:1,unsplit:1,models:{}})),{cost:null,status:'unsplit'});
  assert.deepEqual(L.advisorCost(adv({answers:0,cached:1,unsplit:0,models:{}})),{cost:0,status:'none'});
  assert.equal(L.advisorCost(adv({answers:1,unsplit:0,models:{'nobody/model':{input:1,cached_input:0,output:0}}})).status,'ok','an unknown model falls back to the run\'s Advisor role price');
  const unpriced={...adv({answers:1,unsplit:0,models:{'nobody/model':{input:1,cached_input:0,output:0}}}),locked:{config:{agent_provider:{roles:{...roles,advisor:{model:'nobody/model'}}}}}};
  assert.equal(L.advisorCost(unpriced).status,'unpriced');
  const r=L.runScore({...adv({input:1e6,cached_input:0,output:0,answers:1,cached:0,unsplit:0,models:{'gpt-6.2-astra':{input:1e6,cached_input:0,output:0}}}),best_scene:{passed_of:3,total:3}});
  assert.ok(Math.abs(r.score-2)<1e-9,'J counts Dev + Eval only');assert.ok(Math.abs(r.advisor-8)<1e-9);assert.equal(r.advisorStatus,'ok');
});

test('the break-even wage w*: J_human(w*) = J_AI; N/A when human help solved nothing or costs more at $0/h (11-29 paper)',()=>{
  // human: $2 per solve + 0.5 h per solve; AI: $10 per solve, no human time -> w* = $16/h
  assert.deepEqual(L.breakEven({solved:2,tokens:4,seconds:3600},{solved:1,tokens:10,seconds:0}),{wage:16,why:'ok'});
  assert.equal(L.groupJ({solved:2,tokens:4,seconds:3600},16),10,'at w* the two costs per solve are equal');
  assert.deepEqual(L.breakEven({solved:0,tokens:4,seconds:3600},{solved:1,tokens:10,seconds:0}),{wage:null,why:'no_human_solve'});
  assert.deepEqual(L.breakEven({solved:1,tokens:12,seconds:0},{solved:1,tokens:10,seconds:0}),{wage:null,why:'human_dearer'});
  assert.deepEqual(L.breakEven({solved:1,tokens:2,seconds:60},{solved:0,tokens:10,seconds:0}),{wage:null,why:'no_ai_solve'});
  assert.deepEqual(L.breakEven({solved:1,tokens:2,seconds:60},{solved:1,tokens:10,seconds:600}),{wage:null,why:'always_cheaper'});
  // group J over runs: failed runs are paid for too; the Advisor's tokens are added for the AI side; a run without a split is left out
  const run=(tokens,solved,advisor,status='ok')=>({cost:{tokens,helpSeconds:0,scenes:solved*3,solved,advisor,advisorStatus:status}});
  const g=L.groupParts([run(3,1,1),run(5,0,2),run(4,1,null,'unsplit')],(_,c)=>c.advisor);
  assert.deepEqual(g,{n:2,tokens:11,seconds:0,solved:1});assert.equal(L.groupJ(g),11);
  assert.equal(L.groupJ(L.groupParts([run(5,0,0)])),null,'nothing solved: no J');
});

test('bundles are ranked by J over their tasks; the Analysis page groups by the same tiers and shows w* (11-29)',()=>{
  assert.deepEqual(L.TASK_BUNDLES.map(b=>[b.id,b.tier,b.tasks.length]),[['easy','Easy',5],['medium','Medium',5],['hard','Hard',5]]);
  assert.match(live,/const TASK_BUNDLES=\(typeof LiteModel!=='undefined'&&LiteModel\.TASK_BUNDLES\)\|\|\[/);
  assert.match(live,/entries\.sort\(\(a,b\)=>\(a\.j==null\)-\(b\.j==null\)\|\|\(a\.j!=null\?a\.j-b\.j:0\)/);
  const an=fs.readFileSync(path.join(__dirname,'../ui/analysis.js'),'utf8'),html=fs.readFileSync(path.join(__dirname,'../ui/analysis.html'),'utf8');
  assert.match(an,/humanSeconds: cost\.helpSeconds,/,'human time is the active time T_adv, not the reply wait');
  assert.match(an,/star: L\.breakEven\(human, ai\)/);
  assert.match(html,/<table class="an-table" id="an-tiers"><\/table>/);
  assert.doesNotMatch(html,/Dev, Eval and the AI Advisor\) \+/,'the old text saying the cost includes the Advisor is gone');
  assert.match(html,/are not part of a run's \$35 limit/);
});

test('the run page Details show Dev + Eval and the Advisor apart, active time by class, and the cost per solve (11-29)',()=>{
  const f=live.slice(live.indexOf('  function costSplitHtml(record){'),live.indexOf('  function placeCostSplit(){'));
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const make=new Function('esc','globalThis',f+';return costSplitHtml;');
  const html=make(esc,{LiteModel:L})({cost:{tokens:2,helpSeconds:1800,scenes:3,solved:1,advisor:0.5,advisorStatus:'ok',split:{watch:1200,draw:300,type:240,peer:60,legacy:0}}});
  assert.match(html,/data-cost="de"[^>]*><dt>Dev \+ Eval tokens<\/dt><dd><b>\$2\.00<\/b>/);
  assert.match(html,/data-cost="adv"[^>]*><dt>AI Advisor tokens<\/dt><dd><b>\$0\.50<\/b>/);
  assert.match(html,/30 min · watching 20 min, drawing 5 min, typing 4 min, other runs 1 min · \$12\.26/);
  assert.match(html,/data-cost="j"[^>]*><dt>Cost per solve<\/dt><dd><b>\$14\.26<\/b>/);
  const old=make(esc,{LiteModel:L})({cost:{tokens:2,helpSeconds:600,scenes:0,solved:0,advisorStatus:'unsplit',split:{watch:0,draw:0,type:0,peer:0,legacy:600}}});
  assert.match(old,/<b>Not separable<\/b>/);assert.match(old,/10 min · 10 min before the split/);assert.match(old,/<b>Not solved<\/b>/);
});
