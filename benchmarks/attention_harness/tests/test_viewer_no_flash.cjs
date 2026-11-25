// 11-24 (user): picking another try or attempt flashed the viewer black. The replay <video> and the 3D <iframe> on screen
// are kept; only their source changes.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../ui/live.js'), 'utf8');
const viewer = fs.readFileSync(require.resolve('../ui/free_view.html'), 'utf8');
const cell = '/api/dev-v2/experiments/devexp-' + 'a'.repeat(24) + '/cells/' + 'b'.repeat(64) + '/agent/files/free-view';
function fn(name, next) {
  const start = source.indexOf(`function ${name}(`), end = source.indexOf(next, start);
  assert.ok(start >= 0 && end > start, name);
  const ctx = vm.createContext({location: {origin: 'https://hail.test'}, document: {createElement: () => ({getContext: () => null})}});
  vm.runInContext(source.slice(start, end), ctx);
  return ctx[name];
}
function el(attrs, connected) {
  const a = new Map(Object.entries(attrs)), listeners = [];
  const node = {
    isConnected: connected, readyState: 0, dataset: {}, listeners, loads: 0, replacedBy: null,
    getAttributeNames: () => [...a.keys()], getAttribute: k => a.get(k) ?? null, hasAttribute: k => a.has(k),
    setAttribute: (k, v) => a.set(k, String(v)), removeAttribute: k => a.delete(k),
    pause() {}, load() { node.loads++; }, addEventListener: (...x) => listeners.push(x), removeEventListener() {},
    replaceWith(other) { node.replacedBy = other; node.isConnected = false; other.isConnected = true; },
  };
  return node;
}

test('selecting another try keeps the same <video> and only changes its source', () => {
  const swap = fn('swapReplayVideo', 'function stageReady(');
  const old = el({'data-history-replay': '', 'data-replay-key': '["r","a1"]', src: '/r/a1.mp4', controls: ''}, false);
  const fresh = el({'data-history-replay': '', 'data-replay-key': '["r","a2"]', src: '/r/a2.mp4', controls: '', 'aria-label': 'Try 2'}, true);
  assert.equal(swap(fresh, [old]), old);
  assert.equal(fresh.replacedBy, old, 'the new markup is replaced by the element already on screen');
  assert.equal(old.isConnected, true);
  assert.equal(old.getAttribute('src'), '/r/a2.mp4');
  assert.equal(old.getAttribute('data-replay-key'), '["r","a2"]');
  assert.equal(old.getAttribute('aria-label'), 'Try 2');
  assert.equal(old.loads, 1);
  assert.equal(old.dataset.replaySwapping, '1', 'the stage stays ready (no LOADING cover) until the new video has data');
  assert.equal(swap(el({src: '/x.mp4'}, true), [old]), null, 'an element already reused is not taken twice');
});

test('selecting another try keeps the same 3D <iframe> and tells it to load the new bundle', () => {
  const swap = fn('swapInlineFreeView', 'function openInlineFreeView(');
  const sent = [], frame = {contentWindow: {postMessage: (m, o) => sent.push([m, o])}};
  const state = {base: `${cell}/e000001`, frame};
  assert.equal(swap(state, `${cell}/e000002`, 'Try 2', 'Task'), true);
  assert.equal(state.frame, frame);
  assert.equal(state.base, `${cell}/e000002`);
  assert.deepEqual(JSON.parse(JSON.stringify(sent)), [[{source: 'attentionbench-run-page', type: 'load', data: `${cell}/e000002`, attempt: 'Try 2', title: 'Task'}, 'https://hail.test']]);
  assert.equal(swap(state, `${cell}/e000002`, 'Try 2', 'Task'), false, 'same bundle: nothing sent');
});

test('the page wires both swaps in, and the 3D page swaps bundles in place', () => {
  assert.match(source, /if \(!previous\) \{ if \(video\.hasAttribute\('data-history-replay'\)\) swapReplayVideo\(video, replaySlots\); return; \}/);
  assert.match(source, /if\(inlineFree&&inlineFree\.base!==base\)swapInlineFreeView\(inlineFree,base,/);
  assert.match(viewer, /e\.data\.source !== 'attentionbench-run-page'/);
  assert.match(viewer, /history\.replaceState\(null, '', url\);[\s\S]*load\(true\)/);
  assert.match(viewer, /if \(swap\) \{ scene = null;/, 'the old picture stays until the new buffers are in');
});
