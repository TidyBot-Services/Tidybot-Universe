(function (global) {
  'use strict';
  // 11-23 (yishao): live Analysis page. Reads the public run list (/api/runs) every 30 s and redraws when a run
  // finishes. Each finished run is priced as tokens × token price + human hours × wage; the reader sets both.
  const doc = global.document, $ = id => doc.getElementById(id);
  const FINISHED = new Set(['completed', 'failed', 'cancelled', 'needs_review']);
  const GROUPS = [['none', 'No help'], ['advisor', 'AI Advisor help'], ['human', 'Human help'], ['unknown', 'Help, source not recorded']];
  const POLL_MS = 30000, KEY = 'hail.analysis.prices';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => (typeof v === 'number' && isFinite(v) ? v : 0);
  let runs = [], signature = '', loadedAt = null, failed = false;

  // One finished run in the terms the page needs.
  function summarize(s) {
    const res = s.agent_resources || {}, att = res.attention || {}, by = att.help_by_provider || null;
    const helps = num(att.help_count), humanHelps = by ? num(by.human) + num(by.human_assisted) : 0;
    const group = helps === 0 ? 'none' : !by ? 'unknown' : humanHelps > 0 ? 'human' : 'advisor';
    const actual = num(att.actual_human_seconds), estimate = num(att.hint_human_seconds);
    const tokens = typeof s.tokens_used === 'number' ? s.tokens_used : null;  // not in the run list yet
    return {id: s.experiment_id || s.session_id, task: s.task_id || 'unknown', model: s.model || '', state: s.state,
            solved: s.state === 'completed' && s.reason === 'native_success', group, helps,
            humanSeconds: group === 'human' && actual > 0 ? actual : estimate, measured: group === 'human' && actual > 0, tokens,
            finishedAt: num(s.updated_at)};
  }

  function prices() {return {wage: Math.max(0, parseFloat($('an-wage').value) || 0), token: Math.max(0, parseFloat($('an-token').value) || 0)};}
  const money = v => v == null ? '—' : v >= 100 ? '$' + Math.round(v).toLocaleString() : '$' + v.toFixed(2);
  const minutes = s => s >= 3600 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 60) + ' min';
  const pct = (a, b) => b ? Math.round(100 * a / b) + '%' : '—';

  function totals(list, p) {
    const solved = list.filter(r => r.solved).length, human = list.reduce((a, r) => a + r.humanSeconds, 0);
    const known = list.length > 0 && list.every(r => r.tokens != null), tokens = known ? list.reduce((a, r) => a + r.tokens, 0) : null;
    const humanCost = human / 3600 * p.wage, tokenCost = tokens == null ? null : tokens / 1e6 * p.token;
    const cost = tokenCost == null ? null : humanCost + tokenCost;
    return {n: list.length, solved, human, tokens, humanCost, tokenCost, cost, perSolved: cost != null && solved ? cost / solved : null,
            humanPerSolved: solved ? humanCost / solved : null};
  }

  function render() {
    const p = prices(), all = runs, helped = all.filter(r => r.group !== 'none');
    const t = totals(all, p), tokensKnown = t.tokens != null;
    $('an-kpis').innerHTML = [
      [all.length, 'finished runs'], [`${t.solved} <small class="pg-muted">(${pct(t.solved, all.length)})</small>`, 'solved on all 3 scenes'],
      [helped.length, 'runs that asked for help'], [minutes(t.human), 'human time (measured or estimated)'],
      [tokensKnown ? (t.tokens / 1e6).toFixed(1) + 'M' : '—', tokensKnown ? 'tokens' : 'tokens (not published yet)']
    ].map(([v, k]) => `<div class="an-kpi"><b>${v}</b><span>${esc(k)}</span></div>`).join('');

    const none = totals(all.filter(r => r.group === 'none'), p), withHelp = totals(helped, p);
    let headline;
    if (!all.length) headline = 'No finished runs yet. Results appear here as soon as the first run finishes.';
    else if (!tokensKnown) headline = `Token use per run is not published yet, so only the human side is priced: help cost <strong>${money(withHelp.humanPerSolved)}</strong> of human time per solved task at $${p.wage}/h.`;
    else if (none.perSolved == null || withHelp.perSolved == null) headline = 'Not enough solved runs in both groups to compare yet.';
    else {
      const saved = none.perSolved - withHelp.perSolved;
      headline = saved >= 0
        ? `With help, a solved task costs <strong>${money(withHelp.perSolved)}</strong> against ${money(none.perSolved)} without: help saves <strong>${money(saved)}</strong> per solved task.`
        : `With help, a solved task costs <strong>${money(withHelp.perSolved)}</strong> against ${money(none.perSolved)} without: at these prices help costs <strong>${money(-saved)}</strong> more per solved task.`;
    }
    $('an-headline').innerHTML = headline;

    const rows = GROUPS.map(([g, label]) => [label, totals(all.filter(r => r.group === g), p)]).filter(([, x]) => x.n);
    rows.push(['All runs', t]);
    $('an-groups').innerHTML = '<thead><tr><th>Group</th><th>Runs</th><th>Solved</th><th>Human time / run</th><th>Tokens / run</th><th>Human cost</th><th>Token cost</th><th>Cost / solved task</th></tr></thead><tbody>' +
      (rows.length > 1 ? rows : []).map(([label, x]) => `<tr><td>${esc(label)}</td><td>${x.n}</td><td>${x.solved} (${pct(x.solved, x.n)})</td>
        <td>${x.n ? minutes(x.human / x.n) : '—'}</td><td class="${x.tokens == null ? 'na' : ''}">${x.tokens == null ? '—' : (x.tokens / x.n / 1e6).toFixed(2) + 'M'}</td>
        <td>${money(x.humanCost)}</td><td class="${x.tokenCost == null ? 'na' : ''}">${money(x.tokenCost)}</td><td class="${x.perSolved == null ? 'na' : ''}">${money(x.perSolved)}</td></tr>`).join('') + '</tbody>';
    if (!all.length) $('an-groups').innerHTML += '<tbody><tr><td colspan="8"><div class="an-empty">Waiting for the first finished run.</div></td></tr></tbody>';
    const measured = all.filter(r => r.measured).length;
    $('an-note').textContent = all.length ? `Human time is measured for ${measured} of ${helped.length} runs with help; the rest use the benchmark's estimate.` : '';

    $('an-bars').innerHTML = rows.length > 1 ? rows.slice(0, -1).map(([label, x]) => {
      const rate = x.n ? x.solved / x.n : 0;
      return `<div class="an-bar"><span>${esc(label)}</span><span class="track"><span class="fill" style="width:${(rate * 100).toFixed(1)}%"></span></span><span class="v">${pct(x.solved, x.n)}</span></div>`;
    }).join('') : '<div class="an-empty">No runs yet.</div>';

    const tasks = new Map();
    for (const r of all) {const x = tasks.get(r.task) || {n: 0, solved: 0, helped: 0};x.n++;x.solved += r.solved;x.helped += r.group !== 'none';tasks.set(r.task, x);}
    $('an-tasks').innerHTML = tasks.size ? '<thead><tr><th>Task</th><th>Runs</th><th>Solved</th><th>Asked for help</th></tr></thead><tbody>' +
      [...tasks].sort((a, b) => b[1].n - a[1].n).map(([task, x]) => `<tr><td>${esc(task.replace(/_/g, ' '))}</td><td>${x.n}</td><td>${x.solved}</td><td>${x.helped}</td></tr>`).join('') + '</tbody>'
      : '<tbody><tr><td><div class="an-empty">No runs yet.</div></td></tr></tbody>';

    $('an-status').textContent = failed ? 'Could not reach the run list; showing the last results.' : loadedAt ? `Updated ${loadedAt.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})} · ${all.length} finished runs` : 'Loading runs…';
  }

  async function load() {
    try {
      const response = await global.fetch('/api/runs', {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json(), list = (data.dev_sessions || []).filter(s => FINISHED.has(s.state)).map(summarize);
      const next = list.map(r => r.id + ':' + r.state).sort().join('|');
      failed = false;loadedAt = new Date();
      if (next !== signature) {signature = next;runs = list;}
    } catch (_) {failed = true;}
    render();
  }

  try {const saved = JSON.parse(global.localStorage.getItem(KEY) || 'null');if (saved) {if (saved.wage != null) $('an-wage').value = saved.wage;if (saved.token != null) $('an-token').value = saved.token;}} catch (_) {}
  for (const id of ['an-wage', 'an-token']) $(id).addEventListener('input', () => {try {global.localStorage.setItem(KEY, JSON.stringify(prices()));} catch (_) {}render();});
  let timer = null;
  const schedule = () => {clearTimeout(timer);if (!doc.hidden) timer = setTimeout(async () => {await load();schedule();}, POLL_MS);};
  doc.addEventListener('visibilitychange', () => {if (!doc.hidden) {load();schedule();} else clearTimeout(timer);});
  load();schedule();
  global.HailAnalysis = {summarize, totals};
})(window);
