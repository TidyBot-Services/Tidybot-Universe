/* Run page (trial version): turns the raw dev-v2 "view" of one run into the small model the page draws.
 * Pure functions, no DOM, no network: lite.js fetches, this file only reads. Tested by tests/test_run_lite_ui.cjs.
 * Everything here is derived from fields the existing 8769 API already returns; nothing is invented.
 */
(function (global) {
  'use strict';
  const TERMINAL = ['completed', 'failed', 'cancelled', 'condition_invalid', 'needs_review', 'stopped', 'budget_exhausted', 'not_started'];
  const VIEW_ORDER = [['advisor_replay.mp4', 'external', 'Main'], ['advisor_replay_side.mp4', 'side', 'Side'],
    ['advisor_replay_left_wrist.mp4', 'left_wrist', 'Left wrist'], ['advisor_replay_right_wrist.mp4', 'right_wrist', 'Right wrist'],
    ['advisor_replay_top.mp4', 'top', 'Top']];
  const TRIM_KEY = {external: 'overview'};
  const POLICY_TEXT = {
    reactive_help: 'Asks you after a failed submission.',
    agent_initiated_help: 'Decides for itself when to ask you.',
    shared_help: 'You can write to it anytime; it may also ask you.',
    autonomous: 'Works alone and never asks you.',
    full_trace_aware_attention_planner: 'A planner decides when to ask you.'
  };
  const REASONS = {
    native_success: ['Solved', 'The simulator\'s own success check passed.'],
    operator_cancel: ['Stopped by you', 'You stopped this run. Everything so far is saved.'],
    operator_paused: ['Paused', 'The run is paused and can be resumed.'],
    quota_stop: ['Stopped: model usage limit', 'The robot model reached the usage limit set for this run. Everything so far is saved; continue after the limit resets.'],
    quota_unavailable: ['Stopped: usage limit unreadable', 'The run stopped as a safety measure because the model usage limit could not be read. This is a service problem, not a problem with the task.'],
    fatal_error: ['Stopped on an error', 'The run hit an error it could not recover from.']
  };

  const num = v => (typeof v === 'number' && isFinite(v) ? v : null);
  // 11-22 (user: "chat里不需要出现 (0.535331, -2.396735, 0.958054) 这种坐标"): page text for people drops raw
  // coordinate tuples and rounds long metre values to centimetres. Dev and Eval files keep the exact numbers.
  const NUM = String.raw`-?\d+(?:\.\d+)?`;
  const TUPLE = new RegExp(String.raw`(?:\s+(?:at|of|near))?,?\s*[\(\[]\s*${NUM}(?:\s*,\s*${NUM}){1,3}\s*[\)\]](?:\s*m\b)?,?`, 'g');
  const humanize = t => t.replace(TUPLE, '').replace(/\s*(?:at\s+)?\[region\]\s*m\b/g, '')
    .replace(/(-?\d+\.\d{3,})\s*m\b/g, (_, n) => `${Math.round(Math.abs(Number(n)) * 100)} cm`)
    .replace(/\s+([,.;:])/g, '$1').replace(/,\s*,/g, ',').replace(/\(\s*\)/g, '');
  const clean = s => humanize(String(s == null ? '' : s).replace(/\s+/g, ' ')).replace(/\s+/g, ' ').trim();
  // Failure reasons in words a person understands; raw class names never reach the page.
  const WHY_TEXT = [[/^RecoverablePlanRejection\b/, 'The motion planner refused the move'], [/^(The try failed|failed)\.?$/i, 'Failed without a recorded reason'],
    [/^[A-Z][A-Za-z]+(Error|Exception|Rejection|Timeout)\b/, 'A software error stopped the practice']];
  // 11-29 (owner: "不允许出现 ValueError: resource source drift: [host path] 这种不明所以的描述 … 加一层翻译成人话"): system
  // errors inside any text the conversation shows become plain words. The raw text stays in the Details tab and the run files.
  const ERROR_TEXT = [
    [/(?:\b[A-Z]\w*(?:Error|Exception):\s*)?resource source drift(?::\s*\[host path\])?[^.;|]*/gi, 'a system file changed during the run, so it could not be checked (a system problem, not the robot\'s)'],
    [/(?:\b[A-Z]\w*(?:Error|Exception):\s*)?(?:503\s*)?Service Unavailable[^.;|]*/gi, 'the simulator was briefly unavailable (a system problem)'],
    [/\bRecoverablePlanRejection\b(?::\s*[^.;|]*)?/g, 'the motion planner refused the move'],
    [/\b(?:and )?the program raised an? [A-Z]\w*(?:Error|Exception)\b/g, 'and the program stopped'],
    [/\braised an? [A-Z]\w*(?:Error|Exception)\b/g, 'stopped the program'],
    [/\b(?:Traceback|[A-Z]\w*(?:Error|Exception))\b(?::\s*[^.;|]*)?/g, 'a system error'],
    [/\s*\[host path\]/g, ''],
    [/\bexecution_error:\s*/g, ''], [/\binvalid_policy:\s*forbidden method\b/g, 'not allowed'],
    [/\[artifact withheld by public screening\]/g, '(details hidden on the public site)'],
    [/\b(?:multi-scene\s+)?unverified\b/gi, 'not checked'],
    [/\be0*(\d{1,6})\b(?=[^\w]|$)/g, (_, n) => `practice ${Number(n)}`]];
  const plainErrors = t => ERROR_TEXT.reduce((x, [re, to]) => x.replace(re, to), String(t == null ? '' : t));
  // A practice's failure reason: the fixed table first, then the same plain-words layer as the rest of the page.
  const plainWhy = s => { const t = clean(s).replace(/^execution_error:\s*/, ''); const hit = WHY_TEXT.find(([re]) => re.test(t)); if (hit) return hit[1]; const out = plainErrors(t); return out === t ? t : out.charAt(0).toUpperCase() + out.slice(1); };

  function taskTitle(id) {
    const m = /^pick_place_(.+)_to_(.+)$/.exec(id || '');
    const words = s => s.split('_').map(w => w.toUpperCase()).join(' ');
    if (m) return {a: words(m[1]), b: words(m[2]), sep: '→'};
    return {a: words(id || 'unknown task'), b: '', sep: ''};
  }

  // The file URL of anything under agent-view/ for this run (same rule as live.js devFile).
  function fileUrl(base, uri) {
    if (typeof uri !== 'string') return null;
    const name = uri.startsWith('agent-view/') ? uri.slice(11) : uri;
    if (!name || name.split('/').some(p => !p || p.startsWith('.') || p.includes('\\'))) return null;
    return base + name.split('/').map(encodeURIComponent).join('/');
  }

  function plainProblem(entry) {
    const src = clean(entry.source), err = entry.error;
    const dig = e => typeof e === 'string' ? e : (e && typeof e === 'object') ? (dig(e.message) || dig(e.error) || dig(e.reason) || (e.status ? 'status: ' + e.status : '')) : '';
    const text = dig(err) || JSON.stringify(err);
    const raw = clean(text);
    if (/^Memory staging/.test(src)) return {scope: 'run', text: 'A lesson could not be saved for later runs.', raw: src + ': ' + raw};
    if (/frame cleanup/i.test(src)) return {scope: 'minor', text: 'Disk cleanup of saved frames did not run yet.', raw: src + ': ' + raw};
    if (/^quota/.test(src) || /quota_unreadable/.test(raw)) return {scope: 'run', text: 'The model usage limit could not be read.', raw: src + ': ' + raw};
    if (src === 'controller') return {scope: 'run', text: raw.replace(/^broker_invariant:\s*/, 'Internal check failed: '), raw: src + ': ' + raw};
    if (/^e\d{6}\b/.test(src)) return {scope: 'try', text: 'Practice ' + Number(src.slice(1, 7)) + ': ' + plainErrors(raw).slice(0, 160), raw: src + ': ' + raw};
    return {scope: 'minor', text: raw.slice(0, 200) || 'An unnamed error was recorded.', raw: src + ': ' + raw};
  }

  // One rule for the run view and the run list: the reason code decides what kind of ending it was.
  const ERROR_REASONS = ['quota_stop', 'quota_unavailable', 'fatal_error', 'condition_invalid', 'budget_exhausted'];
  function kindOf(state, reason) {
    if (state === 'paused' || (state === 'planned' && reason === 'operator_paused')) return 'paused';
    if (reason === 'native_success') return 'solved';
    if (reason === 'operator_cancel' || state === 'cancelled') return 'stopped';
    if (ERROR_REASONS.includes(reason) || ['failed', 'needs_review', 'condition_invalid', 'budget_exhausted', 'stopped', 'not_started'].includes(state)) return 'error';
    if (state === 'completed') return 'unsolved';
    return 'running';
  }
  function ownScenePassed(ver) {
    const c = ver && (ver.cross_seed || (ver.agent && ver.agent.cross_seed));
    const own = c?.scenes?.find(s => s.scene === 1);
    // Before v3, the 2 other scenes only ran after the run's main scene passed.
    if (!own) return ver?.scenes_total === 3 ? null : true;
    return own.native === 'passed' ? true : own.native === 'failed' ? false : null;
  }

  // 11-29 (owner: "这一大段话太多了 … 你得取精华，且能让人一眼就懂"): each failed scene in a few plain words, scenes with the
  // same cause grouped ("Scenes 1, 2: the arm found no path · Scene 3: the base path was blocked"). The full per-scene text stays
  // behind Details. A fixed mapping from the recorded reason; anything unknown keeps the first clause of what was recorded.
  function sceneLine(s, tier = '') {
    const native = s.native === 'unverified' || !s.native ? 'not checked' : s.native;
    const evalPart = s.eval && s.eval !== 'unavailable' ? ` · Eval: ${s.eval}${s.eval_rule==='none'?' (no success condition)':''}${s.eval_reason?` — ${plainErrors(clean(s.eval_reason))}`:''}` : s.eval_reason ? ` — ${plainErrors(clean(s.eval_reason))}` : '';
    return `Scene ${s.scene}${tier}: ${native}${s.failed_step?` at step ${s.failed_step}`:''}${s.reason?` · ${plainErrors(clean(s.reason))}`:''}${evalPart}`;
  }
  function sceneWhy(s) {
    const r = `${s.reason || ''} ${s.operation || ''}`, e = String(s.eval_reason || '');
    if (s.native !== 'failed' && s.native !== 'passed') return /drift|Service Unavailable|Error|Exception/i.test(`${s.reason || ''} ${s.eval_reason || ''}`) ? 'not checked (a system problem)' : 'not checked';
    if (/motion planner could not find|no (?:valid |successful )?path|planning failed/i.test(r)) return /base|move_delta/i.test(r) ? 'the base found no path' : 'the arm found no path';
    if (/base move was rejected|path is blocked/i.test(r)) return 'the base path was blocked';
    if (/safe motion refusal|unsafe/i.test(r)) return 'stopped as unsafe';
    if (/too close|collision|clearance|touched/i.test(r)) return 'came too close to something';
    if (/drop|slip/i.test(r + e)) return 'dropped the object';
    if (/time ?out|timed out|wall/i.test(r)) return 'ran out of time';
    const first = clean(s.reason || e).split(/(?<=[.;:])\s|\s[·—-]\s/)[0].replace(/[.;:]$/, '');
    return first ? (first.length > 60 ? first.slice(0, 57).replace(/\s+\S*$/, '') + '…' : first) : 'did not pass';
  }
  function sceneSummary(scenes) {
    const groups = new Map();
    for (const s of scenes) { const w = sceneWhy(s); groups.set(w, [...(groups.get(w) || []), s.scene]); }
    return [...groups].map(([why, ns]) => `${ns.length > 1 ? 'Scenes' : 'Scene'} ${ns.join(', ')}: ${why}`).join(' · ');
  }
  // 11-20: a native success on the run's own scene is only "solved" once the same code also passed 2 other scenes.
  function crossOf(ver, operatorScenes = []) {
    // The run view carries it on the row itself, and the compat copy under row.agent.
    const c = ver && (ver.cross_seed || (ver.agent && ver.agent.cross_seed));
    if (ver && ver.scenes_total === 3) {
      const k = Number(ver.scenes_passed) || 0, here = k === 3;
      const failed = Array.isArray(c?.scenes) ? c.scenes.filter(s=>s.native!=='passed').map(s=>
        sceneLine(s)).join(' | ') : '';
      const bad = Array.isArray(c?.scenes) ? c.scenes.filter(s=>s.native!=='passed') : [];
      return {here, line: `${k} of 3 scenes passed.${ver.scenes_verdict==='unverified'?' Multi-scene unverified.':''}${failed?' '+failed:''}`, headline: `${k}/3`, partial: k > 0 && k < 3,
        short: `${k} of 3 scenes passed${bad.length ? ' · ' + sceneSummary(bad) : ''}${ver.scenes_verdict==='unverified'?' · not all scenes were checked':''}`, details: failed};
    }
    const here = !!(ver && ver.native_success === true);
    if (!c) return {here, line: '', headline: '', partial: false};
    const k = (c.passed || 0) + 1, total = c.extra + 1;
    const need = c.required && c.required < total ? ` (needs ${c.required} of ${total})` : '';
    const line = c.state === 'unverified' ? 'Multi-scene check could not run on the other scenes (not verified).'
      : `Also tried on ${c.extra} other scenes: ${c.passed} of ${c.extra} passed${need}.`;
    const tierNote = c.pending_seed_drawn ? ' · drew a pending seed' : c.tiers_unknown ? ' · seed tier unknown' : '';
    const details = Array.isArray(c.scenes) ? c.scenes.filter(s=>s.scene>1).map(s=> {
      const tier = operatorScenes.find(row=>row.number===s.scene-1)?.tier;
      const tierText = tier==='feasible'?'feasible':tier==='pending'?'pending':tier==='unknown'?'tier unknown':'';
      return sceneLine(s, tierText?` (${tierText})`:'');
    }).join(' | ') : '';
    const partial = c.state === 'failed';
    const bad = Array.isArray(c.scenes) ? c.scenes.filter(s=>s.scene>1&&s.native!=='passed') : [];
    return {here, line: (details ? `${line} ${details}` : line) + tierNote, headline: partial ? `${k}/${total}` : '', partial,
      short: c.state === 'unverified' ? line : `Other scenes: ${c.passed} of ${c.extra} passed${bad.length ? ' · ' + sceneSummary(bad) : ''}`, details: details + tierNote};
  }
  const KIND_LABEL = {paused: 'Paused', solved: 'Solved', stopped: 'Stopped by you', unsolved: 'Not solved', running: 'Running'};
  function statusOf(view, exp, agent, wait) {
    const state = exp && exp.state || view.state, reason = exp && exp.reason || view.reason;
    const kind = kindOf(state, reason), ended = ['solved', 'stopped', 'error', 'unsolved'].includes(kind);
    if (wait && !ended) return {kind: 'needs_you', label: 'Needs you', ended: false};
    // 11-20: once the run has a first native success it counts as solved, whatever ended it.
    const v3 = a => a && a.cross_seed && a.cross_seed.visibility === 'scenes-v3';
    const tierNote = view.pending_seed_drawn ? ' · drew a pending seed' : view.tiers_unknown ? ' · seed tier unknown' : '';
    if (v3(agent) && !view.first_success && view.best_scene && !wait)
      return {kind: kind === 'solved' ? 'unsolved' : kind, label: `Not solved · best ${view.best_scene.passed_of}/3 scenes` + tierNote, ended};
    if (view.first_success && !wait) {
      const b = view.best_scene;
      const label = b && b.passed_of < b.total ? `Solved · best ${b.passed_of}/${b.total} scenes` : 'Solved';
      return {kind, label: label + tierNote, ended, allScenes: v3(agent)};
    }
    return {kind, label: kind === 'error' ? (REASONS[reason] || ['Stopped on error'])[0] : KIND_LABEL[kind], ended};
  }

  // The one structure of a run's attempts and tries (11-23). Input: the agent view (tries, timeline) and, optionally, the version
  // records. A try is an execution; a run request is one Try and can run up to 3 scenes (executions): the timeline names each
  // request's first execution, the executions after it up to the next request are its other scenes. A submitted try closes an attempt
  // (it names it); the tries before it belong to it. Tries after the last submitted one belong to the attempt in progress.
  // Versions only add attempts that have no submitted try (so they still show); they never remove or move tries.
  function agentFlow(agent, versions) {
    const a = agent || {};
    // Runs of the first agent policy have no tries list: the timeline alone names every run request and every submit, so the same
    // structure is read from it (colour and reason then come from the version records, which only decorate).
    let list = a.tries || [];
    if (!list.length && (a.timeline || []).length) {
      let attemptNo = 0, seq = 0;
      list = (a.timeline || []).filter(r => r.execution_id && (r.kind === 'no_eval_execution' || r.kind === 'formal_version')).map(r => {
        const number = /^e(\d+)$/.test(r.execution_id) ? Number(r.execution_id.slice(1)) : ++seq;
        return r.kind === 'formal_version'
          ? {execution_id: r.execution_id, number, submitted: true, attempt: ++attemptNo, ok: true}
          : {execution_id: r.execution_id, number, submitted: false, ok: r.status === 'completed', why: ''};
      });
    }
    const tries = list.slice().sort((x, y) => x.number - y.number);
    const first = new Set((a.timeline || []).filter(r => r.kind === 'no_eval_execution' && r.execution_id).map(r => r.execution_id));
    const attempts = [];
    let tryList = [], requests = [], open = null, ordinal = 0;
    const ordinals = new Map();
    for (const t of tries) {
      if (t.submitted) {
        ordinals.set(t.execution_id, ++ordinal);
        const n = Number.isInteger(t.attempt) ? t.attempt : attempts.length + 1;
        attempts.push({index: n - 1, n, submit: t, tries: tryList, requests});
        tryList = []; requests = []; open = null;
        continue;
      }
      if (!first.size || first.has(t.execution_id) || !open) {
        open = {primary: t, scenes: [t]};
        requests.push(open);
        ordinals.set(t.execution_id, ++ordinal);
      } else open.scenes.push(t);
      tryList.push(t);
    }
    const current = {tries: tryList, requests};
    // An attempt with a version but no submitted try, or a hole in the numbering, still shows (without tries of its own).
    const indexes = new Set(attempts.map(x => x.index));
    const highest = Math.max(-1, ...attempts.map(x => x.index), ...(versions || []).map(v => (Number(v.version) || 0) - 1));
    for (let i = 0; i <= highest; i++) if (!indexes.has(i)) attempts.push({index: i, n: i + 1, submit: null, tries: [], requests: []});
    attempts.sort((x, y) => x.index - y.index);
    for (const x of attempts) for (const r of x.requests) r.ordinal = ordinals.get(r.primary.execution_id);
    for (const r of current.requests) r.ordinal = ordinals.get(r.primary.execution_id);
    // The number a Try is NAMED by, everywhere it is named (chat, timeline, replay panel, story, cards): its place among the run requests
    // when some request ran several scenes (then execution numbers have gaps), else its execution number as always. The identity of
    // anything clickable stays the execution (its id / number), never this label.
    const multi = [...attempts.flatMap(x => x.requests), ...current.requests].some(r => r.scenes.length > 1);
    for (const r of [...attempts.flatMap(x => x.requests), ...current.requests]) r.label = multi ? r.ordinal : r.primary.number;
    // Per execution: its Try number, which scene of the request it ran (the journaled run request names each scene's number; without
    // that the k-th execution of the request is scene k) and how many scenes the request ran.
    const sceneNo = new Map();
    for (const r of a.timeline || []) for (const s of (r.result && r.result.scenes) || []) if (s && s.execution_id && Number.isInteger(s.scene)) sceneNo.set(s.execution_id, s.scene);
    const info = new Map();
    for (const r of [...attempts.flatMap(x => x.requests), ...current.requests])
      r.scenes.forEach((t, i) => info.set(t.execution_id, {tryNo: r.label, scene: sceneNo.get(t.execution_id) || (Number.isInteger(t.scene) && t.scene > 0 ? t.scene : i + 1), of: r.scenes.length, request: r.primary.execution_id}));
    for (const x of attempts) if (x.submit) info.set(x.submit.execution_id, {tryNo: multi ? ordinals.get(x.submit.execution_id) : x.submit.number, scene: 1, of: 1, request: x.submit.execution_id});
    return {attempts, current, info, multiScene: [...attempts.flatMap(x => x.requests), ...current.requests].some(r => r.scenes.length > 1), ordinals};
  }

  // 11-25 (user): what the robot side is doing right now, for the live steps in the chat and the line over the video.
  // One reader for both. `now` is one plain line; `items` are the Dev agent's latest words and kinds of action in its
  // running turn (agent.live, sent only while that turn runs); `since` is when that turn started (epoch seconds).
  const ROBOT_OPS = {ik_check: 'Checking the arm can reach', plan_dry_run: 'Dry-running a motion plan', observe: 'Looking through the robot camera',
    segment_camera_3d: 'Locating objects in the camera view', run: 'Practice', submit: 'Submission', ask_help: 'Asking for help', demo: 'Watching the human demonstration'};
  function activityOf(view) {
    const a = (view && view.agent) || {}, phase = a.phase || '', robot = a.robot || {}, live = a.live || null;
    const rows = (a.timeline || []).filter(r => r && ['accepted', 'running'].includes(r.status) && r.kind !== 'help');
    const exec = a.executing ? String(a.executing) : '';
    const submit = rows.some(r => r.kind === 'formal_version' && (!exec || r.execution_id === exec));
    const tryNo = /^e\d+$/.test(exec) ? Number(exec.slice(1)) : null;
    const moving = submit ? 'The submission is running in the simulator' : tryNo ? `Practice ${tryNo} is running in the simulator` : 'Running in the simulator';
    const probe = rows.map(r => ROBOT_OPS[r.op]).filter(Boolean).filter(t => !['Practice', 'Submission'].includes(t)).at(-1);
    const ahead = Number.isFinite(robot.ahead) && robot.ahead > 0 ? ` · ${robot.ahead} ahead` : '';
    const now = phase === 'waiting for a simulator' ? `${submit ? 'Submission' : tryNo ? `Practice ${tryNo}` : 'The next run'} is waiting for a simulator${ahead}`
      : phase === 'waiting for GPU memory' ? 'Waiting for simulator memory to free up'
      : phase === 'waiting on execution' ? moving
      : phase === 'Eval' ? 'The Eval agent is reviewing the submission'
      : phase === 'help' ? 'Getting help'
      : phase === 'turn running' ? probe || 'The Dev agent is working'
      // 11-25 (user): before the agent's first turn the run prepares the simulator and its starting scene (a few minutes).
      : phase === 'planned' && view.state === 'running' ? 'Getting the simulator and the scene ready'
      : '';
    const items = live && Array.isArray(live.items) ? live.items.filter(i => i && (i.kind === 'say' ? i.text : i.label)) : [];
    const said = items.filter(i => i.kind === 'say').at(-1);
    return {now, phase, items, said: said ? said.text : '', since: live && Number.isFinite(live.started_at) ? live.started_at : null, turn: live ? live.turn : null};
  }

  function build(input) {
    const {session = {}, view, exp = {}, options = {}, now = Date.now() / 1000} = input;
    const a = view.agent || {}, compat = view.dev_v2_compat || {}, sel = exp.selection || {};
    const base = `/api/dev-v2/experiments/${encodeURIComponent(view.experiment_id)}/cells/${encodeURIComponent(view.key)}/agent/files/`;
    const timeline = a.timeline || [], tries = a.tries || [], versions = compat.versions || [];
    const wait = a.human_wait || null;
    const status = statusOf(view, exp, a, wait);
    const reason = exp.reason || view.reason;
    const limit = num(a.limits && a.limits.formal_versions) || num(sel.max_versions) || 10;
    const used = num(a.counts && a.counts.formal_versions) != null ? a.counts.formal_versions : versions.length;

    // 11-20: some records (refused runs) carry no time; Math.min over them gave 0, so Attempt 1 "started" at 08:00.
    const ats = timeline.map(t => t.at).filter(t => Number.isFinite(t) && t > 0);
    const firstAt = num(exp.created_at) || (ats.length ? Math.min(...ats) : null);
    // Attempts = submitted versions. Practice runs before one belong to it.
    const eventsByExec = {};
    timeline.forEach(t => { if (t.execution_id) (eventsByExec[t.execution_id] = eventsByExec[t.execution_id] || []).push(t); });
    // 11-23: attempts, tries and scenes come from ONE place (agentFlow), built from the tries and the timeline alone: the chat and the
    // top timeline both read it. A version record only adds results (solved, verdict, replay); it never decides whether an
    // attempt or a try is drawn, so a version that is late or missing (Eval running, a failed submit) cannot hide anything.
    const flow = agentFlow(a, versions);
    // A scene's seed: scene 1 runs the run's own seed; the other scenes' seeds are the cell's scene slots (scene_seeds). Unknown stays
    // null (the chat then names the scene instead).
    const sceneSeeds = a.scene_seeds || {};
    // Franka draws all three scenes from the run's one base seed (what a version reports for scenes 2 and 3 there is the scene index,
    // 1 and 2, not a seed), so every Franka scene carries that base seed.
    // 11-24 (owner: every Franka chip said seed 0): the gateway sends 0 for every Franka run as a placeholder for the seed the server
    // draws. A Franka seed of 0 is that placeholder, never a drawn seed, so it is not shown (no number rather than a wrong one).
    const franka = sel.embodiment === 'franka';
    const runSeed = franka && num(view.seed) === 0 ? null : num(view.seed);
    const seedOf = scene => Number.isFinite(sceneSeeds[scene]) ? sceneSeeds[scene] : scene === 1 || franka ? runSeed : null;
    const triesInfo = t => { const i = flow.info.get(t.execution_id) || {}; return {tryNo: i.tryNo || t.number, scene: i.scene || 1, of: i.of || 1, request: i.request || t.execution_id, seed: seedOf(i.scene || 1)}; };
    // 11-27 (user): what Dev said while working toward each submission (server dev_agent_view.dev_notes).
    const notesFor = n => ((a.notes || []).find(g => g && g.version === n)?.texts || []).map(clean).filter(Boolean);
    const attempts = [];
    let prevEnd = firstAt;
    flow.attempts.forEach(fa => {
      const sub = fa.submit || {};
      const ver = (sub.execution_id && versions.find(v => v.execution_id === sub.execution_id)) || versions.find(v => v.version === fa.n) || {};
      const submitEv = (eventsByExec[sub.execution_id] || []).find(e => e.kind === 'formal_version');
      const end = submitEv ? submitEv.at : sub.execution_id ? Math.max(...(eventsByExec[sub.execution_id] || [{at: prevEnd}]).map(e => e.at)) : prevEnd;
      const rec = ver.recording || {}, trim = rec.trim && rec.trim.videos ? rec.trim : null;
      const views = VIEW_ORDER.map(([name, key, label]) => {
        const r = (ver.replays || {})[name];
        if (!r) return null;
        const tUri = trim && trim.videos && trim.videos[TRIM_KEY[key] || key] && trim.videos[TRIM_KEY[key] || key].uri;
        return {key, label, url: fileUrl(base, tUri || r.uri), trimmed: Boolean(tUri)};
      }).filter(v => v && v.url);
      const cross = crossOf(ver, a.scenes?.[ver.version_id] || []), solved = cross.here, story = ver.story || {};
      attempts.push({
        n: fa.n, version: ver.version || fa.n, executionId: sub.execution_id || ver.execution_id || null, start: prevEnd, end,
        solved, ownSceneOk: ownScenePassed(ver), partial: cross.partial, cross: cross.line, crossShort: cross.short || '', crossDetails: cross.details || '', headline: cross.partial ? cross.headline : solved ? 'solved' : clean(story.short || 'not solved'),
        sentence: clean(solved ? story.sentence || '' : sub.wrong || story.sentence || sub.why || ''),
        wrong: clean(sub.wrong), next: clean(sub.next), checkerAgrees: ver.agree !== false,
        practice: fa.tries.map(t => ({number: t.number, ok: t.ok, why: plainWhy(t.why), kind: t.kind, video: t.video ? fileUrl(base, t.video) : null, noVideo: t.video ? null : (t.no_video || null), ...triesInfo(t)})),
        replay: views.length ? {views, duration: num(trim ? rec.trim.trimmed_duration_seconds : rec.duration_seconds), real: trim ? num(rec.trim.original_duration_seconds) : null, trimmed: views.some(v => v.trimmed)} : null,
        notRun: !(sub.execution_id || ver.execution_id),
        notes: notesFor(ver.version || fa.n)
      });
      prevEnd = end;
    });
    // Tries after the last attempt belong to the attempt in progress (11-18: in plain words, like finished attempts).
    const current = flow.current.tries.map(t => ({...t, why: plainWhy(t.why), noVideo: t.video ? null : (t.no_video || null), ...triesInfo(t)}));
    const currentStart = prevEnd;

    // Help: keep refusals as notes, and recover answers that arrived after the call gave up.
    const intervals = compat.help_intervals || [];
    const intervalQuestion = iv => iv?.request_view?.items?.find(i => i.label === 'Question')?.value || '';
    const questionOf = eid => eid ? intervalQuestion(intervals.find(x => x.execution_id === eid)) : '';
    // Match only whitespace differences; display cleanup also removes coordinates and must not decide identity.
    const questionKey = s => String(s || '').replace(/\s+/g, ' ').trim();
    const refusalReason = r => plainWhy(r.reason || r.status).replace(/_/g, ' ');
    let hintNo = 0;
    const helps = timeline.filter(t => t.kind === 'help' && t.result && Object.keys(t.result).length)
      .sort((x, y) => x.at - y.at).map(t => {
      const r = t.result, question = t.question || questionOf(t.execution_id), key = questionKey(question);
      const refused = Boolean(r.status && !['delivered', 'completed', 'help_error'].includes(r.status) && !clean(r.content));
      const late = r.status === 'help_error' && key ? intervals.find(iv => iv.help_content?.delivered === true &&
        clean(iv.help_content.content) && questionKey(intervalQuestion(iv)) === key) : null;
      const answer = late ? late.help_content : r;
      const human = !refused && (answer.provider === 'human' || answer.provider === 'human_assisted');
      const timedOut = /timeout/i.test(String(r.error_class || '') + String(r.message || ''));
      const seconds = /(?:after|at)\s+(\d+(?:\.\d+)?)\s*s\b/i.exec(r.message || '');
      const lateText = late ? `the robot's call ${timedOut ? 'timed out' + (seconds ? ` at ${Number(seconds[1])} s` : '') : 'had already failed'}; ${human ? 'you' : 'the AI advisor'} answered afterwards` : '';
      return {at: t.at, executionId: t.execution_id || (late && late.execution_id) || undefined, human, hintNo: human ? ++hintNo : null, content: clean(answer.content),
        provider: answer.provider, trigger: answer.fallback_trigger || (answer.flags && answer.flags.fallback_trigger) || null, forced: Boolean(answer.forced_fallback),
        reasonText: refused ? refusalReason(r) : clean((answer.decision && answer.decision.reason) || answer.reason || ''), question: clean(question),
        refused, late: Boolean(late), lateText,
        // 11-28 (DIY hint): a person's drawn hint (moment, marks, picture) and the words they typed themself.
        hint: human && answer.hint && typeof answer.hint === 'object' ? answer.hint : null, typed: human && typeof answer.typed === 'string' ? clean(answer.typed) : null,
        failed: r.status === 'help_error' && !late, failText: r.status === 'help_error' ? (timedOut ? 'nobody answered in time and the request timed out' : 'the request could not be completed') : ''};
    });

    // Problems.
    const problems = [], seen = new Set();
    if (view.error) problems.push(Object.assign(plainProblem({source: 'controller', error: String(view.error)}), {scope: 'run'}));
    problems.forEach(p => seen.add(p.text));
    (a.errors || []).map(plainProblem).forEach(p => { if (!seen.has(p.text)) { seen.add(p.text); problems.push(p); } });
    const runProblems = problems.filter(p => p.scope === 'run'), tryProblems = problems.filter(p => p.scope === 'try'), minor = problems.filter(p => p.scope === 'minor');

    // Stuck summary (stats page).
    const stuckMap = new Map();
    tries.filter(t => !t.ok).forEach(t => { const w = plainWhy(t.why); stuckMap.set(w, (stuckMap.get(w) || 0) + 1); });
    const stuck = [...stuckMap].map(([why, count]) => ({why, count})).sort((x, y) => y.count - x.count);

    const att = a.attention || {};
    const humanHints = helps.filter(h => h.human);
    const ownKey = Boolean(sel.agent_provider && Object.values(sel.agent_provider.roles || {}).some(r => r && r.credential && r.credential !== 'lab'));
    const ctl = compat.run_controls || {};
    const start = firstAt;
    const lastAt = timeline.length ? Math.max(...timeline.map(t => t.at)) : num(view.updated_at);
    const endAt = status.ended ? (lastAt || null) : null;
    const task = [...(options.tasks || []), ...(options.fixture_tasks || [])].find(t => t.task_id === view.task_id) || {};

    let error = null;
    if (status.kind === 'error') {
      const rr = REASONS[reason] || ['Stopped on an error', 'The run stopped and the reason is not one the page knows.'];
      error = {title: rr[0], body: rr[1] + (REASONS[reason] ? '' : ' Reason code: ' + clean(reason) + '.'),
        saved: `${attempts.length} submission${attempts.length === 1 ? '' : 's'} and ${tries.length} practice${tries.length === 1 ? '' : 's'} are saved.`,
        technical: [view.error, a.fatal_cause, ...(a.errors || []).filter(e => e.source === 'controller').map(e => e.error)].filter(Boolean).map(x => typeof x === 'string' ? x : JSON.stringify(x)).join('\n')};
    }

    const setup = [
      ['Mode', clean(view.mode || sel.mode || 'unknown').replace(/^./, c => c.toUpperCase())],
      ['Asks for help', (POLICY_TEXT[view.policy_id] || clean(view.policy_id)).replace(/\.$/, '').replace(/^Asks you /, '').replace(/^./, c => c.toLowerCase())],
      ['Limits', `${limit} submissions · ${(num(sel.help_budget) || num(a.limits && a.limits.help)) >= 1000 ? 'unlimited' : num(sel.help_budget) || num(a.limits && a.limits.help) || '?'} asks · ${Math.round((num(a.wall_limit) || num(sel.wall_limit) || 0) / 3600 * 10) / 10} h`],
      ...[['Practices', 'moving_executions'], ['Probes', 'read_only_probes']].filter(([, key]) => a.limits && key in a.limits)
        .map(([label, key]) => [label, a.limits[key] === null ? `${a.counts?.[key] ?? 0} · no limit` : `${a.counts?.[key] ?? 0} / ${a.limits[key]}`]),
      ['Who answers help', sel.help_mode === 'human_only' ? (sel.human_reply_seconds > 86400 ? 'only you · waits until you reply, no AI fallback' : `only you · up to ${num(sel.human_reply_seconds) || 600} s, no AI fallback`) : sel.help_mode === 'ai' ? 'the AI advisor, right away' : num(sel.human_reply_seconds) ? `you first · ${sel.human_reply_seconds} s, then the AI advisor` : 'the AI advisor'],
      ['Robot model', clean(a.dev_model || sel.dev_model || 'unknown')],
      ['Checker / advisor', [a.eval_model, a.advisor_model].filter(Boolean).filter((m, i, l) => l.indexOf(m) === i).join(' / ') || 'unknown'],
      ['Scene', runSeed == null ? 'seed not recorded' : 'seed ' + runSeed],
      ['Lessons', (a.memory_use || []).length || sel.run_notes ? `on · ${(a.memory_use || []).reduce((n, m) => n + (m.notes || []).length, 0)} read` : 'off']
    ];

    return {
      id: view.experiment_id, key: view.key, files: base, task: {id: view.task_id, title: taskTitle(view.task_id), prompt: task.task_prompt || '', seed: runSeed}, franka, runSeed,
      strategy: POLICY_TEXT[view.policy_id] || clean(view.policy_id), status, reason, reasonText: (REASONS[reason] || [reason || ''])[0],
      limit, used, cells: Math.min(10, Math.max(0, Math.round(used / limit * 10))), wallSeconds: num(a.wall_seconds),
      attempts, current: {tries: current, start: currentStart, running: Boolean(a.executing)}, executing: a.executing || null,
      waitSeconds: num(sel.human_reply_seconds), helpBudget: (num(sel.help_budget) || num(a.limits && a.limits.help)) >= 1000 ? null : num(sel.help_budget) || num(a.limits && a.limits.help) || null,
      helps, humanHints, advisorHelps: helps.filter(h => !h.human && !h.refused), wait,
      // 11-29 (owner, "You or the agent, anytime"): the person's messages (queued / delivered / acknowledged) and Dev's replies.
      anytime: view.policy_id === 'shared_help', steer: a.steer || null,
      problems, runProblems, tryProblems, minor, stuck, setup, error,
      humanSeconds: num(att.actual_human_seconds) || 0, estimatedHumanSeconds: num(att.hint_human_seconds) || 0,
      quota: ownKey && a.quota ? {percent: a.quota.used_percent, runPoints: a.quota.run_points} : null,
      controls: {state: ctl.state || null, canPause: Boolean(ctl.can_pause), canResume: Boolean(ctl.can_resume), blocked: ctl.resume_blocked_reason || ''},
      start, endAt, lastAt, solvedAttempt: attempts.find(x => x.solved) || null, now,
      live: !status.ended && status.kind !== 'paused' && Boolean(a.executing),
      activity: activityOf(view)
    };
  }

  // The rail groups runs by what they need from the person, using only fields /api/runs already lists.
  function railKind(s) { return kindOf(s.state === 'planned' ? (s.experiment_state || s.state) : s.state, s.reason); }
  function railGroup(s) { const k = railKind(s); return k === 'paused' ? 'paused' : k === 'running' ? 'running' : 'ended'; }
  function railDate(s) { const t = Number(s.created_at); if (!t) return ''; const d = new Date(t * 1000); return ' · ' + d.toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) + ' ' + clock(t); }
  function railLabel(s) { return railLabelOnly(s) + railDate(s); }
  function railLabelOnly(s) { const k = railKind(s); return k === 'error' ? 'stopped on error' : k === 'stopped' ? 'stopped by you' : k === 'unsolved' ? 'not solved' : k === 'running' ? 'running' : k; }

  function clock(sec) {
    if (sec == null) return '--:--';
    const d = new Date(sec * 1000);
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function mmss(sec) {
    if (sec == null || !isFinite(sec)) return '--';
    sec = Math.max(0, Math.round(sec));
    return Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0');
  }
  function span(sec) {
    if (sec == null || !isFinite(sec)) return '--';
    const m = Math.round(sec / 60);
    return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
  }
  function ago(sec, now) {
    if (sec == null) return 'unknown';
    const d = Math.max(0, Math.round(now - sec));
    return d < 90 ? d + ' s ago' : d < 5400 ? Math.round(d / 60) + ' min ago' : d < 172800 ? Math.round(d / 3600) + ' h ago' : Math.round(d / 86400) + ' days ago';
  }

  // 11-25 (user): a run's money score, shared by the run list and the Analysis page. 11-29 (owner, paper eq. 1): the score
  // is the cost per solve J(w) = E[C_DE + w·T_adv] / E[S]: C_DE = Dev + Eval tokens at public list prices, T_adv = the
  // owner's active time (owner_active_seconds, counted by the gateway: shown, focused, input in the last 10 s), w = the
  // wage, S = 1 when the task is solved (all 3 scenes), else 0. For one run J is its total over its solves (no solve: no J);
  // for a group (a bundle, a tier) it is the group's total over its solves, so failed runs are paid for too. The Advisor's
  // tokens (C_adv) are priced apart (advisorCost) and are not part of J or the run's $35 limit.
  // $ per 1M tokens: [new input, cached input, output]. OpenRouter list prices read 2026-11-23.
  const PRICES = {
    'gpt-6.1-sol': {label: 'gpt-6.1-sol', p: [2, 0.10, 10]},
    'gpt-6.2-sol': {label: 'gpt-6.2-sol', p: [2, 0.10, 10]},  // 11-25: OpenRouter openai/gpt-6.2-sol list price, read 2026-11-25
    'gpt-6.2-astra': {label: 'gpt-6.2-astra', p: [8, 0.40, 40]},  // 11-25: OpenRouter openai/gpt-6.2-astra list price, read 2026-11-25
    // 11-29: OpenRouter openai/<model> list prices, read 2026-11-29 (same as harness dev_agent_token_caps.PRICES).
    'gpt-6.1-terra': {label: 'gpt-6.1-terra', p: [1, 0.05, 5]},
    'gpt-6-astra': {label: 'gpt-6-astra', p: [10, 1.0, 50]},
    'gpt-6-sol': {label: 'gpt-6-sol', p: [2, 0.2, 10]},
    'gpt-6-luna': {label: 'gpt-6-luna', p: [0.1, 0.01, 0.5]},
    'gpt-5.6-sol': {label: 'gpt-5.6-sol', p: [4, 0.4, 20]},
    'gpt-5.6-terra': {label: 'gpt-5.6-terra', p: [2, 0.2, 12]},
    'gpt-5.6-luna': {label: 'gpt-5.6-luna', p: [0.2, 0.02, 1.2]},
    'parcc/GLM': {label: 'GLM-5.3', p: [0.07, 0.0689, 1.40]},
    'parcc/Qwen': {label: 'Qwen3.6-35B-A3B', p: [0.05, 0.025, 0.70]},
    'openai/gpt-oss-120b': {label: 'gpt-oss-120b', p: [0.05, 0.05, 0.25]}
  };
  // 11-25 (user: "they should set their wage ... adjustable just on top of the run page and the leaderboard should change
  // accordingly"): the wage is the viewer's own (run page top bar, kept in their browser); it changes only what they see.
  // 11-25 (user: "at some standard price public leaderboard, at $15 $50 or $100"): standard wages. 11-29 (owner, paper
  // III-C): the default is $24.51, the US median hourly wage, here and on the Analysis page.
  const STANDARD_WAGES = [15, 24.51, 50, 100], DEFAULT_WAGE = 24.51, MAX_WAGE = 1000;
  let wage = DEFAULT_WAGE;
  function setWage(v) { const n = Number(v); if (Number.isFinite(n) && n >= 0) wage = Math.min(MAX_WAGE, Math.round(n * 100) / 100); return wage; }
  // 11-25 (user: "no matter where the price are coming from they should use openrouter price"): the server reads OpenRouter's
  // list once a day and sends the price of every model in the run list (/api/runs prices.models, remote_gateway/prices.py);
  // the table above is only used until it has.
  let SERVER_PRICES = {};
  function setPrices(models) { if (models && typeof models === 'object') SERVER_PRICES = models; }
  function priceOf(model) { const p = SERVER_PRICES[model]; return Array.isArray(p) && p.length === 3 ? {label: model, p} : PRICES[model]; }
  const num0 = v => (typeof v === 'number' && isFinite(v) ? v : 0);
  const roleModel = (s, role) => (((s.locked || {}).config || {}).agent_provider || {}).roles?.[role]?.model;
  // Token cost of one run in dollars, or null when its token use is not recorded (or its model has no price).
  function tokenCost(s) {
    const u = s && s.token_usage;if (!u || !u.dev) return null;
    // 11-26 (user: "cost should be dev + eval excluding advisor"; a run showed $128 for about $33): the Dev session and
    // every Eval call, each with its own cached / new / output split (u.eval from the server). The Advisor is not counted.
    // A run listed before the split was sent prices its call total (Eval + Advisor) as new Eval input, as before.
    const dev = priceOf(s.model || roleModel(s, 'dev')), ev = priceOf(roleModel(s, 'eval') || s.model);
    if (!dev || !ev) return null;
    const part = (x, p) => (Math.max(0, num0(x.input) - num0(x.cached_input)) * p[0] + num0(x.cached_input) * p[1] + num0(x.output) * p[2]);
    const d = u.dev;
    const calls = u.eval && typeof u.eval === 'object' ? part(u.eval, ev.p) : num0(u.calls) * ev.p[0];
    return (part(d, dev.p) + num0(d.unsplit) * dev.p[0] + calls) / 1e6;
  }
  // 11-29 (owner, paper III-B): the Advisor's tokens in dollars, apart from Dev + Eval. {cost, status}: status 'ok';
  // 'none' (no Advisor answer used tokens, cost 0); 'unsplit' (the run has no Advisor token split: an older run or an
  // answer whose record has only a total; cost null, never guessed); 'unpriced' (its model has no list price).
  function advisorCost(s) {
    const a = s && s.token_usage && s.token_usage.advisor;
    if (!a || typeof a !== 'object' || num0(a.unsplit) > 0) return {cost: null, status: 'unsplit'};
    if (!num0(a.answers)) return {cost: 0, status: 'none'};
    let cost = 0;
    for (const [model, t] of Object.entries(a.models || {})) {
      const p = priceOf(model) || priceOf(roleModel(s, 'advisor'));
      if (!p) return {cost: null, status: 'unpriced'};
      cost += Math.max(0, num0(t.input) - num0(t.cached_input)) * p.p[0] + num0(t.cached_input) * p.p[1] + num0(t.output) * p.p[2];
    }
    return {cost: cost / 1e6, status: 'ok'};
  }
  // The owner's active time by class (gateway, 11-29): watch, draw, type, peer, and legacy = seconds counted before 11-29
  // by the old rule, which have no class.
  function activeSplit(s) {
    const a = s && s.owner_active_split;
    return a && typeof a === 'object' ? {watch: num0(a.watch), draw: num0(a.draw), type: num0(a.type), peer: num0(a.peer), legacy: num0(a.legacy)} : null;
  }
  function scenesSolved(s) {
    const b = s && s.best_scene;
    if (b && Number.isFinite(Number(b.passed_of))) return Number(b.passed_of);
    return s && (s.first_success || s.reason === 'native_success') ? 1 : 0;
  }
  // {score, tokens, help, helpSeconds, scenes} in dollars; score is null when the run's token cost is unknown.
  // 11-25 (user): a Zero shot run gets no help, so its owner's time watching it is not counted ("the AI alone" stays the AI
  // alone). A run that changed to a help mode part way counts its time.
  function policiesOf(s) {
    const seg = s && (s.policy_ids || s.policy_segments);
    const list = Array.isArray(seg) && seg.length ? seg : s && s.policy_id ? [s.policy_id] : [];
    return list.map(x => typeof x === 'string' ? x : x && x.policy_id).filter(Boolean);
  }
  function zeroShot(s) { const ids = policiesOf(s); return ids.length > 0 && ids.every(id => id === 'autonomous'); }
  // Solved: all scenes of the run passed (3 of 3); a run from before the 3-scene rule: the task's own check passed.
  function solvedOf(s) {
    const b = s && s.best_scene;
    if (b && Number.isFinite(Number(b.passed_of)) && Number.isFinite(Number(b.total)) && Number(b.total) > 0) return Number(b.passed_of) >= Number(b.total) ? 1 : 0;
    return s && (s.first_success || s.reason === 'native_success') ? 1 : 0;
  }
  function runScore(s) {
    const adv = advisorCost(s);
    return atWage({tokens: tokenCost(s), helpSeconds: zeroShot(s) ? 0 : num0(s && s.owner_active_seconds), scenes: scenesSolved(s), solved: solvedOf(s),
      advisor: adv.cost, advisorStatus: adv.status, split: zeroShot(s) ? null : activeSplit(s)});
  }
  // J(w) from a run's (or a group's) wage-free parts at wage w (the current wage when not given). A run list record
  // keeps its parts (record.cost), so a new wage re-ranks without re-reading the runs.
  // {score: J (null when nothing is solved or the tokens are unknown), total: C_DE + w·T_adv, tokens: C_DE, help: w·T_adv, ...}
  function atWage(c, w = wage) {
    const help = num0(c.helpSeconds) / 3600 * w, solved = c.solved == null ? 0 : num0(c.solved);
    // A run that has used no tokens has not worked yet (cancelled before it began, or still starting): no score, not first place.
    const priced = !(c.tokens == null || c.tokens === 0), total = priced ? c.tokens + help : null;
    return {score: priced && solved > 0 ? total / solved : null, total, tokens: c.tokens, help, helpSeconds: num0(c.helpSeconds), scenes: c.scenes,
      solved, advisor: c.advisor ?? null, advisorStatus: c.advisorStatus || 'unsplit', split: c.split || null, priced};
  }
  // 11-29 (owner, paper eq. 1): ranked by J(w), the cost per solve, lowest first (earlier run first on a tie). A run with
  // no solve has no J: after the solved ones, by more scenes passed, then lower total; then runs whose tokens are unknown,
  // newest first. (11-25 "solved def ranked first" still holds: any solve comes before no solve.)
  function rankRuns(rows) {
    const scored = rows.map(r => ({r, s: r.cost ? atWage(r.cost) : runScore(r)}));  // a run list record carries its cost parts
    const group = s => s.score != null ? 0 : s.priced ? 1 : 2;
    scored.sort((a, b) => group(a.s) - group(b.s)
      || (group(a.s) === 0 ? a.s.score - b.s.score : group(a.s) === 1 ? b.s.scenes - a.s.scenes || a.s.total - b.s.total : 0)
      || (group(a.s) === 2 ? num0(b.r.created_at) - num0(a.r.created_at) : num0(a.r.created_at) - num0(b.r.created_at)));
    return scored.map((x, i) => ({row: x.r, place: i + 1, ...x.s}));
  }
  // J(w) of a group of runs: (Σ C_DE + w·Σ T_adv) / Σ S over the runs whose tokens are priced. extra(run) adds a per-run
  // cost to the numerator (the Advisor's tokens, for the AI-help side of the break-even wage).
  function groupParts(rows, extra = null) {
    let tokens = 0, seconds = 0, solved = 0, n = 0, more = 0;
    for (const r of rows) {
      const c = r.cost || runScore(r);
      if (c.tokens == null || c.tokens === 0) continue;
      const add = extra ? extra(r, c) : 0;
      if (add == null) continue;
      n++;tokens += c.tokens;seconds += num0(c.helpSeconds);solved += num0(c.solved);more += add;
    }
    return {n, tokens: tokens + more, seconds, solved};
  }
  const groupJ = (g, w = wage) => g.solved > 0 ? (g.tokens + g.seconds / 3600 * w) / g.solved : null;
  // 11-29 (owner, paper): the break-even wage w* where human help and AI help cost the same per solve,
  // J_human(w*) = J_AI. {wage, why}: wage null with why 'no_human_solve' (no human-helped run solved), 'human_dearer'
  // (human help costs more even at w = 0), 'no_ai_solve' (AI help solved nothing: human help is cheaper at any wage
  // with a solve), 'always_cheaper' (human help costs less at every wage: it uses less human time per solve too).
  function breakEven(human, ai) {
    if (!human.solved) return {wage: null, why: 'no_human_solve'};
    const a = human.tokens / human.solved, b = human.seconds / 3600 / human.solved;
    if (!ai.solved) return {wage: null, why: 'no_ai_solve'};
    const ja = ai.tokens / ai.solved, bAi = ai.seconds / 3600 / ai.solved;
    if (a >= ja) return {wage: null, why: 'human_dearer'};
    if (b <= bAi) return {wage: null, why: 'always_cheaper'};
    return {wage: (ja - a) / (b - bAi), why: 'ok'};
  }
  function money(v) { return v == null ? '—' : v >= 100 ? '$' + Math.round(v).toLocaleString('en-US') : '$' + v.toFixed(2); }
  // 11-29: the three tiers of the 15 tasks (notes plans/task-bundle-15.md; paper Table I), shared by the run list's
  // bundles and the Analysis page.
  const TASK_BUNDLES = [
    {id: 'easy', name: 'Easy bundle', tier: 'Easy', tasks: ['pick_place_counter_to_stove', 'turn_on_electric_kettle', 'turn_off_stove', 'slide_dishwasher_rack', 'stack_bowls_cabinet']},
    {id: 'medium', name: 'Medium bundle', tier: 'Medium', tasks: ['open_drawer', 'open_cabinet', 'open_stand_mixer_head', 'coffee_setup_mug', 'searing_meat']},
    {id: 'hard', name: 'Hard bundle', tier: 'Hard', tasks: ['turn_on_sink_faucet', 'close_toaster_oven_door', 'scrub_cutting_board', 'load_dishwasher', 'separate_freezer_rack']}];
  const api = {build, plainErrors, activityOf, agentFlow, ownScenePassed, kindOf, railKind, railGroup, railLabel, taskTitle, fileUrl, plainProblem, clock, mmss, span, ago, POLICY_TEXT, REASONS, PRICES, STANDARD_WAGES, DEFAULT_WAGE, MAX_WAGE, setWage, atWage, zeroShot, setPrices, priceOf, tokenCost, scenesSolved, solvedOf, advisorCost, activeSplit, runScore, rankRuns, groupParts, groupJ, breakEven, TASK_BUNDLES, money};
  Object.defineProperty(api, 'WAGE', {get: () => wage, enumerable: true});  // the current wage
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else global.LiteModel = api;
})(typeof window !== 'undefined' ? window : globalThis);
