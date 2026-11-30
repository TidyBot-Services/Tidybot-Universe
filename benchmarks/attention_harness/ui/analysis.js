(function (global) {
  'use strict';
  // 11-23 (yishao): live Analysis page. Reads the public run list (/api/runs) every 30 s and redraws when a run
  // finishes. 11-29 (owner, paper eq. 1): a group's cost per solve is J(w) = E[C_DE + w·T_adv] / E[S]: Dev + Eval tokens
  // at public list prices, plus the owners' active time (shown, focused, input in the last 10 s) at the wage the reader
  // enters, over the tasks solved. AI help adds its own tokens (C_adv). Each tier gets the break-even wage w*.
  const doc = global.document, $ = id => doc.getElementById(id);
  const FINISHED = new Set(['completed', 'failed', 'cancelled', 'needs_review']);
  const GROUPS = [['none', 'No help'], ['advisor', 'AI help'], ['human', 'Human help'], ['unknown', 'Help, helper not recorded']];
  const POLL_MS = 30000, KEY = 'hail.analysis.wage';
  // Prices and the token cost of a run are shared with the run list's score (lite_model.js, 11-25).
  const PRICES = global.LiteModel.PRICES;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => (typeof v === 'number' && isFinite(v) ? v : 0);
  let runs = [], signature = '', loadedAt = null, failed = false;

  const tokenCost = global.LiteModel.tokenCost;
  const tokenCount = s => s.token_usage ? num(s.token_usage.dev?.input) + num(s.token_usage.dev?.output) + num(s.token_usage.dev?.unsplit) + num(s.token_usage.calls) : null;
  const L = global.LiteModel, tierOf = new Map(L.TASK_BUNDLES.flatMap(b => b.tasks.map(t => [t, b.tier])));

  function summarize(s) {
    const att = (s.agent_resources || {}).attention || {}, by = att.help_by_provider || null;
    const helps = num(att.help_count), humanHelps = by ? num(by.human) + num(by.human_assisted) : 0;
    const group = helps === 0 ? 'none' : !by ? 'unknown' : humanHelps > 0 ? 'human' : 'advisor';
    const cost = L.runScore(s);
    return {id: s.experiment_id || s.session_id, task: s.task_id || 'unknown', tier: tierOf.get(s.task_id) || null, state: s.state,
            solved: cost.solved > 0, group, helps, cost,
            humanSeconds: cost.helpSeconds,                         // T_adv: the owner's active time (11-29; was the reply wait)
            estimateSeconds: num(att.hint_human_seconds),          // what the same help would take a person
            tokens: tokenCount(s), tokenCost: tokenCost(s), advisorCost: cost.advisor, advisorStatus: cost.advisorStatus};
  }

  const wage = () => Math.max(0, parseFloat($('an-wage').value) || 0);
  const money = v => v == null ? '—' : v >= 100 ? '$' + Math.round(v).toLocaleString() : '$' + v.toFixed(2);
  const minutes = s => s >= 3600 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 60) + ' min';
  const pct = (a, b) => b ? Math.round(100 * a / b) + '%' : '—';

  // A group's numbers at wage w. perSolved = J(w) over the runs whose tokens are priced; advisor = the AI Advisor's tokens
  // (C_adv) of the runs that have them split; noSplit = runs with Advisor answers but no split (counted nowhere).
  function totals(list, w) {
    const solved = list.filter(r => r.solved).length, priced = list.filter(r => r.tokenCost != null);
    const human = list.reduce((a, r) => a + r.humanSeconds, 0), estimate = list.reduce((a, r) => a + r.estimateSeconds, 0);
    const tokens = list.reduce((a, r) => a + (r.tokens || 0), 0), tokenCost = priced.reduce((a, r) => a + r.tokenCost, 0);
    const humanCost = human / 3600 * w, split = list.filter(r => r.advisorCost != null);
    const parts = L.groupParts(list.map(r => ({cost: r.cost})));
    return {n: list.length, solved, human, estimate, tokens, tokenCost: priced.length ? tokenCost : null, humanCost,
            unpriced: list.length - priced.length, perSolved: L.groupJ(parts, w), asPerson: estimate / 3600 * w,
            advisor: split.length ? split.reduce((a, r) => a + r.advisorCost, 0) : null,
            noSplit: list.filter(r => r.advisorStatus === 'unsplit' && r.group !== 'none' && r.group !== 'human').length};
  }
  // 11-29 (owner, paper): per tier, J(w) without help, with AI help (its Advisor tokens added) and with human help, and
  // the break-even wage w*: J_human(w*) = J_AI. AI-help runs without an Advisor token split are left out of J_AI.
  function tierRows(all, w) {
    const parts = (list, adv) => L.groupParts(list.map(r => ({cost: r.cost})), adv ? (_, c) => c.advisor : null);
    return [...L.TASK_BUNDLES.map(b => [b.tier, all.filter(r => r.tier === b.tier)]), ['All tiers', all.filter(r => r.tier)]].map(([tier, list]) => {
      const none = parts(list.filter(r => r.group === 'none')), ai = parts(list.filter(r => r.group === 'advisor'), true), human = parts(list.filter(r => r.group === 'human'));
      return {tier, n: list.length, solved: list.filter(r => r.solved).length, none: L.groupJ(none, w), ai: L.groupJ(ai, w), human: L.groupJ(human, w),
              left: list.filter(r => r.group === 'advisor' && r.advisorCost == null).length, star: L.breakEven(human, ai), nHuman: human.n, nAi: ai.n};
    });
  }
  const WHY = {no_human_solve: 'N/A: no human-helped run solved its task yet', human_dearer: 'N/A: human help costs more even at $0/h',
               no_ai_solve: 'Human help is cheaper at any wage: AI help solved nothing yet', always_cheaper: 'Human help is cheaper at any wage'};
  const starText = x => x.why === 'ok' ? money(x.wage) + '/h' : x.why === 'no_ai_solve' || x.why === 'always_cheaper' ? 'Any wage' : 'N/A';

  function render() {
    const w = wage(), all = runs, t = totals(all, w);
    const by = Object.fromEntries(GROUPS.map(([g]) => [g, totals(all.filter(r => r.group === g), w)]));
    $('an-kpis').innerHTML = [
      [all.length, 'finished runs'], [`${t.solved} <small class="pg-muted">(${pct(t.solved, all.length)})</small>`, 'solved on all 3 scenes'],
      [all.filter(r => r.group !== 'none').length, 'runs that asked for help'], [minutes(t.human), 'active human time'],
      [t.tokens ? (t.tokens / 1e6).toFixed(0) + 'M' : '—', 'tokens'], [money(t.tokenCost), `Dev + Eval tokens · AI Advisor ${money(t.advisor)}`]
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
      say(ai, 'AI help');say(human, `human help at $${w}/h of active time`);
      if (ai.n && ai.estimate) parts.push(`<span class="pg-muted">The AI help given would have taken a person about ${minutes(ai.estimate)} (${money(ai.asPerson)} at $${w}/h).</span>`);
    }
    $('an-headline').innerHTML = parts.join(' ');

    const rows = GROUPS.map(([g, label]) => [label, by[g]]).filter(([, x]) => x.n);
    if (rows.length) rows.push(['All runs', t]);
    $('an-groups').innerHTML = '<thead><tr><th>Group</th><th>Runs</th><th>Solved</th><th>Tokens / run</th><th>Dev + Eval</th><th>AI Advisor</th><th>Active human time</th><th>Cost / solved task</th><th>If a person had helped</th></tr></thead><tbody>' +
      rows.map(([label, x]) => `<tr><td>${esc(label)}</td><td>${x.n}</td><td>${x.solved} (${pct(x.solved, x.n)})</td>
        <td>${x.n ? (x.tokens / x.n / 1e6).toFixed(1) + 'M' : '—'}</td><td>${money(x.tokenCost)}${x.unpriced ? '*' : ''}</td>
        <td class="${x.advisor == null ? 'na' : ''}">${x.advisor == null ? (x.noSplit ? 'Not separable' : '—') : money(x.advisor) + (x.noSplit ? '†' : '')}</td>
        <td>${x.human ? `${minutes(x.human)} · ${money(x.humanCost)}` : '—'}</td><td class="${x.perSolved == null ? 'na' : ''}">${money(x.perSolved)}</td>
        <td class="${x.estimate ? '' : 'na'}">${x.estimate ? money(x.asPerson) : '—'}</td></tr>`).join('') + '</tbody>';
    if (!all.length) $('an-groups').innerHTML += '<tbody><tr><td colspan="9"><div class="an-empty">Waiting for the first finished run.</div></td></tr></tbody>';
    $('an-note').textContent = [t.unpriced ? `* ${t.unpriced} of ${all.length} runs have no recorded token use (older runs, or a model without a list price); token cost and cost per solved task count only the runs that do.` : '',
      t.noSplit ? `† ${t.noSplit} runs with AI help have no separate record of the Advisor's tokens (older runs), so their Advisor cost is not shown and they are left out of the AI-help cost per solve by tier.` : ''].filter(Boolean).join(' ');

    // 11-29 (owner, paper): by tier, with the break-even wage.
    const tiers = tierRows(all, w);
    $('an-tiers').innerHTML = '<thead><tr><th>Tier</th><th>Runs</th><th>Solved</th><th>Cost / solve, no help</th><th>AI help</th><th>Human help</th><th>Break-even wage w*</th></tr></thead><tbody>' +
      tiers.map(x => `<tr${x.tier === 'All tiers' ? ' class="an-total"' : ''}><td>${esc(x.tier)}</td><td>${x.n}</td><td>${x.solved} (${pct(x.solved, x.n)})</td>
        <td class="${x.none == null ? 'na' : ''}">${money(x.none)}</td><td class="${x.ai == null ? 'na' : ''}">${money(x.ai)}${x.left ? '†' : ''}</td>
        <td class="${x.human == null ? 'na' : ''}">${money(x.human)}</td>
        <td class="${x.star.why === 'ok' ? 'an-star' : 'na'}" data-wstar="${esc(x.star.why)}" title="${esc(x.star.why === 'ok' ? `Human help is cheaper per solve than AI help below ${money(x.star.wage)} an hour of active time, and dearer above it.` : WHY[x.star.why])}">${esc(starText(x.star))}</td></tr>`).join('') + '</tbody>';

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

  // 11-25 (user): prices are OpenRouter's, read by the server once a day; the table lists the models the runs used.
  let serverPrices = null;
  function renderPrices() {
    const rows = serverPrices && Object.keys(serverPrices.models || {}).length
      ? Object.entries(serverPrices.models).sort(([a], [b]) => a.localeCompare(b)).map(([id, p]) => ({label: id, p}))
      : Object.values(PRICES);
    $('an-prices').innerHTML = '<thead><tr><th>Model</th><th>New input</th><th>Cached input</th><th>Output</th></tr></thead><tbody>' +
      rows.map(m => `<tr><td>${esc(m.label)}</td>${m.p.map(v => `<td>$${v < 0.1 ? v.toFixed(3) : v.toFixed(2)}</td>`).join('')}</tr>`).join('') + '</tbody>';
    const when = $('an-prices-read');
    if (when) when.textContent = serverPrices && serverPrices.read_at ? new Date(serverPrices.read_at * 1000).toLocaleDateString('en-US', {year: 'numeric', month: 'short', day: 'numeric'}) : 'not yet (built-in copy)';
  }

  async function load() {
    try {
      const response = await global.fetch('/api/runs', {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json(), finished = (data.dev_sessions || []).filter(s => FINISHED.has(s.state));
      if (data.prices && global.LiteModel.setPrices) {global.LiteModel.setPrices(data.prices.models);serverPrices = data.prices;renderPrices();signature = '';}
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
