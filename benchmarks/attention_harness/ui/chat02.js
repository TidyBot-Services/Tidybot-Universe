/* 02 HUMAN ATTENTION · conversation (experiment, 11-18 "ui改动").
 * The chart above is the map; this is the story. Built from LiteModel.build (the trial Run page's model, same API data).
 * Pure HTML strings, no network. live.js places the result inside 02 and wires the clicks.
 */
(function (global) {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  // Technical answers carry formula marks the page cannot draw.
  // 11-24 (owner): the chat shows no workspace file citations ("See stdout.txt:11–15, trace.json:472–568, and frames/left_wrist-000087.jpg.").
  // Only what the chat displays changes: the stored text and the Details / debug views keep them. The clause goes, the rest of the sentence
  // stays, and nothing dangles ("See ." or an empty bubble).
  const FILE = String.raw`(?:[\w.\-]+\/)*(?:(?:stdout|stderr)\.txt|trace\.json|summary\.json|state_log\.json|policy\.py|[\w\-]+\.(?:txt|json|jsonl|py|log)|frames\/[^\s,;)]*\.(?:jpe?g|png)|[\w.\-]+\.(?:jpe?g|png))`;
  const LINES = String.raw`(?::\d+(?:\s*[–—-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–—-]\s*\d+)?)*)?`;
  const CITE = `${FILE}${LINES}`;
  const LIST = String.raw`${CITE}(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|;\s*)${CITE})*`;
  const POINTER = new RegExp(String.raw`^\s*(?:see(?: also)?|refer to|cf\.?|check|look at|open|read|inspect|details in|more in)\b[^]*${CITE}`, 'i');
  // A sentence about the log files themselves ("Stdout confirms the gripper closed.") is file talk too, with or without a file name.
  const LOGTALK = /^\s*(?:the\s+)?(?:stdout|stderr|state[ _]log|trace(?:\.json)?|policy\.py|summary\.json)\b/i;
  const INLINE = new RegExp(String.raw`[,;]?\s*\b(?:see(?: also)?|refer to|cf\.?)\s+${LIST}(?:\s+for\s+(?:more\s+)?(?:details?|evidence|context|information))?`, 'gi');
  const PAREN = new RegExp(String.raw`\s*[\[(]\s*${LIST}\s*[\])]`, 'g');
  const BARE = new RegExp(String.raw`(?:\s*,)?\s*\b${CITE}`, 'g');
  function scrub(text) {
    const t = String(text == null ? '' : text);
    if (!/\.(?:txt|json|jsonl|py|log|jpe?g|png)\b/i.test(t) && !LOGTALK.test(t) && !/[.!?]\s+(?:the\s+)?(?:stdout|stderr|state[ _]log|trace)\b/i.test(t)) return t;
    // A sentence that only points at files ("See stdout.txt:11–15, trace.json:472–568, and frames/….jpg.") goes whole; inside any other
    // sentence a "(stdout.txt:3)" or ", see trace.json:5 for details" clause goes and the rest stays.
    return t.split(/(?<=[.!?])\s+(?=[A-Z])/).filter(sentence => !POINTER.test(sentence) && !LOGTALK.test(sentence))
      .map(sentence => sentence.replace(PAREN, '').replace(INLINE, '').replace(BARE, ''))
      .join(' ').replace(/\(\s*\)/g, '').replace(/\b(?:and|or|in|from|at|on|with|of)\s*([.!?]|$)/gi, '$1')
      .replace(/\s+([,.;:!?])/g, '$1').replace(/([,;])\s*([.!?])/g, '$2').replace(/\s{2,}/g, ' ').trim();
  }
  const plainErr = t => global.LiteModel && global.LiteModel.plainErrors ? global.LiteModel.plainErrors(t) : t;
  const tidy = s => plainErr(scrub(String(s || '').replace(/\\\(|\\\)/g, '').replace(/\\text\{([^}]*)\}/g, '$1').replace(/\\_/g, '_'))).replace(/\s+/g, ' ').trim();
  const tryId = n => 'e' + String(n).padStart(6, '0');
  const clock = sec => global.LiteModel ? global.LiteModel.clock(sec) : '';
  // 11-25 (user: "this is busy"): a message shows only the date and time it came, e.g. "Nov 24 16:05"; how long into the run is on the flow.
  const when = sec => {
    if (sec == null || !isFinite(sec)) return clock(sec);
    return new Date(sec * 1000).toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) + ' ' + clock(sec);
  };
  const span = sec => global.LiteModel ? global.LiteModel.span(sec) : '';

  function long(text, limit = 260) {
    const t = tidy(text);
    if (!t) return '';
    if (t.length <= limit) return `<p>${esc(t)}</p>`;
    const cut = t.slice(0, limit).replace(/\s+\S*$/, '') + '…';
    return `<details class="c2-more"><summary><span class="c2-short">${esc(cut)}</span><span class="c2-show">Show more</span></summary><p>${esc(t)}</p></details>`;
  }
  const watch = (attr, id) => id ? `<button type="button" class="c2-watch" ${attr}="${esc(id)}">Watch →</button>` : '';

  // Tries before an attempt: one message, one row per reason (most frequent first, "ran through" last),
  // each row with the same mini marks as the chart and the try numbers to open.
  const MARK={no:'<svg class="c2-m no" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8"/></svg>',
    ok:'<svg class="c2-m ok" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><circle class="d" cx="8" cy="8" r="2"/></svg>'};
  function practice(m, tries, label, recordings) {
    if (!tries.length) return '';
    const groups = new Map();
    tries.forEach(t => { const key = (t.ok ? 'ok|' : 'no|') + (t.ok ? '' : t.why); if (!groups.has(key)) groups.set(key, {ok: t.ok, why: t.why, items: []}); groups.get(key).items.push(t); });
    // 11-20 (user: the order looked out of time): rows follow the tries' own order (the row whose first try came first leads).
    const first = g => Math.min(...g.items.map(t => Number(t.number) || Infinity));
    const rows = [...groups.values()].sort((a, b) => first(a) - first(b));
    const stopped = tries.filter(t => !t.ok).length;
    let anySeed = false, anyScene = false;
    const body = rows.map(r => {
      // 11-24 (owner: "能再丑一点吗"): the same capsules as the timeline: a light capsule per Try with a tiny "T1" label and a small
      // circle per scene holding its seed (the scene number where the seeds are not distinct and known), sorted by Try number, one
      // left-aligned line that wraps only between capsules. The hover says everything: "Try 1 · scene 2/3 · seed 1".
      const byTry = new Map();
      [...r.items].sort((x, y) => (Number(x.number) || 0) - (Number(y.number) || 0)).forEach(t => { const k = t.request || t.number; if (!byTry.has(k)) byTry.set(k, []); byTry.get(k).push(t); });
      const nums = [...byTry.values()].sort((x, y) => (Number(x[0].number) || 0) - (Number(y[0].number) || 0)).map(items => {
        const tryNo = items[0].tryNo || items[0].number, of = items[0].of || items.length;
        const seeds = items.map(t => t.seed);
        const bySeed = seeds.every(v => Number.isFinite(v)) && (items.length === 1 || new Set(seeds).size === seeds.length);
        // 11-24 (owner: an empty white circle means nothing): never draw an empty circle. A known seed reads "s7" (explained once in the
        // header, "s = scene seed"); an unknown seed on a multi-scene try shows the scene number ("scene 1 of 3 · seed not recorded"); a
        // one-scene try with no known seed has no circle at all and its "T25" label is the clickable chip.
        const chip = (t, label, cls = '') => {
          const multi = (t.of || of) > 1;
          const where = `Practice ${tryNo} · scene ${t.scene || 1}${multi ? `/${t.of || of}` : ''}${Number.isFinite(t.seed) ? ` · scene seed ${t.seed}` : ' · seed not recorded'}`;
          const rec = recordings.has(t.number);
          const why = t.noVideo || 'No replay for this practice';
          return `<button type="button" class="c2-try ${t.ok ? 'ok' : 'no'}${rec ? '' : ' c2-norec'}${cls}" data-c2-try="${t.number}"${rec ? '' : ` data-c2-why="${esc(why)}"`} title="${esc(where + (rec ? ' · click to watch' : ' · ' + why))}">${esc(label)}</button>`;
        };
        // 11-27 (user): a one-scene practice looks like a several-scene one: "P5" then its one circle (its seed, else its scene number).
        const chips = items.map(t => {
          const label = bySeed ? `s${t.seed}` : (t.scene || 1);
          if (bySeed) anySeed = true; else anyScene = true;
          return chip(t, label);
        }).join('');
        return `<span class="c2-tryset"><b class="c2-tryname">P${esc(tryNo)}</b>${chips}</span>`;
      }).join('');
      return `<li class="c2-row ${r.ok ? 'ok' : 'no'}" ${r.items.map(t => `data-feed-try-${t.number}`).join(' ')}>${MARK[r.ok ? 'ok' : 'no']}<span class="c2-why">${esc(r.ok ? 'Execution completed' : r.why)}${r.items.length > 1 ? ` <small>×${r.items.length}</small>` : ''}</span><span class="c2-nums">${nums}</span></li>`;
    }).join('');
    return `<div class="c2-msg">${av('dev')}<div class="c2-card slim c2-trylog"><div class="c2-meta">${esc(label)} · <b>${tries.length} ${tries.length === 1 ? 'practice' : 'practices'}</b>${stopped ? ` · ${stopped} stopped` : ''}${anySeed && anyScene ? ' · s = scene seed, a plain number is the scene' : anySeed ? ' · s = scene seed' : anyScene ? ' · circles show scenes' : ''}</div><ul class="c2-rows">${body}</ul></div></div>`;
  }

  // 11-28 (owner, "DIY hint"): each help request shows the frame where it went wrong (the practice just before the ask, at the
  // moment it stopped), labelled in plain words, with a button that opens the mark-up editor. A sent drawn hint shows the time
  // chip, how many marks, the words and the marked-up picture; clicking the chip jumps the replay there, the picture reopens
  // the editor read-only. live.js supplies the frames (opts.helpFrame) and the picture links (opts.hintPicture).
  let hintOpts = {};
  const PEN = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 14l2-6 8-6 2 2-6 8z"/></svg>';
  const seconds = s => `${Math.round(s)} s`;
  const momentText = a => a ? `${a.name || 'Practice ' + a.practice} · ${a.end - a.start < 0.5 ? 'at ' + seconds(a.start) : `${Math.round(a.start)}–${seconds(a.end)}`}` : '';
  const frameLabel = f => `${f.name || 'Practice ' + f.tryNo}${f.at != null ? ` · at ${seconds(f.at)}` : ''}${f.why ? ` · ${f.why}` : ''}`;
  // Every <video> here has its own data-replay-key: live.js keeps videos across redraws by that key (one without a key would
  // be merged with the others and vanish from its card).
  function frameCard(executionId, open, label) {
    const f = hintOpts.helpFrame && executionId ? hintOpts.helpFrame(executionId) : null;
    if (!f) return '';
    return `<button type="button" class="c2-frame" data-hint-open="${esc(executionId)}" data-hint-mode="${open ? 'edit' : 'look'}" aria-label="${esc(frameLabel(f))} · ${open ? 'open to mark up' : 'open to look closer'}"><video data-replay-key="hint-card:${esc(executionId)}:${open ? 'wait' : 'ask'}" muted playsinline preload="metadata" src="${esc(f.url)}#t=${f.at != null ? f.at : 0}" aria-hidden="true" tabindex="-1"></video><span class="c2-frame-tag">${esc(frameLabel(f))}</span><span class="c2-frame-go">${PEN}${esc(label || (open ? 'Open to mark up' : 'Look closer'))}</span></button>`;
  }
  function hintParts(h, n) {
    const hint = h.hint;
    if (!hint) return '';
    const marks = (hint.marks || []).length, pic = hint.picture && hintOpts.hintPicture ? hintOpts.hintPicture(hint.picture) : '';
    const f = hintOpts.helpFrame && hint.anchor ? hintOpts.helpFrame(hint.anchor.execution_id) : null;
    const thumb = pic ? `<img src="${esc(pic)}" alt="">` : f ? `<video data-replay-key="hint-chip:${n}" muted playsinline preload="metadata" src="${esc(f.url)}#t=${hint.anchor.start}" aria-hidden="true" tabindex="-1"></video>` : '';
    const chip = hint.anchor ? `<button type="button" class="c2-pin" data-hint-jump="${n}" title="Show this moment in the replay with the marks">${thumb}<b>${esc(momentText(hint.anchor))}</b></button>` : '';
    const count = marks ? `<span class="c2-marks">${marks} ${marks === 1 ? 'mark' : 'marks'}</span>` : '';
    const missing = hint.picture_error ? `<p class="c2-dim" role="alert">The picture could not be saved: ${esc(hint.picture_error)}</p>` : '';
    return { head: chip || count ? `<div class="c2-pins">${chip}${count}</div>` : '',
      picture: pic ? `<button type="button" class="c2-hintpic" data-hint-view="${n}" aria-label="Your marked-up picture; open it again"><img src="${esc(pic)}" alt="" loading="lazy"></button>` : missing };
  }

  // 11-29 (owner: "应该有4个icon，Dev，Eval，Advisor，Human，eval也要单独说话 … 颜色要有差别 图标要足够清晰"): every speaker in the
  // conversation has its own colour, glyph and name under the icon. Dev writes and runs the robot's code, Eval checks each submission,
  // Advisor is the AI that answers when nobody does, Human is the person on the page.
  // 11-29 (owner picked style C): tinted circle, coloured ring, filled glyph in the speaker's colour. var(--c2-cut) is the circle's
  // own tint, so the eyes and the check read as cut-outs in both themes.
  const GLYPH = {
    dev: '<circle cx="12" cy="2.2" r="1.6"/><rect x="11" y="1.5" width="2" height="4" rx="1"/><path d="M7 6.5h10a3.5 3.5 0 0 1 3.5 3.5v6A3.5 3.5 0 0 1 17 19.5H7A3.5 3.5 0 0 1 3.5 16v-6A3.5 3.5 0 0 1 7 6.5z"/><rect x="1" y="10.5" width="2" height="5" rx="1"/><rect x="21" y="10.5" width="2" height="5" rx="1"/><circle cx="9.4" cy="12.8" r="1.7" fill="var(--c2-cut)"/><circle cx="14.6" cy="12.8" r="1.7" fill="var(--c2-cut)"/>',
    eval: '<path d="M12 1.5l8.5 3.2v6.1c0 5.3-3.6 9.8-8.5 11.7C7.1 20.6 3.5 16.1 3.5 10.8V4.7z"/><path d="M8 11.8l2.8 2.8L16.3 9" fill="none" stroke="var(--c2-cut)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>',
    adv: '<path d="M12 1.8l1.9 5.3 5.3 1.9-5.3 1.9L12 16.2l-1.9-5.3L4.8 9l5.3-1.9z"/><path d="M18.5 14.5l.9 2.4 2.4.9-2.4.9-.9 2.4-.9-2.4-2.4-.9 2.4-.9z"/><path d="M5.5 15.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>',
    you: '<circle cx="12" cy="7.5" r="4.5"/><path d="M3.5 21.5c.6-5 4-8 8.5-8s7.9 3 8.5 8z"/>'
  };
  const SPEAKER = {dev: 'Dev', eval: 'Eval', adv: 'Advisor', you: 'Human'};
  const av = (kind, title) => `<div class="c2-av ${kind}" title="${esc(title || SPEAKER[kind])}"><svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">${GLYPH[kind]}</svg><span class="c2-av-name">${SPEAKER[kind]}</span></div>`;

  function youBubble(h, n, content, extra = '') {
    const parts = hintParts(h, n), words = h.hint ? (h.typed ? long(h.typed) : '') : content;
    return `<div class="c2-msg you"${h.sample ? ' data-hint-sample' : ''}><div class="c2-bubble${h.hint ? ' c2-hinted' : ''}"><div class="c2-meta">You · hint ${h.hintNo} · ${when(h.at)}${h.late ? ' · ' + esc(h.lateText) : ''}${extra}</div>${parts ? parts.head : ''}${words}${parts ? parts.picture : ''}</div>${av('you', 'Human · you')}</div>`;
  }

  function exchange(m, h, n) {
    const anchor = `data-feed-help="${n}"`;
    const questionNote = h.question ? long(h.question) : '';
    if (h.refused) return `<div class="c2-sys" ${anchor}>${when(h.at)} · Help #${n}: the request was not accepted (${esc(h.reasonText)}). The robot carried on.${questionNote}</div>`;
    if (h.failed) return `<div class="c2-sys bad" ${anchor} title="${esc(h.failText)}">${when(h.at)} · Help #${n}: no answer arrived. ${/timed out/.test(h.failText) ? 'Nobody replied within the wait, and the request hit its time limit before the AI advisor could answer.' : 'The request could not be completed.'} The robot carried on without an answer.${questionNote}</div>`;
    const ask = `<div class="c2-msg" ${anchor}>${av('dev')}<div class="c2-card slim ask"><div class="c2-meta"><b>Help #${n} · Dev asks</b> · ${when(h.at)}</div>${(h.question && long(h.question)) || '<p class="c2-dim">The question text was not recorded.</p>'}${frameCard(h.executionId, false)}</div></div>`;
    const content = (h.content && long(h.content)) || '<p class="c2-dim">Answered, but no text was recorded.</p>';
    if (h.human) {
      // A drawn hint: the person's own words (Dev also got the moment and the numbered list), the chips and the picture.
      return ask + youBubble(h, n, content);
    }
    const why = h.late ? h.lateText : m.waitSeconds ? `you did not reply within ${m.waitSeconds} s` : 'answered for you';
    return ask + `<div class="c2-msg you"><div class="c2-bubble adv"><div class="c2-meta">Advisor · ${when(h.at)} · ${esc(why)} · <b>0 min of your attention</b></div>${content}</div>${av('adv', 'Advisor · the AI that answers when nobody does')}</div>`;
  }

  // 11-27 (user: "is there a reasoning of its own mistakes on the ui?"): Dev's own words while it worked toward this
  // submission, in order, folded under the card. Its private reasoning is not recorded; these are what it said.
  function devNotes(a) {
    const notes = Array.isArray(a.notes) ? a.notes.filter(Boolean) : [];
    if (!notes.length) return '';
    return `<details class="c2-devnotes"><summary>What the AI said while working on it · ${notes.length}</summary><ol>${notes.map(t => `<li>${esc(tidy(t))}</li>`).join('')}</ol></details>`;
  }

  function attempt(m, a, ids, scenes, ownSeed) {
    const tag = a.partial ? `<span class="c2-tag mid">${esc(a.headline)}</span>` : a.solved ? '<span class="c2-tag good">solved</span>' : `<span class="c2-tag bad">${esc(a.headline || 'not solved')}</span>`;
    const outcome = a.partial ? 'mid' : a.solved ? 'good' : 'bad';
    const dev = `<div class="c2-msg" data-feed-attempt="${a.n}">${av('dev')}<div class="c2-card c2-attempt c2-submit" data-outcome="${outcome}"><div class="c2-head"><div class="c2-meta" title="Dev sent this version for checking."><b class="c2-att-label">Submission ${a.n}</b> · ${when(a.start || a.end)} · <span class="c2-dim">sent for checking</span></div>${watch('data-c2-attempt', a.notRun ? null : ids.get(a.n))}</div>${devNotes(a)}</div></div>`;
    const verdict = `${long(a.sentence, 240)}${a.cross ? `<div class="c2-cross">${a.crossShort ? `<p class="c2-cross-short">${esc(a.crossShort)}</p>${a.crossDetails ? `<details class="c2-cross-more"><summary>Details per scene</summary>${a.crossDetails.split(' | ').map(t => `<p>${esc(tidy(t))}</p>`).join('')}</details>` : ''}` : long(a.cross, 200)}</div>` : ''}${scenes.length && m.franka ? `<p class="c2-scenes c2-scenes-s">${[[1, a.ownSceneOk === undefined ? true : a.ownSceneOk, scenes[0].of]].concat(scenes.map((x, i) => [i + 2, x.ok, x.id])).map(([n, ok, id]) => `<span class="c2-tryset"><span class="c2-tryname">S${n}</span><button type="button" class="c2-try ${ok === true ? 'ok' : 'no'}" data-c2-scene="${esc(id)}" data-of="${esc(scenes[0].of)}" data-tone="${ok === true ? 'ok' : ok === false ? 'fail' : 'neutral'}" title="Scene ${n}: ${ok === true ? 'passed' : ok === false ? 'failed' : 'no result'} · click to watch">${ok === true ? '✓' : ok === false ? '✕' : '–'}</button></span>`).join('')}</p>` : scenes.length ? `<p class="c2-scenes">${[[m.franka || ownSeed == null ? 'scene 1' : `seed ${ownSeed}`, a.ownSceneOk === undefined ? true : a.ownSceneOk, scenes[0].of]].concat(scenes.map((x, i) => [m.franka || x.seed == null ? `scene ${i + 2}` : `seed ${x.seed}`, x.ok, x.id])).map(([text, ok, id]) => `<button type="button" class="c2-scene" data-c2-scene="${esc(id)}" data-of="${esc(scenes[0].of)}" data-tone="${ok === true ? 'ok' : ok === false ? 'fail' : 'neutral'}">${esc(text)}${ok === true ? ' ✓' : ok === false ? ' ✕' : ''}</button>`).join('')}</p>` : ''}${a.next && !a.solved && scrub(a.next) ? `<div class="c2-next"><b>Eval suggests</b>${long(a.next, 200)}</div>` : ''}`;
    return dev + `<div class="c2-msg c2-evalmsg" data-feed-eval="${a.n}">${av('eval', 'Eval · checks each submission')}<div class="c2-card c2-verdict" data-outcome="${outcome}"><div class="c2-head"><div class="c2-meta"><b>Eval · Submission ${a.n}</b> · ${when(a.end || a.start)}</div>${tag}</div>${verdict}</div></div>`;
  }

  // Memory: what the system handed the robot and what the robot itself said about it.
  // The robot's own words decide "used / not used" ("Not using note …" was being counted as used, 11-18).
  const NOT_USING = /\b(not using|won'?t use|do not use|don'?t use|declin\w*|ignor\w*)\b[^.]*\bnote\b|\bnote\b[^.]*\b(not used|ignored|declined)\b/i;
  const cleanWords = t => tidy(String(t || '').replace(/`/g, '').replace(/\b[rp]-[0-9a-f]{12,}\b/g, '').replace(/^#\s*/, ''));
  function memoryVerdict(note) {
    const quotes = [...(note.considered_not_used_evidence || []), ...(note.evidence || [])].map(e => String(e.excerpt || ''));  // code comments are whole sentences; transcript excerpts are cut
    const refusal = quotes.find(q => NOT_USING.test(q));
    if (refusal) {
      const why = cleanWords(refusal.split(/not using note[^:]*:/i)[1] || '').replace(/\s+\S*$/, m => /[.;]$/.test(m) ? m : m);
      return {used: false, why};
    }
    if (note.referenced === 'explicit') return {used: true, why: ''};
    if (note.considered_not_used) return {used: false, why: ''};
    return {used: null, why: ''};
  }
  function memoryMsg(entry, n) {
    const notes = (entry.notes || []).filter(x => x.delivered !== false).map(note => {
      const v = memoryVerdict(note), title = cleanWords(String(note.title || '').replace(/^[^:]{0,80}:\s*/, ''));
      const verdict = v.used === true ? `<b>used it</b>` : v.used === false ? `<b>did not use it</b>${v.why ? ': ' + esc(v.why.replace(/[.;,]?\s*$/, '')) : ''}` : 'did not mention it';
      return `<li><span class="c2-note-q">“${esc(title)}”</span> → Submission ${n} ${verdict}.</li>`;
    }).join('');
    const errors = (entry.errors || []).map(e => `<div class="c2-sys bad" role="alert">Memory analysis error before Submission ${n}: ${esc(typeof e.error === 'object' ? JSON.stringify(e.error) : e.error)}</div>`).join('');
    return (notes ? `<div class="c2-msg c2-memory"><div class="c2-av mem" aria-hidden="true">M</div><div class="c2-card slim"><div class="c2-meta"><b>Memory gave ${entry.notes.length === 1 ? 'a note' : entry.notes.length + ' notes'}</b> · before Submission ${n}</div><ul class="c2-notes">${notes}</ul></div></div>` : '') + errors;
  }

  // 11-24: one message that cannot be drawn must not blank the whole conversation (or stop the page). Each builder is guarded: on an error the
  // rest of the column still draws, with a short line in its place, and the cause goes to the console with what was being drawn.
  const guard = (what, fn) => (...args) => {
    try { return fn(...args); }
    catch (error) {
      if (global.console) console.error('[attention] render failed', what, args[1] && (args[1].number || args[1].n || args[1].id) || '', error);
      return `<div class="c2-sys bad" data-render-failed="${esc(what)}">This message could not be drawn.</div>`;
    }
  };
  practice = guard('tries', practice);
  exchange = guard('help exchange', exchange);
  attempt = guard('attempt', attempt);
  memoryMsg = guard('memory note', memoryMsg);

  /* opts: {attemptIds: Map(n -> attempt_id), tryRecordings: Map(tryNumber -> attempt_id), memory: [{version, notes, errors}], memoryFailures: [text]} */
  const FOLD_MS = 6000;
  // Seconds since the agent's turn started, as m:ss (h:mm:ss past an hour). live.js ticks the same text every second.
  function liveClock(since) {
    const t = Math.max(0, Math.floor(Date.now() / 1000 - since)), h = Math.floor(t / 3600), mm = Math.floor(t % 3600 / 60), ss = String(t % 60).padStart(2, '0');
    return h ? `${h}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
  }
  let shownTurn = null, shownCount = 0, folded = null;
  function liveSteps(m, working) {
    const act = m.activity || {items: []}, items = working ? act.items || [] : [];
    const key = working ? act.turn || null : null;
    // The turn that was on screen has ended (or the run now waits for you): remember it briefly as one folded line.
    if (shownTurn && shownTurn !== key && shownCount) folded = {count: shownCount, at: Date.now()};
    shownTurn = key; shownCount = items.filter(i => i.kind === 'act').reduce((n, i) => n + (i.n || 1), 0) + items.filter(i => i.kind === 'say').length;
    const age = folded ? Date.now() - folded.at : Infinity;
    // A negative delay keeps the fade where it was when the chat is redrawn.
    const fold = age < FOLD_MS ? `<div class="c2-live-folded" aria-hidden="true" style="animation-delay:-${(age / 1000).toFixed(2)}s">✓ ${folded.count} step${folded.count === 1 ? '' : 's'} done</div>` : '';
    if (!working) return fold;
    const line = act.now || (m.executing ? 'Practice ' + Number(String(m.executing).slice(1)) + ' is running' : 'Working');
    const since = Number.isFinite(act.since) ? `<span class="c2-live-time" data-c2-since="${act.since}">${liveClock(act.since)}</span>` : '';
    const rows = items.map(i => i.kind === 'say'
      ? `<li class="c2-live-say">${esc(i.text)}</li>`
      : `<li class="c2-live-act" data-state="${esc(i.state || 'done')}"><i aria-hidden="true"></i>${esc(i.label)}${i.n > 1 ? ` <small>×${i.n}</small>` : ''}</li>`).join('');
    return `${fold}<div class="c2-live" role="status" aria-live="polite"><div class="c2-live-head"><span class="c2-spin" aria-hidden="true"></span><b>${esc(line)}</b>${since}</div>${rows ? `<ol class="c2-live-steps">${rows}</ol>` : ''}</div>`;
  }

  function feed(m, opts) {
    hintOpts = opts || {};
    const ids = opts.attemptIds || new Map(), recs = opts.tryRecordings || new Map();
    const claimed = new Set(), helpNo = new Map(m.helps.map((h, i) => [h, i + 1]));
    let html = '';
    const helpsAfterTry = (tries) => {
      // A help asked right after one of these tries sits after that stretch.
      return m.helps.filter(h => !claimed.has(h) && tries.some(t => tryId(t.number) === h.executionId));
    };
    const stretch = (tries, label) => {
      let out = '', group = [];
      const flush = () => { if (group.length) { out += practice(m, group, label, recs); group = []; } };
      tries.forEach(t => {
        group.push(t);
        const hs = m.helps.filter(h => h.executionId === tryId(t.number) && !claimed.has(h));
        if (hs.length) { flush(); hs.forEach(h => { claimed.add(h); out += exchange(m, h, helpNo.get(h)); }); }
      });
      flush();
      return out;
    };
    const memory = new Map((opts.memory || []).map(e => [e.version, e]));
    m.attempts.forEach(a => {
      html += stretch(a.practice, `Before Submission ${a.n}`);
      if (memory.has(a.version)) html += memoryMsg(memory.get(a.version), a.n);
      html += attempt(m, a, ids, (opts.sceneIds && opts.sceneIds.get(a.version)) || [], opts.ownSeed);
      m.helps.filter(h => h.executionId === a.executionId && !claimed.has(h)).forEach(h => { claimed.add(h); html += exchange(m, h, helpNo.get(h)); });
    });
    const st = m.status;
    if (!(st.kind === 'solved' && m.solvedAttempt) && (m.current.tries.length || !st.ended)) {
      const n = m.attempts.length + 1;
      html += stretch(m.current.tries, `Before Submission ${n}`);
      if (!st.ended) html += `<div class="c2-sys" data-feed-attempt="${n}">Submission ${n} · ${m.executing ? 'running practice ' + Number(String(m.executing).slice(1)) + ' now' : m.current.tries.length ? m.current.tries.length + (m.current.tries.length === 1 ? ' practice' : ' practices') + ' so far' : 'nothing has run yet'}</div>`;
    }
    m.helps.filter(h => !claimed.has(h)).forEach(h => { claimed.add(h); html += exchange(m, h, helpNo.get(h)); });
    // 11-25 (user): while the robot side works, live steps appear here (what it is doing now, the Dev agent's latest
    // words and actions in its running turn); when that turn ends they fold into one line that fades, and what stays is the
    // conversation. Replaces the 11-18 "Working" spinner row.
    html += liveSteps(m, st.kind === 'running' && !m.wait);
    (opts.memoryFailures || []).forEach(text => { html += `<div class="c2-sys bad" role="alert">Memory analysis error: ${esc(text)}</div>`; });
    if (st.ended) html += `<div class="c2-sys">${st.kind === 'solved' ? `Solved on Submission ${m.solvedAttempt ? m.solvedAttempt.n : ''}.` : st.kind === 'stopped' ? (opts.stoppedBy === 'manager' ? 'A manager stopped this run.' : 'You stopped this run.') : /^Solved/.test(st.label||'') ? (st.allScenes ? 'The run counts as solved: a submission passed all 3 scenes.' : `The run counts as solved: a submission passed the run's main scene (${st.label.replace('Solved · ','')}).`) + ` It ended with ${m.used} of ${m.limit} submissions used.` : `The run ended without solving the task (${m.used} of ${m.limit} submissions used).`} The conversation stays here.</div>`;
    // 11-29 ("You or the agent, anytime"): your messages and the robot's replies, newest at the bottom; NEEDS YOU stays last.
    html += steerThread(m, {all: opts.steerAll});
    if (m.wait) html += needsYou(m, opts.needsInner);   // the NEEDS YOU card is the newest thing, last in the conversation
    return html || '<div class="c2-sys">Nothing has happened yet.</div>';
  }

  // Composer shown when the robot is not asking: says why it is off.
  // 11-18 (user: redesign the hint box): one chat-style box in both states. While the robot is not asking, the same box
  // is shown dimmed (a hint can only answer a question); the live reply form uses the same look (shell.css .c2-hint).
  const SEND_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  function idleComposer(m) {
    if (m.status.ended) return '<div class="c2-composer off"><p class="c2-idle">The run has ended · hints are closed.</p></div>';
    return `<div class="c2-composer off c2-hint c2-dock"><div class="c2-hint-head"><b>Hint for Submission ${m.attempts.length + 1}</b><span>Opens when the robot asks</span></div><div class="c2-hint-box"><textarea rows="1" disabled aria-label="Your hint" placeholder="Nothing to answer right now"></textarea><button type="button" class="c2-hint-send" disabled aria-label="Send hint">${SEND_ICON}</button></div></div>`;
  }
  // 11-29 (owner, "You or the agent, anytime": "像和coding agent一样 随时能打断 在发送hint"): the box is always open. Send queues
  // the words for the robot's next step (its next tool call, or its next turn); Interrupt now ends the robot's thinking so
  // it reads them at once. A practice running in the simulator is never stopped: the words arrive with its result.
  function anytimeComposer(m, opts = {}) {
    if (m.status.ended) return '<div class="c2-composer off"><p class="c2-idle">The run has ended · messages are closed.</p></div>';
    const sim = /^(waiting on execution|Eval)$/.test((m.activity || {}).phase || '');
    const note = m.status.kind === 'paused' ? 'The robot reads it when the run resumes' : sim ? 'Arrives when this practice ends' : 'The robot reads it at its next step';
    return `<div class="c2-composer live c2-hint c2-steer c2-dock" data-c2-steer><div class="c2-hint-head"><b>Message Dev</b><span data-c2-steer-when>${esc(note)}</span></div><div class="c2-hint-box"><textarea rows="1" maxlength="2000" aria-label="Your message to the robot" placeholder="Tell it what to change, anytime" data-c2-steer-input>${esc(opts.draft || '')}</textarea><button type="button" class="c2-hint-send" data-c2-steer-send aria-label="Send at the robot's next step" title="Send · it reads this at its next step">${SEND_ICON}</button></div><div class="c2-steer-foot"><button type="button" class="c2-link" data-c2-steer-interrupt${sim || m.status.kind === 'paused' ? ' title="A running practice is never stopped; the message arrives when it ends"' : ''}>Interrupt now</button><small>Enter sends · Shift+Enter for a new line</small><small class="c2-err" data-c2-steer-err role="alert"></small></div></div>`;
  }

  // The conversation with the robot, oldest first: your messages on the right with where each one is
  // (queued → delivered → acknowledged), the robot's replies on the left. Pinned above "What happened".
  const STEER_STATE = {queued: ['Queued', 'waits for the robot\'s next step'], delivered: ['Delivered', 'the robot has read it'], acknowledged: ['Acknowledged', 'the robot answered']};
  function steerThread(m, opts = {}) {
    const t = m.steer;
    if (!m.anytime || !t || !(t.rows || []).length) return '';
    const rows = t.rows, shown = opts.all ? rows : rows.slice(-6), more = rows.length - shown.length;
    const via = r => r.delivered_via === 'interrupt' ? ' · you interrupted' : r.delivered_via === 'step' ? ' · at its next step' : r.delivered_via === 'turn' ? ' · at its next turn' : '';
    const body = shown.map(r => {
      if (r.kind === 'dev') return `<div class="c2-msg">${av('dev')}<div class="c2-card slim${r.ask ? ' ask' : ''}"><div class="c2-meta"><b>${r.ask ? 'Dev asks you back' : 'Dev'}</b> · ${when(r.at)}</div>${long(r.text)}</div></div>`;
      const [label, why] = STEER_STATE[r.state] || [r.state, ''];
      const chip = `<span class="c2-steer-state" data-state="${esc(r.state)}" title="${esc(why)}">${esc(label)}${esc(r.state !== 'queued' ? via(r) : r.interrupt ? ' · interrupt asked' : '')}</span>`;
      return `<div class="c2-msg you"><div class="c2-bubble"><div class="c2-meta">You · ${when(r.at)} ${chip}</div>${long(r.text)}</div>${av('you', 'Human · you')}</div>`;
    }).join('');
    return `<section class="c2-steer-thread" data-c2-thread aria-label="Your conversation with the robot"><div class="c2-section">Talking with Dev · ${t.count} ${t.count === 1 ? 'message' : 'messages'} from you</div>${more > 0 ? `<button type="button" class="c2-link c2-steer-more" data-c2-thread-all>Show ${more} earlier</button>` : ''}${body}</section>`;
  }

  // 11-29 (owner: "这个tell it框有点生硬，应该是一个常驻栏 放在最底下 more like claude"): the reply box is the one bar at the bottom
  // of the column, in every state; while Dev asks it holds the question's reply (pen "Mark up", Send, let the Advisor decide).
  function demoComposer(m) {
    return `<div class="c2-composer live c2-hint c2-dock"><div class="c2-hint-head"><b>Reply to Dev · <b class="c2-sample">SAMPLE</b></b></div><div class="c2-hint-box"><textarea rows="1" maxlength="2000" aria-label="Your reply" placeholder="Tell Dev what to do differently…" data-c2-demo-input></textarea><button type="button" class="c2-hint-send c2-send" data-c2-demo-send aria-label="Send">${SEND_ICON}</button></div><div class="c2-steer-foot"><button type="button" class="c2-link" data-c2-demo-send>Let the AI advisor decide</button><small class="c2-err" data-c2-demo-err role="alert"></small></div></div>`;
  }

  // The typed hint is pinned to the same moment as the card: a chip above the box (thumbnail and plain words) and a pen that
  // opens the editor. Empty when the moment is not known.
  function pinChip(executionId) {
    const f = hintOpts.helpFrame && executionId ? hintOpts.helpFrame(executionId) : null;
    if (!f) return '';
    return `<div class="c2-pinrow"><span class="c2-pin" data-hint-pinned="${esc(executionId)}" title="Your hint is pinned to this moment"><video data-replay-key="hint-pin:${esc(executionId)}" muted playsinline preload="metadata" src="${esc(f.url)}#t=${f.at != null ? f.at : 0}" aria-hidden="true" tabindex="-1"></video><b>${esc(`${f.name || 'Practice ' + f.tryNo}${f.at != null ? ' · at ' + seconds(f.at) : ''}`)}</b>${f.why ? `<em>${esc(f.why)}</em>` : ''}</span><button type="button" class="c2-pen" data-hint-open="${esc(executionId)}" data-hint-mode="edit" aria-label="Open the picture editor" title="Draw on the scene">${PEN}</button></div>`;
  }


  // 11-29 (owner: "robot plan常驻在最上面 … 你的文字正常人难以听懂"): the robot's plan, always at the top of the column, in plain
  // words. Built from the replay's code outline with a fixed mapping from robot calls to short steps (no model): each line's
  // calls give it a kind (look, find, base, reach, grip, let go, pull), consecutive lines of one kind merge, and the object
  // names come from the call's own words ("Find the drawer handle"). Steps follow the order they ran when the run recorded it.
  function callKind(call) {
    const [g, f = ''] = String(call).split('.');
    if (g === 'yolo' && /to_world|project|depth/.test(f)) return 'look';   // turning a detection into a point: part of finding it
    if (g === 'yolo' || /detect|segment|locate|find/.test(f)) return 'find';
    if (/gripper$/.test(g)) return /close|grasp|grip/.test(f) ? 'grip' : /get_|state|width/.test(f) ? 'look' : 'open';
    if (/grasp|grip|pick/.test(f)) return 'grip';
    if (/release|place|drop/.test(f)) return 'release';
    if (/pull|open_(drawer|door)/.test(f)) return 'pull';
    if (/push|close_(drawer|door)/.test(f)) return 'push';
    if (g === 'sensors' || g === 'head' || /^get_|observation/.test(f)) return 'look';
    if (g === 'base') return 'base';
    if (/arm$|^bimanual$|^torso$/.test(g)) return 'reach';
    return 'other';
  }
  const KIND_RANK = ['pull', 'push', 'grip', 'release', 'open', 'reach', 'base', 'find', 'look', 'other'];
  // The first quoted name in the call that is an object, not a camera or a field ("'drawer handle, drawer door'" → drawer handle).
  const NOT_OBJECT = /^(overview|(left |right )?wrist|head|front|side|top|back|base|position|orientation|rgb|depth|cam(era)?)$/;
  const objectIn = text => {
    for (const q of String(text || '').matchAll(/(['"])([^'"]{2,80})\1/g)) {
      const w = q[2].split(/[,;|]/)[0].trim().replace(/[_-]+/g, ' ').toLowerCase();
      if (/^[a-z][a-z ]{1,40}$/.test(w) && !NOT_OBJECT.test(w)) return w;
    }
    return '';
  };
  const plainVerb = call => { const f = String(call).split('.').pop().replace(/_+/g, ' ').trim(); return f ? f[0].toUpperCase() + f.slice(1) : 'Move'; };
  function planSteps(rows, opts = {}) {
    const lined = !!opts.lined, max = opts.max || 7;
    let list = rows.filter(r => r.pseudo ? r.moves !== false && r.kind !== 'loop' : (r.calls || []).length);
    if (lined) list = list.map((r, i) => ({r, i})).sort((x, y) => (x.r.first == null ? Infinity : x.r.first) - (y.r.first == null ? Infinity : y.r.first) || x.i - y.i).map(x => x.r);
    let target = '', holding = false;
    const steps = [];
    list.forEach(r => {
      let text, kind;
      // 11-29: the model marks scene objects as [stove]; the plan shows plain words.
      if (r.pseudo) { text = String(r.text || '').replace(/\[([^\]\n]{1,40})\]/g, '$1').replace(/:\s*$/, '').trim(); kind = 'own'; }
      else {
        const kinds = r.calls.map(callKind);
        kind = KIND_RANK.find(k => kinds.includes(k)) || 'other';
        const short = target ? target.split(' ').pop() : '', noun = /\b(drawer|door|cabinet|fridge|oven|lid)\b/.exec(target)?.[1];
        if (holding && (kind === 'reach' || kind === 'base')) kind = 'pull';
        if (kind === 'look') text = 'Look at the scene';
        else if (kind === 'find') { const o = objectIn(r.text); if (o) target = o; text = o ? `Find the ${o}` : short ? `Look for the ${short} again` : 'Find the target'; }
        else if (kind === 'base') text = target ? 'Move the base closer' : 'Move the base';
        else if (kind === 'reach') text = short ? `Reach to the ${short}` : 'Move the arm';
        else if (kind === 'grip') { holding = true; text = short ? `Grip the ${short}` : 'Close the gripper'; }
        else if (kind === 'release' || (kind === 'open' && holding)) { holding = false; text = 'Let go'; }
        else if (kind === 'open') text = 'Open the gripper';
        else if (kind === 'pull') text = noun ? `Pull the ${noun} open` : 'Pull back';
        else if (kind === 'push') text = noun ? `Push the ${noun} closed` : 'Push';
        else text = plainVerb(r.calls[0]);
      }
      const last = steps[steps.length - 1];
      // One step per run of the same kind; a second look at the scene folds into the step before it.
      if (last && (last.text === text || (kind === 'look' && steps.length))) { last.n += r.n || 0; last.fail += r.fail || 0; if (r.fail && !last.failRow) last.failRow = r.row; return; }
      steps.push({text, row: r.row, failRow: r.fail ? r.row : null, n: r.n || 0, fail: r.fail || 0});
    });
    let stuck = false;
    steps.forEach(s => { s.state = !lined ? 'plain' : !s.n ? 'todo' : s.fail && !stuck ? (stuck = true, 'stuck') : s.fail ? 'ran' : 'ok'; if (s.failRow != null && s.state === 'stuck') s.row = s.failRow; delete s.failRow; });
    if (steps.length <= max) return steps;
    const at = Math.max(0, steps.findIndex(s => s.state === 'stuck')), from = Math.max(0, Math.min(at - Math.floor(max / 2), steps.length - max));
    return steps.slice(from, from + max);
  }
  function planList(plan) {
    if (!plan || !plan.rows || !plan.rows.length) return '';
    const mark = {ok: '✓', stuck: '✗', todo: '', ran: '·', plain: '', running: '●'};
    // 11-29 (owner: "违和感太足 … 应该是一个一行的东西，固定在上边栏，然后可以按键展开"): one line pinned at the top (where the robot
    // is in its plan), the full list behind the chevron.
    const rows = plan.rows, stuckAt = rows.findIndex(r => r.state === 'stuck'), done = rows.filter(r => r.state === 'ok').length;
    // 11-29 (owner: "在没有收到下一个步的消息的时候 默认他在进行中"): while a practice runs, the step after the last finished one is
    // "running" (●) until its own result arrives.
    const runAt = rows.findIndex(r => r.state === 'running');
    const now = stuckAt >= 0 ? `stuck at step ${stuckAt + 1}: ${rows[stuckAt].text}` : runAt >= 0 ? `step ${runAt + 1} of ${rows.length}: ${rows[runAt].text}` : done === rows.length ? `all ${rows.length} steps ran` : done ? `${done} of ${rows.length} steps ran` : `${rows.length} steps`;
    return `<details class="c2-plan" data-c2-plan${plan.live ? ' data-live' : ''}${plan.closed === false ? ' open' : ''}><summary><b class="c2-plan-k">Plan</b><span class="c2-plan-now" data-state="${stuckAt >= 0 ? 'stuck' : runAt >= 0 ? 'running' : 'ok'}">${esc(now)}</span><small>${esc(plan.source)}</small><i class="c2-plan-chev" aria-hidden="true">▾</i></summary><ol>${plan.rows.map((r, i) => `<li data-state="${r.state}"><button type="button" class="c2-plan-row" data-plan-try="${esc(plan.tryNo)}" data-plan-row="${r.row}" title="${r.state === 'todo' ? (plan.live ? 'Not reached yet' : 'Not reached in this practice') : r.state === 'running' ? 'Running now' : plan.live ? 'Done in this practice' : 'Watch when this ran'}"${r.state === 'todo' || plan.live ? ' disabled' : ''}><i aria-hidden="true">${mark[r.state] || i + 1}</i><span>${esc(r.text)}</span>${r.state === 'stuck' ? `<em>failed ${r.fail} of ${r.n}</em><b class="c2-plan-watch">Watch ▶</b>` : ''}</button></li>`).join('')}</ol></details>`;
  }
  // While the robot asks: the NEEDS YOU card (tag, "The robot asks", time left, the question, the frame where it went wrong with
  // Watch ▶; 11-29 (owner: the pen and "Open to mark up" overlapped) the pen "Mark up" in the reply box is the one way into the editor). It ends the conversation, at its real moment.
  function needsYou(m, inner) {
    if (!m.wait) return '';
    return `<section class="c2-needs" data-feed-wait aria-label="The robot needs you"><div class="c2-needs-head"><span class="c2-needs-tag">NEEDS YOU</span>${av('dev')}<b>Dev asks</b>${m.wait.demo ? '<b class="c2-sample">SAMPLE</b>' : ''}<span class="c2-count" data-c2-deadline="${esc(m.wait.deadline_at)}"></span></div>${long(m.wait.question || '', 140)}${frameRow(m.wait.execution_id, !hintOpts.lookOnly)}${inner || (hintOpts.lookOnly ? '' : '<p class="c2-needs-reply">Reply in the box at the bottom ↓</p>')}</section>`;
  }
  function frameRow(executionId, open) {
    const f = hintOpts.helpFrame && executionId ? hintOpts.helpFrame(executionId) : null;
    if (!f) return '';
    const practice = /^Practice/.test(f.name || 'Practice');
    const pic = `<video data-replay-key="hint-card:${esc(executionId)}:needs" muted playsinline preload="metadata" src="${esc(f.url)}#t=${f.at != null ? f.at : 0}" aria-hidden="true" tabindex="-1"></video><i class="c2-frame-play" aria-hidden="true">▶</i>`;
    // 11-29 (owner: "我点这个框进不去界面"): while the robot asks, the picture opens the mark-up editor at this moment (a "Mark up"
    // tag on it says so); Watch ▶ beside it plays the recording.
    const editPic = `<button type="button" class="c2-frame-pic c2-frame-edit" data-hint-open="${esc(executionId)}" data-hint-mode="edit" aria-label="Mark up ${esc(frameLabel(f))}">${pic.replace('<i class="c2-frame-play" aria-hidden="true">▶</i>', '<i class="c2-frame-mark" aria-hidden="true">✎ Mark up</i>')}</button>`;
    return `<div class="c2-frame-row">${open ? editPic : practice ? `<button type="button" class="c2-frame-pic" data-c2-try="${esc(f.tryNo)}" aria-label="Watch ${esc(frameLabel(f))}">${pic}</button>` : `<span class="c2-frame-pic">${pic}</span>`}<span class="c2-frame-text"><small>${esc(frameLabel(f))}</small><span>${practice ? `<button type="button" class="c2-link" data-c2-try="${esc(f.tryNo)}">Watch ▶</button>` : ''}${open ? '' : `<button type="button" class="c2-link" data-hint-open="${esc(executionId)}" data-hint-mode="look">Look closer →</button>`}</span></span></div>`;
  }

  global.Chat02 = {scrub, feed, idleComposer, demoComposer, anytimeComposer, steerThread, tryId, SEND_ICON, liveClock, pinChip, momentText, frameLabel, youBubble, planSteps, planList, needsYou};
})(typeof window !== 'undefined' ? window : globalThis);
