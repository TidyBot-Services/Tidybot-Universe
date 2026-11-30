// 11-25 (user): "put a timer on the page for attention time". The run's owner sees "Your time" in the run header: the
// server's count of their active time on that run's page, plus the seconds this page saw itself active since; it pauses
// when the page is hidden, unfocused or idle for a minute, the same rule the gateway counts by, and never goes back.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=f=>fs.readFileSync(path.join(__dirname,'../ui',f),'utf8');
const live=ui('live.js'),logjs=ui('attention_log.js'),server=fs.readFileSync(path.join(__dirname,'../../../remote_gateway/attention_log.py'),'utf8');
const cut=(a,b)=>live.slice(live.indexOf(a),live.indexOf(b));

function clock({records,selected='s1',active=()=>true}){
  const chip={dataset:{active:'false'},parts:{'[data-attn-clock-time]':{textContent:''},'[data-attn-clock-state]':{textContent:''}},querySelector(q){return this.parts[q];}};
  const ctx={view:{querySelector:q=>q==='[data-attn-clock]'?chip:null},navigationRecords:()=>records(),selectedDev:selected,selectedRun:null,
    HailActive:{active},Date:{now:()=>ctx.t},t:1000,LiteModel:{WAGE:30},setInterval:()=>0,
    currentSnapshot:{run:{status:'running'}},isTerminal:s=>['completed','failed','cancelled','stopped','budget_exhausted','timed_out'].includes(s.run.status)};
  vm.runInNewContext(cut('  const attnClock={key:null','  function placeAttnSummary(){')+'\nthis.tick=attnClockTick;this.html=attnClockHtml;',ctx);
  return {ctx,chip,tick:()=>ctx.tick(),time:()=>chip.parts['[data-attn-clock-time]'].textContent,state:()=>chip.parts['[data-attn-clock-state]'].textContent};
}
const rec=(sec,id='s1')=>({development:true,session_id:id,cost:{helpSeconds:sec}});

test('the clock starts at the server count, ticks only while active, and never goes back',()=>{
  let sec=125,on=true;const c=clock({records:()=>[rec(sec)],active:()=>on});
  c.tick();assert.equal(c.time(),'2:05');assert.equal(c.chip.dataset.active,'true');assert.equal(c.state(),'');
  for(let i=0;i<3;i++){c.ctx.t+=1000;c.tick();}
  assert.equal(c.time(),'2:08');
  on=false;c.ctx.t+=1000;c.tick();c.ctx.t+=30000;c.tick();
  assert.equal(c.time(),'2:08');assert.equal(c.state(),'paused');assert.equal(c.chip.dataset.active,'false');
  sec=130;c.ctx.t+=1000;c.tick();assert.equal(c.time(),'2:10');  // the server's count arrives
  sec=127;c.ctx.t+=1000;c.tick();assert.equal(c.time(),'2:10');  // never back
  sec=4000;c.ctx.t+=1000;c.tick();assert.equal(c.time(),'1:06:40');
});
test('a long gap (sleeping laptop) adds at most 2 s per tick; another run starts from its own count',()=>{
  let id='s1';const c=clock({records:()=>[rec(60,'s1'),rec(10,'s2')],selected:'s1'});
  c.tick();c.ctx.t+=600000;c.tick();assert.equal(c.time(),'1:02');
  c.ctx.selectedDev='s2';c.ctx.t+=1000;c.tick();assert.equal(c.time(),'0:10');
});
test('only the run\'s owner sees it, on the signed-in site; the header holds no number (no redraw each second)',()=>{
  assert.match(live,/const clock = record && globalThis\.HailActive && globalThis\.Lobby\?\.isMine\?\.\(record\) && !globalThis\.LiteModel\?\.zeroShot\?\.\(record\) \? attnClockHtml\(\) : '';/);
  assert.match(live,/\$\{devNote\}\$\{status\}\$\{clock\}\$\{newRun\}/);
  const html=clock({records:()=>[]}).ctx.html();
  assert.doesNotMatch(html.replace(/title="[^"]*"/,''),/\d/);
  assert.match(html,/adds \$30\/h to this run's cost per solve/);
  assert.match(html,/used the mouse or keys in the last 10 seconds/);
});
test('the page asks the same question the gateway counts by (shown, focused, input in the last 10 s; 11-29 paper III-B)',()=>{
  assert.match(logjs,/const IDLE_MS = 10000;/);
  assert.match(logjs,/global\.HailActive = \{idleMs: IDLE_MS, active: \(\) => doc\.visibilityState === 'visible' && doc\.hasFocus\(\) && now\(\) - lastInput < IDLE_MS\};/);
  assert.match(server,/^IDLE_MS = 10_000$/m);
  // what the hands do is sent as 'act' events so the gateway can split drawing and typing from watching
  assert.match(logjs,/function setAct\(e\) \{const a = actOf\(e\);if \(a !== act\) \{act = a;add\('act', a\);\}\}/);
  assert.match(logjs,/const DRAW = '\.he-stage,\.he-tools,\[data-he-svg\],\.he-cam';/);
});
test('an ended run (failed, stopped, solved...) does not tick and says so',()=>{
  const c=clock({records:()=>[rec(300)]});
  c.tick();c.ctx.t+=1000;c.tick();assert.equal(c.time(),'5:01');
  for(const status of ['failed','stopped','cancelled','completed']){
    c.ctx.currentSnapshot={run:{status}};c.ctx.t+=1000;c.tick();
    assert.equal(c.time(),'5:01');assert.equal(c.state(),'run ended');assert.equal(c.chip.dataset.active,'false');
  }
  assert.match(c.ctx.html(),/It stops when the run ends/);
});
