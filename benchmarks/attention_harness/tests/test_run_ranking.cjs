// 11-25 (user): in each task the runs are ranked by who did best: a money score (token cost at list prices + the owner's
// time on their own run's page at $30/h); 11-28: the run's total, no longer divided by scenes; every row has the
// owner's avatar, and "All runs | Mine" shows only your runs with your place in the task.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const L=require('../ui/lite_model.js');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const glm=(over={})=>({model:'parcc/GLM',token_usage:{dev:{input:2e6,cached_input:1e6,output:1e5},calls:0},owner_active_seconds:0,created_at:10,...over});

test('the score is the run\'s total: tokens plus the owner\'s page time (11-28: not divided by scenes)',()=>{
  const tokens=(1e6*0.07+1e6*0.0689+1e5*1.40)/1e6;
  L.setWage(30);const s=L.runScore(glm({owner_active_seconds:600,best_scene:{passed_of:2,total:3}}));L.setWage(L.DEFAULT_WAGE);
  assert.ok(Math.abs(s.tokens-tokens)<1e-9);
  assert.equal(s.help,5);assert.equal(s.scenes,2);
  assert.ok(Math.abs(s.score-(tokens+5))<1e-9,'the total, a bundle adds it up as shown');
  assert.ok(Math.abs(L.runScore(glm()).score-tokens)<1e-9,'no scene solved: the same total');
  assert.equal(L.runScore(glm({first_success:{version:1}})).scenes,1,'a run from before 3 scenes counts its one solved scene');
  assert.equal(L.runScore({model:'unknown/model',token_usage:{dev:{input:5}}}).score,null,'no list price: no score');
  assert.equal(L.runScore(glm({token_usage:{dev:{input:0,cached_input:0,output:0,unsplit:0}}})).score,null,'no tokens used yet: no score, not first place');
  assert.equal(L.money(0.4167),'$0.42');assert.equal(L.money(null),'—');
});

test('runs are ranked by scenes solved first, then lowest score; unscored runs after the scored ones with as many scenes, newest first',()=>{
  const rows=[glm({id:'slow',owner_active_seconds:3600}),glm({id:'cheap'}),{id:'old',model:'x',created_at:1},{id:'new',model:'x',created_at:5},
    glm({id:'solved',owner_active_seconds:600,best_scene:{passed_of:3,total:3}})];
  assert.deepEqual(L.rankRuns(rows).map(x=>x.place),[1,2,3,4,5]);
  const order=L.rankRuns(rows).map(x=>x.row.id);
  assert.deepEqual(order,['solved','cheap','slow','new','old']);
  // 11-25 (user): a solved run is ahead of a cheaper one that solved less, even an unpriced one
  assert.deepEqual(L.rankRuns([{id:'cheap0',cost:{tokens:1,helpSeconds:0,scenes:0}},{id:'pricey3',cost:{tokens:27,helpSeconds:0,scenes:3}},{id:'unpriced2',cost:{tokens:null,helpSeconds:0,scenes:2}}]).map(x=>x.row.id),['pricey3','unpriced2','cheap0']);
  assert.deepEqual(L.rankRuns([{id:'a',cost:{tokens:3,helpSeconds:0,scenes:0}},{id:'b',cost:{tokens:1,helpSeconds:0,scenes:0}}]).map(x=>x.row.id),['b','a'],'a run list record carries its cost parts (scored at the current wage)');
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

test('the viewer\'s wage re-ranks: at $0/h help is free, at $30/h an hour of help costs $30 (user 11-25)',()=>{
  // helper: $1 of tokens and an hour on the page; agent alone: $10 of tokens and no help; both solved 1 scene
  const helper={created_at:1,cost:{tokens:1,helpSeconds:3600,scenes:1}},alone={created_at:2,cost:{tokens:10,helpSeconds:0,scenes:1}};
  try{
    assert.equal(L.setWage(30),30);assert.equal(L.WAGE,30);
    assert.deepEqual(L.rankRuns([helper,alone]).map(x=>[x.row===helper?'helper':'alone',x.score]),[['alone',10],['helper',31]]);
    L.setWage(0);
    assert.deepEqual(L.rankRuns([helper,alone]).map(x=>[x.row===helper?'helper':'alone',x.score]),[['helper',1],['alone',10]]);
    L.setWage(9);  // the crossover: $1 + $9 = $10
    assert.equal(L.rankRuns([helper])[0].score,10);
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

test('standard wages $15, $50, $100 are one click in the wage box; $50 is the starting wage (user 11-25)',()=>{
  assert.deepEqual([...L.STANDARD_WAGES],[15,50,100]);assert.equal(L.DEFAULT_WAGE,50);assert.equal(L.WAGE,50);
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
  assert.match(src,/function devNotes\(a\)/);assert.match(src,/      devNotes\(a\)\]\.filter\(Boolean\)\.join\(''\);/,'11-29 (C4-Clean): the notes are inside the submission row, which opens in place');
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
  assert.match(live,/`seed \$\{franka\?1:/);assert.match(live,/`seed \$\{franka\?i\+2:/);
  assert.match(live,/Each submission runs on all \$\{esc\(cs\.extra\+1\)\} seeds of the task/);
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
