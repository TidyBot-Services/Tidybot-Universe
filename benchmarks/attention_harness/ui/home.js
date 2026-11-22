(function () {
  'use strict';
  // The general cover. Reads /api/home/status only; New run opens the main UI's run dialog,
  // so nothing on this page is tied to one task or starts anything by itself.
  const $ = id => document.getElementById(id);
  const WORDS = {ready: ['ok', 'Ready'], unstable: ['warn', 'Unstable'], blocked: ['bad', 'Blocked'], down: ['bad', 'Down'],
    low: ['warn', 'Low'], checking: ['dim', 'Checking'], unknown: ['dim', 'Unknown']};
  const shell = window.AttentionShell;
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let status = null, firstPaint = true;

  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function dot(kind, pulse) { return el('span', `dot ${kind}${pulse ? ' pulse' : ''}`); }

  const notices = window.AttentionNotices?.createNotices({mount: $('home-notices'), experiment: () => status?.running?.[0]?.experiment_id || null});
  if (notices) window.AttentionNotices.installFetchCapture(notices);

  // Title entrance: letters rise one by one. The first letter of Human, Attention, In and Loop is lit, so the
  // second line reads as the spelling-out of HAIL (11-23, user picked this over a wider-tracked title).
  (function title() {
    let i = 0;
    for (const line of document.querySelectorAll('#headline [data-split]')) {
      const text = line.textContent; line.textContent = '';
      const second = line.classList.contains('l2');
      for (const [k, ch] of [...text].entries()) {
        const s = el('span', 'ch', ch === ' ' ? '\u00a0' : ch); s.style.setProperty('--i', i++);
        if (second && ch !== ' ' && (k === 0 || text[k - 1] === ' ') && !/^the /i.test(text.slice(k))) s.classList.add('cap');
        line.append(s);
      }
    }
  })();

  // Background: the HAIL cover loop. The poster is part of the page; the video is fetched only after the page has loaded
  // and the browser is idle, then fades in over it. Reduced motion keeps the poster only.
  (function background() {
    const video = $('bg-video');
    if (calm || !video) return;
    const start = () => {
      if (video.src) return;
      video.src = video.dataset.src;
      video.addEventListener('playing', () => video.classList.add('on'), {once: true});
      video.play().catch(() => {});
    };
    const later = () => (window.requestIdleCallback || (f => setTimeout(f, 400)))(start, {timeout: 2500});
    document.readyState === 'complete' ? later() : addEventListener('load', later, {once: true});
    document.addEventListener("visibilitychange", () => { if (video.src) document.hidden ? video.pause() : video.play().catch(() => {}); });
  })();

  function instrument(label, state, value, detail) {
    const [kind, word] = WORDS[state] || WORDS.unknown;
    const box = el('div'); box.append(el('div', 'k', label));
    const s = el('div', 's'); s.append(dot(kind), document.createTextNode(value || word)); box.append(s, el('div', 'd', detail || ''));
    return box;
  }

  function renderInstruments(s) {
    const r = s.readiness, inst = $('inst');
    const planner = s.planner_seconds == null ? instrument('PLANNER', 'unknown', 'No data', 'No planner timing in recent runs.')
      : instrument('PLANNER', 'ready', `~${s.planner_seconds} s`, 'Per plan in recent runs · limit 180 s');
    // The public gateway leaves out this machine's Codex account and disk.
    const rows = [r.codex && instrument('CODEX', r.codex.state, null, r.codex.detail), instrument('PARCC GLM', r.glm.state, null, r.glm.detail),
      instrument('PARCC QWEN', r.qwen.state, null, r.qwen.detail), planner, r.disk && instrument('DISK', r.disk.state, r.disk.value, r.disk.detail)].filter(Boolean);
    inst.replaceChildren(...rows);inst.style.gridTemplateColumns = `repeat(${rows.length},1fr)`;
    if (firstPaint && !calm) {  // Staggered entrance once; later refreshes just update in place.
      [...inst.children].forEach((c, i) => c.style.setProperty('--i', i)); inst.classList.add('enter');
      setTimeout(() => inst.classList.remove('enter'), 1600);
    }
  }

  function renderHero(s) {
    const running = s.running[0], go = $('go');
    $('eyebrow').replaceChildren(dot(running ? 'ok' : 'warn', true), document.createTextNode(running ? 'LIVE · A RUN IS GOING' : 'STANDBY · READY FOR THE NEXT RUN'));
    // Remote (11-10, user): several runs share the robot, so New run is always offered; a visitor is sent to the invite page first.
    const remote = document.body.dataset.gateway === '1', guest = document.body.dataset.guest === '1';
    const open = running && !remote;
    go.href = open ? shell.runUrl(running) : guest ? '/login' : '/ui/#new-run';
    $('go-label').textContent = open ? 'OPEN THE RUN' : 'NEW RUN';
  }

  function countUp(node, target) {
    // Animation frames pause in hidden tabs, so the final value is also set by a timer.
    if (document.hidden) { node.textContent = String(target); return; }
    const span = 900;
    setTimeout(() => {
      const begun = performance.now();
      const step = now => { const t = Math.min(1, (now - begun) / span); node.textContent = String(Math.round(target * (1 - Math.pow(1 - t, 3)))); if (t < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    }, 450);
    setTimeout(() => { node.textContent = String(target); }, 450 + span + 100);
  }

  function renderStats(s) {
    const t = s.today, box = $('today'); box.replaceChildren();
    for (const [n, l, bad] of [[t.runs, 'RUNS TODAY'], [t.solved, 'SOLVED', t.solved === 0 && t.runs > 0], [t.attempts, 'ATTEMPTS']]) {
      const d = el('div'), num = el('div', 'n', firstPaint && !calm ? '0' : String(n)); if (bad) num.style.color = 'var(--bad)'; d.append(num, el('div', 'l', l)); box.append(d);
      if (firstPaint && !calm) countUp(num, n);
    }
  }

  function render() { if (!status) return; renderHero(status); renderInstruments(status); renderStats(status); firstPaint = false; }

  function showError(text) { const e = $('error'); e.textContent = text; e.hidden = !text; }

  let loading=false,resumeRefresh=false;
  async function load(refresh) {
    if(document.hidden || loading)return;
    loading=true;
    try {
      const response = await fetch(`/api/home/status${refresh ? '?refresh=1' : ''}`, {cache: 'no-store'});
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || `HTTP ${response.status}`);
      status = body; render(); showError('');
    } catch (error) { showError(`Could not read the current status: ${error.message}. Retrying every 10 seconds.`); } finally {loading=false;if(resumeRefresh&&!document.hidden){resumeRefresh=false;load(false);}}
  }

  document.addEventListener('visibilitychange',()=>{resumeRefresh=false;if(!document.hidden){if(loading)resumeRefresh=true;else load(false);}});
  load(true);
  setInterval(() => load(false), 10000);
})();
