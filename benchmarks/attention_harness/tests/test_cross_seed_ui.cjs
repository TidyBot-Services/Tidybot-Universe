// 11-20: a native success on the run's own scene is only "Solved" when the 2 extra scenes also passed.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const model = require('../ui/lite_model.js');
const chatWindow = {LiteModel: model};
vm.runInNewContext(fs.readFileSync(require.resolve('../ui/chat02.js'), 'utf8'), {window: chatWindow});
const liveSource = fs.readFileSync(require.resolve('../ui/live.js'),'utf8');
function liveFunction(name,next,context={}) {
  const start=liveSource.indexOf(`function ${name}(`),end=liveSource.indexOf(`function ${next}(`,start);
  assert.ok(start>=0 && end>start);
  return vm.runInNewContext(`(()=>{${liveSource.slice(start,end)};return ${name}})()`,context);
}
function run(cross, native = true) {
  const v = {version: 1, version_id: 'v0001', execution_id: 'e000001', native_success: native, agree: true, ...(cross ? {agent: {cross_seed: cross}} : {})};   // the compat row nests it under agent
  return model.build({view: {experiment_id: 'x', key: 'k', state: 'running', dev_v2_compat: {versions: [v]}, agent: {tries: [{number: 1, execution_id: 'e000001', submitted: true}], timeline: []}}, exp: {selection: {}}, now: 1e9}).attempts[0];
}
function helpRun(timeline, help_intervals = []) {
  return model.build({view: {experiment_id: 'x', key: 'k', state: 'running', agent: {tries: [], timeline},
    dev_v2_compat: {help_intervals}}, exp: {selection: {human_reply_seconds: 120}}, now: 1e9});
}
const helpInterval = (execution_id, question, content, provider = 'advisor', delivered = true) => ({
  execution_id, request_view: {items: [{label: 'Question', value: question}]},
  help_content: {delivered, status: 'delivered', provider, content}
});
const timeoutHelp = (at, question, seconds = 120) => ({kind: 'help', op: 'ask_help', status: 'completed', at, question,
  result: {status: 'help_error', error_class: 'TimeoutError', message: `collaborator_timeout after ${seconds}.0 s`}});
test('rejected empty help results do not create or number a conversation exchange', () => {
  const completed = {kind: 'help', op: 'ask_help', status: 'completed', at: 100, execution_id: 'e000004',
    result: {delivered: true, provider: 'human', content: 'Open the gripper before approaching.'}};
  const m = helpRun([
    {kind: 'help', op: 'ask_help', status: 'rejected', result: {}, error: 'busy', at: null}, completed
  ]);
  assert.equal(m.helps.length, 1);
  assert.equal(m.helps[0].hintNo, 1);
  assert.equal(m.helps[0].content, completed.result.content);
  assert.deepEqual(m.helps, helpRun([completed]).helps);
  assert.equal(m.humanHints.length, 1);
  assert.equal(m.advisorHelps.length, 0);
  const html = chatWindow.Chat02.feed(m, {});
  assert.equal((html.match(/data-feed-help=/g) || []).length, 1);
  assert.match(html, /Help #1 · the robot asks/);
  assert.match(html, /You · hint 1/);
  assert.match(html, /Open the gripper before approaching\./);
  assert.doesNotMatch(html, /Help #2|Answered, but no text was recorded\./);
});
test('completed help results retain human, assisted, advisor and help_error exchanges', () => {
  const results = [
    {delivered: true, provider: 'human', content: 'Human hint.'},
    {delivered: true, provider: 'human_assisted', content: 'Assisted hint.'},
    {delivered: true, provider: 'advisor', content: 'Advisor hint.'},
    {status: 'help_error', error_class: 'TimeoutError'}
  ];
  const m = helpRun(results.map((result, i) => ({kind: 'help', status: 'completed', at: 100 + i, result})));
  assert.deepEqual(m.helps.map(h => [h.at, h.human, h.hintNo, h.content, h.failed]), [
    [100, true, 1, 'Human hint.', false], [101, true, 2, 'Assisted hint.', false],
    [102, false, null, 'Advisor hint.', false], [103, false, null, '', true]
  ]);
  assert.equal(m.humanHints.length, 2);
  assert.equal(m.advisorHelps.length, 2);
  const html = chatWindow.Chat02.feed(m, {});
  assert.equal((html.match(/data-feed-help=/g) || []).length, 4);
  assert.match(html, /Human hint\./);
  assert.match(html, /Assisted hint\./);
  assert.match(html, /Advisor hint\./);
  assert.match(html, /Help #4: no answer arrived\./);
});
test('journal-only asks recover late Advisor answers around a refused call, in time order', () => {
  const first = timeoutHelp(100, 'My left-arm approach needs help within 9600 control steps?');
  const refused = {kind: 'help', op: 'ask_help', status: 'completed', at: 200,
    question: 'How should I align a left-arm pinch?', result: {status: 'not_eligible', reason: 'not_eligible'}};
  const last = timeoutHelp(300, 'The upper-arc grasp now confirms contact?');
  const m = helpRun([last, first, refused], [
    helpInterval('e000003', '  My left-arm approach\n needs help within 9600 control steps?  ', 'Back off and observe the left wrist.'),
    helpInterval('e000006', last.question, 'Raise the wrist before lifting.')
  ]);
  assert.deepEqual(m.helps.map(h => [h.at, h.refused, h.late, h.failed]), [
    [100, false, true, false], [200, true, false, false], [300, false, true, false]
  ]);
  assert.equal(m.advisorHelps.length, 2);
  assert.equal(m.humanHints.length, 0);
  const html = chatWindow.Chat02.feed(m, {});
  assert.equal((html.match(/data-feed-help=/g) || []).length, 3);
  assert.match(html, /Help #1 · the robot asks/);
  assert.match(html, /Help #2: the request was not accepted \(not eligible\)\. The robot carried on\./);
  assert.match(html, /Help #3 · the robot asks/);
  for (const question of [first.question, refused.question, last.question]) assert.ok(html.includes(question));
  assert.match(html, /Back off and observe the left wrist\./);
  assert.match(html, /Raise the wrist before lifting\./);
  assert.equal((html.match(/the robot&#39;s call timed out at 120 s; the AI advisor answered afterwards/g) || []).length, 2);
  assert.doesNotMatch(html, /no answer arrived|not recorded|you did not reply within/);
  // 11-29 (owner): one conversation in time order again, oldest at the top.
  assert.ok(html.indexOf('Help #1') < html.indexOf('Help #2') && html.indexOf('Help #2') < html.indexOf('Help #3'));
});
test('refusals use system notes, plain reasons, escaped questions, and no answered-help counts', () => {
  const results = [{status: 'not_eligible'}, {status: 'busy', reason: 'another_help_is_active', provider: 'human'},
    {status: 'policy_denied', reason: '<policy> & budget'}];
  const m = helpRun(results.map((result, i) => ({kind: 'help', at: 100 + i, question: '<Where> & why?', result})));
  assert.ok(m.helps.every(h => h.refused && h.hintNo === null));
  assert.equal(m.humanHints.length, 0);
  assert.equal(m.advisorHelps.length, 0);
  const html = chatWindow.Chat02.feed(m, {});
  assert.equal((html.match(/the request was not accepted/g) || []).length, 3);
  assert.match(html, /\(another help is active\)/);
  assert.match(html, /\(&lt;policy&gt; &amp; budget\)/);
  assert.match(html, /&lt;Where&gt; &amp; why\?/);
  assert.doesNotMatch(html, /AI advisor|You · hint|c2-bubble|not recorded/);
});
test('timeouts without a matching delivered answer retain their question and no-answer note', () => {
  const question = 'Where is the handle at (1, 2, 3)?';
  const m = helpRun([timeoutHelp(100, question)], [
    helpInterval('e000001', question, 'Undelivered answer.', 'advisor', false),
    helpInterval('e000002', question, ''),
    helpInterval('e000003', 'Where is the handle at (4, 5, 6)?', 'Different question.')
  ]);
  assert.equal(m.helps[0].failed, true);
  assert.equal(m.helps[0].late, false);
  const html = chatWindow.Chat02.feed(m, {});
  assert.match(html, /Help #1: no answer arrived\./);
  assert.match(html, /Where is the handle/);
  assert.doesNotMatch(html, /Undelivered answer|Different question|c2-bubble|not recorded/);
});
test('late human and assisted replies use their provider and the call timeout, with hint numbers in time order', () => {
  for (const provider of ['human', 'human_assisted']) {
    const m = helpRun([timeoutHelp(200, 'Second question?', 45), timeoutHelp(100, 'First question?', 30)], [
      helpInterval('e000001', 'First question?', 'First human answer.', provider),
      helpInterval('e000002', 'Second question?', 'Second human answer.', provider)
    ]);
    assert.deepEqual(m.humanHints.map(h => h.hintNo), [1, 2]);
    assert.equal(m.advisorHelps.length, 0);
    const html = chatWindow.Chat02.feed(m, {});
    assert.match(html, /You · hint 1/);
    assert.match(html, /You · hint 2/);
    assert.match(html, /timed out at 30 s; you answered afterwards/);
    assert.match(html, /timed out at 45 s; you answered afterwards/);
    assert.match(html, /First human answer\./);
    assert.doesNotMatch(html, /AI advisor|120 s|no answer arrived/);
  }
});
test('question fallback supports old execution-linked data and only truly missing text gets placeholders', () => {
  const result = {status: 'delivered', provider: 'advisor', content: 'Recorded answer.'};
  const m = helpRun([
    {kind: 'help', at: 100, question: 'Journal question?', execution_id: 'e000001', result},
    {kind: 'help', at: 200, execution_id: 'e000001', result},
    {kind: 'help', at: 300, result: {status: 'completed', provider: 'advisor'}},
    {kind: 'help', at: 400, result: {status: 'unavailable', content: 'Still a recorded answer.'}}
  ], [helpInterval('e000001', 'Legacy interval question?', 'Interval answer.')]);
  assert.deepEqual(m.helps.map(h => h.question), ['Journal question?', 'Legacy interval question?', '', '']);
  assert.equal(m.helps[3].refused, false);
  const html = chatWindow.Chat02.feed(m, {});
  assert.match(html, /Journal question\?/);
  assert.match(html, /Legacy interval question\?/);
  assert.equal((html.match(/The question text was not recorded\./g) || []).length, 2);
  assert.equal((html.match(/Answered, but no text was recorded\./g) || []).length, 1);
  assert.match(html, /Still a recorded answer\./);
  const missing = helpRun([timeoutHelp(100, '')], [helpInterval('e000009', '', 'Unrelated answer.')]);
  assert.equal(missing.helps[0].late, false);
});
test('no cross-seed record: unchanged', () => {
  const a = run(null);
  assert.equal(a.solved, true); assert.equal(a.cross, '');
});
test('v3 attempt uses native k of 3 even when scene 1 passed', () => {
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:true,scenes_passed:2,scenes_total:3,scenes_verdict:'failed'};
  const a=model.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[],cross_seed:{visibility:'scenes-v3'}}},exp:{selection:{}},now:1e9}).attempts[0];
  assert.equal(a.solved,false);assert.equal(a.partial,true);assert.equal(a.headline,'2/3');
  assert.match(a.cross,/2 of 3 scenes passed/);
});
test('v3 zero passes is failed and three passes is solved', () => {
  const attempt=k=>{
    const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:true,scenes_passed:k,scenes_total:3};
    return model.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[]}},exp:{selection:{}},now:1e9}).attempts[0];
  };
  assert.equal(attempt(0).solved,false);assert.equal(attempt(0).partial,false);
  assert.equal(attempt(3).solved,true);assert.equal(attempt(3).partial,false);
});
test('conversation own-scene chip uses scene 1 native result, including unknown and legacy results', () => {
  for (const submissionBased of [false, true]) for (const nested of [false, true]) {
    for (const [native, v3, tone, mark] of [
      ['failed', true, 'fail', ' ✕'], ['passed', true, 'ok', ' ✓'],
      ['unverified', true, 'neutral', ''], [undefined, true, 'neutral', ''],
      [undefined, false, 'ok', ' ✓']
    ]) {
      const cross = {scenes: native === undefined ? [] : [{scene: 1, native, eval: native === 'passed' ? 'failed' : 'passed'}]};
      const v = {version: 1, version_id: 'v0001', execution_id: 'e000001', native_success: true,
        ...(v3 ? {scenes_total: 3, scenes_passed: native === 'passed' ? 1 : 0} : {}),
        ...(nested ? {agent: {cross_seed: cross}} : {cross_seed: cross}),
        // Force the submission-based path as well as the usual version-based model.
        ...(submissionBased ? {before_attempt: {trials: [{}]}} : {})};
      const m = model.build({view: {experiment_id: 'x', key: 'k', state: 'running',
        dev_v2_compat: {versions: [v]}, agent: {tries: [{number: 1, execution_id: 'e000001', submitted: true}], timeline: []}},
        exp: {selection: {}}, now: 1e9});
      const html = chatWindow.Chat02.feed(m, {ownSeed: 102, sceneIds: new Map([[1, [
        {id: 's2', of: 'a1', seed: 118, ok: false}, {id: 's3', of: 'a1', seed: 124, ok: false}
      ]]])});
      const where = `native=${native}, v3=${v3}, nested=${nested}, submissionBased=${submissionBased}`;
      if (native === undefined) {
        // No per-scene record: the scene chips as before.
        assert.ok(html.includes(`data-c2-scene="a1" data-of="a1" data-tone="${tone}">seed 102${mark}</button>`), where);
        assert.match(html, /seed 118 ✕<\/button>/);
        assert.match(html, /seed 124 ✕<\/button>/);
      } else {
        // 11-29 (owner): one short line per scene; scene 1 follows its native result, ▶ opens that scene.
        const line = {fail: '<i aria-hidden="true">✗</i>', ok: '<i aria-hidden="true">✓</i> passed', neutral: '– not checked'}[tone];
        assert.ok(html.includes(`<li data-tone="${tone === 'neutral' ? 'off' : tone}"><span class="c2-scn-line"><b>Scene 1</b> <small>seed 102</small> ${line}`), where);
        assert.match(html, /data-c2-scene="a1" aria-label="Watch scene 1"/);
        assert.match(html, /<b>Scene 2<\/b> <small>seed 118<\/small> <i aria-hidden="true">✗<\/i> didn&#39;t finish the task<\/span><button type="button" class="c2-hplay" data-of="a1" data-label="seed 118" data-c2-scene="s2"/);
        assert.match(html, /<b>Scene 3<\/b> <small>seed 124<\/small> <i aria-hidden="true">✗<\/i>/);
      }
    }
  }
});
test('v3 run status is unsolved at best 2 of 3', () => {
  const status=model.build({view:{experiment_id:'x',key:'k',state:'failed',best_scene:{passed_of:2,total:3},dev_v2_compat:{versions:[]},agent:{tries:[],timeline:[],cross_seed:{visibility:'scenes-v3'}}},exp:{selection:{}},now:1e9}).status;
  assert.equal(status.label,'Not solved · best 2/3 scenes');
  const solvedWord=liveFunction('solvedWord','recordStatus');
  assert.equal(solvedWord({scenes_v3:true,best_scene:{passed_of:2,total:3}}),'Not solved · best 2/3 scenes');
  assert.equal(solvedWord({scenes_v3:true,best_scene:{passed_of:2,total:3},pending_seed_drawn:true}),'Not solved · best 2/3 scenes · drew a pending seed');
  const flowShort=liveFunction('flowShort','agentStoryReason');
  assert.equal(flowShort({dev_session:{versions:[{version:1,native_success:true,scenes_passed:2,scenes_total:3}]}},1),'2/3');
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
test('tier labels use run flags and never expose tier lists to Dev', () => {
  const pending=run({state:'solved',extra:2,passed:2,failed:0,pending_seed_drawn:true});
  assert.match(pending.cross,/drew a pending seed/);
  const unknown=run({state:'solved',extra:2,passed:2,failed:0,tiers_unknown:true});
  assert.match(unknown.cross,/seed tier unknown|tier unknown/);
  const status=(marks)=>model.build({view:{experiment_id:'x',key:'k',state:'running',first_success:{version_id:'v0001'},
    best_scene:{passed_of:2,total:3},dev_v2_compat:{versions:[]},agent:{tries:[],timeline:[]},...marks},
    exp:{selection:{}},now:1e9}).status.label;
  assert.match(status({pending_seed_drawn:true}),/drew a pending seed/);
  assert.match(status({tiers_unknown:true}),/seed tier unknown|tier unknown/);
});
test('lite scene rows use operator tier projection', () => {
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:true,cross_seed:{state:'solved',extra:2,passed:2,failed:0,
    scenes:[{scene:1,native:'passed'},{scene:2,native:'passed',eval:'passed'},{scene:3,native:'passed',eval:'passed'}]}};
  const a=model.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{
    tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[],scenes:{v0001:[{number:1,tier:'feasible'},{number:2,tier:'pending'}]}}},
    exp:{selection:{}},now:1e9}).attempts[0];
  assert.match(a.cross,/Scene 2 \(feasible\)/);
  assert.match(a.cross,/Scene 3 \(pending\)/);
});
test('lite chat text drops raw coordinates and rounds metres (user 11-22)', () => {
  const reason='The final object center, (0.535331, -2.396735, 0.958054) m, is outside the sink. The right gripper is only 0.120573 m away, at [region] m from the object.';
  const v={version:1,version_id:'v0001',execution_id:'e000001',native_success:true,cross_seed:{state:'failed',extra:2,passed:0,failed:2,
    scenes:[{scene:1,native:'passed'},{scene:2,native:'failed',eval:'failed',eval_reason:reason},{scene:3,native:'failed',eval:'failed',eval_reason:reason}]}};
  const a=model.build({view:{experiment_id:'x',key:'k',state:'running',dev_v2_compat:{versions:[v]},agent:{
    tries:[{number:1,execution_id:'e000001',submitted:true}],timeline:[],scenes:{v0001:[{number:1,tier:'pending'},{number:2,tier:'pending'}]}}},
    exp:{selection:{}},now:1e9}).attempts[0];
  assert.doesNotMatch(a.cross,/0\.535331|-2\.396735|\[region\]|0\.120573/);
  assert.match(a.cross,/center is outside the sink/);
  assert.match(a.cross,/12 cm away/);
});
test('live page shows both run labels and private scene tiers', () => {
  const solvedWord=liveFunction('solvedWord','recordStatus');
  const base={first_success:{version_id:'v0001'},best_scene:{passed_of:2,total:3}};
  assert.match(solvedWord({...base,pending_seed_drawn:true}),/drew a pending seed/);
  assert.match(solvedWord({...base,tiers_unknown:true}),/seed tier unknown|tier unknown/);
  const strip=liveFunction('operatorSceneStrip','operatorAttemptPills',{esc:String,LiteModel:model});
  const snapshot={rawCell:{seed:101},agent:{cross_seed:{extra:2,required:3}},scene_attempts:[
    {scene_of:'a1',attempt_id:'a2',seed:104,tier:'feasible',status:'succeeded'},
    {scene_of:'a1',attempt_id:'a3',seed:105,tier:'pending',status:'failed'}]};
  const html=strip(snapshot,{attempt_id:'a1'},null);
  // 11-22 (user): the chip shows only the seed; the tier is in the hover title
  assert.match(html,/title="feasible">seed 104 ✓</);
  assert.match(html,/title="pending">seed 105 ✕</);
  assert.doesNotMatch(html,/seed 10[45] · /);
});
test('replay strip own-scene chip uses the same per-scene result for own and extra replay selection', () => {
  const strip=liveFunction('operatorSceneStrip','operatorAttemptPills',{esc:String,LiteModel:model});
  for (const [native, tone, mark] of [['failed','fail',' ✕'],['passed','ok',' ✓'],['unverified','neutral',''],[undefined,'neutral','']]) {
    const snapshot={rawCell:{seed:102},dev_session:{versions:[
      {version:1,scenes_total:3,cross_seed:{scenes:[{scene:1,native:'passed'}]}},
      {version:6,scenes_total:3,cross_seed:{scenes:native===undefined?[]:[{scene:1,native}]}}
    ]},scene_attempts:[{scene_of:'a6',attempt_id:'s2',index:5,seed:118,status:'failed'}]};
    for (const attempt of [{attempt_id:'a6',index:5},snapshot.scene_attempts[0]]) {
      const html=strip(snapshot,attempt,null);
      assert.ok(html.includes(`data-history-select="a6" data-tone="${tone}" aria-pressed="${!attempt.scene_of}">seed 102${mark}</button>`));
    }
  }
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
