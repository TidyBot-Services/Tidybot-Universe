// 11-24 (owner, live 1e2e145, devexp-916d… turn_off_stove): clicking the "Attempt 2" circle, the Attempt 2 card or the scene chips under
// Attempt 2 did nothing. The run died (fatal_error) after Attempt 2's submit: the timeline has its formal_version and the scene records
// v0002 exist, but no version 2 was recorded, so the page built no attempt 2 (no pill, no scene strip) and the clicks found nothing to
// press. The fixture is that run's real view, read-only on qifei.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const LiteModel=require('../ui/lite_model.js');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const {view}=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/died-after-submit-view-franka.json'),'utf8'));
const versions=view.dev_v2_compat.versions;

test('the real shape: two sends, one recorded version, scene records for both',()=>{
  const flow=LiteModel.agentFlow(view.agent,versions);
  assert.equal(flow.attempts.length,2);
  assert.deepEqual(flow.attempts.map(a=>a.submit?.execution_id),['e000004','e000005']);
  assert.deepEqual(versions.map(v=>v.execution_id),['e000004'],'no version for the second send');
  assert.deepEqual(Object.keys(view.agent.scenes).sort(),['v0001','v0002']);
  assert.ok(view.agent.tries.find(t=>t.execution_id==='e000005').video,'the second send has its own recording');
});
test('a send without a recorded version keeps its recording playable (as a practice)',()=>{
  const line=live.split('\n').find(l=>l.includes('const tries=(cell.agent.tries||[]).filter('));
  assert.match(line,/t\.video&&\(!t\.submitted\|\|!versioned\.has\(t\.execution_id\)\)/);
  const versioned=new Set(versions.map(v=>v.execution_id).filter(Boolean));
  const playable=view.agent.tries.filter(t=>t.video&&(!t.submitted||!versioned.has(t.execution_id))).map(t=>t.execution_id);
  assert.deepEqual(playable,['e000003','e000005'],'e000004 is Submission 1 itself; e000005 has no submission, so it is kept');
});
test('submission circles, submission cards and scene chips resolve by id, never by waiting for a button that may not exist',()=>{
  assert.match(live,/const attemptReplayOf=n=>attemptIdOf\(n\)\|\|submitRecordingOf\(n\);/);
  assert.match(live,/const openAttempt=n=>\{const id=attemptReplayOf\(n\);if\(openReplay\(id\)\)return true;\s*showNoReplay\(n,\{kind:'attempt'/);
  assert.match(live,/if\(button\)button\.click\(\);else\{selectAgentAttempt\(currentSnapshot,id\);render\(currentSnapshot\);\}/);
  assert.match(live,/if\(id===base\)return n\?openAttempt\(n\):false;\s*if\(openReplay\(id\)\)return true;/);
  assert.match(live,/showNoReplay\(n\|\|0,\{kind:'scene'/);
  assert.match(live,/e\.preventDefault\(\);e\.stopPropagation\(\);openAttempt\(att\.dataset\.attnAttempt\);/,'timeline circle');
  assert.match(live,/openScene\(id,base,sceneButton\.dataset\.label\|\|sceneButton\.textContent/,'scene chip (11-29: a ▶ on a scene line carries its name)');
  assert.match(live,/if\(card\.classList\.contains\('c2-msg'\)\)openAttempt\(card\.dataset\.feedAttempt\);/,'submission card');
  assert.doesNotMatch(live,/let left=40;const go=\(\)=>/,'the old 2-second wait for the scene strip is gone');
});
test('the no-replay panel names what has nothing to play',()=>{
  const i=live.indexOf('  function noReplayViewer(');const body=live.slice(i,live.indexOf('\n  }\n',i));
  assert.match(body,/<b>No replay for this \$\{esc\(gapNoun\(gap\.kind\)\)\}<\/b>/);
  assert.match(body,/<h4>\$\{esc\(gap\.title\|\|tryTitle\(gap\.n\)\)\}<\/h4>/);
});
