"""Remote only: N simulators per host, FIFO by execution with a per-run cap.

Each grant holds sim.lock shared and one sim.lock.<i> exclusively. Outside tools and old
single-token harnesses still take sim.lock exclusively, so neither can overlap new grants.
Legacy queue tickets (mode NULL) are exclusive FIFO barriers; new tickets use mode shared.
Dead owners are removed. Local 8769 runs never construct a token. Read-only probes do not take one.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import time

from .dev_loop import owner_alive, process_identity

POLL_SECONDS = .5
MIN_FREE_MB = 3072
WARMUP_RESERVE_MB = 2800
WARMUP_SECONDS = 90
KEPT = []  # Both locks survive until the process and its simulator exit.
_VRAM_LOCK = threading.Lock()
_VRAM_CACHE = (None, None)


def free_vram_mb():
    """A brief cached host-wide minimum; unavailable GPU telemetry never blocks work."""
    global _VRAM_CACHE
    with _VRAM_LOCK:
        now = time.monotonic();at, value = _VRAM_CACHE
        if at is not None and now - at < 2:return value
        try:
            result = subprocess.run(['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
                                    capture_output=True, text=True, timeout=5, check=True)
            value = min(int(line.strip()) for line in result.stdout.splitlines())
        except (OSError, ValueError, subprocess.SubprocessError):value = None
        _VRAM_CACHE = (now, value)
        return value


# 11-24 owner rule: a GPU-memory floor. Below it no new run, simulator or planner starts; it waits instead
# (devexp-162a8b33…: several runs starting together -> cuRobo warmup "Warp CUDA error 2: out of memory" -> 503 ->
# probe_owner_unrecoverable). qifei (32 GB): 5 runs steady 10-13 GB, startup peak 25.6 GB, other users ~4 GB.
VRAM_FLOOR_ENV = 'ATTENTIONBENCH_VRAM_FLOOR_MB'
DEFAULT_VRAM_FLOOR_MB = 4096
VRAM_WAIT_SECONDS = 600
VRAM_POLL_SECONDS = 5.
GPU_OOM = ('out of memory', 'HTTP Error 503', 'CUDA error 2')


def vram_floor_mb():
    try:value = int(os.environ.get(VRAM_FLOOR_ENV, DEFAULT_VRAM_FLOOR_MB))
    except ValueError:value = DEFAULT_VRAM_FLOOR_MB
    return max(0, value)


def vram_below_floor(reader=None, floor_mb=None):
    """True only when telemetry reads below the floor; unreadable telemetry never blocks work."""
    value = (reader or free_vram_mb)()
    return value is not None and value < (vram_floor_mb() if floor_mb is None else floor_mb)


def wait_for_vram(*, timeout=VRAM_WAIT_SECONDS, cancelled=lambda: False, reader=None, floor_mb=None,
                  sleep=time.sleep, clock=time.monotonic, poll=VRAM_POLL_SECONDS):
    """Wait (bounded) until free GPU memory reaches the floor. True when it does (or telemetry is unavailable),
    False on timeout or cancel; the caller then must not start a simulator/planner."""
    until = clock() + max(0., timeout)
    while vram_below_floor(reader, floor_mb):
        if cancelled() or clock() >= until:return False
        sleep(min(poll, max(0., until - clock())))
    return True


def gpu_oom(exc):
    text = str(exc)
    return any(marker in text for marker in GPU_OOM)


class GpuMemoryUnavailable(RuntimeError):
    """Free GPU memory stayed below the floor for the whole bounded wait; nothing was started."""


class SimWaitCancelled(Exception):
    """The run stopped while waiting for a simulator; nothing was executed."""


class Grant:
    """One execution's slot; keep both locks if its simulator may still be running."""
    def __init__(self, slot=None):self.kept = False;self.slot = slot
    def keep(self):self.kept = True


class SimToken:
    def __init__(self, lock_path, *, label, slots=4, per_run=2, clock=time.time, poll=POLL_SECONDS, identity=None,
                 free_vram_mb=free_vram_mb, min_free_mb=MIN_FREE_MB, planners=None):
        if type(slots) is not int or type(per_run) is not int or not 1 <= per_run <= slots <= 16:
            raise ValueError('invalid_sim_slots')
        self.lock_path = Path(lock_path);self.label, self.clock, self.poll = label, clock, poll
        self.slots, self.per_run = slots, per_run
        self.free_vram_mb, self.min_free_mb = free_vram_mb, min_free_mb
        # planner_slots.PlannerSlots (11-24): each execution's cuRobo planner also needs a host-wide planner ticket.
        self.planners = planners
        self._local = threading.local()
        self.queue_path = self.lock_path.with_name(self.lock_path.name + '.queue.sqlite3')
        self.identity = identity or process_identity()
        if self.identity is None:raise ValueError('sim_token_identity_unavailable')
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS tickets (seq INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, owner TEXT NOT NULL, requested_at REAL NOT NULL, granted_at REAL)')
            columns = {row[1] for row in db.execute('PRAGMA table_info(tickets)')}
            for name, kind in (('mode', 'TEXT'), ('slot', 'INTEGER')):
                if name not in columns:db.execute(f'ALTER TABLE tickets ADD COLUMN {name} {kind}')

    @property
    def wait_reason(self):return getattr(self._local, 'wait_reason', None)

    @property
    def slot(self):return getattr(self._local, 'slot', None)

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.queue_path, timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE');yield db;db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    def _drop_dead(self, db):
        for seq, owner in db.execute('SELECT seq, owner FROM tickets').fetchall():
            if not owner_alive(json.loads(owner)):db.execute('DELETE FROM tickets WHERE seq=?', (seq,))

    def line(self):
        """Holders and waiters, including legacy exclusive tickets, in request order."""
        with self.tx() as db:
            self._drop_dead(db)
            return [dict(zip(('seq','label','requested_at','granted_at','mode','slot'), row)) for row in
                    db.execute('SELECT seq, label, requested_at, granted_at, mode, slot FROM tickets ORDER BY seq')]

    def _try_lock(self):
        base = open(self.lock_path, 'a')
        try:fcntl.flock(base, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            base.close();return None, 'host_lock'
        for slot in range(self.slots):
            handle = open(self.lock_path.with_name(self.lock_path.name + f'.{slot}'), 'a')
            try:fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:handle.close();continue
            return (base, handle, slot), None
        base.close();return None, 'slots_full'

    @contextmanager
    def hold(self, *, cancelled=lambda:False, on_wait=lambda ahead:None, on_granted=lambda waited:None):
        """A new ticket for each execution. ahead counts eligible starts beyond currently free slots."""
        requested = self.clock()
        with self.tx() as db:
            seq = db.execute("INSERT INTO tickets (label, owner, requested_at, mode) VALUES (?,?,?,'shared')",
                             (self.label, json.dumps(self.identity, sort_keys=True), requested)).lastrowid
        handles = None;grant = Grant();self._local.slot = None;planner = None
        try:
            last = None
            while True:
                if cancelled():raise SimWaitCancelled('stopped while waiting for a simulator')
                with self.tx() as db:
                    self._drop_dead(db)
                    rows = db.execute('SELECT seq, label, granted_at, mode FROM tickets ORDER BY seq').fetchall()
                    held = [r for r in rows if r[2] is not None]
                    shared = [r for r in held if r[3] == 'shared']
                    counts = {}
                    for r in held:counts[r[1]] = counts.get(r[1], 0) + 1
                    free = self.slots - len(shared)
                    exclusive = sum(r[0] < seq and r[3] is None for r in rows)
                    eligible = sum(r[0] < seq and r[2] is None and r[3] == 'shared' and counts.get(r[1], 0) < self.per_run for r in rows)
                    ahead = max(0, eligible - free) + exclusive
                    reason = ('line' if exclusive else 'run_cap' if counts.get(self.label, 0) >= self.per_run else
                              'slots_full' if free <= 0 else 'line' if eligible >= free else None)
                    if reason is None and held:
                        memory = self.free_vram_mb()
                        recent = sum(self.clock() - r[2] < WARMUP_SECONDS for r in shared)
                        if memory is not None and memory - WARMUP_RESERVE_MB * recent < self.min_free_mb:reason = 'gpu_memory'
                    if reason is None:
                        handles, reason = self._try_lock()
                        if handles is not None:
                            grant.slot = self._local.slot = handles[2]
                            db.execute('UPDATE tickets SET granted_at=?, slot=? WHERE seq=?', (self.clock(), grant.slot, seq))
                            break
                self._local.wait_reason = reason
                if (ahead, reason) != last:
                    on_wait(ahead);last = (ahead, reason)
                time.sleep(self.poll)
            if self.planners is not None:
                def planner_wait(ahead, limit):
                    self._local.wait_reason = 'planner_slots';on_wait(ahead)
                # Raises planner_slots.PlannerSlotsBusy after the wait; the simulator slot is handed back below.
                planner = self.planners.acquire('execution', cancelled=cancelled, on_wait=planner_wait)
            self._local.wait_reason = None
            on_granted(self.clock() - requested)
            yield grant
        finally:
            self._local.wait_reason = None
            if handles is not None and grant.kept:
                KEPT.extend(handles[:2])  # Keep the ticket too: this simulator still consumes capacity.
            else:
                if planner is not None:self.planners.release(planner)
                if handles is not None:
                    for handle in reversed(handles[:2]):fcntl.flock(handle, fcntl.LOCK_UN);handle.close()
                with self.tx() as db:db.execute('DELETE FROM tickets WHERE seq=?', (seq,))
            self._local.slot = None


def _try_hold(self, *, burst=3):
    """Item 12 (owner 11-25): an opportunistic slot for an extra scene of a submission, or None, never waiting.
    Granted only if it takes nothing anyone is waiting for: no exclusive ticket, this run holds < `burst`,
    more free slots than other runs' waiting tickets (with one waiter at most free-1 is taken), the VRAM check
    of hold(), and a free planner slot with nobody waiting for one. The 7-slot / planner caps are unchanged."""
    grant = Grant();handles = None;seq = None;planner = None
    with self.tx() as db:
        self._drop_dead(db)
        rows = db.execute('SELECT seq, label, granted_at, mode FROM tickets ORDER BY seq').fetchall()
        shared = [r for r in rows if r[2] is not None and r[3] == 'shared']
        mine = sum(r[1] == self.label for r in rows if r[2] is not None)
        waiting_others = sum(r[2] is None and r[1] != self.label for r in rows)
        free = self.slots - len(shared)
        ok = (not any(r[3] is None for r in rows) and mine < burst and free > waiting_others and free > 0)
        if ok:
            memory = self.free_vram_mb()
            recent = sum(self.clock() - r[2] < WARMUP_SECONDS for r in shared)
            if memory is not None and memory - WARMUP_RESERVE_MB * recent < self.min_free_mb:ok = False
        if ok:
            handles, _ = self._try_lock()
            if handles is not None:
                grant.slot = handles[2]
                seq = db.execute("INSERT INTO tickets (label, owner, requested_at, granted_at, mode, slot) VALUES (?,?,?,?,'shared',?)",
                                 (self.label, json.dumps(self.identity, sort_keys=True), self.clock(), self.clock(), grant.slot)).lastrowid
    if handles is not None and self.planners is not None:
        planner = self.planners.try_acquire('execution')
        if planner is None:
            for handle in reversed(handles[:2]):fcntl.flock(handle, fcntl.LOCK_UN);handle.close()
            with self.tx() as db:db.execute('DELETE FROM tickets WHERE seq=?', (seq,))
            handles = None
    return (grant, handles, seq, planner) if handles is not None else None


@contextmanager
def try_hold(token, *, burst=3):
    """`with try_hold(token) as grant:` -> a Grant, or None when no opportunistic slot is free right now."""
    held = _try_hold(token, burst=burst)
    if held is None:
        yield None;return
    grant, handles, seq, planner = held
    try:yield grant
    finally:
        if grant.kept:KEPT.extend(handles[:2])
        else:
            if planner is not None:token.planners.release(planner)
            for handle in reversed(handles[:2]):fcntl.flock(handle, fcntl.LOCK_UN);handle.close()
            with token.tx() as db:db.execute('DELETE FROM tickets WHERE seq=?', (seq,))


def in_use(lock_path):
    """How many simulators the whole host runs now (both harnesses, cross-seed scenes, old exclusive tickets), for the lobby.
    Read-only: never creates the queue, never writes or locks it beyond SQLite's shared read. None when unreadable."""
    queue = Path(lock_path).with_name(Path(lock_path).name + '.queue.sqlite3')
    if not queue.exists():return 0
    try:
        db = sqlite3.connect(f'file:{queue}?mode=ro', uri=True, timeout=1)
        try:rows = db.execute('SELECT owner FROM tickets WHERE granted_at IS NOT NULL').fetchall()
        finally:db.close()
        return sum(1 for (owner,) in rows if owner_alive(json.loads(owner)))
    except (sqlite3.Error, ValueError, TypeError):return None


def write_state(private, value):
    """What the run page and the lobby read about this run and the robot: waiting (with how many ahead), executing, or nothing."""
    from .dev_agent_workspace import atomic_write, encode
    if value is None:
        try:os.unlink(Path(private) / 'sim-token.json')
        except FileNotFoundError:pass
        return
    atomic_write(Path(private), 'sim-token.json', encode(value))


def read_state(private):
    path = Path(private) / 'sim-token.json'
    try:value = json.loads(path.read_bytes())
    except (OSError, ValueError):return None
    if not isinstance(value, dict) or value.get('state') not in ('waiting', 'executing'):return None
    # A run that died mid-execution leaves its file behind; only a live owner's state is true.
    if not isinstance(value.get('owner'), dict) or not owner_alive(value['owner']):return None
    return {k: v for k, v in value.items() if k in ('state', 'ahead', 'since', 'waited_seconds', 'reason', 'slot', 'slots')}
