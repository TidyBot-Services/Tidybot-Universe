// 11-24 (owner): (1) the chat's Attempt card overflowed over the page header and ran on for pages of per-scene Eval text; (2) a just-started
// run's page stayed on its empty skeleton because one request never answered and refresh() ignores new polls while one is running.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const LiteModel=require('../ui/lite_model.js'),window={LiteModel};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ui/chat02.js'),'utf8'),{window});
const css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const LONG='Scene 1 failed: the arm moved toward the mug but the grasp never closed on the handle, so the lift started with an empty hand and the mug stayed on the counter. '.repeat(6);
function feedWith(attempt){
  const m={helps:[],attempts:[{n:1,version:1,start:1000,end:1840,solved:false,partial:false,headline:'out of reach',executionId:'e000003',practice:[],replay:null,notRun:false,...attempt}],current:{tries:[],start:0},waitSeconds:0,status:{}};
  return window.Chat02.feed(m,{attemptIds:new Map([[1,'attempt:k:0']])});
}
test('the Attempt card clamps its long Eval text behind "Show more" and shows no file talk',()=>{
  const html=feedWith({sentence:'Stdout confirms the gripper closed on the mug. '+LONG+' See stdout.txt:11–15, trace.json:472–568, and frames/left_wrist-000087-sim-15.900000s.jpg.',cross:LONG,next:LONG});
  assert.doesNotMatch(html,/Stdout confirms|stdout\.txt|trace\.json|frames\/|\.jpg/);
  const clamped=(html.match(/<details class="c2-more">/g)||[]).length;
  // 11-29 (owner: too long to read): the long sentence is no longer repeated in the card (its first sentence is the row's grey line);
  // the per-scene text and the checker's advice are folded and clamped.
  assert.equal(clamped,2,'the per-scene line and the checker suggestion are each clamped');
  assert.ok(html.length<LONG.length*3+3000,'the full text is in the page once per field, not repeated');
  assert.match(html,/Show more/);
  assert.match(html,/Watch →|c2-watch|c2-hplay/);
});
test('the chat panel sits under the top bar and its cards cannot run wider than the column',()=>{
  const z=Number(/\.c2-panel\{position:fixed;z-index:(\d+);/.exec(css)[1]);
  assert.ok(z<30,`panel z-index ${z} is below the top bar's 30`);
  assert.match(css,/\.c2-panel\{[^}]*top:var\(--sh-bar,68px\)[^}]*max-height:calc\(100dvh - var\(--sh-bar,68px\)\)/);
  assert.match(css,/\.c2-card,\.c2-bubble\{min-width:0;max-width:100%;overflow-wrap:anywhere;/);
});
test('a load that never answers stops after its time limit with the cause, so the next poll can run',async()=>{
  const a=live.indexOf('  function withTimeout('),b=live.indexOf('  async function refresh()');
  const ctx=vm.createContext({setTimeout,clearTimeout,Promise,Error,Math});
  vm.runInContext(live.slice(a,b)+'\nthis.withTimeout=withTimeout;',ctx);
  await assert.rejects(ctx.withTimeout(new Promise(()=>{}),30,'Loading this run'),/Loading this run took longer than 0 s \(the server is busy\)/);
  assert.equal(await ctx.withTimeout(Promise.resolve(7),1000,'x'),7);
  assert.match(live,/await withTimeout\(updateDevSnapshot\(dev\),RUN_LOAD_MS,'Loading this run'\)/);
  assert.match(live,/<p class="minor op-run-loading" role="status" data-run-loading>Loading this run…<\/p>/,'the skeleton says what it is waiting for');
});
