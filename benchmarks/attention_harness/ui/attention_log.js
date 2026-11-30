(function (global) {
  'use strict';
  // 11-23 (yishao): raw record of how a signed-in person uses the run page, for human-attention analysis
  // ("how long they watch videos, click through things, when the mouse stops, whether they come back after the
  // alert"). Only on the public site (the gateway marks the page) and only for a signed-in user; local operator
  // pages and visitors without an invite send nothing. What is typed is never recorded, only that a key was pressed.
  // Events are [browser ms, kind, ...values]; the gateway stores them as received (remote_gateway/attention_log.py).
  const doc = global.document, root = doc && doc.querySelector('#attentionbench-clear');
  if (!root || root.dataset.gateway !== '1' || root.dataset.guest === '1' || !root.dataset.controlToken || !global.fetch) return;

  const URL_PATH = '/api/attention-log', FLUSH_MS = 5000, BEAT_MS = 15000, MOVE_MS = 100, SCROLL_MS = 250, VIDEO_MS = 1000;
  const MAX_QUEUE = 20000, MAX_BATCH = 2000;
  const rand = () => {const a = new Uint8Array(12);global.crypto.getRandomValues(a);return Array.from(a, b => b.toString(16).padStart(2, '0')).join('');};
  const page = rand();
  let queue = [], seq = 0, stopped = false, sending = false, lastInput = Date.now(), lastUrl = '';
  const now = () => Date.now();
  const cut = (value, n = 80) => {const s = String(value ?? '').replace(/\s+/g, ' ').trim();return s.length > n ? s.slice(0, n) : s;};
  function add(kind, ...values) {
    if (stopped) return;
    queue.push([now(), kind, ...values]);
    if (queue.length > MAX_QUEUE) queue.splice(0, queue.length - MAX_QUEUE);
    if (queue.length >= MAX_BATCH) flush();
  }

  // What an element is, in a short stable string: tag#id.class[data-x=y] "label" @region. Never an input's value.
  const ACTIVE = 'button,a,summary,input,textarea,select,video,label,option,[role="button"],[role="tab"],[data-sel],[tabindex]';
  const REGION = '[data-core-region],[data-hr-block],section[aria-label],aside,header,nav,[role="dialog"],main,section';
  function describe(node) {
    const el = node && node.nodeType === 1 ? node : node && node.parentElement;
    if (!el) return '';
    const tag = el.tagName.toLowerCase(), cls = Array.from(el.classList || []).slice(0, 2).map(c => '.' + c).join('');
    const data = Array.from(el.attributes || []).filter(a => a.name.startsWith('data-') && a.value.length <= 60).slice(0, 2).map(a => `[${a.name}=${a.value}]`).join('');
    const typed = /^(input|textarea|select)$/.test(tag);
    const label = typed ? (el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('name') || '') + (el.type === 'radio' || el.type === 'checkbox' ? '=' + el.value : '')
      : (el.getAttribute('aria-label') || el.getAttribute('title') || (tag !== 'video' && el.matches(ACTIVE) ? el.textContent : ''));
    const region = el.closest(REGION), where = region && region !== el ? describeRegion(region) : '';
    const text = cut(`${tag}${el.id ? '#' + el.id : ''}${cls}${data}${label ? ' "' + cut(label, 50) + '"' : ''}${where ? ' @' + where : ''}`, 280);
    return text;
  }
  function describeRegion(el) {
    const name = el.dataset.coreRegion || el.dataset.hrBlock && 'help-' + el.dataset.hrBlock || el.getAttribute('aria-label') || el.id || (el.className && String(el.className).split(/\s+/)[0]) || el.tagName.toLowerCase();
    return cut(name, 60);
  }
  const target = event => describe(event.target && event.target.closest ? event.target.closest(ACTIVE) || event.target : event.target);

  // Page and device: once per visit, and again when the window size changes.
  function geometry(kind) {add(kind, global.innerWidth, global.innerHeight, global.screen && global.screen.width, global.screen && global.screen.height, global.devicePixelRatio || 1);}
  add('start', cut(global.navigator.language, 20), Intl.DateTimeFormat().resolvedOptions().timeZone || '', new Date().getTimezoneOffset(),
      global.matchMedia && global.matchMedia('(pointer: coarse)').matches ? 'coarse' : 'fine', doc.visibilityState, doc.hasFocus(),
      'Notification' in global ? global.Notification.permission : 'none', cut(global.localStorage && (() => {try {return global.localStorage.getItem('attention.alerts');} catch (_) {return '';}})(), 10),
      Math.round(global.performance && global.performance.timeOrigin || 0));
  geometry('size');
  let resizeTimer = null;
  global.addEventListener('resize', () => {clearTimeout(resizeTimer);resizeTimer = setTimeout(() => geometry('size'), 300);});

  // Is the person here: tab shown, window focused, page frozen or closed.
  doc.addEventListener('visibilitychange', () => {add('vis', doc.visibilityState);if (doc.visibilityState === 'hidden') flush(true);});
  global.addEventListener('focus', () => add('focus', true));
  global.addEventListener('blur', () => add('focus', false));
  global.addEventListener('pageshow', e => add('pageshow', !!e.persisted));
  global.addEventListener('pagehide', e => {add('pagehide', !!e.persisted);flush(true);});
  doc.addEventListener('freeze', () => {add('freeze');flush(true);});
  doc.addEventListener('resume', () => add('resume'));
  global.addEventListener('online', () => add('online', true));
  global.addEventListener('offline', () => add('online', false));

  // Hands: mouse position (sampled while moving), what the pointer is over, presses, clicks, scrolling, keys.
  // 11-29 (owner, paper III-B): what the hands are doing, so the gateway can split active time: 'draw' (marking up a
  // picture in the hint editor), 'type' (keys in a text field) or 'watch' (anything else on the page). Sent as
  // ['act', class] just before the input that changes it.
  const DRAW = '.he-stage,.he-tools,[data-he-svg],.he-cam';
  let act = '';
  function actOf(e) {
    const el = e.target && e.target.closest ? e.target : null;
    if (e.type === 'keydown' && el && (el.isContentEditable || /^(textarea)$/i.test(el.tagName) || (/^input$/i.test(el.tagName) && !/^(checkbox|radio|button|submit|range|color|file)$/i.test(el.type || '')))) return 'type';
    return el && el.closest(DRAW) ? 'draw' : 'watch';
  }
  function setAct(e) {const a = actOf(e);if (a !== act) {act = a;add('act', a);}}
  let lastMove = 0, pendingMove = null, moveTimer = null, lastOver = '', lastWheel = 0;
  function emitMove() {moveTimer = null;if (pendingMove) {add('m', ...pendingMove);lastMove = now();pendingMove = null;}}
  doc.addEventListener('pointermove', e => {
    lastInput = now();setAct(e);
    pendingMove = [Math.round(e.clientX), Math.round(e.clientY), e.pointerType === 'mouse' ? undefined : e.pointerType].filter(v => v !== undefined);
    if (now() - lastMove >= MOVE_MS) emitMove(); else if (!moveTimer) moveTimer = setTimeout(emitMove, MOVE_MS - (now() - lastMove));
  }, {capture: true, passive: true});
  doc.addEventListener('pointerover', e => {
    const region = e.target && e.target.closest && e.target.closest(REGION), name = region ? describeRegion(region) : '';
    if (name !== lastOver) {lastOver = name;add('over', name);}
  }, {capture: true, passive: true});
  doc.addEventListener('pointerdown', e => {lastInput = now();setAct(e);add('down', Math.round(e.clientX), Math.round(e.clientY), e.button, e.pointerType, target(e));}, {capture: true, passive: true});
  doc.addEventListener('click', e => add('click', Math.round(e.clientX), Math.round(e.clientY), target(e)), {capture: true, passive: true});
  doc.addEventListener('dblclick', e => add('dblclick', target(e)), {capture: true, passive: true});
  doc.addEventListener('contextmenu', e => add('contextmenu', target(e)), {capture: true, passive: true});
  const scrolled = new Map();
  doc.addEventListener('scroll', e => {
    lastInput = now();
    const el = e.target === doc ? doc.scrollingElement : e.target, key = el || doc;
    const at = scrolled.get(key) || 0;if (now() - at < SCROLL_MS) return;scrolled.set(key, now());
    add('scroll', el === doc.scrollingElement ? 'page' : describe(el), Math.round(el ? el.scrollTop : global.scrollY), Math.round(el ? el.scrollHeight : 0), Math.round(el ? el.clientHeight : 0));
  }, {capture: true, passive: true});
  // A wheel turn that scrolls nothing (zooming the 3D view) is input too; at most four a second are sent.
  global.addEventListener('wheel', e => {lastInput = now();if (now() - lastWheel >= SCROLL_MS) {lastWheel = now();setAct(e);add('wheel');}}, {capture: true, passive: true});
  function keyKind(e) {
    if (e.key === 'Enter' || e.key === 'Backspace' || e.key === 'Delete' || e.key === 'Tab' || e.key === 'Escape' || e.key === ' ') return e.key === ' ' ? 'space' : e.key.toLowerCase();
    if (e.key && e.key.startsWith('Arrow')) return 'arrow';
    if (e.metaKey || e.ctrlKey || e.altKey) return 'shortcut';
    if (e.key && e.key.length === 1) return 'char';
    return 'other';
  }
  doc.addEventListener('keydown', e => {lastInput = now();setAct(e);add('key', keyKind(e), e.repeat, target(e));}, {capture: true, passive: true});
  doc.addEventListener('focusin', e => add('focusin', target(e)), {capture: true, passive: true});
  doc.addEventListener('focusout', e => add('focusout', target(e)), {capture: true, passive: true});
  for (const kind of ['copy', 'paste', 'cut']) doc.addEventListener(kind, e => add(kind, target(e)), {capture: true, passive: true});
  let selectTimer = null;
  doc.addEventListener('selectionchange', () => {clearTimeout(selectTimer);selectTimer = setTimeout(() => {const s = doc.getSelection && doc.getSelection();if (s && !s.isCollapsed) {const n = String(s).length;if (n) add('select', n);}}, 400);}, {passive: true});

  // Videos: every play, pause, seek, speed change and stall, and the playhead about once a second while playing,
  // so the seconds actually watched can be counted per video.
  const videoName = v => {let src = v.currentSrc || v.src || '';try {src = new URL(src, global.location.href).pathname;} catch (_) {}
    const box = v.closest('[data-view],[data-camera],[data-core-region]');return cut((box ? describeRegion(box) + ' ' : '') + src, 280);};
  const videoAt = new WeakMap();
  const vt = v => Math.round((v.currentTime || 0) * 1000) / 1000;
  for (const kind of ['play', 'pause', 'seeking', 'seeked', 'ended', 'ratechange', 'waiting', 'playing', 'volumechange', 'loadedmetadata', 'enterpictureinpicture', 'leavepictureinpicture']) {
    doc.addEventListener(kind, e => {
      const v = e.target;if (!v || v.tagName !== 'VIDEO') return;
      add('video.' + kind, videoName(v), vt(v), v.playbackRate, Math.round((v.duration || 0) * 1000) / 1000, v.muted, !!v.paused);
    }, {capture: true, passive: true});
  }
  doc.addEventListener('timeupdate', e => {
    const v = e.target;if (!v || v.tagName !== 'VIDEO' || v.paused) return;
    if (now() - (videoAt.get(v) || 0) < VIDEO_MS) return;videoAt.set(v, now());add('video.t', videoName(v), vt(v));
  }, {capture: true, passive: true});
  doc.addEventListener('fullscreenchange', () => add('fullscreen', doc.fullscreenElement ? describe(doc.fullscreenElement) : ''));

  // The run: which run is open (URL), its state as the page shows it (data-tone: waiting = the robot asks for help),
  // and the help alert from live.js (sound, toast, system notification, notification clicked).
  let tones = new Map();
  function tone() {
    doc.querySelectorAll('[data-tone]').forEach(el => {const t = el.dataset.tone || '', key = el.id || 'view';if (tones.get(key) !== t) {tones.set(key, t);add('state', key, t);}});
  }
  new global.MutationObserver(tone).observe(root, {subtree: true, attributes: true, attributeFilter: ['data-tone']});
  tone();
  doc.addEventListener('hail:attention', e => {const d = e.detail || {};add('alert.' + cut(d.kind || 'other', 20), cut(d.run || '', 80), !!d.sound, !!d.system, doc.visibilityState, doc.hasFocus());});
  const url = () => cut(global.location.pathname + global.location.search + global.location.hash, 600);
  function checkUrl() {const u = url();if (u !== lastUrl) {lastUrl = u;add('url', u);}}
  checkUrl();

  // 11-25 (user): the run header's "Your time" clock asks the same question the gateway asks
  // (remote_gateway/attention_log.py ActiveClock: shown, focused, hand input in the last 10 s; 11-29 owner, paper III-B),
  // so it never shows a different rule from what is counted.
  const IDLE_MS = 10000;
  global.HailActive = {idleMs: IDLE_MS, active: () => doc.visibilityState === 'visible' && doc.hasFocus() && now() - lastInput < IDLE_MS};
  // Heartbeat: shown, focused, and ms since the last hand input, so long still periods are visible even with no events.
  setInterval(() => {checkUrl();add('beat', doc.visibilityState, doc.hasFocus(), now() - lastInput);}, BEAT_MS);
  setInterval(checkUrl, 1000);

  // Sending: a batch every few seconds; on hide/close with keepalive (header still carries the CSRF token).
  function flush(closing = false) {
    if (stopped || !queue.length || (sending && !closing)) return;
    const events = queue.splice(0, closing ? 400 : MAX_BATCH), body = JSON.stringify({v: 1, page, seq: seq++, sent_at: now(), url: url(), events});
    sending = !closing;
    global.fetch(URL_PATH, {method: 'POST', keepalive: closing && body.length < 60000, credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Attention-Token': root.dataset.controlToken || ''}, body})
      .then(r => {
        if (r.status === 401 || r.status === 413 || r.status === 507 || r.status === 404) stopped = true;  // signed out, full, disk low, old gateway
        else if (!r.ok && r.status !== 400) queue.unshift(...events);  // try again with the next batch
      })
      .catch(() => {if (!closing) queue.unshift(...events);})
      .finally(() => {if (!closing) sending = false;});
    if (closing && queue.length) flush(true);
  }
  setInterval(() => flush(), FLUSH_MS);
  global.AttentionLog = {page, flush, add};
})(window);
