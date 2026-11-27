// 11-23 (user): a replayed try opens on 3D by default. 11-26 (owner): a running try opens on its live 3D too.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../ui/live.js'), 'utf8');
const viewer = fs.readFileSync(require.resolve('../ui/free_view.html'), 'utf8');
const cell = '/api/dev-v2/experiments/devexp-' + 'a'.repeat(24) + '/cells/' + 'b'.repeat(64) + '/agent/files/free-view';
function pick(bases, state = {}) {
  const start = source.indexOf('function defaultFreeViewBase(');
  const end = source.indexOf('function openDefaultFreeView(', start);
  assert.ok(start >= 0 && end > start);
  const ctx = vm.createContext({});
  vm.runInContext(source.slice(start, end), ctx);
  return ctx.defaultFreeViewBase(bases, {auto: true, chosen: false, open: false, failed: new Set(), ...state});
}

test('a replayed try opens on its 3D view', () => {
  assert.equal(pick([`${cell}/e000003`]), `${cell}/e000003`);
  assert.equal(pick([`${cell}/v0001/scene-2`]), `${cell}/v0001/scene-2`);
});
test('11-26 (owner): a try that is running opens on its live 3D view too', () => {
  assert.equal(pick([`${cell}/live`]), `${cell}/live`);
  assert.equal(pick([`${cell}/live`], {chosen: true}), null);  // a camera picked by hand still wins
  assert.equal(pick([`${cell}/live`], {auto: false}), null);   // and a 3D box closed by hand stays closed
});
test('no 3D button (no bundle, old run) means no default and no error', () => {
  assert.equal(pick([]), null);
});
test('a camera picked by hand, an open 3D view, or a 3D box closed by hand keeps today\'s behaviour', () => {
  assert.equal(pick([`${cell}/e000003`], {chosen: true}), null);
  assert.equal(pick([`${cell}/e000003`], {open: true}), null);
  assert.equal(pick([`${cell}/e000003`], {auto: false}), null);
});
test('a replay whose 3D failed to load falls back to Overview and is not retried', () => {
  assert.equal(pick([`${cell}/e000003`], {failed: new Set([`${cell}/e000003`])}), null);
  assert.equal(pick([`${cell}/e000003`, `${cell}/e000004`], {failed: new Set([`${cell}/e000003`])}), `${cell}/e000004`);
});
test('the run page applies the default after each render and handles close / failed from the viewer', () => {
  assert.match(source, /step\('keepInlineFreeView',\(\)=>keepInlineFreeView\(\)\);\s*step\('openDefaultFreeView',\(\)=>openDefaultFreeView\(snapshot\)\);/);
  assert.match(source, /type==='close'\)\{replay3dAuto=false;closeInlineFreeView\(\)/);
  assert.match(source, /type==='failed'&&inlineFree\?\.frame===frame&&inlineFree\.auto\)\{free3dFailed\.add\(base\)/);
});
test('the viewer reports a failed load to the page, except live (which waits and retries)', () => {
  assert.match(viewer, /const fail = msg => \{ if \(!\/\\\/live\$\/\.test\(new URLSearchParams\(location\.search\)\.get\('data'\) \|\| ''\)\) tellParent\('failed'\);/);
});
