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
  const tidy = s => scrub(String(s || '').replace(/\\\(|\\\)/g, '').replace(/\\text\{([^}]*)\}/g, '$1').replace(/\\_/g, '_')).replace(/\s+/g, ' ').trim();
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
  // 11-28 (owner, C2-Final): every ▶ and every P chip opens the replay at that moment.
  const watch = (attr, id) => id ? `<button type="button" class="c2-watch" ${attr}="${esc(id)}">Watch ▶</button>` : '';
  // Practice chips "P7 ● P8 ●": one per practice (the first scene of a several-scene practice), each opens its replay.
  function pchips(tries, recordings, max = 8) {
    const seen = new Set(), list = [];
    [...tries].sort((x, y) => (Number(x.number) || 0) - (Number(y.number) || 0)).forEach(t => { const k = t.request || t.number; if (!seen.has(k)) { seen.add(k); list.push(t); } });
    const shown = list.length > max ? list.slice(-max) : list;
    return `<span class="c2-pchips">${list.length > max ? '<span class="c2-pchip-more">…</span>' : ''}${shown.map(t => {
      const rec = recordings.has(t.number), name = `Practice ${t.tryNo || t.number}`;
      return `<button type="button" class="c2-pchip ${t.ok ? 'ok' : 'no'}${rec ? '' : ' c2-norec'}" data-c2-try="${t.number}"${rec ? '' : ` data-c2-why="${esc(t.noVideo || 'No replay for this practice')}"`} title="${esc(name + (t.ok ? ' · ran through' : t.why ? ' · ' + t.why : '') + (rec ? ' · click to watch' : ' · no replay'))}">P${esc(t.tryNo || t.number)}<i aria-hidden="true"></i></button>`;
    }).join('')}</span>`;
  }

  // Tries before an attempt: one message, one row per reason (most frequent first, "ran through" last),
  // each row with the same mini marks as the chart and the try numbers to open.
  const MARK={no:'<svg class="c2-m no" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8"/></svg>',
    ok:'<svg class="c2-m ok" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><circle class="d" cx="8" cy="8" r="2"/></svg>'};
  function practice(m, tries, label, recordings, mode) {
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
    // 11-28 (owner, conversation redesign idea 2): every round folds to one line, "Tried 6 times · 3 kinds of failure"; the
    // reasons (plain words) and the practice chips are inside. "Watch last" on the line opens the newest replay in one click.
    const kinds = rows.filter(r => !r.ok), top = kinds.length === 1 ? kinds[0] : null;
    const line = `Tried ${tries.length} ${tries.length === 1 ? 'time' : 'times'}${!stopped ? ' · all ran through' : top ? ` · ${lowerFirst(top.why)}${top.items.length > 1 ? ` ×${top.items.length}` : ''}` : ` · ${kinds.length} kinds of failure`}`;
    const legend = `<div class="c2-meta"><b>${tries.length} ${tries.length === 1 ? 'practice' : 'practices'}</b>${stopped ? ` · ${stopped} stopped` : ''}${anySeed && anyScene ? ' · s = scene seed, a plain number is the scene' : anySeed ? ' · s = scene seed' : anyScene ? ' · circles show scenes' : ''}</div>`;
    if (mode === 'inner') return `<div class="c2-trylog">${legend}<ul class="c2-rows">${body}</ul></div>`;
    return `<details class="c2-fold c2-round" data-persist-detail="c2-round:${esc(label)}" ${tries.map(t => `data-feed-try-${t.number}`).join(' ')}><summary><span class="c2-fold-line"><small>${esc(label)}</small><b>${esc(line)}</b></span>${pchips(tries, recordings, 5)}</summary><div class="c2-fold-body c2-trylog"><div class="c2-meta"><b>${tries.length} ${tries.length === 1 ? 'practice' : 'practices'}</b>${stopped ? ` · ${stopped} stopped` : ''}${anySeed && anyScene ? ' · s = scene seed, a plain number is the scene' : anySeed ? ' · s = scene seed' : anyScene ? ' · circles show scenes' : ''}</div><ul class="c2-rows">${body}</ul></div></details>`;
  }
  const lowerFirst = t => { const x = String(t || ''); return x ? x[0].toLowerCase() + x.slice(1) : x; };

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

  function youBubble(h, n, content, extra = '') {
    const parts = hintParts(h, n), words = h.hint ? (h.typed ? long(h.typed) : '') : content;
    return `<div class="c2-msg you"${h.sample ? ' data-hint-sample' : ''}><div class="c2-bubble${h.hint ? ' c2-hinted' : ''}"><div class="c2-meta">You · hint ${h.hintNo} · ${when(h.at)}${h.late ? ' · ' + esc(h.lateText) : ''}${extra}</div>${parts ? parts.head : ''}${words}${parts ? parts.picture : ''}</div><div class="c2-av you">Y</div></div>`;
  }

  // 11-28 (owner, redesign idea 6): each help question is kept together with its answer: robot on the left, you or the AI
  // advisor on the right, system notes small and centred.
  const together = (n, inner) => `<section class="c2-qa" data-feed-help="${n}" aria-label="Help #${n}: question and answer">${inner}</section>`;
  const askWatch = eid => { const n = /^e(\d{6})$/.exec(String(eid || ''))?.[1]; return n && hintOpts.tryRecordings && hintOpts.tryRecordings.has(Number(n)) ? ` <button type="button" class="c2-watch inline" data-c2-try="${Number(n)}" title="Watch the practice before this question">Watch ▶</button>` : ''; };
  function exchange(m, h, n) {
    const anchor = `data-feed-help-note="${n}"`;
    const questionNote = h.question ? long(h.question) : '';
    if (h.refused) return `<div class="c2-sys" data-feed-help="${n}">${when(h.at)} · Help #${n}: the request was not accepted (${esc(h.reasonText)}). The robot carried on.${questionNote}</div>`;
    if (h.failed) return `<div class="c2-sys bad" data-feed-help="${n}" title="${esc(h.failText)}">${when(h.at)} · Help #${n}: no answer arrived. ${/timed out/.test(h.failText) ? 'Nobody replied within the wait, and the request hit its time limit before the AI advisor could answer.' : 'The request could not be completed.'} The robot carried on without an answer.${questionNote}</div>`;
    const ask = `<div class="c2-msg"><div class="c2-av">R</div><div class="c2-card slim ask"><div class="c2-meta"><b>Help #${n} · the robot asks</b> · ${when(h.at)}${askWatch(h.executionId)}</div>${(h.question && long(h.question)) || '<p class="c2-dim">The question text was not recorded.</p>'}</div></div>`;
    const content = (h.content && long(h.content)) || '<p class="c2-dim">Answered, but no text was recorded.</p>';
    if (h.human) {
      // A drawn hint: the person's own words (Dev also got the moment and the numbered list), the chips and the picture.
      return together(n, ask + youBubble(h, n, content));
    }
    const why = h.late ? h.lateText : m.waitSeconds ? `you did not reply within ${m.waitSeconds} s` : 'answered for you';
    return together(n, ask + `<div class="c2-msg you"><div class="c2-bubble adv"><div class="c2-meta">AI advisor · ${when(h.at)} · ${esc(why)} · <b>0 min of your attention</b></div>${content}</div><div class="c2-av adv">AI</div></div>`);
  }

  // 11-27 (user: "is there a reasoning of its own mistakes on the ui?"): Dev's own words while it worked toward this
  // submission, in order, folded under the card. Its private reasoning is not recorded; these are what it said.
  function devNotes(a) {
    const notes = Array.isArray(a.notes) ? a.notes.filter(Boolean) : [];
    if (!notes.length) return '';
    return `<details class="c2-devnotes"><summary>What the AI said while working on it · ${notes.length}</summary><ol>${notes.map(t => `<li>${esc(t)}</li>`).join('')}</ol></details>`;
  }

  // 11-28 (owner, redesign idea 5): a submission card starts with what changed and the result; the long text is folded.
  // There is no recorded "what changed" field: the line is the robot's own last note before the submission (its words),
  // and says "not recorded" when it wrote none.
  const firstSentence = (t, limit = 150) => { const x = tidy(t).replace(/^#+\s*/, ''); if (!x) return ''; const cut = x.search(/(?<=[.!?])\s/); const one = cut > 0 ? x.slice(0, cut) : x; return one.length > limit ? one.slice(0, limit - 1).replace(/\s+\S*$/, '') + '…' : one; };
  function resultLine(a) {
    const k = /^(\d+)\/(\d+)$/.exec(a.headline || '') || /(\d+) of (\d+) scenes/.exec(a.cross || '');
    const scenes = a.solved ? 'solved' : k ? `${k[1]} of ${k[2]} scenes` : a.notRun ? 'did not run' : 'not solved';
    const why = a.solved ? '' : firstSentence(a.wrong || a.sentence, 110);
    return scenes + (why ? ` · ${lowerFirst(why)}` : '');
  }
  // 11-29 (owner, C4-Clean): "What happened" is one quiet list, one row per thing: a colour dot (red failed, green solved,
  // amber part, grey practices and notes, purple help), a short bold title, one grey line, ▶ on the right for the replay at that
  // point. Tapping the row opens its details in place. Empty fields are not shown (no "Changed: not recorded").
  const play = (attr, id, label) => id ? `<button type="button" class="c2-hplay" ${attr}="${esc(id)}" aria-label="${esc(label)}" title="${esc(label)}">▶</button>` : '';
  function hrow(o) {
    const head = `<i class="c2-dot" aria-hidden="true"></i><span class="c2-htext"><span class="c2-htitle">${o.title}</span>${o.line ? `<span class="c2-hline">${esc(o.line)}</span>` : ''}</span>${o.play || ''}`;
    return o.body
      ? `<details class="c2-hrow" data-tone="${o.tone}"${o.attrs ? ' ' + o.attrs : ''} data-persist-detail="${esc(o.persist)}"><summary>${head}${o.play ? '' : '<span class="c2-hmore" aria-hidden="true">›</span>'}</summary><div class="c2-hbody">${o.body}</div></details>`
      : `<div class="c2-hrow" data-tone="${o.tone}"${o.attrs ? ' ' + o.attrs : ''}><div class="c2-hsum">${head}</div></div>`;
  }
  const newestRecorded = (tries, recordings) => [...tries].sort((x, y) => (Number(y.number) || 0) - (Number(x.number) || 0)).find(t => recordings.has(t.number));
  function round(m, tries, label, recordings, now) {
    if (!tries.length) return '';
    const stopped = tries.filter(t => !t.ok), count = new Map();
    stopped.forEach(t => count.set(t.why, (count.get(t.why) || 0) + 1));
    const top = [...count.entries()].sort((x, y) => y[1] - x[1])[0];
    const line = !stopped.length ? 'all ran through' : count.size === 1 ? lowerFirst(top[0]) : `mostly ${lowerFirst(top[0])}`;
    const last = newestRecorded(tries, recordings);
    return hrow({tone: 'try', attrs: tries.map(t => `data-feed-try-${t.number}`).join(' '), persist: `c2-round:${label}`,
      title: `Tried ${tries.length} ${tries.length === 1 ? 'time' : 'times'}${now ? ' · <span class="c2-hnow">now</span>' : ''}`, line,
      play: last ? play('data-c2-try', last.number, `Watch Practice ${last.tryNo || last.number}, the newest ${lowerFirst(label)}`) : '',
      body: `<div class="c2-meta">${esc(label)}${now ? ' · in progress' : ''}</div>${practice(m, tries, label, recordings, 'inner')}`});
  }
  // 11-29 (owner: "这个也太复杂了 我感觉根本不会仔细看"): one short line per scene in plain words, "Scene 1 ✗ couldn't plan the
  // arm move ▶". The failed step's operation becomes a plain phrase; the checker's long note is behind "checker's full note".
  // A system error stays visible (owner rule: always surface errors) as "not checked (system error)", which opens the raw message.
  const OPS = [[/base|navigat|drive/i, 'the base move'], [/grasp|grip|close_gripper|pick/i, 'the grip'], [/open_gripper|release|place|drop/i, 'letting go'],
    [/pull|open_(drawer|door)/i, 'the pull'], [/push|close_(drawer|door)/i, 'the push'], [/lift|raise/i, 'the lift'], [/pose|move|reach|arm|joint|ik/i, 'the arm move']];
  const doing = op => { const hit = OPS.find(([re]) => re.test(op || '')); return hit ? hit[1] : op ? `the ${String(op).replace(/[_.]+/g, ' ').trim()} step` : ''; };
  function scenePhrase(s) {
    const what = doing(s.op), r = `${s.reason} ${s.native === 'failed' && !s.op ? s.evalReason : ''}`;
    const during = what ? ` during ${what}` : '';
    if (/plan|path|inverse kinematic|\bik\b|unreachable|no solution/i.test(r)) return `couldn't plan ${what || 'the move'}`;
    if (/collision|contact|touch|hit\b|bump/i.test(r)) return `hit something${during}`;
    if (/unsafe|refus|safety|limit exceeded/i.test(r)) return `stopped as unsafe${during}`;
    if (/time ?out|timed out|time limit/i.test(r)) return `ran out of time${during}`;
    if (/drop|slip|lost (the )?grip/i.test(r)) return `lost its grip${during}`;
    if (what) return `failed${during}`;
    return s.evalState === 'failed' ? "the checker says the task wasn't done" : "didn't finish the task";
  }
  function sceneLines(m, a, ids, scenes, ownSeed) {
    const list = Array.isArray(a.sceneList) ? [...a.sceneList] : [];
    if (!list.length) return '';
    // Scenes the page knows only from their replays (no record of their own) still get a line.
    scenes.forEach((x, i) => { if (!list.some(s => s.n === i + 2)) list.push({n: i + 2, native: x.ok === true ? 'passed' : x.ok === false ? 'failed' : 'unverified', op: '', reason: '', evalState: '', evalReason: ''}); });
    list.sort((x, y) => x.n - y.n);
    const seedOf = n => m.franka ? null : n === 1 ? ownSeed : scenes[n - 2] && scenes[n - 2].seed;
    const name = n => { const seed = seedOf(n); return `<b>Scene ${n}</b>${seed != null ? ` <small>seed ${esc(seed)}</small>` : ''}`; };
    const sceneId = n => n === 1 ? (scenes[0] && scenes[0].of) : scenes[n - 2] && scenes[n - 2].id;
    const playFor = s => { const id = sceneId(s.n); if (id) { const seed = seedOf(s.n); return play('data-c2-scene', id, `Watch scene ${s.n}`).replace('class="c2-hplay"', `class="c2-hplay" data-of="${esc(scenes[0].of)}" data-label="${esc(seed != null ? 'seed ' + seed : 'scene ' + s.n)}"`); } return s.n === 1 && !a.notRun && ids.get(a.n) ? play('data-c2-attempt', ids.get(a.n), 'Watch scene 1') : ''; };
    return `<ul class="c2-scn">${list.map(s => {
      const note = s.evalReason ? `<details class="c2-scn-note"><summary>checker's full note</summary><p>${esc(s.evalReason)}</p></details>` : '';
      if (s.native === 'passed') return `<li data-tone="ok"><span class="c2-scn-line">${name(s.n)} <i aria-hidden="true">✓</i> passed</span>${playFor(s)}${s.evalState === 'failed' ? note : ''}</li>`;
      if (s.native === 'failed') return `<li data-tone="fail"><span class="c2-scn-line">${name(s.n)} <i aria-hidden="true">✗</i> ${esc(scenePhrase(s))}</span>${playFor(s)}${note}</li>`;
      // Not checked: the run stopped first, or the system failed (an error is always shown, behind ▸).
      if (/stopped before/i.test(s.evalReason)) return `<li data-tone="off"><span class="c2-scn-line">${name(s.n)} – not checked (the run was stopped)</span></li>`;
      const raw = s.evalReason || s.reason;
      return raw ? `<li data-tone="off"><details class="c2-scn-err"><summary><span class="c2-scn-line">${name(s.n)} – not checked (system error)</span></summary><p role="alert">${esc(raw)}</p></details></li>`
        : `<li data-tone="off"><span class="c2-scn-line">${name(s.n)} – not checked</span>${playFor(s)}</li>`;
    }).join('')}</ul>`;
  }
  function attempt(m, a, ids, scenes, ownSeed, recordings = new Map()) {
    const notes = Array.isArray(a.notes) ? a.notes.filter(Boolean) : [];
    const changed = notes.length ? firstSentence(notes[notes.length - 1]) : '';
    const tries = a.practice || [];
    const outcome = a.partial ? 'mid' : a.solved ? 'good' : 'bad', full = resultLine(a), short = full.split(' · ')[0].replace(/ scenes$/, '');
    const why = a.solved ? changed : firstSentence(a.wrong || a.sentence, 110);
    const lines = sceneLines(m, a, ids, scenes, ownSeed);
    const sceneRow = !lines && scenes.length ? `<p class="c2-scenes">${[[m.franka || ownSeed == null ? 'scene 1' : `seed ${ownSeed}`, a.ownSceneOk === undefined ? true : a.ownSceneOk, scenes[0].of]].concat(scenes.map((x, i) => [m.franka || x.seed == null ? `scene ${i + 2}` : `seed ${x.seed}`, x.ok, x.id])).map(([text, ok, id]) => `<button type="button" class="c2-scene" data-c2-scene="${esc(id)}" data-of="${esc(scenes[0].of)}" data-tone="${ok === true ? 'ok' : ok === false ? 'fail' : 'neutral'}">${esc(text)}${ok === true ? ' ✓' : ok === false ? ' ✕' : ''}</button>`).join('')}</p>` : '';
    const next = a.next && !a.solved && scrub(a.next);
    const body = [
      changed && `<p class="c2-sum"><b>Changed:</b> ${esc(changed)}</p>`,
      // Without per-scene records (older runs) the result is one line, its full text folded.
      lines || `<p class="c2-sum"><b>Result:</b> ${esc(full)}</p>`,
      !lines && tidy(a.cross) && `<details class="c2-scn-note"><summary>each scene</summary>${long(a.cross, 400)}</details>`,
      sceneRow,
      tries.length && `<div class="c2-att-tries"><small>Practices</small>${pchips(tries, recordings)}</div>`,
      next && `<details class="c2-scn-note c2-next"><summary>checker's advice</summary>${long(a.next, 400)}</details>`,
      devNotes(a)].filter(Boolean).join('');
    return hrow({tone: outcome, attrs: `data-feed-attempt="${a.n}" data-outcome="${outcome}" title="${esc(when(a.end || a.start))}"`, persist: `c2-att-card:${a.n}`,
      title: `<b>Submission ${a.n}</b> · ${esc(short)}`, line: why,
      play: play('data-c2-attempt', a.notRun ? null : ids.get(a.n), `Watch Submission ${a.n}`), body});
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
  round = guard('tries', round);

  /* opts: {attemptIds: Map(n -> attempt_id), tryRecordings: Map(tryNumber -> attempt_id), memory: [{version, notes, errors}], memoryFailures: [text]} */
  const FOLD_MS = 6000;
  // Seconds since the agent's turn started, as m:ss (h:mm:ss past an hour). live.js ticks the same text every second.
  function liveClock(since) {
    const t = Math.max(0, Math.floor(Date.now() / 1000 - since)), h = Math.floor(t / 3600), mm = Math.floor(t % 3600 / 60), ss = String(t % 60).padStart(2, '0');
    return h ? `${h}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
  }
  let shownTurn = null, shownCount = 0, folded = null;
  function liveParts(m, working) {
    const act = m.activity || {items: []}, items = working ? act.items || [] : [];
    const key = working ? act.turn || null : null;
    // The turn that was on screen has ended (or the run now waits for you): remember it briefly as one folded line.
    if (shownTurn && shownTurn !== key && shownCount) folded = {count: shownCount, at: Date.now()};
    shownTurn = key; shownCount = items.filter(i => i.kind === 'act').reduce((n, i) => n + (i.n || 1), 0) + items.filter(i => i.kind === 'say').length;
    const age = folded ? Date.now() - folded.at : Infinity;
    // A negative delay keeps the fade where it was when the chat is redrawn.
    const fold = age < FOLD_MS ? `<div class="c2-live-folded" aria-hidden="true" style="animation-delay:-${(age / 1000).toFixed(2)}s">✓ ${folded.count} step${folded.count === 1 ? '' : 's'} done</div>` : '';
    if (!working) return {fold, line: '', since: '', rows: '', count: 0};
    const line = act.now || (m.executing ? 'Practice ' + Number(String(m.executing).slice(1)) + ' is running' : 'Working');
    const since = Number.isFinite(act.since) ? `<span class="c2-live-time" data-c2-since="${act.since}">${liveClock(act.since)}</span>` : '';
    const rows = items.map(i => i.kind === 'say'
      ? `<li class="c2-live-say">${esc(i.text)}</li>`
      : `<li class="c2-live-act" data-state="${esc(i.state || 'done')}"><i aria-hidden="true"></i>${esc(i.label)}${i.n > 1 ? ` <small>×${i.n}</small>` : ''}</li>`).join('');
    return {fold, line, since, rows, count: shownCount};
  }
  // The pre-11-28 block (kept for anything that still asks for it): the live steps as one message.
  function liveSteps(m, working) {
    const p = liveParts(m, working);
    if (!working) return p.fold;
    return `${p.fold}<div class="c2-live" role="status" aria-live="polite"><div class="c2-live-head"><span class="c2-spin" aria-hidden="true"></span><b>${esc(p.line)}</b>${p.since}</div>${p.rows ? `<ol class="c2-live-steps">${p.rows}</ol>` : ''}</div>`;
  }

  // 11-29 (owner: "就按照时间顺序 顺序穿插在对话中就行"): one conversation in time order, oldest at the top, newest at the bottom
  // next to the reply box: practice rounds and submissions as quiet rows (dot, short title, one grey line, ▶, open in place),
  // each help question with its answer, memory notes and system lines, each at its moment.
  function feed(m, opts) {
    hintOpts = opts || {};
    const ids = opts.attemptIds || new Map(), recs = opts.tryRecordings || new Map();
    const claimed = new Set(), helpNo = new Map(m.helps.map((h, i) => [h, i + 1])), blocks = [];
    const helpsFor = eids => m.helps.filter(h => !claimed.has(h) && eids.has(h.executionId)).forEach(h => { claimed.add(h); blocks.push(exchange(m, h, helpNo.get(h))); });
    const memory = new Map((opts.memory || []).map(e => [e.version, e]));
    const st = m.status, current = !(st.kind === 'solved' && m.solvedAttempt) && m.current.tries.length;
    m.attempts.forEach(a => {
      const tries = a.practice || [];
      // A help follows the practice it was asked after.
      blocks.push(round(m, tries, `Before Submission ${a.n}`, recs, false));
      helpsFor(new Set(tries.map(t => tryId(t.number))));
      if (memory.has(a.version)) blocks.push(memoryMsg(memory.get(a.version), a.n));
      blocks.push(attempt(m, a, ids, (opts.sceneIds && opts.sceneIds.get(a.version)) || [], opts.ownSeed, recs));
      helpsFor(new Set([a.executionId]));
    });
    if (current) {
      blocks.push(round(m, m.current.tries, `Before Submission ${m.attempts.length + 1}`, recs, !st.ended));
      helpsFor(new Set(m.current.tries.map(t => tryId(t.number))));
    }
    m.helps.filter(h => !claimed.has(h)).forEach(h => { claimed.add(h); blocks.push(exchange(m, h, helpNo.get(h))); });
    (opts.memoryFailures || []).forEach(text => { blocks.push(`<div class="c2-sys bad" role="alert">Memory analysis error: ${esc(text)}</div>`); });
    if (st.ended) blocks.push(`<div class="c2-sys">${st.kind === 'solved' ? `Solved on Submission ${m.solvedAttempt ? m.solvedAttempt.n : ''}.` : st.kind === 'stopped' ? (opts.stoppedBy === 'manager' ? 'A manager stopped this run.' : 'You stopped this run.') : /^Solved/.test(st.label||'') ? (st.allScenes ? 'The run counts as solved: a submission passed all 3 scenes.' : `The run counts as solved: a submission passed the run's main scene (${st.label.replace('Solved · ','')}).`) + ` It ended with ${m.used} of ${m.limit} submissions used.` : `The run ended without solving the task (${m.used} of ${m.limit} submissions used).`}</div>`);
    const list = blocks.filter(Boolean);
    return list.length ? list.join('') : '<div class="c2-sys">Nothing has happened yet.</div>';
  }

  // Composer shown when the robot is not asking: says why it is off.
  // 11-18 (user: redesign the hint box): one chat-style box in both states. While the robot is not asking, the same box
  // is shown dimmed (a hint can only answer a question); the live reply form uses the same look (shell.css .c2-hint).
  const SEND_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  function idleComposer(m) {
    if (m.status.ended) return '<div class="c2-composer off"><p class="c2-idle">The run has ended · hints are closed.</p></div>';
    return `<div class="c2-composer off c2-hint"><div class="c2-hint-head"><b>Hint for Submission ${m.attempts.length + 1}</b><span>Opens when the robot asks</span></div><div class="c2-hint-box"><textarea rows="1" disabled aria-label="Your hint" placeholder="Nothing to answer right now"></textarea><button type="button" class="c2-hint-send" disabled aria-label="Send hint">${SEND_ICON}</button></div></div>`;
  }
  function demoComposer(m) {
    return `<div class="c2-composer live"><label>Hint for Submission ${m.attempts.length + 1} · <b class="c2-sample">SAMPLE</b> · the robot keeps running while you decide</label><div class="c2-row-in"><input type="text" placeholder="Tell it what to do differently" data-c2-demo-input><button type="button" class="c2-send" data-c2-demo-send>Send</button><button type="button" class="c2-alt" data-c2-demo-send>Let the AI advisor decide</button></div><small class="c2-err" data-c2-demo-err></small></div>`;
  }

  // 11-28 (owner, redesign ideas 1, 3, 4): a block pinned above the conversation. One live status line ("Now · Practice 9 ·
  // putting the bowl on the shelf · 2:13") that opens to the running turn's steps and the robot's latest words (the
  // "✓ N steps done" fold-away stays); the robot's plan as a short checklist; and, while the robot asks, the big NEEDS YOU
  // card with the question, the frame where it went wrong and the reply box inside it.
  // 11-28 (owner, C3-Now, STEP 1 only: what the page already knows): blue = the Dev agent works (its live steps open under the
  // bar, foldable; "✓ N steps done" when the turn ends), green = a practice runs in the simulator (timer + Watch live), grey =
  // waiting in line, purple = the checker reviews, orange = waiting for you (points at the NEEDS YOU card). No step tracking
  // inside a running practice (STEP 2, not built).
  // The bar's own short clock ("1:47"); live.js ticks every [data-c2-left] each second. Over a day: the run waits until you reply.
  function leftText(deadline) {
    const t = Math.max(0, Math.round(Number(deadline) - Date.now() / 1000));
    return !isFinite(t) ? '' : t > 86400 ? '' : `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
  }
  function nowLine(m, opts = {}) {
    const st = m.status, act = m.activity || {}, phase = act.phase || '', working = st.kind === 'running' && !m.wait;
    const parts = liveParts(m, working && phase === 'turn running');
    const clockOf = since => Number.isFinite(since) ? `<span class="c2-live-time" data-c2-since="${since}">${liveClock(since)}</span>` : '';
    let kind = 'idle', text = '', tail = '', list = '';
    if (m.wait) {
      kind = 'ask'; text = m.wait.demo ? 'Sample · waiting for you' : 'Waiting for your reply';
      tail = `<span class="c2-count" data-c2-left="${esc(m.wait.deadline_at)}">${esc(leftText(m.wait.deadline_at))}</span><button type="button" class="c2-now-go" data-now-answer>Answer ↓</button>`;
    } else if (st.ended) {
      kind = 'ended'; text = st.kind === 'solved' ? `Ended · solved on Submission ${m.solvedAttempt ? m.solvedAttempt.n : ''}` : st.kind === 'stopped' ? 'Ended · stopped' : /^Solved/.test(st.label || '') ? 'Ended · counts as solved' : `Ended · not solved · ${m.used} of ${m.limit} submissions used`;
    } else if (phase === 'turn running') {
      kind = 'dev'; text = parts.line || act.now || 'The Dev agent is working'; tail = parts.since; list = parts.rows;
    } else if (phase === 'waiting on execution') {
      kind = 'sim'; text = act.now || 'Running in the simulator'; tail = clockOf(act.execSince) + '<button type="button" class="c2-now-go" data-now-live>Watch live ▶</button>';
    } else if (/^waiting for/.test(phase)) {
      kind = 'queue'; text = act.now || 'Waiting for a simulator';
    } else if (phase === 'Eval') {
      kind = 'check'; text = act.now || 'The checker is reviewing';
    } else {
      text = act.now || (m.executing ? 'Practice ' + Number(String(m.executing).slice(1)) + ' is running' : 'Working');
    }
    const head = `<i class="c2-now-dot" aria-hidden="true"></i><b>Now</b><span class="c2-now-text">${esc(text)}</span>${tail}`;
    const box = list ? `<details class="c2-now" data-kind="${kind}" data-c2-now${opts.closed ? '' : ' open'}><summary role="status" aria-live="polite">${head}</summary><ol class="c2-live-steps">${list}</ol><div class="c2-now-fold" aria-hidden="true">${parts.count} step${parts.count === 1 ? '' : 's'} · fold</div></details>`
      : `<div class="c2-now" data-kind="${kind}" role="status" aria-live="polite">${head}</div>`;
    return box + parts.fold;
  }
  function planList(plan) {
    if (!plan || !plan.rows || !plan.rows.length) return '';
    const mark = {ok: '✓', stuck: '▶', todo: '○', ran: '·', plain: '·'};
    return `<details class="c2-plan" data-c2-plan${plan.closed ? '' : ' open'}><summary><span>Robot's plan</span><small>${esc(plan.source)}${plan.note ? ' · ' + esc(plan.note) : ''}</small></summary><ol>${plan.rows.map(r => `<li data-state="${r.state}"><button type="button" class="c2-plan-row" data-plan-try="${esc(plan.tryNo)}" data-plan-row="${r.row}" title="${r.state === 'todo' ? 'Not reached in this practice' : r.state === 'plain' ? 'Watch this practice' : 'Watch when this ran'}"${r.state === 'todo' ? ' disabled' : ''}><i aria-hidden="true">${mark[r.state] || '·'}</i><span>${esc(r.text)}</span>${r.state === 'stuck' ? `<em>failed ${r.fail} of ${r.n}</em><b class="c2-plan-watch">Watch a failure ▶</b>` : r.n > 1 ? `<small>×${r.n}</small>` : ''}</button></li>`).join('')}${plan.more > 0 ? `<li class="c2-plan-more">+ ${plan.more} more in the replay's code panel</li>` : ''}</ol></details>`;
  }
  function needsYou(m, inner) {
    if (!m.wait) return '';
    return `<section class="c2-needs" data-feed-wait aria-label="The robot needs you"><div class="c2-needs-head"><span class="c2-needs-tag">NEEDS YOU</span><b>The robot asks</b>${m.wait.demo ? '<b class="c2-sample">SAMPLE</b>' : ''}<span class="c2-count" data-c2-deadline="${esc(m.wait.deadline_at)}"></span></div>${long(m.wait.question || '', 140)}${frameRow(m.wait.execution_id, !hintOpts.lookOnly)}${inner || ''}</section>`;
  }
  // The NEEDS YOU card's picture: a small frame beside its words, so the reply box stays in view.
  function frameRow(executionId, open) {
    const f = hintOpts.helpFrame && executionId ? hintOpts.helpFrame(executionId) : null;
    if (!f) return '';
    const practice = /^Practice/.test(f.name || 'Practice');
    const pic = `<video data-replay-key="hint-card:${esc(executionId)}:needs" muted playsinline preload="metadata" src="${esc(f.url)}#t=${f.at != null ? f.at : 0}" aria-hidden="true" tabindex="-1"></video><i class="c2-frame-play" aria-hidden="true">▶</i>`;
    return `<div class="c2-frame-row">${practice ? `<button type="button" class="c2-frame-pic" data-c2-try="${esc(f.tryNo)}" aria-label="Watch ${esc(frameLabel(f))}">${pic}</button>` : `<span class="c2-frame-pic">${pic}</span>`}<span class="c2-frame-text"><small>${esc(frameLabel(f))}</small><span>${practice ? `<button type="button" class="c2-link" data-c2-try="${esc(f.tryNo)}">Watch ▶</button>` : ''}<button type="button" class="c2-link" data-hint-open="${esc(executionId)}" data-hint-mode="${open ? 'edit' : 'look'}">${open ? 'Open to mark up →' : 'Look closer →'}</button></span></span></div>`;
  }


  // The typed hint is pinned to the same moment as the card: a chip above the box (thumbnail and plain words) and a pen that
  // opens the editor. Empty when the moment is not known.
  function pinChip(executionId) {
    const f = hintOpts.helpFrame && executionId ? hintOpts.helpFrame(executionId) : null;
    if (!f) return '';
    return `<div class="c2-pinrow"><span class="c2-pin" data-hint-pinned="${esc(executionId)}" title="Your hint is pinned to this moment"><video data-replay-key="hint-pin:${esc(executionId)}" muted playsinline preload="metadata" src="${esc(f.url)}#t=${f.at != null ? f.at : 0}" aria-hidden="true" tabindex="-1"></video><b>${esc(`${f.name || 'Practice ' + f.tryNo}${f.at != null ? ' · at ' + seconds(f.at) : ''}`)}</b>${f.why ? `<em>${esc(f.why)}</em>` : ''}</span><button type="button" class="c2-pen" data-hint-open="${esc(executionId)}" data-hint-mode="edit" aria-label="Open the picture editor" title="Draw on the scene">${PEN}</button></div>`;
  }

  global.Chat02 = {leftText, scrub, feed, idleComposer, demoComposer, tryId, SEND_ICON, liveClock, pinChip, momentText, frameLabel, youBubble, nowLine, planList, needsYou};
})(typeof window !== 'undefined' ? window : globalThis);
