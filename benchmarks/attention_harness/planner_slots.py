"""Remote only: a host-wide cap on concurrent cuRobo planners (11-24 owner rule).

Each probe owner and each execution starts its own simulator + cuRobo planner (about 0.8 GB GPU each). On 11-24 night
up to 11 started at once and the warmups ran the 32 GB qifei card out of memory. A planner now needs a ticket from one
SQLite queue shared by every run on the host (next to the simulator lock): FIFO, at most max_planners granted at once,
tickets of dead processes removed. A run that cannot get one within the wait raises PlannerSlotsBusy, which the
broker reports as a probe / execution that did not start; it never ends the run.

The cap is read on every poll: the settings file `<queue>.json` ({"max_planners": N, "wait_seconds": S}) wins over
ATTENTIONBENCH_MAX_PLANNERS / ATTENTIONBENCH_PLANNER_WAIT_SECONDS, which win over the defaults (6, 900 s), so the
cap can be tuned on a running host. Local 8769 runs never construct one.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

from .dev_loop import owner_alive, process_identity

MAX_PLANNERS_ENV = 'ATTENTIONBENCH_MAX_PLANNERS'
WAIT_ENV = 'ATTENTIONBENCH_PLANNER_WAIT_SECONDS'
DEFAULT_MAX_PLANNERS = 6
DEFAULT_WAIT_SECONDS = 900.
POLL_SECONDS = 1.


class PlannerSlotsBusy(RuntimeError):
    """No planner ticket within the wait; nothing was started."""


def queue_path(sim_lock):
    sim_lock = Path(sim_lock)
    return sim_lock.with_name(sim_lock.name + '.planners.sqlite3')


def _number(text, default, kind):
    try:return kind(text)
    except (TypeError, ValueError):return default


def settings(path):
    """(max_planners, wait_seconds) now: settings file, then environment, then defaults."""
    limit = _number(os.environ.get(MAX_PLANNERS_ENV), DEFAULT_MAX_PLANNERS, int)
    wait = _number(os.environ.get(WAIT_ENV), DEFAULT_WAIT_SECONDS, float)
    try:value = json.loads(Path(str(path) + '.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):value = {}
    if isinstance(value, dict):
        limit = _number(value.get('max_planners', limit), limit, int)
        wait = _number(value.get('wait_seconds', wait), wait, float)
    return max(1, limit), max(0., wait)


class PlannerSlots:
    def __init__(self, path, *, label, clock=time.time, poll=POLL_SECONDS, identity=None, sleep=time.sleep):
        self.path = Path(path);self.label, self.clock, self.poll, self.sleep = label, clock, poll, sleep
        self.identity = identity or process_identity()
        if self.identity is None:raise ValueError('planner_slots_identity_unavailable')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS tickets (seq INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, kind TEXT NOT NULL, owner TEXT NOT NULL, requested_at REAL NOT NULL, granted_at REAL)')

    @property
    def waiting(self):
        """(ahead, max) while this thread waits for a ticket, else None."""
        return getattr(self._local, 'waiting', None)

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE');yield db;db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    @staticmethod
    def _drop_dead(db):
        for seq, owner in db.execute('SELECT seq, owner FROM tickets').fetchall():
            try:alive = owner_alive(json.loads(owner))
            except (ValueError, TypeError):alive = False
            if not alive:db.execute('DELETE FROM tickets WHERE seq=?', (seq,))

    def acquire(self, kind, *, cancelled=lambda: False, on_wait=lambda ahead, limit: None):
        """Wait FIFO for a ticket; returns its id. Raises PlannerSlotsBusy after the wait, or when cancelled."""
        with self.tx() as db:
            seq = db.execute('INSERT INTO tickets (label, kind, owner, requested_at) VALUES (?,?,?,?)',
                             (self.label, kind, json.dumps(self.identity, sort_keys=True), self.clock())).lastrowid
        started = time.monotonic();last = None
        try:
            while True:
                limit, wait = settings(self.path)
                with self.tx() as db:
                    self._drop_dead(db)
                    rows = db.execute('SELECT seq, granted_at FROM tickets ORDER BY seq').fetchall()
                    held = sum(granted is not None for _, granted in rows)
                    before = sum(s < seq and granted is None for s, granted in rows)
                    if held < limit and before == 0:
                        db.execute('UPDATE tickets SET granted_at=? WHERE seq=?', (self.clock(), seq))
                        self._local.waiting = None
                        return seq
                ahead = before + max(0, held - limit + 1)
                self._local.waiting = (ahead, limit)
                if (ahead, limit) != last:on_wait(ahead, limit);last = (ahead, limit)
                if cancelled():raise PlannerSlotsBusy('planner_slots_busy: the run stopped while waiting for a planner slot')
                if time.monotonic() - started >= wait:
                    raise PlannerSlotsBusy(f'planner_slots_busy: all {limit} planner slots on this host stayed in use for {round(wait)} s; nothing was started')
                self.sleep(self.poll)
        except BaseException:
            self._local.waiting = None
            self.release(seq);raise

    def try_acquire(self, kind):
        """A ticket now or None, never waiting (item 12: opportunistic extra scenes). Never jumps a waiter:
        only when nobody waits and a slot is free."""
        limit, _ = settings(self.path)
        with self.tx() as db:
            self._drop_dead(db)
            rows = db.execute('SELECT seq, granted_at FROM tickets').fetchall()
            if any(granted is None for _, granted in rows) or sum(granted is not None for _, granted in rows) >= limit:return None
            return db.execute('INSERT INTO tickets (label, kind, owner, requested_at, granted_at) VALUES (?,?,?,?,?)',
                              (self.label, kind, json.dumps(self.identity, sort_keys=True), self.clock(), self.clock())).lastrowid

    def release(self, seq):
        if seq is None:return
        with self.tx() as db:db.execute('DELETE FROM tickets WHERE seq=?', (seq,))

    @contextmanager
    def hold(self, kind, **kwargs):
        seq = self.acquire(kind, **kwargs)
        try:yield seq
        finally:self.release(seq)


def status(path, *, now=None):
    """Holders and waiters for monitoring (read-only; never creates the queue). None when unreadable."""
    path = Path(path);limit, wait = settings(path)
    base = dict(max_planners=limit, wait_seconds=wait, in_use=0, waiting=0, holders=[], waiters=[])
    if not path.exists():return base
    now = time.time() if now is None else now
    try:
        db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=1)
        try:rows = db.execute('SELECT seq, label, kind, owner, requested_at, granted_at FROM tickets ORDER BY seq').fetchall()
        finally:db.close()
    except sqlite3.Error:return None
    holders, waiters = [], []
    for seq, label, kind, owner, requested, granted in rows:
        try:
            if not owner_alive(json.loads(owner)):continue
        except (ValueError, TypeError):continue
        row = dict(run=label, kind=kind, seconds=round(now - (granted if granted is not None else requested), 1))
        (holders if granted is not None else waiters).append(row)
    return dict(base, in_use=len(holders), waiting=len(waiters), holders=holders, waiters=waiters)


def main(argv=None):
    """python -m benchmarks.attention_harness.planner_slots <sim.lock>: print the planner queue as JSON."""
    import argparse
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument('sim_lock')
    print(json.dumps(status(queue_path(parser.parse_args(argv).sim_lock)), indent=1))


if __name__ == '__main__':main()
