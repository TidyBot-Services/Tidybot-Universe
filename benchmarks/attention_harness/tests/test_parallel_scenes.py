"""Item 12 (owner 11-25): the 3 scenes of a submission run at once when simulator slots are free, serially otherwise.
Real SimToken / PlannerSlots queues in a temp dir, a fake simulator (sleep + record); no GPU, no model."""
import json
import threading
import time
from pathlib import Path

import pytest

from benchmarks.attention_harness.dev_agent_cross_seed import Confirm
from benchmarks.attention_harness.planner_slots import PlannerSlots, queue_path
from benchmarks.attention_harness.sim_timeshare import SimToken, try_hold

SECONDS = .6


def token(tmp_path, label, *, slots=7, per_run=2, planners=None, vram=lambda:None):
    return SimToken(tmp_path / 'sim.lock', label=label, slots=slots, per_run=per_run, poll=.02,
                    free_vram_mb=vram, planners=planners)


def planners(tmp_path, label, limit=10):
    path = queue_path(tmp_path / 'sim.lock')
    Path(str(path) + '.json').write_text(json.dumps(dict(max_planners=limit, wait_seconds=5)))
    return PlannerSlots(path, label=label, poll=.02)


class FakeSim:
    """run_one(config, source, directory, opportunistic=False) like make_run_one, with a fake simulator."""
    def __init__(self, sim_token):
        self.sim_token, self.spans, self.lock = sim_token, {}, threading.Lock()
        self.charges_side = False
        self.opportunistic = sim_token is not None

    def __call__(self, config, source, directory, *, opportunistic=False):
        hold = try_hold(self.sim_token) if opportunistic else self.sim_token.hold()
        with hold as grant:
            if opportunistic and grant is None:return None
            start = time.monotonic();time.sleep(SECONDS)
            Path(directory).mkdir(parents=True, exist_ok=True)
            (Path(directory) / 'record.json').write_text(json.dumps(dict(seed=config['seed'], source=source.decode())))
            with self.lock:self.spans[config['seed']] = (start, time.monotonic())
        return dict(outcome='pass', status='completed', trace=[{'seed': config['seed']}], seconds=SECONDS)


def confirm(tmp_path, run_one):
    block = dict(visibility='scenes-v3', candidates=[11, 12], configs={'11': dict(seed=11), '12': dict(seed=12)})
    c = Confirm(block, tmp_path / 'cross-seed', run_one)
    slots = c.slots()
    for n in ('2', '3'):slots['slots'][n]['verified'] = True
    c.save_slots(slots)
    return c


def submit(tmp_path, c, sim_token, vid='v0001', *, prestart=True):
    """Scene 1 on the normal FIFO hold; when it is granted, prestart; then confirm_v3 like the version handler."""
    spans = {}
    with sim_token.hold():
        if prestart:c.prestart(vid, b'print(1)\n')
        start = time.monotonic();time.sleep(SECONDS);spans[1] = (start, time.monotonic())
    result = c.confirm_v3(vid, b'print(1)\n', parallel=True)
    return result, spans


def overlap(a, b):return a[0] < b[1] and b[0] < a[1]


def test_three_scenes_run_at_once_when_slots_are_free(tmp_path):
    t = token(tmp_path, 'run-a', planners=planners(tmp_path, 'run-a'))
    sim = FakeSim(t);c = confirm(tmp_path, sim)
    result, spans = submit(tmp_path, c, t)
    assert result['passed'] == 2 and [r['seed'] for r in result['runs']] == [11, 12]
    assert overlap(spans[1], sim.spans[11]) and overlap(spans[1], sim.spans[12]) and overlap(sim.spans[11], sim.spans[12])
    assert t.line() == []  # every ticket handed back


def test_records_are_identical_to_the_serial_path(tmp_path):
    rows = {}
    for mode in ('parallel', 'serial'):
        root = tmp_path / mode;root.mkdir()
        t = token(root, 'run-a', slots=1 if mode == 'serial' else 7, per_run=1 if mode == 'serial' else 2)
        sim = FakeSim(t);c = confirm(root, sim)
        result, _ = submit(root, c, t, prestart=mode == 'parallel')
        rows[mode] = ([{k: v for k, v in r.items() if k != 'seconds'} for r in result['runs']],
                      sorted(str(p.relative_to(root)) for p in (root / 'cross-seed').rglob('*') if p.is_file()),
                      [(root / 'cross-seed/v0001' / s / 'record.json').read_text() for s in ('11', '12')])
    assert rows['parallel'] == rows['serial']


def test_no_free_slot_falls_back_to_today_without_deadlock(tmp_path):
    # One slot on the host: scene 1 holds it, so prestart gets nothing and scenes 2/3 run afterwards in confirm_v3.
    t = token(tmp_path, 'run-a', slots=1, per_run=1)
    sim = FakeSim(t);c = confirm(tmp_path, sim)
    done = []
    thread = threading.Thread(target=lambda:done.append(submit(tmp_path, c, t)), daemon=True);thread.start()
    thread.join(10)
    assert done, 'deadlock: the run waited behind itself'
    result, spans = done[0]
    assert result['passed'] == 2
    assert not overlap(spans[1], sim.spans[11]) and not overlap(spans[1], sim.spans[12])


def test_extra_scenes_never_take_a_slot_another_run_waits_for(tmp_path):
    # 2 slots: run-a holds one (scene 1), run-b waits in line -> free (1) is not more than waiting (1): no extra slot.
    a = token(tmp_path, 'run-a', slots=2);b = token(tmp_path, 'run-b', slots=2)
    with a.hold():
        waiter = threading.Thread(target=lambda:b.hold().__enter__(), daemon=True)
        with b.tx() as db:  # a queued, not yet granted ticket of run-b
            db.execute("INSERT INTO tickets (label, owner, requested_at, mode) VALUES ('run-b', ?, ?, 'shared')",
                       (json.dumps(b.identity, sort_keys=True), time.time()))
        with try_hold(a) as grant:assert grant is None
        with a.tx() as db:db.execute("DELETE FROM tickets WHERE label='run-b'")
        with try_hold(a) as grant:assert grant is not None  # nobody waits: the free slot may be used
    del waiter


def test_burst_cap_three_per_run_and_exclusive_tickets_block(tmp_path):
    a = token(tmp_path, 'run-a')
    with a.hold(), try_hold(a) as g2, try_hold(a) as g3, try_hold(a) as g4:
        assert g2 is not None and g3 is not None and g4 is None
    with a.tx() as db:  # a legacy exclusive ticket (mode NULL) is a barrier
        db.execute("INSERT INTO tickets (label, owner, requested_at) VALUES ('old', ?, ?)",
                   (json.dumps(a.identity, sort_keys=True), time.time()))
    with try_hold(a) as grant:assert grant is None


def test_planner_cap_and_vram_check_apply_to_extra_scenes(tmp_path):
    p = planners(tmp_path, 'run-a', limit=1)
    a = token(tmp_path, 'run-a', planners=p)
    with a.hold():  # takes the only planner ticket
        with try_hold(a) as grant:assert grant is None
        assert len(a.line()) == 1  # the simulator slot was handed back when no planner was free
    low = token(tmp_path / 'low', 'run-a', vram=lambda:1000)
    (tmp_path / 'low').mkdir(exist_ok=True)
    with low.hold(), try_hold(low) as grant:assert grant is None


def test_prestart_is_skipped_for_unverified_slots_and_never_runs_a_version_twice(tmp_path):
    t = token(tmp_path, 'run-a');sim = FakeSim(t);c = confirm(tmp_path, sim)
    slots = c.slots();slots['slots']['3']['verified'] = False;c.save_slots(slots)
    assert c.prestart('v0001', b'x') == []
    slots['slots']['3']['verified'] = True;c.save_slots(slots)
    assert c.prestart('v0002', b'x') == [2, 3] and c.prestart('v0002', b'x') == []
    assert c._prestarted('v0002', 2)['outcome'] == 'pass'
    assert FakeSim(None).opportunistic is False  # local runs (no SimToken) never prestart
