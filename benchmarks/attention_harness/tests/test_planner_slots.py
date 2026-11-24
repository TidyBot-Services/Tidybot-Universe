"""11-24 (owner): a host-wide cap on concurrent cuRobo planners (probe owners and executions). No simulator or GPU:
a real SQLite queue in tmp_path, fake owners."""
import json
import threading

import pytest

from benchmarks.attention_harness import planner_slots
from benchmarks.attention_harness.dev_agent_adapters import Prober
from benchmarks.attention_harness.planner_slots import PlannerSlots, PlannerSlotsBusy, queue_path, status
from benchmarks.attention_harness.sim_timeshare import SimToken, read_state

DEAD = dict(pid=2 ** 22 + 7, start_ticks='0', boot_id='gone')


def test_at_most_max_planners_first_come_first_served_dead_owners_dropped_and_status(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTIONBENCH_MAX_PLANNERS', '2')
    path = queue_path(tmp_path / 'sim.lock')
    a, b, c = (PlannerSlots(path, label=name, poll=.01) for name in 'abc')
    first, second = a.acquire('probe'), b.acquire('execution')
    order = [];waits = []
    worker = threading.Thread(target=lambda: order.append(c.acquire('probe', on_wait=lambda ahead, limit: waits.append((ahead, limit)))))
    worker.start()
    while not waits:pass
    now = status(path)
    assert (now['max_planners'], now['in_use'], now['waiting']) == (2, 2, 1)
    assert [(h['run'], h['kind']) for h in now['holders']] == [('a', 'probe'), ('b', 'execution')] and now['waiters'][0]['run'] == 'c'
    assert waits[0] == (1, 2) and not order
    a.release(first);worker.join(5)
    assert order and status(path)['in_use'] == 2
    # A ticket left by a process that died is removed, so it never holds a planner slot.
    with b.tx() as db:db.execute("UPDATE tickets SET owner=? WHERE seq=?", (json.dumps(DEAD, sort_keys=True), second))
    assert a.acquire('probe') and status(path)['in_use'] == 2


def test_a_full_host_gives_planner_slots_busy_after_the_wait_and_the_settings_file_retunes_it(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTIONBENCH_MAX_PLANNERS', '1');monkeypatch.setenv('ATTENTIONBENCH_PLANNER_WAIT_SECONDS', '0')
    path = queue_path(tmp_path / 'sim.lock')
    a, b = PlannerSlots(path, label='a', poll=.01), PlannerSlots(path, label='b', poll=.01)
    a.acquire('probe')
    with pytest.raises(PlannerSlotsBusy, match='planner_slots_busy'):b.acquire('probe')
    assert status(path)['waiting'] == 0  # the refused ticket leaves the line
    path.with_name(path.name + '.json').write_text(json.dumps(dict(max_planners=2)))  # tuned on a running host
    assert b.acquire('probe') and planner_slots.settings(path) == (2, 0.)


def test_a_probe_owner_holds_a_planner_ticket_until_closed_and_a_busy_host_is_not_an_owner_failure(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTIONBENCH_MAX_PLANNERS', '1');monkeypatch.setenv('ATTENTIONBENCH_PLANNER_WAIT_SECONDS', '0')
    path = queue_path(tmp_path / 'sim.lock')
    started = []

    class Owner:
        def __init__(self, **kw):self.deadline = None
        def start(self):started.append(1);return {}
        def rpc(self, *a, **kw):return dict(ok=True)
        def stop(self):pass

    config = dict(budget_tier='dev', runner_boundary='dev_loop')
    make = lambda name: Prober(config, sim_python='python', private_dir=tmp_path / name, owner_factory=Owner,
                               planner_slots=PlannerSlots(path, label=name, poll=.01))
    one, two = make('one'), make('two')
    for p in (one, two):p.vram_reader = lambda: None;p.validate = lambda *a: None
    assert one.probe('observe', {}, deadline=0) == dict(ok=True) and status(path)['in_use'] == 1
    with pytest.raises(PlannerSlotsBusy):two.probe('observe', {}, deadline=0)
    assert not two.start_failed and two.cold and len(started) == 1 and read_state(tmp_path / 'two') is None
    one.close();assert status(path)['in_use'] == 0
    assert two.probe('observe', {}, deadline=0) == dict(ok=True) and status(path)['holders'][0]['run'] == 'two'


def test_an_execution_takes_a_planner_ticket_with_its_simulator_and_hands_both_back(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTIONBENCH_MAX_PLANNERS', '1');monkeypatch.setenv('ATTENTIONBENCH_PLANNER_WAIT_SECONDS', '0')
    lock = tmp_path / 'sim.lock';path = queue_path(lock)
    held = PlannerSlots(path, label='other', poll=.01);ticket = held.acquire('probe')
    token = SimToken(lock, label='r', free_vram_mb=lambda: None, poll=.01, planners=PlannerSlots(path, label='r', poll=.01))
    with pytest.raises(PlannerSlotsBusy):
        with token.hold():pass
    assert token.line() == []  # the simulator slot went back too
    held.release(ticket)
    with token.hold():assert status(path)['holders'] == [dict(run='r', kind='execution', seconds=status(path)['holders'][0]['seconds'])]
    assert status(path)['in_use'] == 0
