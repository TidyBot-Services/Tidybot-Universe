// 11-20: a native success on the run's own scene is only "Solved" when the 2 extra scenes also passed.
const test = require('node:test'), assert = require('node:assert/strict');
const model = require('../ui/lite_model.js');
function run(cross, native = true) {
  const v = {version: 1, version_id: 'v0001', execution_id: 'e000001', native_success: native, agree: true, ...(cross ? {agent: {cross_seed: cross}} : {})};   // the compat row nests it under agent
  return model.build({view: {experiment_id: 'x', key: 'k', state: 'running', dev_v2_compat: {versions: [v]}, agent: {tries: [{number: 1, execution_id: 'e000001', submitted: true}], timeline: []}}, exp: {selection: {}}, now: 1e9}).attempts[0];
}
test('no cross-seed record: unchanged', () => {
  const a = run(null);
  assert.equal(a.solved, true); assert.equal(a.cross, '');
});
test('3 of 3 is solved and says so', () => {
  const a = run({state: 'solved', extra: 2, passed: 2, failed: 0});
  assert.equal(a.solved, true); assert.match(a.cross, /2 of 2 passed/);
});
test('1 of 2: solved on its own scene, amber partial tag with its own k/3', () => {
  const a = run({state: 'failed', extra: 2, passed: 1, failed: 1, required: 3, failures: ['a robot step was rejected, at step 2 (move_to_pose)']});
  assert.equal(a.solved, true); assert.equal(a.partial, true); assert.equal(a.headline, '2/3');
  assert.match(a.cross, /1 of 2 passed\./);
});
test('unverified is solved but says it could not be checked', () => {
  const a = run({state: 'unverified', extra: 2, passed: 0, failed: 0});
  assert.equal(a.solved, true); assert.match(a.cross, /not verified/);
});
test('the line never carries a seed number', () => {
  assert.doesNotMatch(run({state: 'failed', extra: 2, passed: 0, failed: 2}).cross, /10\d|seed/i);
});
test('full-v2 remote summary shows each scene failure and Eval verdict', () => {
  const a=run({state:'failed',extra:2,passed:1,failed:1,scenes:[
    {scene:1,native:'passed',eval:'passed'},
    {scene:2,native:'failed',failed_step:3,operation:'move_delta',reason:'The base move was rejected: its path is blocked.',eval:'failed',eval_reason:'Base route blocked.',eval_rule:'none'},
    {scene:3,native:'passed',eval:'passed'}]});
  assert.match(a.cross,/Scene 2: failed at step 3 \(move_delta\)/);
  assert.match(a.cross,/Eval: failed \(no success condition\)/);
  assert.match(a.cross,/Scene 3: passed/);
});
test('the row itself may carry it too', () => {
  const v = {version: 1, version_id: 'v0001', execution_id: 'e000001', native_success: true, agree: true, cross_seed: {state: 'failed', extra: 2, passed: 0, failed: 2}};
  const a = model.build({view: {experiment_id: 'x', key: 'k', state: 'running', dev_v2_compat: {versions: [v]}, agent: {tries: [{number: 1, execution_id: 'e000001', submitted: true}], timeline: []}}, exp: {selection: {}}, now: 1e9}).attempts[0];
  assert.equal(a.solved, true); assert.equal(a.headline, '1/3');
});
test('test phase: solved with failed extras shows the count and the threshold, stays solved', () => {
  const a = run({state: 'solved', extra: 2, passed: 0, failed: 2, required: 1});
  assert.equal(a.solved, true); assert.equal(a.headline, 'solved'); assert.equal(a.partial, false);
  assert.match(a.cross, /0 of 2 passed \(needs 1 of 3\)/);
});
test('run status says solved with the best k/3 once a first success exists, whatever ended the run', () => {
  const status = (fs, best, state, reason) => model.build({view: {experiment_id: 'x', key: 'k', state, reason, first_success: fs, best_scene: best, dev_v2_compat: {versions: []}, agent: {tries: [], timeline: []}}, exp: {selection: {}, state, reason}, now: 1e9}).status;
  const s = status({version_id: 'v0005'}, {passed_of: 2, total: 3, version_id: 'v0009'}, 'failed', 'budget_exhausted');
  assert.equal(s.label, 'Solved · best 2/3 scenes'); assert.equal(s.ended, true);
  assert.equal(status({version_id: 'v0005'}, null, 'running', null).label, 'Solved');
  assert.notEqual(status(null, null, 'failed', 'budget_exhausted').label, 'Solved');
});
