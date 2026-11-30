"""Raw page-behaviour log for human-attention analysis (11-23, yishao: "collect raw data so we can do all analysis we want").

The run page (benchmarks/attention_harness/ui/attention_log.js) sends signed-in users' page events in batches:
tab shown/hidden, focus, mouse position, clicks, scrolling, keys (kind only, never the text), video play/seek,
the run's help state and the help alert. This module only checks the shape and size of a batch and appends it,
as received, as one JSON line to <state_dir>/attention-log/<YYYY-MM-DD>/<page id>.jsonl. Nothing is interpreted
here; analysis reads the files afterwards. The format is described in the notes repository (02-system-map.md).

Each line: received_at (gateway clock, s), user (gateway user id, not a name), session (hash prefix of the login
session), admin, ua, page, seq, sent_at (browser clock, ms), url (path+query+hash of the run page), events.
An event is a list [browser ms, kind, ...values]; values are short strings, numbers, booleans or null.
"""
import json
import re
import shutil
import threading
import time
from pathlib import Path

BODY_LIMIT = 256 * 1024          # one batch; the page sends one every few seconds
FILE_LIMIT = 32 * 1024 * 1024    # one page visit; the page stops sending when refused
DISK_FLOOR = 20 * 1024 ** 3      # run-storage v1.1: preview/measurement data never takes the disk below 20 GB
MAX_EVENTS = 5000
PAGE_ID = re.compile(r'[a-z0-9]{16,40}')
KIND = re.compile(r'[a-z][a-z0-9_.]{0,31}')


class Refused(Exception):
    def __init__(self, code, status):
        super().__init__(code);self.code, self.status = code, status


def _value(value):
    if value is None or type(value) is bool:return True
    if type(value) in (int, float):return value == value and abs(value) < 1e15
    if type(value) is str:return len(value) <= 300
    return False


def check(batch):
    """Raise Refused unless batch is {v:1, page, seq, sent_at, url, events:[[ms, kind, scalars...], ...]}."""
    if not isinstance(batch, dict) or batch.get('v') != 1:raise Refused('invalid_batch', 400)
    page, seq, sent, url, events = (batch.get(k) for k in ('page', 'seq', 'sent_at', 'url', 'events'))
    if type(page) is not str or not PAGE_ID.fullmatch(page):raise Refused('invalid_batch', 400)
    if type(seq) is not int or not 0 <= seq < 10 ** 7 or type(sent) not in (int, float) or not _value(sent):raise Refused('invalid_batch', 400)
    if type(url) is not str or len(url) > 600 or not url.startswith('/'):raise Refused('invalid_batch', 400)
    if type(events) is not list or len(events) > MAX_EVENTS:raise Refused('invalid_batch', 400)
    for event in events:
        if (type(event) is not list or not 2 <= len(event) <= 12 or type(event[0]) not in (int, float) or not _value(event[0])
                or type(event[1]) is not str or not KIND.fullmatch(event[1]) or not all(_value(v) for v in event[2:])):
            raise Refused('invalid_batch', 400)


class AttentionLog:
    def __init__(self, root, clock=time.time, free_bytes=None):
        self.root, self.clock, self.lock = Path(root), clock, threading.Lock()
        self.free_bytes = free_bytes or (lambda path:shutil.disk_usage(path).free)

    def append(self, batch, *, user, session, admin, ua):
        check(batch)
        now = self.clock()
        folder = self.root / time.strftime('%Y-%m-%d', time.localtime(now))
        path = folder / f"{batch['page']}.jsonl"
        line = json.dumps(dict(received_at=round(now, 3), user=user, session=session, admin=bool(admin), ua=str(ua or '')[:300],
                               page=batch['page'], seq=batch['seq'], sent_at=batch['sent_at'], url=batch['url'], events=batch['events']),
                          separators=(',', ':'), ensure_ascii=False) + '\n'
        with self.lock:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.free_bytes(folder) - len(line) < DISK_FLOOR:raise Refused('disk_low', 507)
            size = path.stat().st_size if path.exists() else 0
            if size + len(line) > FILE_LIMIT:raise Refused('attention_log_full', 413)
            with path.open('a', encoding='utf-8') as stream:
                stream.write(line)
            path.chmod(0o600)
        return dict(ok=True, seq=batch['seq'])


# 11-25 (user): "a clock recording how long the user is spending helping their own runs". 11-29 (owner, paper III-B):
# time counts only while the tab is shown and focused AND the person is using it: mouse, keys, drawing, scrolling or the
# video controls. Each such input keeps the page active for IDLE_MS (10 s) after it; a hidden or unfocused tab, a closed
# page or 10 s without input stops it. The counting is done here from the raw events (attention_log.js), in the
# browser's own clock, so the 15 s 'beat' only refreshes the shown/focused state. Active time is split in four classes:
#   watch  the person's own run page (failure replays, chat, progress): anything that is not drawing or typing
#   draw   marking up a picture in the hint editor (the page says so with an 'act' event)
#   type   keys pressed in a text field (the hint, a message, a mark's name)
#   peer   someone else's run page. It is the viewer's time, never the watched run's: it is kept per person, and goes to
#          the viewer's own runs that are going at that moment (shared equally); with none going, only to the person.
# A run's T_adv = its owner's watch + draw + type + peer. Totals live in <state_dir>/active-time.json (written
# atomically): 'split' per run, 'people' per person. 'runs' holds the totals counted before 11-29 by the old rule (a beat
# with input in the last 60 s); they are kept as they were and never recounted. Each counted stretch is also appended
# to <state_dir>/active-time/<experiment>.jsonl as [start epoch s, seconds, class], so the time in each class during one
# help request (requested_at to answered_at) can be read later (help_split). A batch sent twice counts once.
ACTIVE_BEAT_S = 15
IDLE_MS = 10_000
ACTIVE_IDLE_MS = IDLE_MS
CLASSES = ('watch', 'draw', 'type', 'peer')
# Video controls count through the presses and keys on them; video.play/pause themselves are not input, since the page
# also starts and stops videos on its own.
INPUT = {'m', 'down', 'click', 'dblclick', 'key', 'scroll', 'wheel', 'contextmenu', 'paste', 'cut', 'copy', 'select'}
GONE = {'pagehide', 'freeze'}
PAGE_KEEP_S = 2 * 86400
RUN_IN_URL = (re.compile(r'[#&]exp=(devexp-[a-f0-9]{8,64})'), re.compile(r'[?&]dev=([A-Za-z0-9_.:-]{1,200})'))
TYPED_TARGET = re.compile(r'^(input|textarea)\b|\[contenteditable')


def run_in_url(url):
    """('exp', experiment id) or ('dev', session id) named in a run page URL, else None."""
    url = str(url or '')
    if (m := RUN_IN_URL[0].search(url)):return 'exp', m[1]
    if (m := RUN_IN_URL[1].search(url)):return 'dev', m[1]
    return None


def input_class(event, current, acts):
    """The class of one input event. A page that says what the person is doing ('act' events: watch, draw, type) is
    taken at its word; an older page that sends none still gets 'type' for a key pressed in a text field (the key event
    names its target) and 'watch' for everything else."""
    if acts:return current if current in ('watch', 'draw', 'type') else 'watch'
    typed = event[1] == 'key' and len(event) > 4 and type(event[4]) is str and TYPED_TARGET.search(event[4])
    return 'type' if typed else 'watch'


class ActiveClock:
    def __init__(self, path, clock=time.time):
        self.path, self.clock, self.lock = Path(path), clock, threading.Lock()
        self.segments = self.path.parent / 'active-time'
        try:data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):data = {}
        runs, pages, split, people = (data.get(k) for k in ('runs', 'pages', 'split', 'people'))
        self.runs = {k: float(v) for k, v in runs.items() if type(v) in (int, float)} if isinstance(runs, dict) else {}
        self.pages = {k: v for k, v in pages.items() if isinstance(v, dict)} if isinstance(pages, dict) else {}
        clean = lambda d:{c: float(d.get(c) or 0) for c in CLASSES if type(d.get(c)) in (int, float)}
        self.split = {k: clean(v) for k, v in split.items() if isinstance(v, dict)} if isinstance(split, dict) else {}
        self.people = {k: clean(v) for k, v in people.items() if isinstance(v, dict)} if isinstance(people, dict) else {}
        self._help_cache = {}

    def seconds(self):
        """{experiment: T_adv seconds}: the old rule's total (before 11-29) plus the four classes since."""
        with self.lock:
            return {k: round(self.runs.get(k, 0.0) + sum(self.split.get(k, {}).values()), 3) for k in set(self.runs) | set(self.split)}

    def detail(self, experiment):
        """{watch, draw, type, peer, legacy}: the four classes, and the seconds counted before 11-29 without a split."""
        with self.lock:
            part = self.split.get(experiment, {})
            return dict({c: round(part.get(c, 0.0), 3) for c in CLASSES}, legacy=round(self.runs.get(experiment, 0.0), 3))

    def person(self, user):
        with self.lock:return {c: round(self.people.get(user, {}).get(c, 0.0), 3) for c in CLASSES}

    def observe(self, batch, *, user, resolve, owner_of, ended=lambda experiment: False, going_of=lambda user: ()):
        """Count one accepted batch. resolve(('exp'|'dev', id)) -> experiment id or None; owner_of(experiment id) -> user id;
        ended(experiment id) -> True once the run counts no more time (ended, or Zero shot; 11-25 user); going_of(user) ->
        that person's runs that are going (for peer time). Returns the seconds added."""
        if not user:return 0.0
        now = self.clock();added = 0.0;stretches = []
        with self.lock:
            page = self.pages.get(batch['page']) or dict(seq=-1)
            if batch['seq'] <= page.get('seq', -1):return 0.0
            offset = now - batch['sent_at'] / 1000  # browser ms -> gateway epoch s
            st = dict(url=page.get('url'), vis=page.get('vis', True), focus=page.get('focus', True), last=page.get('last'),
                      mark=page.get('mark'), cls=page.get('cls'), t=page.get('t'), acts=page.get('acts', False))
            if st['url'] is None:st['url'] = batch['url']

            def credit(upto):
                nonlocal added
                if st['last'] is None or st['mark'] is None:return
                end = min(upto, st['last'] + IDLE_MS)
                if end <= st['mark']:return
                seconds = (end - st['mark']) / 1000;start = st['mark'];st['mark'] = end
                named = run_in_url(st['url'])
                experiment = resolve(named) if named else None
                if not experiment:return
                owner = owner_of(experiment)
                if owner == user:
                    if ended(experiment):return
                    cls = st['cls'] if st['cls'] in ('draw', 'type') else 'watch'
                    targets = [experiment]
                elif owner:
                    cls = 'peer'
                    targets = [e for e in going_of(user) if not ended(e)]
                    person = self.people.setdefault(user, {});person['peer'] = round(person.get('peer', 0.0) + seconds, 3)
                else:return
                if cls != 'peer':
                    person = self.people.setdefault(user, {});person[cls] = round(person.get(cls, 0.0) + seconds, 3)
                for target in targets:
                    share = seconds / len(targets)
                    part = self.split.setdefault(target, {});part[cls] = round(part.get(cls, 0.0) + share, 3)
                    stretches.append((target, round(start / 1000 + offset, 3), round(share, 3), cls))
                added += seconds

            def stop(at):
                credit(at);st['last'] = st['mark'] = None

            for event in sorted(batch['events'], key=lambda e:e[0]):
                at, kind, values = event[0], event[1], event[2:]
                if type(st['t']) in (int, float) and at < st['t']:continue  # already seen
                st['t'] = at
                if kind == 'url' and values and type(values[0]) is str:
                    credit(at);st['url'] = values[0];continue
                if kind == 'start' and len(values) >= 6:
                    stop(at);st.update(vis=values[4] == 'visible', focus=values[5] is True);continue
                if kind == 'vis' and values:
                    if values[0] != 'visible':stop(at)
                    st['vis'] = values[0] == 'visible';continue
                if kind == 'focus' and values:
                    if values[0] is not True:stop(at)
                    st['focus'] = values[0] is True;continue
                if kind == 'beat' and len(values) >= 2:
                    if values[0] != 'visible' or values[1] is not True:stop(at)
                    else:credit(at)
                    st.update(vis=values[0] == 'visible', focus=values[1] is True);continue
                if kind in GONE:stop(at);continue
                if kind == 'act' and values and values[0] in ('watch', 'draw', 'type'):
                    credit(at);st.update(cls=values[0], acts=True);continue
                if kind not in INPUT:continue
                if not (st['vis'] and st['focus']):continue
                credit(at)
                st['cls'] = input_class(event, st['cls'], st['acts'])
                if st['last'] is None or at - st['last'] > IDLE_MS:st['mark'] = at
                st['last'] = at
            page.update(seq=batch['seq'], at=now, **st)
            self.pages[batch['page']] = page
            self.pages = {k: v for k, v in self.pages.items() if now - float(v.get('at') or 0) < PAGE_KEEP_S}
            self._save()
            self._append(stretches)
        return round(added, 3)

    def _append(self, stretches):
        if not stretches:return
        self.segments.mkdir(mode=0o700, parents=True, exist_ok=True)
        by = {}
        for target, start, seconds, cls in stretches:by.setdefault(target, []).append([start, seconds, cls])
        for target, rows in by.items():
            if not re.fullmatch(r'devexp-[a-f0-9]{8,64}', target):continue
            path = self.segments / f'{target}.jsonl'
            with path.open('a', encoding='utf-8') as stream:
                stream.write(''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows))
            path.chmod(0o600)

    def help_split(self, experiment, start, end):
        """{watch, draw, type, peer} seconds the run's owner was active during [start, end] (epoch s), from the stretches
        counted since 11-29; None for a run with none recorded (older help, or a run never opened by its owner)."""
        if type(start) not in (int, float) or type(end) not in (int, float) or end < start:return None
        path = self.segments / f'{experiment}.jsonl'
        try:stat = path.stat()
        except OSError:return None
        key = (stat.st_size, stat.st_mtime_ns)
        cached = self._help_cache.get(experiment)
        if not cached or cached[0] != key:
            rows = []
            for line in path.read_text(encoding='utf-8').splitlines():
                try:row = json.loads(line)
                except ValueError:continue
                if isinstance(row, list) and len(row) == 3:rows.append(row)
            cached = self._help_cache[experiment] = (key, rows)
        total = {c: 0.0 for c in CLASSES}
        for begin, seconds, cls in cached[1]:
            if cls not in total or seconds <= 0:continue
            overlap = min(end, begin + seconds) - max(start, begin)
            if overlap > 0:total[cls] += overlap
        return {c: round(v, 1) for c, v in total.items()}

    def _save(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(runs=self.runs, split=self.split, people=self.people, pages=self.pages), separators=(',', ':')), encoding='utf-8')
        tmp.chmod(0o600);tmp.replace(self.path)
