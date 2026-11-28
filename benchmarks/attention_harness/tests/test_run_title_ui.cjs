// The run page title: the status chip always, and New run (the page's call to action) always — hero once ended, quiet outlined while live (11-18 redesign).
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../ui/live.js'), 'utf8');
const start = source.indexOf('  function operatorTitle(snapshot) {');
const block = source.slice(start, source.indexOf('\n  }\n', start) + 4);
const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');

// Globals operatorTitle reads besides its arguments (11-18: New run, ⋯ menu, dev-test tag).
const shell = {
  esc, isTerminal: s => Boolean(s.ended), DEBUG_VIEW: false, root: {dataset: {}}, runAgainButton: () => '', continueButton: () => '', forkIcon: () => '',
  launchButton: (s, hero) => `<button class="ab-button-primary${hero ? ' op-new-run' : ''}" type="button" data-open-launch>New run</button>`,
  recordStatus: () => '', outcomeKind: () => '', fixtureSceneNotice: () => '',
  recordIsActive: () => false, treeEndWhy: () => '', devEndSummary: () => ({title: ''}),   // 11-27: the end reason beside the status
};

function title(ended) {
  const record = {development: true, session_id: 'v2-k', created_at: 1};
  return vm.runInNewContext(block + '\noperatorTitle(snapshot)', {
    ...shell, snapshot: {run: {seed: 102, policy_id: 'autonomous'}, ended}, selectedDev: 'v2-k', selectedRun: null,
    navigationRecords: () => [record], taskTitle: () => 'Pick Place: Counter → Sink', taskDisplayName: () => 'Pick Place: Counter → Sink', policyTitle: () => 'Autonomous',
    relativeTime: () => '23 h ago', recordStatus: () => 'Needs review',
  });
}

test('an ended run puts New run in the page title, next to its status', () => {
  const html = title(true);
  // 11-18: the eyebrow line (Run · time · policy · seed) was removed from the title.
  assert.doesNotMatch(html, /Run · 23 h ago|Scene seed 102/);
  assert.match(html, /Pick Place <em>Counter → Sink<\/em>/);
  assert.match(html, /class="op-title-actions"><span class="op-title-status" data-outcome="">Needs review<\/span><button class="ab-button-primary op-new-run"[^>]*data-open-launch>New run/);
});

// 11-18: New run is always in the title; while the run is live it is the quiet outlined form.
test('a running run keeps New run quiet in the title', () => {
  const html = title(false);
  assert.match(html, /<span class="op-title-status" data-outcome="">Needs review<\/span><button class="ab-button-primary op-new-run op-new-run-quiet"[^>]*data-open-launch>New run/);
  assert.doesNotMatch(title(true), /op-new-run-quiet/);
});

test('attention summary removes stale title chips and keeps Human cost at the top of Details', () => {
  const start = source.indexOf('  function placeAttnSummary(){');
  const summary = source.slice(start, source.indexOf('\n  }\n', start) + 4);
  const metrics = [['all', '3', 'All help'], ['human', '1606.4 s', 'Human time'], ['auto', '1', 'AI replies'], ['cost', '$0.04', 'AI cost']];
  let cards = metrics.map(([key, value, name]) => ({
    dataset: {attnFilter: key}, title: `Recorded ${name}`,
    querySelector: selector => ({textContent: selector === 'b' ? value : name}),
  }));
  let chips = [{remove() { chips = []; }}], box = null, prepends = 0;
  const body = {
    querySelector: selector => { assert.equal(selector, ':scope>.op-attn-costbox'); return box; },
    prepend: element => { box = element; prepends++; },
  };
  const place = vm.runInNewContext(summary + '\nplaceAttnSummary', {
    esc,
    view: {
      querySelectorAll: selector => {
        if (selector === '.op-page-title .op-title-actions .op-attn-chip') return chips;
        assert.equal(selector, '[data-b1] .op-attn-filters>.op-attn-filter'); return cards;
      },
      querySelector: selector => { assert.equal(selector, '[data-c2] .c2-details .op-run-details-body'); return body; },
    },
    document: {createElement: tag => { assert.equal(tag, 'div'); return {}; }},
  });
  place();
  assert.equal(chips.length, 0);
  assert.equal(box.className, 'op-attn-costbox');
  assert.match(box.innerHTML, /^<h5>Human cost<\/h5><dl>/);
  for (const [, value, name] of metrics) assert.ok(box.innerHTML.includes(`<dt>${name}</dt><dd><b>${value}</b>`));
  cards[1].querySelector = selector => ({textContent: selector === 'b' ? '0 s' : 'Human time'});
  place();
  assert.equal(prepends, 1, 'refresh updates the existing Human cost block');
  assert.match(box.innerHTML, /<dt>Human time<\/dt><dd><b>0 s<\/b>/);
  cards = [];
  chips = [{remove() { chips = []; }}];
  place();
  assert.equal(chips.length, 0, 'stale chips are removed even without attention cards');
  assert.doesNotMatch(fs.readFileSync(path.join(__dirname, '../ui/shell.css'), 'utf8'), /\.op-attn-chip/);
});

test('the title keeps to the task name; what a run cannot be compared with moves to Resources', () => {
  const notesStart = source.indexOf('  function operatorRunNotes(snapshot) {');
  const notes = source.slice(notesStart, source.indexOf('\n  }\n', notesStart) + 4);
  const config = {execution_settings: {profile: 'r3-20261025'}, dev_sdk_description: 'base enabled', dev_sdk_sha256: 'b'.repeat(64), scene_verification: 'fixture_contract_only'};
  const snapshot = {run: {seed: 101, policy_id: 'reactive_help'}, dev_session: {locked: {config}}};
  const html = vm.runInNewContext(block + '\noperatorTitle(snapshot)', {
    ...shell, snapshot, selectedDev: null, selectedRun: null, navigationRecords: () => [], taskTitle: () => 'Task', policyTitle: () => 'Reactive help', relativeTime: () => 'just now',
  });
  // 11-18: no eyebrow line; the title shows only the task name.
  assert.match(html, /<p><\/p><h1>Task<\/h1>/);
  assert.doesNotMatch(html, /SDK description|Scene verification|not compared|not comparable/);
  const scene = () => '<span data-scene-verification>Scene verification: fixture rules only · scene positions not verified · interactive · not compared</span>';
  const moved = vm.runInNewContext(notes + '\noperatorRunNotes(snapshot)', {esc, snapshot, fixtureSceneNotice: scene});
  for (const text of [/Execution settings r3 · not comparable with earlier runs/, /SDK description: base enabled/, /title="b{64}"/, /scene positions not verified · interactive · not compared/]) assert.match(moved, text);
  assert.equal(vm.runInNewContext(notes + '\noperatorRunNotes(snapshot)', {esc, snapshot: {run: {}}, fixtureSceneNotice: () => ''}), '');
  assert.match(source, /<\/div>\$\{operatorRunNotes\(snapshot\)\}<div class="op-budget-foot">/);
});

test('host drift and differing hosts are visible on the run page', () => {
  const html=vm.runInNewContext(block+'\noperatorTitle(snapshot)',{
    ...shell,snapshot:{run:{run_id:'run-1'},dev_v2:{jobs:[{receipt:{host_drift:[{path:'/lib/libc.so.6',expected:'old',actual:'new'}],host_fingerprint_sha256:'a'}},{receipt:{host_fingerprint_sha256:'b'}}]}},
    selectedDev:null,selectedRun:null,navigationRecords:()=>[],taskTitle:()=>'Task',policyTitle:()=>'',
    relativeTime:()=>'',
  });
  assert.match(html,/host libs changed since lock built: \/lib\/libc.so.6: old -> new/);
  assert.match(html,/host differs/);
});

test('between practices an Agent run keeps its black stage with the last frame and what the AI is doing', () => {
  const start = source.indexOf('  function operatorHeldStage(');
  const held = source.slice(source.indexOf('  function isFrankaSession('), source.indexOf('  function newRunProfiles(')) + source.slice(start, source.indexOf('\n  }\n', start) + 4);
  const stage = (snapshot, frame = null, attempts = [{attempt_id: 'a', try_number: 2}]) => vm.runInNewContext(held + '\noperatorHeldStage(snapshot,attempts,"model",{short:"Model working",text:"The robot is not executing it."})', {
    esc, snapshot, attempts, heldFrame: () => frame, attemptName: a => `Practice ${a.try_number}`,
  });
  const base = {run: {run_id: 'r'}, station: {}, traces: {}};
  const empty = stage(base, null, []);
  assert.match(empty, /class="op-stage" data-op-held data-lifecycle="model"/);
  assert.match(empty, /The AI is writing its next step/);
  assert.doesNotMatch(empty, /<img|<video|Last frame/);
  const live = stage(base, {url: 'blob:x', transform: ''});
  assert.match(live, /<img data-held-frame[^>]*src="blob:x"/);
  assert.match(live, /Last frame · Practice 2/);
  const reopened = stage({...base, traces: {t: {attempt_id: 'a', evidence: [{kind: 'advisor_replay', media_url: '/m.mp4', mime_type: 'video/mp4'}]}}});
  assert.match(reopened, /<video data-held-video[^>]*src="\/m.mp4"/);
  const review = vm.runInNewContext(held + '\noperatorHeldStage(snapshot,[],"eval",null)', {esc, snapshot: base, heldFrame: () => null, attemptName: String});
  assert.match(review, /The Eval agent is reviewing the last practice<\/b><p>The robot is not moving\.<\/p>/);
});

test('a redraw changes nothing the eye can catch', () => {
  const css = fs.readFileSync(path.join(__dirname, '../ui/shell.css'), 'utf8');
  assert.match(css, /\.view\[data-settled\]>\.panel\{animation:none\}/);
  assert.match(source, /if\(previousRun\)view\.setAttribute\('data-settled',''\)/);
  // The running clock is the one thing that may change without a redraw, and only an action's forced redraw skips the check.
  assert.match(source, /snapshot\.agent && lastRendered && previousRun === run\.run_id && drawn === lastDrawn/);
  const clock = /(<em data-count-to=")[\d.]+(" data-count-seconds="1">)([^<]*)(<\/em>)/g;
  assert.equal('<em data-count-to="12.5" data-count-seconds="1">0:12</em>'.replace(clock, '$1$2$4'), '<em data-count-to="" data-count-seconds="1"></em>');
});
