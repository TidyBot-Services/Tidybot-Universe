/* 11-28 (owner, "DIY hint"): the mark-up editor for a person's hint.
 * Opened from a help request's frame card or the pen by the hint box. A timeline of the practices before the request picks
 * the moment (click) or a stretch (drag). The picture area shows the 3D view by default (free_view.html in its hint mode:
 * pick object, freehand line on the surfaces, 3D path with its height shadow) with a switch to the camera pictures (marker, arrow, circle,
 * keep-clear cross). Marks are numbered in one list; a text box and Cancel / Send hint below.
 * live.js gives everything the editor needs in open(ctx); the editor never reads the page's state itself.
 *
 * ctx: {title, question, deadline (epoch s) | null, practices: [{tryNo, executionId, why, fail, duration, videos: [{view, label, url}],
 *       freeView (bundle base) | null, frameAt(t) -> 3D frame | null}], start: {executionId, start, end, at},
 *       readOnly, sent: {anchor, marks, picture (url), text} (read-only), text, onSend(payload) -> Promise, onText(text), onJump(anchor)}
 */
(function (global) {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COLOURS = [['#f5b800', 'Yellow'], ['#2f6fd6', 'Blue'], ['#d33', 'Red']];
  const KIND_COLOUR = {pick: '#f5b800', path3d: '#2f6fd6', draw3d: '#f5b800', arrow: '#2f6fd6', cross: '#d33', circle: '#f5b800', marker: '#f5b800'};
  const CAM_TOOLS = [['marker', 'Marker', '<path d="M3 15l2-6 7-7 3 3-7 7z"/>'], ['arrow', 'Arrow', '<path d="M3 15L15 3M15 3h-7M15 3v7"/>'],
    ['circle', 'Circle', '<circle cx="9" cy="9" r="6"/>'], ['cross', 'Keep clear cross', '<path d="M4 4l10 10M14 4L4 14"/>'], ['eraser', 'Eraser', '<rect x="3" y="7" width="12" height="7" rx="2"/>']];
  // 11-29 (owner: "我有点不知所措 不知道能做些什么"): each tool has an icon and a one-line tip, shown on the picture while it is on.
  const TOOLS_3D = [
    ['orbit', 'Look around', '<path d="M9 3a6 6 0 1 0 6 6"/><path d="M15 4v5h-5"/>', 'Drag to turn the view · scroll to zoom · right-drag to pan'],
    ['pick', 'Pick object', '<path d="M4 3l10 5-4 1.5L8.5 14z"/>', 'Click a thing in the scene: it gets a number and its name'],
    ['draw3d', 'Draw', '<path d="M3 15l2-6 7-7 3 3-7 7z"/>', 'Drag over the scene to draw · the line sticks to the surfaces under it'],
    ['path3d', '3D path', '<path d="M3 14c3-8 9 0 12-9"/><circle cx="3" cy="14" r="1.4"/><circle cx="15" cy="5" r="1.4"/>', 'Click points along the way the arm should go · double-click to finish']];
  // 11-29 (owner): the picture's own buttons, top right: hide or show the toolbar, full screen.
  const TOOLS_ICON = '<rect x="2" y="3" width="14" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M2 11h14M7 13.4l2-1.4 2 1.4" fill="none" stroke="currentColor" stroke-width="1.6"/>';
  const FULL_ICON = '<path d="M2.5 6.5v-4h4M15.5 6.5v-4h-4M2.5 11.5v4h4M15.5 11.5v4h-4" fill="none" stroke="currentColor" stroke-width="1.7"/>';
  const UNFULL_ICON = '<path d="M6.5 2.5v4h-4M11.5 2.5v4h4M6.5 15.5v-4h-4M11.5 15.5v-4h4" fill="none" stroke="currentColor" stroke-width="1.7"/>';
  const SEND_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  const CAM_TIP = {marker: 'Drag on the picture to draw', arrow: 'Drag from where to where', circle: 'Drag a box around a thing to circle it', cross: 'Click a spot the arm must keep clear of', eraser: 'Click a mark to remove it'};
  // A stretch before the stop, shaded on the timeline as "where it went wrong" (the stop itself is the red tick). A practice
  // that stopped with no stop time recorded ended at its stop, so its last seconds are shaded.
  const TROUBLE_BEFORE = 5, TROUBLE_AFTER = 1;
  const trouble = p => {
    if (!p) return null;
    const d = Math.max(1, p.duration || 10), at = p.fail != null ? p.fail : p.why && p.duration ? d : null;
    return at == null ? null : [Math.max(0, at - TROUBLE_BEFORE), Math.min(d, at + TROUBLE_AFTER)];
  };
  const LIFTS = [['0.06', 'Low'], ['0.15', 'Mid'], ['0.3', 'High']];
  const VIEW_LABEL = {external: 'Overview', overview: 'Overview', side: 'Side', top: 'Top', left_wrist: 'Wrist', right_wrist: 'Right wrist'};
  const secs = s => `${Math.round(s)} s`;
  const moment = (p, a, b) => `${typeof p === 'string' ? p : 'Practice ' + p} · ${Math.abs(b - a) < 0.5 ? 'at ' + secs(a) : `${Math.round(a)}–${secs(b)}`}`;
  // What each mark says in the list, in plain words (the server writes Dev's sentences from the same fields).
  const SIDE = {top: 'top', bottom: 'underside', front: 'side facing the robot', back: 'far side', left: 'left side', right: 'right side'};
  function markText(m) {
    const name = m.label || m.object;
    if (m.kind === 'pick') return `<b>${esc(name || 'unnamed part')}</b> · picked in 3D${m.side ? ` · ${esc(SIDE[m.side])}` : ''}`;
    if (m.kind === 'path3d') return `<b>path</b>${m.from_object ? ` · from ${esc(m.from_object)}` : ''}${m.over_object ? ` · over ${esc(m.over_object)}` : ''}${m.to_object ? ` · to ${esc(m.to_object)}` : ''}${m.direction && m.direction.length ? ` · ${esc(m.direction.join(', '))}` : ''}`;
    if (m.kind === 'draw3d') return `<b>drawn</b> in 3D${m.from_object ? ` · from ${esc(m.from_object)}` : ''}${m.to_object ? ` · to ${esc(m.to_object)}` : ''}${name && !m.from_object && !m.to_object ? ` · over ${esc(name)}` : ''}`;
    if (m.kind === 'cross') return `<b>keep clear</b>${name ? `: ${esc(name)}` : ''}`;
    if (m.kind === 'arrow') return `<b>arrow</b>${name ? `: ${esc(name)}` : ''}`;
    if (m.kind === 'circle') return `<b>circled</b>${name ? `: ${esc(name)}` : ''}`;
    return `<b>marked</b>${name ? `: ${esc(name)}` : ''}`;
  }
  // Only the fields the server takes; drawing helpers (colour, box, ground) stay here.
  const WIRE = ['kind', 'object', 'label', 'side', 'from_object', 'to_object', 'over_object', 'direction', 'points', 'view', 'colour'];
  const wire = (m, n) => Object.fromEntries([['n', n], ...WIRE.filter(k => m[k] !== undefined && m[k] !== '' && !(Array.isArray(m[k]) && !m[k].length)).map(k => [k, m[k]])]);

  let box = null;
  function close() {
    if (!box) return;
    box.cleanup.forEach(f => { try { f(); } catch (_) {} });
    box.el.remove(); box = null;
    document.documentElement.classList.remove('he-open');
  }

  function open(ctx) {
    close();
    const practices = (ctx.practices || []).filter(Boolean);
    const start = ctx.start || {};
    const state = {
      mode: ctx.readOnly ? 'sent' : (ctx.mode || (practices.some(p => p.freeView) ? '3d' : 'camera')),
      practice: practices.find(p => p.executionId === start.executionId) || practices[practices.length - 1] || null,
      a: start.start ?? 0, b: start.end ?? 0, t: start.at ?? start.end ?? 0,
      view: null, tool: 'marker', tool3d: 'orbit', colour: COLOURS[0][0], colour3d: COLOURS[0][0], lift: '0.15', picked: false,
      marks3d: [], marksCam: [], pathOpen: 0, busy: false, error: '', ready3d: false,
    };
    if (state.practice && !state.view) state.view = (state.practice.videos[0] || {}).view || null;
    const el = document.createElement('div');
    el.className = 'he-shade'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', ctx.title || 'Mark up');
    document.body.append(el); document.documentElement.classList.add('he-open');
    box = {el, cleanup: []};
    const $ = sel => el.querySelector(sel);

    // ---------- layout ----------
    // 11-29 round 2 (owner: "是不是不需要出现 p？是不是default 出现attempt的replay，而且应该是类似于一个控件去进行切换的…时间轴应该放在
    // 视频里，然后再下面标注关键错误的位置"): a recording switcher (newest first, the one the robot asks about by default) instead of
    // the P1…Pn strip; the time axis is the player's scrubber under the picture, with the key errors marked under it.
    const steps = ctx.readOnly ? '' : `<ol class="he-steps" data-he-steps aria-label="How to give a hint">
        <li data-he-step="1"><i>1</i><span><b>Moment</b><small data-he-step-1>Scrub the bar under the picture · red marks = where it went wrong</small></span></li>
        <li data-he-step="2"><i>2</i><span><b>Mark</b><small data-he-step-2>Optional · pick a tool on the picture</small></span></li>
        <li data-he-step="3"><i>3</i><span><b>Say</b><small data-he-step-3>${ctx.lookOnly ? 'You can send a hint while the robot is asking' : 'Type below, then send'}</small></span></li></ol>`;
    const modeSwitch = ctx.readOnly ? '' : `<div class="he-seg" role="group" aria-label="Picture"><button type="button" data-he-mode="camera">Camera picture</button><button type="button" data-he-mode="3d"${practices.some(p => p.freeView) ? '' : ' disabled title="No 3D view for these recordings"'}><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1l6 3.5v7L8 15l-6-3.5v-7z M8 8l6-3.5 M8 8v7 M8 8L2 4.5"/></svg>3D</button></div>`;
    const foot = ctx.readOnly
      ? `<div class="he-foot"><span class="he-chip" data-he-chip></span><p class="he-sent-text">${esc((ctx.sent && ctx.sent.text) || '')}</p><span class="he-grow"></span>${ctx.onJump ? '<button type="button" class="he-btn" data-he-jump>Show in the replay</button>' : ''}<button type="button" class="he-btn primary" data-he-close>Close</button></div>`
      : `<div class="he-foot he-dock"><div class="he-dock-box${ctx.lookOnly ? ' off' : ''}">
          <label class="he-sr" for="he-text">Hint text</label><textarea id="he-text" class="he-text" rows="1" maxlength="2000"${ctx.lookOnly ? ' disabled' : ''} placeholder="${ctx.lookOnly ? 'You can send a hint while the robot is asking' : 'Say what the robot should do · refer to marks by their number'}">${esc(ctx.text || '')}</textarea>
          <div class="he-dock-row"><span class="he-chip" data-he-chip></span><span class="he-why" data-he-why></span><span class="he-grow"></span>
            <button type="button" class="he-link" data-he-close>${ctx.lookOnly ? 'Close' : 'Cancel'}</button>${ctx.lookOnly ? '' : `<button type="button" class="he-send" data-he-send aria-label="Send hint" title="Send hint">${SEND_ICON}</button>`}</div></div></div>`;
    // 11-29 (owner, layout A + B's right column): the three steps are one compact line in the head (each step's detail is
    // its tooltip), the practice picker and the picture buttons sit on the video, the marks keep the right column.
    el.innerHTML = `<div class="he-box">
      <div class="he-head"><b class="he-title">${esc(ctx.title || 'Mark up')}</b>${ctx.question ? `<span class="he-q" title="${esc(ctx.question)}">“${esc(ctx.question)}”</span>` : ''}<span class="he-grow"></span>
        ${steps}${ctx.deadline ? '<span class="he-left" data-he-left></span>' : ''}${modeSwitch}
        <button type="button" class="he-x" data-he-close aria-label="${ctx.readOnly ? 'Close' : 'Close without sending'}">✕</button></div>
      <div class="he-main"><div class="he-col">
        <div class="he-player" data-he-player>
          <div class="he-recrow"><span class="he-rec" data-he-recwrap></span><span class="he-views" data-he-views></span><span class="he-about" data-he-about hidden></span></div>
          <div class="he-pbtns">${ctx.readOnly ? '' : `<button type="button" class="he-pbtn" data-he-hidetools aria-pressed="false" aria-label="Hide toolbar" title="Hide toolbar"><svg viewBox="0 0 18 18" aria-hidden="true">${TOOLS_ICON}</svg></button>`}<button type="button" class="he-pbtn" data-he-full aria-label="Full screen" title="Full screen"><svg viewBox="0 0 18 18" aria-hidden="true">${FULL_ICON}</svg></button></div>
          <div class="he-stage" data-he-stage></div><div class="he-scrub" data-he-scrub></div></div></div>
        <aside class="he-side"><b>Marks</b><ol class="he-marks" data-he-marks></ol><p class="he-note" data-he-note></p></aside></div>
      ${foot}<p class="he-err" role="alert" data-he-err></p></div>`;

    // ---------- which recording ----------
    const nameOf = p => p.name || 'Practice ' + p.tryNo;
    const statusOf = p => p.fail != null ? `stopped at ${secs(p.fail)}${p.why ? ' · ' + p.why : ''}` : p.why ? `stopped · ${p.why}` : 'ran to the end';
    function drawRec() {
      const p = state.practice, wrap = $('[data-he-recwrap]'); if (!wrap) return;
      if (!p) { wrap.innerHTML = ''; return; }
      const list = practices.slice().reverse();
      wrap.innerHTML = `<button type="button" class="he-recbtn" data-he-rec aria-haspopup="listbox" aria-expanded="false"${ctx.readOnly || list.length < 2 ? ' disabled' : ''}><b>${esc(nameOf(p))}</b><small>${esc(statusOf(p))}</small>${list.length > 1 && !ctx.readOnly ? '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 4.5l3 3 3-3"/></svg>' : ''}</button>
        <ul class="he-recmenu" role="listbox" aria-label="Recording" data-he-recmenu hidden>${list.map(q => `<li role="option" aria-selected="${q === p}"><button type="button" data-he-pick="${esc(q.executionId)}"><b>${esc(nameOf(q))}</b><small>${esc(statusOf(q))}</small>${q.executionId === start.executionId ? '<em>the robot asks about this one</em>' : ''}</button></li>`).join('')}</ul>`;
    }

    // ---------- the scrubber (the player's time axis) and the error marks under it ----------
    const scrub = $('[data-he-scrub]');
    const dur = () => Math.max(1, (state.practice && state.practice.duration) || (video && Number.isFinite(video.duration) && video.duration) || 10);
    const clock = t => { const v = Math.max(0, Math.round(t)); return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`; };
    function drawScrub() {
      const p = state.practice; if (!p) { scrub.innerHTML = ''; return; }
      const d = dur(), pc = x => `${Math.max(0, Math.min(1, x / d)) * 100}%`, tr = trouble(p);
      const marks = (p.errors || []).filter(e => e.at <= d + 0.5);
      // The stop: at its recorded time, or at the end of a recording that stopped with no time recorded (it ended there).
      const stopAt = p.fail != null ? p.fail : p.why && p.duration ? d : null;
      if (stopAt != null && !marks.some(e => Math.abs(e.at - stopAt) < 0.75)) marks.push({at: stopAt, stop: true, why: p.why});
      marks.forEach(e => { if (stopAt != null && Math.abs(e.at - stopAt) < 0.75) { e.stop = true; e.why = p.why || e.why; } });
      marks.sort((a, b) => a.at - b.at);
      const label = e => `${e.stop ? 'Stopped' : e.refused ? 'Refused' : 'Failed'} at ${secs(e.at)}${e.why ? ' · ' + e.why : ''}`;
      scrub.innerHTML = `<button type="button" class="he-play" data-he-play aria-label="Play" title="Play"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9-5.5z"/></svg></button>
        <span class="he-clock" data-he-clock></span>
        <div class="he-rail" data-he-rail title="${ctx.readOnly ? '' : 'Click to pick the moment · drag for a stretch'}">
          <div class="he-rail-track">${tr ? `<i class="he-trouble" data-he-trouble style="left:${pc(tr[0])};width:${(tr[1] - tr[0]) / d * 100}%" title="Went wrong around ${Math.round(tr[0])}–${secs(tr[1])} · click to use this stretch"></i>` : ''}<i class="he-range" data-he-range></i><i class="he-fillbar" data-he-fill></i><i class="he-knob" data-he-playhead></i></div>
          <div class="he-errs" aria-label="Where it went wrong">${marks.map(e => `<button type="button" class="he-errmark${e.stop ? ' stop' : ''}${e.at / d > 0.82 ? ' end' : e.at / d < 0.12 ? ' start' : ''}" data-he-errat="${e.at}" style="left:${pc(e.at)}" aria-label="${esc(label(e))}"><i></i><span class="he-errtip">${esc(label(e))}</span>${e.stop ? `<span class="he-errlabel">stopped ${secs(e.at)}</span>` : ''}</button>`).join('')}</div>
        </div>`;
      placeRange();
    }
    function placeRange() {
      const p = state.practice; if (!p || !scrub.firstChild) return;
      const d = dur(), pc = x => `${Math.max(0, Math.min(1, x / d)) * 100}%`, lo = Math.min(state.a, state.b), hi = Math.max(state.a, state.b);
      const range = $('[data-he-range]'); range.style.left = pc(lo); range.style.width = hi - lo < 0.5 ? '0' : `${(hi - lo) / d * 100}%`; range.classList.toggle('dot', hi - lo < 0.5);
      if (hi - lo < 0.5) range.style.left = pc(lo);
      // 11-29 (owner): say what the yellow box is. On the stretch where it went wrong it is where Dev asks for help.
      const tr = trouble(p), onTrouble = tr && Math.abs(lo - tr[0]) < 0.5 && (Math.abs(hi - tr[1]) < 0.5 || (p.fail != null && Math.abs(hi - p.fail) < 0.5));
      range.dataset.tag = onTrouble ? (ctx.readOnly ? 'Dev asked for help here' : 'Dev asks for your help here') : (ctx.readOnly ? 'The hint was about this' : 'Your hint is about this');
      range.classList.toggle('ask', !!onTrouble);
      range.classList.toggle('tag-end', (lo + hi) / 2 / d > 0.75);
      $('[data-he-playhead]').style.left = pc(state.t); $('[data-he-fill]').style.width = pc(state.t);
      $('[data-he-clock]').textContent = `${clock(state.t)} / ${clock(d)}`;
      $('[data-he-about]').innerHTML = `Your hint is about <b>${esc(moment(nameOf(p), lo, hi))}</b>`;
      const chip = $('[data-he-chip]'); if (chip) chip.innerHTML = `<span class="c2-pin static"><b>About: ${esc(moment(nameOf(p), lo, hi))}</b>${p.why ? `<em>${esc(p.why)}</em>` : ''}</span>`;
      drawSteps();
    }
    // The 1-2-3 strip: each step says what is set so far, and the send button says why it cannot send yet.
    function drawSteps() {
      if (ctx.readOnly) return;
      const p = state.practice, marks = state.marks3d.length + state.marksCam.length, text = (($('#he-text') || {}).value || '').trim();
      const set = (n, done, line) => { const li = el.querySelector(`[data-he-step="${n}"]`); if (!li) return; li.classList.toggle('done', !!done); li.querySelector('i').textContent = done ? '✓' : n; if (line) li.querySelector('small').textContent = line; li.title = li.querySelector('small').textContent; };
      if (p) set(1, true, `${moment(nameOf(p), Math.min(state.a, state.b), Math.max(state.a, state.b))} · scrub the bar to change`);
      else set(1, false);
      set(2, marks, marks ? `${marks} mark${marks > 1 ? 's' : ''} · refer to them by number` : 'Optional · pick a tool on the picture');
      set(3, text, ctx.lookOnly ? 'You can send a hint while the robot is asking' : text ? 'Ready · press send' : 'Type below, then send');
      const send = $('[data-he-send]'), why = $('[data-he-why]');
      if (send && !state.busy) { const ready = Boolean(p && (text || marks)); send.disabled = !ready; send.title = ready ? 'Send hint' : 'Type what to do, or add a mark first'; if (why) why.textContent = ready ? '' : 'Type what to do, or add a mark'; }
    }
    function setPractice(p) {
      if (!p || p === state.practice) return;
      stop(); state.practice = p;
      // A new recording opens at its stop (or its end): the stretch before it is where it went wrong.
      const tr = trouble(p); if (tr) { state.a = tr[0]; state.b = p.fail != null ? p.fail : tr[1]; state.t = state.b; } else { state.a = state.b = state.t = 0; }
      switchPractice(); drawRec(); drawScrub(); seek();
    }
    const timeAt = clientX => { const r = $('[data-he-rail]').getBoundingClientRect(); return Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * dur(); };
    let drag = null;
    scrub.addEventListener('pointerdown', e => {
      if (ctx.readOnly || !state.practice) return;
      const err = e.target.closest('[data-he-errat]');
      if (err) { stop(); const at = Number(err.dataset.heErrat); state.a = Math.max(0, at - 2); state.b = at; state.t = at; seek(); placeRange(); return; }
      if (e.target.closest('[data-he-trouble]')) { stop(); const [a, b] = trouble(state.practice); state.a = a; state.b = b; state.t = state.practice.fail != null ? state.practice.fail : b; seek(); placeRange(); return; }
      if (!e.target.closest('[data-he-rail]')) return;
      stop(); const t = timeAt(e.clientX); drag = {from: t}; scrub.setPointerCapture(e.pointerId);
      state.a = state.b = state.t = t; seek(); placeRange();
    });
    scrub.addEventListener('pointermove', e => { if (!drag) return; const t = timeAt(e.clientX); state.a = Math.min(drag.from, t); state.b = Math.max(drag.from, t); state.t = t; placeRange(); seek(); });
    scrub.addEventListener('pointerup', () => { drag = null; });
    // Play runs the recording from the playhead; the picked moment stays until the next click on the bar.
    let playing = null;
    function stop() { if (!playing) return; cancelAnimationFrame(playing.raf); if (video && !video.paused) video.pause(); playing = null; const b = $('[data-he-play]'); if (b) { b.classList.remove('on'); b.setAttribute('aria-label', 'Play'); } }
    function play() {
      if (playing) { stop(); return; }
      if (state.t >= dur() - 0.1) state.t = 0;
      playing = {last: performance.now(), raf: 0}; const b = $('[data-he-play]'); b.classList.add('on'); b.setAttribute('aria-label', 'Pause');
      const tick = now => {
        if (!playing) return;
        if (state.mode === 'camera' && video) state.t = video.currentTime; else { state.t += (now - playing.last) / 1000; seek(); }
        playing.last = now;
        if (state.t >= dur()) { state.t = dur(); stop(); }
        const p = $('[data-he-playhead]'), f = $('[data-he-fill]'), c = $('[data-he-clock]'), x = `${Math.min(1, state.t / dur()) * 100}%`;
        if (p) p.style.left = x; if (f) f.style.width = x; if (c) c.textContent = `${clock(state.t)} / ${clock(dur())}`;
        if (playing) playing.raf = requestAnimationFrame(tick);
      };
      if (state.mode === 'camera' && video) { try { video.currentTime = state.t; } catch (_) {} video.play().catch(() => {}); }
      playing.raf = requestAnimationFrame(tick);
    }
    box.cleanup.push(stop);

    // ---------- picture area ----------
    const stage = $('[data-he-stage]');
    let frame = null, video = null, svg = null;
    function viewsRow() {
      const holder = $('[data-he-views]');
      if (state.mode !== 'camera' || !state.practice) { holder.innerHTML = ''; return; }
      holder.innerHTML = state.practice.videos.map(v => `<button type="button" class="he-pill${v.view === state.view ? ' on' : ''}" data-he-view="${esc(v.view)}">${esc(v.label || VIEW_LABEL[v.view] || v.view)}</button>`).join('');
    }
    function seek() {
      const p = state.practice; if (!p) return;
      if (video && Number.isFinite(state.t)) { try { video.currentTime = Math.min(state.t, (video.duration || 1e9) - 0.05); } catch (_) {} }
      if (frame && frame.contentWindow && p.frameAt) {
        const f = p.frameAt(state.t);
        if (f != null) frame.contentWindow.postMessage({source: 'attentionbench-run-page', type: 'time', frame: f}, location.origin);
      }
      const tag = $('[data-he-at]'); if (tag) tag.textContent = `Robot shown at ${p.name || 'Practice ' + p.tryNo}, ${secs(state.t)}`;
    }
    function switchPractice() {
      const has = state.practice.videos.some(v => v.view === state.view); if (!has) state.view = (state.practice.videos[0] || {}).view || null;
      if (state.mode === 'camera') showCamera(); else if (state.mode === '3d') show3d();
      viewsRow();
    }
    function toolbar(html) { return `<div class="he-tools" role="toolbar" aria-label="Mark-up tools">${html}</div>`; }
    // Two layers: the 3D view stays loaded (only hidden) while the camera picture is shown, so 3D marks can still be
    // deleted and both pictures can be sent together.
    const layer = name => { let l = stage.querySelector(`[data-he-layer="${name}"]`); if (!l) { l = document.createElement('div'); l.className = 'he-layer'; l.dataset.heLayer = name; stage.append(l); } return l; };
    let built3d = null;
    function show3d() {
      const p = state.practice, host = layer('3d');
      if (!p || !p.freeView) { host.innerHTML = `<div class="he-empty"><b>No 3D view for ${esc(p ? p.name || 'this practice' : 'this practice')}</b><p>Switch to the camera picture to mark it up.</p></div>`; frame = null; built3d = null; return; }
      if (built3d && frame) { if (built3d !== p.freeView) { built3d = p.freeView; state.ready3d = false; send3d({type: 'load', data: p.freeView, attempt: p.name || `Practice ${p.tryNo}`}); } seek(); return; }
      built3d = p.freeView;
      host.innerHTML = `<iframe class="he-3d" title="3D view of Practice ${esc(p.tryNo)}" src="/ui/free_view.html?embed=1&inline=1&hint=1&paused=1&data=${encodeURIComponent(p.freeView)}&attempt=${encodeURIComponent('Practice ' + p.tryNo)}"></iframe>
        <div class="he-tips"><span class="he-tip" data-he-tip>${esc(tip3d())}</span></div>
        ${toolbar(TOOLS_3D.map(([k, l, icon, tip]) => `<button type="button" class="he-tool${state.tool3d === k ? ' on' : ''}" data-he-tool3d="${k}" aria-pressed="${state.tool3d === k}" title="${esc(tip)}"><svg viewBox="0 0 18 18" aria-hidden="true">${icon}</svg>${l}</button>`).join('')
          + `<span class="he-lift" data-he-colourrow${state.tool3d === 'draw3d' ? '' : ' hidden'}><span class="he-sep"></span>${COLOURS.map(([c, l]) => `<button type="button" class="he-dot${state.colour3d === c ? ' on' : ''}" data-he-colour3d="${c}" style="--c:${c}" aria-label="${l}" aria-pressed="${state.colour3d === c}"></button>`).join('')}</span>`
          + `<span class="he-lift" data-he-liftrow${state.tool3d === 'path3d' ? '' : ' hidden'}><span class="he-sep"></span>Height ${LIFTS.map(([v, l]) => `<button type="button" class="he-tool small${state.lift === v ? ' on' : ''}" data-he-lift="${v}">${l}</button>`).join('')}<button type="button" class="he-tool small" data-he-finish hidden>Finish path</button></span>`
          + `<span class="he-sep"></span>${['top', 'front', 'side'].map(v => `<button type="button" class="he-tool small" data-he-cam="${v}">${v[0].toUpperCase() + v.slice(1)}</button>`).join('')}<button type="button" class="he-tool small" data-he-undo3d>Undo</button>`)}`;
      frame = host.querySelector('iframe');
      seek();
    }
    function tip3d() { return (TOOLS_3D.find(t => t[0] === state.tool3d) || TOOLS_3D[0])[3]; }
    function send3d(msg) { if (frame && frame.contentWindow) frame.contentWindow.postMessage({source: 'attentionbench-run-page', ...msg}, location.origin); }
    function showCamera() {
      const p = state.practice, host = layer('cam');
      const v = p && p.videos.find(x => x.view === state.view);
      if (!v) { host.innerHTML = `<div class="he-empty"><b>No camera recording for this practice</b><p>${esc((p && p.noVideo) || 'This practice has no saved replay.')}</p></div>`; video = null; svg = null; return; }
      if (video && video.dataset.src === v.url) { seek(); return; }
      host.innerHTML = `<div class="he-tips"><span class="he-tip" data-he-camtip>${esc(CAM_TIP[state.tool])}</span></div><div class="he-cam" data-he-cam><video muted playsinline preload="auto" src="${esc(v.url)}" aria-label="Practice ${esc(p.tryNo)} · ${esc(v.label || v.view)} camera"></video><svg viewBox="0 0 1000 1000" preserveAspectRatio="none" data-he-svg aria-label="Your marks"></svg></div>
        ${toolbar(CAM_TOOLS.map(([k, l, icon]) => `<button type="button" class="he-icon${state.tool === k ? ' on' : ''}" data-he-tool="${k}" aria-label="${l}" aria-pressed="${state.tool === k}" title="${l} · ${CAM_TIP[k]}"><svg viewBox="0 0 18 18" aria-hidden="true">${icon}</svg></button>`).join('')
          + '<span class="he-sep"></span>' + COLOURS.map(([c, l]) => `<button type="button" class="he-dot${state.colour === c ? ' on' : ''}" data-he-colour="${c}" style="--c:${c}" aria-label="${l}" aria-pressed="${state.colour === c}"></button>`).join('')
          + '<span class="he-sep"></span><button type="button" class="he-tool" data-he-undo>Undo</button>')}`;
      video = host.querySelector('video'); svg = host.querySelector('svg'); video.dataset.src = v.url;
      video.addEventListener('loadedmetadata', () => {
        if (video.videoWidth) host.querySelector('.he-cam').style.aspectRatio = `${video.videoWidth} / ${video.videoHeight}`;
        if (!state.practice.duration && Number.isFinite(video.duration)) { state.practice.duration = video.duration; drawScrub(); }
        seek();
      }, {once: true});
      video.addEventListener('error', () => fail('The camera recording could not be loaded.'), {once: true});
      drawCam(); bindDraw();
    }
    function showSent() {
      const sent = ctx.sent || {};
      layer('sent').innerHTML = sent.picture ? `<img class="he-sentpic" src="${esc(sent.picture)}" alt="Your marked-up picture">` : `<div class="he-empty"><b>No picture</b><p>This hint has words only.</p></div>`;
    }
    function render() {
      el.querySelectorAll('[data-he-mode]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.heMode === state.mode)));
      stage.dataset.mode = state.mode;
      if (state.mode === 'sent') showSent(); else if (state.mode === '3d') show3d(); else showCamera();
      viewsRow(); drawList();
    }

    // ---------- camera drawing ----------
    const camNo = i => state.marks3d.length + i + 1;
    const pt = p => `${p[0] * 1000},${p[1] * 1000}`;
    function shape(m, i, scale = 1) {
      const c = m.colour, w = 7 * scale, n = camNo(i), p = m.points;
      let body = '';
      if (m.kind === 'marker') body = `<polyline points="${p.map(pt).join(' ')}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;
      else if (m.kind === 'arrow' && p.length > 1) { const [a, b] = [p[0], p[p.length - 1]]; body = `<line x1="${a[0] * 1000}" y1="${a[1] * 1000}" x2="${b[0] * 1000}" y2="${b[1] * 1000}" stroke="${c}" stroke-width="${w}" stroke-linecap="round" vector-effect="non-scaling-stroke" marker-end="url(#he-head-${i})"/><defs><marker id="he-head-${i}" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill="${c}"/></marker></defs>`; }
      else if (m.kind === 'circle' && p.length > 1) { const [a, b] = [p[0], p[1]]; body = `<ellipse cx="${(a[0] + b[0]) * 500}" cy="${(a[1] + b[1]) * 500}" rx="${Math.abs(b[0] - a[0]) * 500}" ry="${Math.abs(b[1] - a[1]) * 500}" fill="none" stroke="${c}" stroke-width="${w}" vector-effect="non-scaling-stroke"/>`; }
      else if (m.kind === 'cross') { const [x, y] = [p[0][0] * 1000, p[0][1] * 1000], s = 30; body = `<path d="M${x - s} ${y - s}L${x + s} ${y + s}M${x + s} ${y - s}L${x - s} ${y + s}" stroke="${c}" stroke-width="${w}" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`; }
      const at = m.kind === 'circle' && p.length > 1 ? [Math.min(p[0][0], p[1][0]), Math.min(p[0][1], p[1][1])] : p[0];
      return `<g data-he-mark="${i}" class="he-m">${body}<g transform="translate(${at[0] * 1000} ${at[1] * 1000 - 34})"><circle r="0" /></g></g>`;
    }
    function drawCam() {
      if (!svg) return;
      svg.innerHTML = state.marksCam.map((m, i) => shape(m, i)).join('');
      // Numbers as HTML badges (an SVG stretched to the picture would squash them).
      const holder = stage.querySelector('.he-cam');
      holder.querySelectorAll('.he-badge').forEach(b => b.remove());
      state.marksCam.forEach((m, i) => {
        const p = m.kind === 'circle' && m.points.length > 1 ? [Math.min(m.points[0][0], m.points[1][0]), Math.min(m.points[0][1], m.points[1][1])] : m.points[0];
        const b = document.createElement('span'); b.className = 'he-badge'; b.textContent = camNo(i); b.style.cssText = `left:${p[0] * 100}%;top:${p[1] * 100}%;--c:${m.colour}`;
        holder.append(b);
      });
    }
    function bindDraw() {
      if (ctx.readOnly || !svg) return;
      let cur = null;
      const at = e => { const r = svg.getBoundingClientRect(); return [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))].map(v => Math.round(v * 1000) / 1000); };
      svg.addEventListener('pointerdown', e => {
        if (state.tool === 'eraser') { const g = e.target.closest('[data-he-mark]'); if (g) { state.marksCam.splice(Number(g.dataset.heMark), 1); drawCam(); drawList(); } return; }
        svg.setPointerCapture(e.pointerId);
        cur = {kind: state.tool, colour: state.colour, view: state.view, points: [at(e)]};
        if (cur.kind === 'cross') { state.marksCam.push(cur); cur = null; drawCam(); drawList(); }
      });
      svg.addEventListener('pointermove', e => {
        if (!cur) return;
        const p = at(e);
        if (cur.kind === 'marker') { const q = cur.points[cur.points.length - 1]; if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 0.008) cur.points.push(p); }
        else cur.points[1] = p;
        const i = state.marksCam.length; svg.innerHTML = state.marksCam.map((m, j) => shape(m, j)).join('') + shape(cur, i);
      });
      const end = () => {
        if (!cur) return;
        const ok = cur.kind === 'marker' ? cur.points.length > 1 : cur.points.length > 1 && Math.hypot(cur.points[1][0] - cur.points[0][0], cur.points[1][1] - cur.points[0][1]) > 0.01;
        if (ok) {
          // A long freehand line is thinned to the server's limit; the picture keeps the full stroke.
          if (cur.points.length > 64) { const step = (cur.points.length - 1) / 63; cur.points = Array.from({length: 64}, (_, k) => cur.points[Math.round(k * step)]); }
          state.marksCam.push(cur);
        }
        cur = null; drawCam(); drawList();
      };
      svg.addEventListener('pointerup', end); svg.addEventListener('pointercancel', end);
    }

    // ---------- marks list ----------
    function drawList() {
      const list = $('[data-he-marks]');
      const sent = ctx.readOnly ? ((ctx.sent && ctx.sent.marks) || []) : null;
      const rows = sent ? sent.map((m, i) => ({m, n: i + 1, colour: m.colour || KIND_COLOUR[m.kind] || '#f5b800', src: 'sent'}))
        : [...state.marks3d.map((m, i) => ({m, n: i + 1, colour: (m.kind === 'draw3d' && m.colour) || KIND_COLOUR[m.kind], src: '3d', i})), ...state.marksCam.map((m, i) => ({m, n: camNo(i), colour: m.colour, src: 'cam', i}))];
      list.innerHTML = rows.length ? rows.map(r => `<li><span class="he-num" style="--c:${r.colour}">${r.n}</span><span class="he-what"><span>${markText(r.m)}</span>${r.src === 'sent' ? '' : `<input class="he-name" data-he-name="${r.src}:${r.i}" value="${esc(r.m.label || '')}" placeholder="${esc(r.m.object ? 'Rename ' + r.m.object : 'Name it (optional)')}" aria-label="Name for mark ${r.n}" maxlength="80">`}</span>${r.src === 'sent' ? '' : `<button type="button" class="he-del" data-he-del="${r.src}:${r.i}" aria-label="Delete mark ${r.n}">✕</button>`}</li>`).join('')
        : ctx.readOnly ? '<li class="he-none">No marks · words only.</li>'
          : `<li class="he-none he-example"><p>No marks yet. Optional: a sentence alone is fine.</p>
            <div class="he-ex"><span><span class="he-num" style="--c:#f5b800">1</span><span><b>handle</b></span></span><span><span class="he-num" style="--c:#2f6fd6">2</span><span><b>path</b></span></span><q>Grip ① and pull along ②.</q></div></li>`;
      drawSteps();
      $('[data-he-note]').textContent = ctx.readOnly ? '' : '';
    }
    el.addEventListener('input', e => {
      const name = e.target.closest('[data-he-name]');
      if (name) { const [src, i] = name.dataset.heName.split(':'); const m = (src === '3d' ? state.marks3d : state.marksCam)[Number(i)]; if (m) m.label = name.value.slice(0, 80); if (src === '3d') send3d({type: 'hint-set', marks: state.marks3d}); return; }
      if (e.target.id === 'he-text') { e.target.style.height = 'auto'; e.target.style.height = `${Math.min(120, e.target.scrollHeight)}px`; drawSteps(); if (ctx.onText) ctx.onText(e.target.value); }
    });

    // ---------- clicks ----------
    // Full screen: the player alone (picture, its buttons, the bar). A browser that refuses gets the same in the window.
    const player = $('[data-he-player]');
    const isFull = () => document.fullscreenElement === player || el.classList.contains('he-big');
    const drawFull = () => { const b = $('[data-he-full]'); if (!b) return; const on = isFull(); b.title = b.ariaLabel = on ? 'Exit full screen' : 'Full screen'; b.setAttribute('aria-label', b.title); b.querySelector('svg').innerHTML = on ? UNFULL_ICON : FULL_ICON; };
    const onFull = () => drawFull();
    document.addEventListener('fullscreenchange', onFull); box.cleanup.push(() => { document.removeEventListener('fullscreenchange', onFull); if (document.fullscreenElement === player) document.exitFullscreen().catch(() => {}); });
    el.addEventListener('click', e => {
      const t = e.target;
      if (t.closest('[data-he-close]') || t === el) { close(); return; }
      if (t.closest('[data-he-hidetools]')) {
        const off = el.classList.toggle('he-notools'), b = t.closest('[data-he-hidetools]');
        b.setAttribute('aria-pressed', String(off)); b.title = off ? 'Show toolbar' : 'Hide toolbar'; b.setAttribute('aria-label', b.title); return;
      }
      if (t.closest('[data-he-full]')) {
        if (el.classList.contains('he-big')) { el.classList.remove('he-big'); drawFull(); return; }
        if (document.fullscreenElement === player) { document.exitFullscreen().catch(() => {}); return; }
        const go = player.requestFullscreen ? player.requestFullscreen() : Promise.reject();
        go.catch(() => { el.classList.add('he-big'); drawFull(); }); return;
      }
      const menu = $('[data-he-recmenu]');
      if (t.closest('[data-he-rec]')) { const open = menu.hidden; menu.hidden = !open; t.closest('[data-he-rec]').setAttribute('aria-expanded', String(open)); return; }
      const pick = t.closest('[data-he-pick]'); if (pick) { setPractice(practices.find(q => q.executionId === pick.dataset.hePick)); return; }
      if (menu && !menu.hidden) { menu.hidden = true; const b = $('[data-he-rec]'); if (b) b.setAttribute('aria-expanded', 'false'); }
      if (t.closest('[data-he-play]')) { play(); return; }
      const err = t.closest('[data-he-errat]'); if (err && e.detail === 0) { const at = Number(err.dataset.heErrat); state.a = Math.max(0, at - 2); state.b = at; state.t = at; seek(); placeRange(); return; }
      const mode = t.closest('[data-he-mode]'); if (mode && !mode.disabled) { state.mode = mode.dataset.heMode; render(); return; }
      const view = t.closest('[data-he-view]'); if (view) { state.view = view.dataset.heView; showCamera(); viewsRow(); return; }
      const tool = t.closest('[data-he-tool]'); if (tool) { state.tool = tool.dataset.heTool; const ct = $('[data-he-camtip]'); if (ct) ct.textContent = CAM_TIP[state.tool]; el.querySelectorAll('[data-he-tool]').forEach(b => { b.classList.toggle('on', b === tool); b.setAttribute('aria-pressed', String(b === tool)); }); return; }
      const colour = t.closest('[data-he-colour]'); if (colour) { state.colour = colour.dataset.heColour; el.querySelectorAll('[data-he-colour]').forEach(b => { b.classList.toggle('on', b === colour); b.setAttribute('aria-pressed', String(b === colour)); }); return; }
      if (t.closest('[data-he-undo]')) { state.marksCam.pop(); drawCam(); drawList(); return; }
      const t3 = t.closest('[data-he-tool3d]'); if (t3) { state.tool3d = t3.dataset.heTool3d; send3d({type: 'hint-tool', tool: state.tool3d}); el.querySelectorAll('[data-he-tool3d]').forEach(b => { b.classList.toggle('on', b === t3); b.setAttribute('aria-pressed', String(b === t3)); }); const row = $('[data-he-liftrow]'); if (row) row.hidden = state.tool3d !== 'path3d'; const crow = $('[data-he-colourrow]'); if (crow) crow.hidden = state.tool3d !== 'draw3d'; const tip = $('[data-he-tip]'); if (tip) tip.textContent = tip3d(); return; }
      const c3 = t.closest('[data-he-colour3d]'); if (c3) { state.colour3d = c3.dataset.heColour3d; send3d({type: 'hint-colour', value: state.colour3d}); el.querySelectorAll('[data-he-colour3d]').forEach(b => { b.classList.toggle('on', b === c3); b.setAttribute('aria-pressed', String(b === c3)); }); return; }
      const lift = t.closest('[data-he-lift]'); if (lift) { state.lift = lift.dataset.heLift; send3d({type: 'hint-lift', value: Number(state.lift)}); el.querySelectorAll('[data-he-lift]').forEach(b => b.classList.toggle('on', b === lift)); return; }
      if (t.closest('[data-he-finish]')) { send3d({type: 'hint-finish'}); return; }
      const cam = t.closest('[data-he-cam]'); if (cam && cam.tagName === 'BUTTON') { send3d({type: 'hint-view', view: cam.dataset.heCam}); return; }
      if (t.closest('[data-he-undo3d]')) { send3d({type: 'hint-undo'}); return; }
      const del = t.closest('[data-he-del]');
      if (del) { const [src, i] = del.dataset.heDel.split(':'); if (src === '3d') send3d({type: 'hint-remove', index: Number(i)}); else { state.marksCam.splice(Number(i), 1); drawCam(); drawList(); } return; }
      if (t.closest('[data-he-jump]') && ctx.onJump) { ctx.onJump(ctx.sent.anchor); close(); return; }
      if (t.closest('[data-he-send]')) send();
    });
    const key = e => { if (e.key !== 'Escape') return; e.stopPropagation(); const menu = $('[data-he-recmenu]'); if (menu && !menu.hidden) { menu.hidden = true; return; } close(); };
    document.addEventListener('keydown', key, true); box.cleanup.push(() => document.removeEventListener('keydown', key, true));
    const resize = () => placeRange(); window.addEventListener('resize', resize); box.cleanup.push(() => window.removeEventListener('resize', resize));

    // ---------- the 3D box talks back ----------
    const snapshots = new Map();
    const onMessage = e => {
      if (e.origin !== location.origin || !frame || e.source !== frame.contentWindow || !e.data || e.data.source !== 'attentionbench-free-view') return;
      const d = e.data;
      if (d.type === 'hint-ready') { state.ready3d = true; send3d({type: 'hint-tool', tool: state.tool3d}); send3d({type: 'hint-colour', value: state.colour3d}); send3d({type: 'hint-lift', value: Number(state.lift)}); send3d({type: 'hint-set', marks: state.marks3d}); seek(); }
      else if (d.type === 'hint-marks') {
        // Names typed in the list are kept for marks that are still there.
        state.marks3d = (d.marks || []).map((m, i) => ({...m, label: (state.marks3d[i] && state.marks3d[i].kind === m.kind && state.marks3d[i].label) || m.label}));
        const fin = $('[data-he-finish]'); if (fin) fin.hidden = !d.path;
        if (d.error) fail('3D: ' + d.error); drawList(); drawCam();
      } else if (d.type === 'hint-snapshot' && snapshots.has(d.id)) { const done = snapshots.get(d.id); snapshots.delete(d.id); done(d); }
      else if (d.type === 'failed') fail('The 3D view could not be loaded. Switch to the camera picture.');
    };
    window.addEventListener('message', onMessage); box.cleanup.push(() => window.removeEventListener('message', onMessage));
    function fail(text) { const err = $('[data-he-err]'); if (err) err.textContent = text; }

    // ---------- the picture that is sent ----------
    function snapshot3d() {
      return new Promise((resolve, reject) => {
        const id = Math.random().toString(36).slice(2); snapshots.set(id, d => d.error ? reject(new Error(d.error)) : resolve(d.image));
        send3d({type: 'hint-snapshot', id});
        setTimeout(() => { if (snapshots.delete(id)) reject(new Error('the 3D view did not answer')); }, 4000);
      });
    }
    function cameraPicture() {
      if (!video || !video.videoWidth) throw new Error('the camera picture is not loaded yet');
      const scale = Math.min(1, 960 / video.videoWidth), c = document.createElement('canvas');
      c.width = Math.round(video.videoWidth * scale); c.height = Math.round(video.videoHeight * scale);
      const g = c.getContext('2d'); g.drawImage(video, 0, 0, c.width, c.height);
      const W = c.width, H = c.height, lw = Math.max(4, W / 140);
      state.marksCam.forEach((m, i) => {
        g.strokeStyle = m.colour; g.fillStyle = m.colour; g.lineWidth = lw; g.lineCap = 'round'; g.lineJoin = 'round';
        const P = m.points.map(([x, y]) => [x * W, y * H]);
        g.beginPath();
        if (m.kind === 'marker') { P.forEach((p, j) => j ? g.lineTo(...p) : g.moveTo(...p)); g.stroke(); }
        else if (m.kind === 'arrow') { const [a, b] = [P[0], P[P.length - 1]], ang = Math.atan2(b[1] - a[1], b[0] - a[0]), s = lw * 4; g.moveTo(...a); g.lineTo(...b); g.moveTo(b[0] - s * Math.cos(ang - 0.5), b[1] - s * Math.sin(ang - 0.5)); g.lineTo(...b); g.lineTo(b[0] - s * Math.cos(ang + 0.5), b[1] - s * Math.sin(ang + 0.5)); g.stroke(); }
        else if (m.kind === 'circle') { g.ellipse((P[0][0] + P[1][0]) / 2, (P[0][1] + P[1][1]) / 2, Math.abs(P[1][0] - P[0][0]) / 2, Math.abs(P[1][1] - P[0][1]) / 2, 0, 0, 7); g.stroke(); }
        else if (m.kind === 'cross') { const [x, y] = P[0], s = W * 0.03; g.moveTo(x - s, y - s); g.lineTo(x + s, y + s); g.moveTo(x + s, y - s); g.lineTo(x - s, y + s); g.stroke(); }
        const at = m.kind === 'circle' ? [Math.min(P[0][0], P[1][0]), Math.min(P[0][1], P[1][1])] : P[0], r = lw * 2.6;
        g.beginPath(); g.arc(at[0], at[1] - r * 1.4, r, 0, 7); g.fill();
        g.fillStyle = m.colour === '#f5b800' ? '#1d1b18' : '#fff'; g.font = `700 ${Math.round(r * 1.15)}px "DM Sans",system-ui,sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(String(camNo(i)), at[0], at[1] - r * 1.4 + 1);
      });
      return c.toDataURL('image/jpeg', 0.85);
    }
    const loadImage = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('the picture could not be drawn')); i.src = src; });
    async function picture() {
      const shots = [];
      if (state.marks3d.length) shots.push(await snapshot3d());
      if (state.marksCam.length) shots.push(cameraPicture());
      if (shots.length < 2) return shots[0] || null;
      const imgs = await Promise.all(shots.map(loadImage)), h = Math.min(...imgs.map(i => i.height)), c = document.createElement('canvas');
      c.width = imgs.reduce((s, i) => s + Math.round(i.width * h / i.height), 0); c.height = h;
      let x = 0; const g = c.getContext('2d'); imgs.forEach(i => { const w = Math.round(i.width * h / i.height); g.drawImage(i, x, 0, w, h); x += w; });
      return c.toDataURL('image/jpeg', 0.85);
    }
    async function send() {
      if (state.busy) return;
      const text = ($('#he-text') || {}).value || '', p = state.practice;
      const marks = [...state.marks3d, ...state.marksCam];
      if (!p) { fail('There is no practice to point at.'); return; }
      if (!text.trim() && !marks.length) { fail('Type what the robot should do, or add at least one mark.'); return; }
      state.busy = true; stop(); el.querySelectorAll('[data-he-send]').forEach(b => { b.disabled = true; b.classList.add('busy'); b.title = 'Sending…'; });
      try {
        // Camera marks are sent in picture fractions, 3D marks in scene points; both only for the record (Dev reads names).
        const image = marks.length ? await picture() : null;
        const payload = {text, hint: {anchor: {practice: Number(p.tryNo), name: p.name || `Practice ${p.tryNo}`, execution_id: p.executionId, start: Math.round(Math.min(state.a, state.b) * 100) / 100, end: Math.round(Math.max(state.a, state.b) * 100) / 100, mode: state.mode === '3d' ? '3d' : 'camera'},
          marks: marks.map((m, i) => wire(m, i + 1)), image}};
        await ctx.onSend(payload, {marks: marks.map((m, i) => ({...wire(m, i + 1), colour: m.colour}))});
        close();
      } catch (error) {
        fail(`Hint not sent: ${error && error.message || error}`);
        state.busy = false; el.querySelectorAll('[data-he-send]').forEach(b => { b.disabled = false; b.classList.remove('busy'); }); drawSteps();
      }
    }

    // ---------- countdown ----------
    if (ctx.deadline) {
      const tick = () => { const left = Math.max(0, Math.round(ctx.deadline - Date.now() / 1000)), l = $('[data-he-left]'); if (l) l.textContent = left > 86400 ? 'The robot waits for you' : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} left`; };
      tick(); const id = setInterval(tick, 1000); box.cleanup.push(() => clearInterval(id));
    }
    drawRec(); drawScrub(); render();
    const input = $('#he-text'); if (input) input.focus({preventScroll: true});
    return {close, state};
  }

  global.HintEditor = {open, close, markText, wire, isOpen: () => Boolean(box)};
})(typeof window !== 'undefined' ? window : globalThis);
