// 11-27 (owner: "Fix first-screen loading"): a run page reads only the newest versions and tries before its first draw,
// then the rest. EASY15b stack_bowls (16 versions, 78 tries) read 191 files first (10-11 s cold) and held every deploy at
// the page performance gate; scripts/attentionbench/perf_check.py mirrors firstScreenScope (test_first_screen.py).
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const slice=(from,to)=>{const a=source.indexOf(from),b=source.indexOf(to,a);assert.ok(a>=0&&b>a,from);return source.slice(a,b);};

function cell(versions,tries){
  return {key:'k',experiment_id:'devexp-'+'a'.repeat(24),
    dev_v2_compat:{versions:Array.from({length:versions},(_,i)=>({version:i+1,execution_id:'e'+(i+1)})),
      jobs:Array.from({length:versions},(_,i)=>({kind:'execute',version:i+1,receipt:{bundle:{sha256:'b'+i}}}))},
    agent:{tries:Array.from({length:tries},(_,i)=>({number:i+1,execution_id:'t'+(i+1),video:'replays/t'+(i+1)+'/x/advisor_replay.mp4',submitted:false,ok:false,why:'w'})),
      scenes:Object.fromEntries(Array.from({length:versions},(_,i)=>['v'+String(i+1).padStart(4,'0'),[{execution_id:'x'+(i+1),video:'v',label:'s'}]]))}};
}
function scopeOf(c){
  const ctx=vm.createContext({});vm.runInContext(slice('  const FIRST_SCREEN_VERSIONS=','  async function agentWorkspaceSnapshot(')+';this.f=firstScreenScope;this.N=[FIRST_SCREEN_VERSIONS,FIRST_SCREEN_TRIES];',ctx);
  const s=ctx.f(c);return {N:ctx.N,scope:s&&{versions:[...s.versions],tries:[...s.tries]}};
}

test('a run with many versions reads only the newest executed versions and tries first',()=>{
  const {N,scope}=scopeOf(cell(16,78));
  assert.deepEqual(JSON.parse(JSON.stringify(N)),[2,4]);
  assert.deepEqual(scope,{versions:[15,16],tries:[75,76,77,78]});
  const c=cell(16,78);c.dev_v2_compat.jobs.pop();  // v16 never ran: the newest *executed* versions
  assert.deepEqual(scopeOf(c).scope.versions,[14,15]);
});

test('a small run reads everything at once (no second pass)',()=>{
  assert.equal(scopeOf(cell(2,4)).scope,null);
  assert.equal(scopeOf(cell(1,2)).scope,null);
});

test('tries and extra scenes outside the first screen are not fetched until the second pass',async()=>{
  const block=slice('  const agentTryReplays=new Map()','  function devV2State(');
  const fetched=[];
  const ctx=vm.createContext({fetch:async url=>{fetched.push(url);return {ok:true,json:async()=>({views:{},replays:{}})};},Date,
    tryReplayDue:()=>true,devFile:(s,u)=>u,isFrankaSession:()=>true,tryLabel:()=>'t',trimUsable:()=>false,attachTrim(){},console});
  vm.runInContext(block+';this.tries=addAgentTries;this.scenes=addAgentScenes;',ctx);
  const c=cell(16,78),full=()=>({agent:{files_base:'/f/'},traces:{}});
  await ctx.tries(full(),c,{session_id:'s',first_screen:{versions:new Set([15,16]),tries:new Set([75,76,77,78])}});
  await ctx.scenes(full(),c,{session_id:'s',first_screen:{versions:new Set([15,16]),tries:new Set([75,76,77,78])}});
  assert.deepEqual(fetched.sort(),['/f/compat/t75/replay.json','/f/compat/t76/replay.json','/f/compat/t77/replay.json',
    '/f/compat/t78/replay.json','/f/compat/x15/replay.json','/f/compat/x16/replay.json']);
  fetched.length=0;
  const s=full();await ctx.tries(s,c,{session_id:'s'});await ctx.scenes(s,c,{session_id:'s'});
  assert.equal(fetched.length,78+16);  // the second pass (no first_screen) reads everything
  assert.equal(s.try_attempts.length,78);  // every try is listed either way
});

test('the render path draws the first screen, then redraws once with everything',()=>{
  const body=slice('      const firstScreen=firstScreenScope(cell);','    const quiet=goal=>');
  assert.match(body,/agentWorkspaceSnapshot\(s,cell,experiment,\{firstScreen\}\)/);
  assert.match(body,/if\(firstScreen\)\{[\s\S]*agentWorkspaceSnapshot\(s,cell,experiment\)\.then\(full=>/);
  assert.match(body,/currentSnapshot!==snapshot\)return;/);  // a newer draw wins over the late full read
  assert.match(slice('    const loadPacket = async job => {','      const version = s.versions.find'),/s\.first_screen && !s\.first_screen\.versions\.has\(job\.version\)/);
});
