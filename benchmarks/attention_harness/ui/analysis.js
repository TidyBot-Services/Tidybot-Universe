(function (global) {
  'use strict';
  // 11-23 (yishao): live Analysis page. Reads the public run list (/api/runs) every 30 s and redraws when a run
  // finishes. A run costs its tokens at public list prices (per model) plus the time a person spent answering at
  // the wage the reader enters. AI help is "a very cheap human": it costs only its tokens.
  const doc = global.document, $ = id => doc.getElementById(id);
  const FINISHED = new Set(['completed', 'failed', 'cancelled', 'needs_review']);
  const GROUPS = [['none', 'No help'], ['advisor', 'AI help'], ['human', 'Human help'], ['unknown', 'Help, helper not recorded']];
  const POLL_MS = 30000, KEY = 'hail.analysis.wage';
  // $ per 1M tokens: [new input, cached input, output]. OpenRouter list prices read 2026-11-23.
  const PRICES = {
    'gpt-6.1-sol': {label: 'gpt-6.1-sol', p: [2, 0.10, 10]},
    'parcc/GLM': {label: 'GLM-5.3', p: [0.07, 0.0689, 1.40]},
    'parcc/Qwen': {label: 'Qwen3.6-35B-A3B', p: [0.05, 0.025, 0.70]},
    'openai/gpt-oss-120b': {label: 'gpt-oss-120b', p: [0.05, 0.05, 0.25]}
  };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => (typeof v === 'number' && isFinite(v) ? v : 0);
  let runs = [], signature = '', loadedAt = null, failed = false;

  const roleModel = (s, role) => (((s.locked || {}).config || {}).agent_provider || {}).roles?.[role]?.model;
  // Token cost of one run in dollars, or null when its token use is not recorded (or its model has no price).
  function tokenCost(s) {
    const u = s.token_usage;if (!u || !u.dev) return null;
    const dev = PRICES[s.model || roleModel(s, 'dev')], call = PRICES[roleModel(s, 'advisor') || roleModel(s, 'eval') || s.model];
    if (!dev || !call) return null;
    const d = u.dev, fresh = Math.max(0, num(d.input) - num(d.cached_input));
    return (fresh * dev.p[0] + num(d.cached_input) * dev.p[1] + num(d.output) * dev.p[2] + num(d.unsplit) * dev.p[0] + num(u.calls) * call.p[0]) / 1e6;
  }
  const tokenCount = s => s.token_usage ? num(s.token_usage.dev?.input) + num(s.token_usage.dev?.output) + num(s.token_usage.dev?.unsplit) + num(s.token_usage.calls) : null;

  function summarize(s) {
    const att = (s.agent_resources || {}).attention || {}, by = att.help_by_provider || null;
    const helps = num(att.help_count), humanHelps = by ? num(by.human) + num(by.human_assisted) : 0;
    const group = helps === 0 ? 'none' : !by ? 'unknown' : humanHelps > 0 ? 'human' : 'advisor';
    return {id: s.experiment_id || s.session_id, task: s.task_id || 'unknown', state: s.state,
            solved: s.state === 'completed' && s.reason === 'native_success', group, helps,
            humanSeconds: num(att.actual_human_seconds),           // a person actually answering
            estimateSeconds: num(att.hint_human_seconds),          // what the same help would take a person
            tokens: tokenCount(s), tokenCost: tokenCost(s)};
  }

  const wage = () => Math.max(0, parseFloat($('an-wage').value) || 0);
  const money = v => v == null ? '—' : v >= 100 ? '$' + Math.round(v).toLocaleString() : '$' + v.toFixed(2);
  const minutes = s => s >= 3600 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 60) + ' min';
  const pct = (a, b) => b ? Math.round(100 * a / b) + '%' : '—';

  function totals(list, w) {
    const solved = list.filter(r => r.solved).length, priced = list.filter(r => r.tokenCost != null);
    const human = list.reduce((a, r) => a + r.humanSeconds, 0), estimate = list.reduce((a, r) => a + r.estimateSeconds, 0);
    const tokens = list.reduce((a, r) => a + (r.tokens || 0), 0), tokenCost = priced.reduce((a, r) => a + r.tokenCost, 0);
    const humanCost = human / 3600 * w;
    // Cost per solved task over the runs whose tokens are recorded (their tokens + their human time).
    const pricedSolved = priced.filter(r => r.solved).length, pricedHuman = priced.reduce((a, r) => a + r.humanSeconds, 0) / 3600 * w;
    return {n: list.length, solved, human, estimate, tokens, tokenCost: priced.length ? tokenCost : null, humanCost,
            unpriced: list.length - priced.length, perSolved: pricedSolved ? (tokenCost + pricedHuman) / pricedSolved : null,
            asPerson: estimate / 3600 * w};
  }

  function render() {
    const w = wage(), all = runs, t = totals(all, w);
    const by = Object.fromEntries(GROUPS.map(([g]) => [g, totals(all.filter(r => r.group === g), w)]));
    $('an-kpis').innerHTML = [
      [all.length, 'finished runs'], [`${t.solved} <small class="pg-muted">(${pct(t.solved, all.length)})</small>`, 'solved on all 3 scenes'],
      [all.filter(r => r.group !== 'none').length, 'runs that asked for help'], [minutes(t.human), 'a person spent answering'],
      [t.tokens ? (t.tokens / 1e6).toFixed(0) + 'M' : '—', 'tokens'], [money(t.tokenCost), 'spent on tokens']
    ].map(([v, k]) => `<div class="an-kpi"><b>${v}</b><span>${esc(k)}</span></div>`).join('');

    const none = by.none, ai = by.advisor, human = by.human, parts = [];
    if (!all.length) parts.push('No finished runs yet. Results appear here as soon as the first run finishes.');
    else if (none.perSolved == null) parts.push('No solved run without help yet, so there is nothing to compare against.');
    else {
      parts.push(`Without help a solved task costs <strong>${money(none.perSolved)}</strong>.`);
      const say = (x, label) => {
        if (x.perSolved == null) return;
        const d = none.perSolved - x.perSolved;
        parts.push(`With ${label} it costs <strong>${money(x.perSolved)}</strong>: ${d >= 0 ? `<strong>${money(d)} saved</strong>` : `${money(-d)} more`} per solved task.`);
      };
      say(ai, 'AI help');say(human, `human help at $${w}/h`);
      if (ai.n && ai.estimate) parts.push(`<span class="pg-muted">The AI help given would have taken a person about ${minutes(ai.estimate)} (${money(ai.asPerson)} at $${w}/h).</span>`);
    }
    $('an-headline').innerHTML = parts.join(' ');

    const rows = GROUPS.map(([g, label]) => [label, by[g]]).filter(([, x]) => x.n);
    if (rows.length) rows.push(['All runs', t]);
    $('an-groups').innerHTML = '<thead><tr><th>Group</th><th>Runs</th><th>Solved</th><th>Tokens / run</th><th>Token cost</th><th>Person answering</th><th>Cost / solved task</th><th>If a person had helped</th></tr></thead><tbody>' +
      rows.map(([label, x]) => `<tr><td>${esc(label)}</td><td>${x.n}</td><td>${x.solved} (${pct(x.solved, x.n)})</td>
        <td>${x.n ? (x.tokens / x.n / 1e6).toFixed(1) + 'M' : '—'}</td><td>${money(x.tokenCost)}${x.unpriced ? '*' : ''}</td>
        <td>${x.human ? `${minutes(x.human)} · ${money(x.humanCost)}` : '—'}</td><td class="${x.perSolved == null ? 'na' : ''}">${money(x.perSolved)}</td>
        <td class="${x.estimate ? '' : 'na'}">${x.estimate ? money(x.asPerson) : '—'}</td></tr>`).join('') + '</tbody>';
    if (!all.length) $('an-groups').innerHTML += '<tbody><tr><td colspan="8"><div class="an-empty">Waiting for the first finished run.</div></td></tr></tbody>';
    $('an-note').textContent = t.unpriced ? `* ${t.unpriced} of ${all.length} runs have no recorded token use (older runs, or a model without a list price); token cost and cost per solved task count only the runs that do.` : '';

    $('an-bars').innerHTML = rows.length ? rows.slice(0, -1).map(([label, x]) =>
      `<div class="an-bar"><span>${esc(label)}</span><span class="track"><span class="fill" style="width:${(x.n ? 100 * x.solved / x.n : 0).toFixed(1)}%"></span></span><span class="v">${pct(x.solved, x.n)}</span></div>`).join('')
      : '<div class="an-empty">No runs yet.</div>';

    const tasks = new Map();
    for (const r of all) {const x = tasks.get(r.task) || {n: 0, solved: 0, helped: 0};x.n++;x.solved += r.solved;x.helped += r.group !== 'none';tasks.set(r.task, x);}
    $('an-tasks').innerHTML = tasks.size ? '<thead><tr><th>Task</th><th>Runs</th><th>Solved</th><th>Asked for help</th></tr></thead><tbody>' +
      [...tasks].sort((a, b) => b[1].n - a[1].n).map(([task, x]) => `<tr><td>${esc(task.replace(/_/g, ' '))}</td><td>${x.n}</td><td>${x.solved}</td><td>${x.helped}</td></tr>`).join('') + '</tbody>'
      : '<tbody><tr><td><div class="an-empty">No runs yet.</div></td></tr></tbody>';

    $('an-status').textContent = failed ? 'Could not reach the run list; showing the last results.' : loadedAt ? `Updated ${loadedAt.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})} · ${all.length} finished runs` : 'Loading runs…';
  }

  function renderPrices() {
    $('an-prices').innerHTML = '<thead><tr><th>Model</th><th>New input</th><th>Cached input</th><th>Output</th></tr></thead><tbody>' +
      Object.values(PRICES).map(m => `<tr><td>${esc(m.label)}</td>${m.p.map(v => `<td>$${v < 0.1 ? v.toFixed(3) : v.toFixed(2)}</td>`).join('')}</tr>`).join('') + '</tbody>';
  }

  async function load() {
    try {
      const response = await global.fetch('/api/runs', {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json(), finished = (data.dev_sessions || []).filter(s => FINISHED.has(s.state));
      const next = finished.map(s => (s.experiment_id || s.session_id) + ':' + s.state + ':' + (tokenCount(s) || 0)).sort().join('|');
      failed = false;loadedAt = new Date();
      if (next !== signature) {signature = next;runs = finished.map(summarize);}
    } catch (_) {failed = true;}
    render();
  }

  try {const saved = global.localStorage.getItem(KEY);if (saved != null && saved !== '') $('an-wage').value = saved;} catch (_) {}
  $('an-wage').addEventListener('input', () => {try {global.localStorage.setItem(KEY, String(wage()));} catch (_) {}render();});
  renderPrices();
  let timer = null;
  const schedule = () => {clearTimeout(timer);if (!doc.hidden) timer = setTimeout(async () => {await load();schedule();}, POLL_MS);};
  doc.addEventListener('visibilitychange', () => {if (!doc.hidden) {load();schedule();} else clearTimeout(timer);});
  load();schedule();
  global.HailAnalysis = {summarize, totals, tokenCost, PRICES};
})(window);
