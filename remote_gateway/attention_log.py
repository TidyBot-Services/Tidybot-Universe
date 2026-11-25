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


# 11-25 (user): "a clock recording how long the user is spending helping their own runs ... if they are spending time on
# their own run's page, the counter for that run should advance ... if you leave the page alone, it should not advance".
# Each page sends a 'beat' every 15 s: [ms, 'beat', visibility, has_focus, ms_since_last_input]. A beat counts the time
# since that page's previous beat (at most 15 s) for the run the page is on, when the tab is visible and focused, there
# was input in the last minute, and the signed-in person owns that run. Per page the last batch number and beat time are
# kept, so a batch sent twice counts once. Totals live in <state_dir>/active-time.json (written atomically).
ACTIVE_BEAT_S = 15
ACTIVE_IDLE_MS = 60_000
PAGE_KEEP_S = 2 * 86400
RUN_IN_URL = (re.compile(r'[#&]exp=(devexp-[a-f0-9]{8,64})'), re.compile(r'[?&]dev=([A-Za-z0-9_.:-]{1,200})'))


def run_in_url(url):
    """('exp', experiment id) or ('dev', session id) named in a run page URL, else None."""
    url = str(url or '')
    if (m := RUN_IN_URL[0].search(url)):return 'exp', m[1]
    if (m := RUN_IN_URL[1].search(url)):return 'dev', m[1]
    return None


class ActiveClock:
    def __init__(self, path, clock=time.time):
        self.path, self.clock, self.lock = Path(path), clock, threading.Lock()
        try:data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):data = {}
        runs, pages = data.get('runs'), data.get('pages')
        self.runs = {k: float(v) for k, v in runs.items() if type(v) in (int, float)} if isinstance(runs, dict) else {}
        self.pages = {k: v for k, v in pages.items() if isinstance(v, dict)} if isinstance(pages, dict) else {}

    def seconds(self):
        with self.lock:return dict(self.runs)

    def observe(self, batch, *, user, resolve, owner_of, ended=lambda experiment: False):
        """Count one accepted batch. resolve(('exp'|'dev', id)) -> experiment id or None; owner_of(experiment id) -> user id;
        ended(experiment id) -> True once the run has ended (11-25, user: no time counts on a failed or stopped run)."""
        if not user:return 0.0
        now = self.clock();added = 0.0
        with self.lock:
            page = self.pages.get(batch['page']) or dict(seq=-1, beat=None, url=None)
            if batch['seq'] <= page.get('seq', -1):return 0.0
            url = page.get('url')
            for event in batch['events']:
                kind = event[1]
                if kind == 'url' and len(event) > 2 and type(event[2]) is str:url = event[2];continue
                if kind != 'beat':continue
                at = event[0];last = page.get('beat')
                if type(last) in (int, float) and at <= last:continue
                gap = ACTIVE_BEAT_S if type(last) not in (int, float) else min(ACTIVE_BEAT_S, (at - last) / 1000)
                page['beat'] = at
                values = event[2:]
                if not (len(values) >= 3 and values[0] == 'visible' and values[1] is True and type(values[2]) in (int, float) and values[2] < ACTIVE_IDLE_MS):continue
                named = run_in_url(url if url is not None else batch['url'])
                experiment = resolve(named) if named else None
                if experiment and owner_of(experiment) == user and gap > 0 and not ended(experiment):
                    self.runs[experiment] = round(self.runs.get(experiment, 0.0) + gap, 3);added += gap
            page.update(seq=batch['seq'], url=url, at=now)
            self.pages[batch['page']] = page
            self.pages = {k: v for k, v in self.pages.items() if now - float(v.get('at') or 0) < PAGE_KEEP_S}
            self._save()
        return added

    def _save(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(runs=self.runs, pages=self.pages), separators=(',', ':')), encoding='utf-8')
        tmp.chmod(0o600);tmp.replace(self.path)
