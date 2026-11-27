// 11-23 (user): an ended live attempt turned the LIVE 3D box into that attempt's replay with "Back to live".
// 11-27 (owner: "这个界面希望他一直是live"): the live box stays live; it keeps the last frame and loads the next practice.
// replayAfterLive / waitForReplay remain for replay links that still carry ?from=…/live.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const html = fs.readFileSync(require.resolve('../ui/free_view.html'), 'utf8');
const cell = '/api/dev-v2/experiments/devexp-' + 'a'.repeat(24) + '/cells/' + 'b'.repeat(64) + '/agent/files/free-view';
function api(search, {liveAttempt = 'e000005', live = false} = {}) {
  const a = html.indexOf('const LIVE_BASE'), b = html.indexOf('async function liveTick(');
  const c = html.indexOf('const REPLAY_WAIT_TRIES'), d = html.indexOf('if (gl) load()');
  assert.ok(a > 0 && b > a && c > b && d > c);
  const moved = [], timers = [], text = {};
  const el = id => (text[id] ||= {textContent: '', hidden: false});
  const ctx = vm.createContext({URLSearchParams, location: {search, pathname: '/ui/free_view.html', replace: url => moved.push(url)},
    liveAttempt, live, $: el, setTimeout: (fn, ms) => timers.push([fn, ms])});
  vm.runInContext(html.slice(a, b) + html.slice(c, d) + '\nthis.api = {replayAfterLive, fromLiveParam, waitForReplay};', ctx);
  return {...ctx.api, moved, timers, text};
}
const live = cell + '/live';
const search = `?embed=1&inline=1&data=${encodeURIComponent(live)}&title=Open%20the%20drawer&attempt=`;

test('an ended live attempt becomes its own saved replay, keeping the page options, and remembers the way back', () => {
  const v = api(search);
  assert.equal(v.replayAfterLive(live), true);
  const q = new URLSearchParams(v.moved[0].split('?')[1]);
  assert.equal(q.get('data'), cell + '/e000005');
  assert.equal(q.get('from'), live);
  assert.equal(q.get('embed'), '1'); assert.equal(q.get('inline'), '1'); assert.equal(q.get('title'), 'Open the drawer');
});
test('without a known attempt, or on a replay base, nothing is switched (the old message stays as the fallback)', () => {
  assert.equal(api(search, {liveAttempt: ''}).replayAfterLive(live), false);
  assert.equal(api(search).replayAfterLive(cell + '/e000003'), false);
  assert.equal(api(search).replayAfterLive('/api/other/live'), false);
});
test('a replay reached from live loads quietly and retries until its bundle is built, then gives up with the normal error', () => {
  const from = `?embed=1&data=${encodeURIComponent(cell + '/e000005')}&from=${encodeURIComponent(live)}`;
  const v = api(from);
  assert.equal(v.fromLiveParam(), live);
  assert.equal(v.waitForReplay(), true);
  assert.equal(v.text.word.textContent, 'LOADING');
  assert.match(v.text.ltext.textContent, /Loading the replay/);
  assert.equal(v.timers.length, 1); v.timers[0][0]();
  assert.equal(new URLSearchParams(v.moved[0].split('?')[1]).get('retry'), '1');
  assert.equal(api(from + '&retry=60').waitForReplay(), false, 'after about three minutes the normal error shows');
  assert.equal(api(`?embed=1&data=${encodeURIComponent(cell + '/e000005')}`).waitForReplay(), false, 'a replay opened any other way fails at once as before');
  assert.equal(api(`?data=${encodeURIComponent(cell + '/e000005')}&from=${encodeURIComponent('/evil/live')}`).fromLiveParam(), '', 'only this site\'s live route is accepted');
});
test('11-27: the live box never turns into a replay; it waits on the last frame and reloads for the next practice', () => {
  const tick = html.slice(html.indexOf('async function liveTick('), html.indexOf('/* ---------- load'));
  assert.doesNotMatch(tick, /replayAfterLive\(/);
  assert.match(tick, /Practice ended · waiting for the next one/);
  assert.match(tick, /if \(st\) \{ location\.reload\(\); return; \}/);
  assert.match(tick, /wait = 1000;/);
  // Back to live only shows while the live view is following a running practice and the viewer scrolled back.
  assert.match(html, /\$\('golive'\)\.hidden = !live \|\| liveEnded \|\| liveFollow;/);
});
