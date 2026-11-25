// 11-25 (user): in each task the runs are ranked by who did best: a money score (token cost at list prices + the owner's
// time on their own run's page at $30/h), divided by the scenes solved (1 when none), lowest first; every row has the
// owner's avatar, and "All runs | Mine" shows only your runs with your place in the task.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const L=require('../ui/lite_model.js');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const glm=(over={})=>({model:'parcc/GLM',token_usage:{dev:{input:2e6,cached_input:1e6,output:1e5},calls:0},owner_active_seconds:0,created_at:10,...over});

test('the score is tokens plus the owner\'s page time at $30/h, divided by scenes solved (1 when none)',()=>{
  const tokens=(1e6*0.07+1e6*0.0689+1e5*1.40)/1e6;
  const s=L.runScore(glm({owner_active_seconds:600,best_scene:{passed_of:2,total:3}}));
  assert.ok(Math.abs(s.tokens-tokens)<1e-9);
  assert.equal(s.help,5);assert.equal(s.scenes,2);
  assert.ok(Math.abs(s.score-(tokens+5)/2)<1e-9);
  assert.ok(Math.abs(L.runScore(glm()).score-tokens)<1e-9,'no scene solved: divided by 1');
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
  assert.deepEqual(L.rankRuns([{id:'cheap0',cost:{score:1,scenes:0}},{id:'pricey3',cost:{score:9,scenes:3}},{id:'unpriced2',cost:{score:null,scenes:2}}]).map(x=>x.row.id),['pricey3','unpriced2','cheap0']);
  assert.deepEqual(L.rankRuns([{id:'a',cost:{score:3,scenes:0}},{id:'b',cost:{score:1,scenes:0}}]).map(x=>x.row.id),['b','a'],'a run list record carries its cost');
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
