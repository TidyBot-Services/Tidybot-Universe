"""11-28: an arm_contact stop says what touched (contact_details), and contact_force_stop lets light touches pass."""
import json
import math

import numpy as np
import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.franka365 import motion_tools as tools, sdk, worker
from benchmarks.attention_harness.franka365.tests.test_franka_limits import joint_mover

GOAL = np.full(7, .3)


def test_a_contact_stop_returns_what_touched_only_when_switched_on(monkeypatch):
    e, q, contacts = joint_mover(monkeypatch)
    contacts[0] = {(1, 2)}
    r = e.joint_move(GOAL, .5, request_id='a', primitive='move_to')
    assert r['reason'] == 'arm_contact' and 'contact' not in r  # off: the result is as before
    q[:] = 0;e.goals = np.zeros(7);e.sequence = 0;e.contact_details = True
    r = e.joint_move(GOAL, .5, request_id='b', primitive='move_to')
    assert r['contact'] == dict(robot_part='arm link 6', touched='cab_main', force_n=5., hand_stopped_at=[.5, .1, .9])


def test_the_force_threshold_lets_light_touches_pass_and_stops_hard_ones(monkeypatch):
    e, q, contacts = joint_mover(monkeypatch)
    logged = []
    e.log = lambda name, value: logged.append(value)
    contacts[0] = {(1, 2)};e.contact_stop_force_n = 10.
    r = e.joint_move(GOAL, .5, request_id='a', primitive='move_to')
    assert r['status'] == 'reached'
    assert logged[-1]['event'] == 'arm_contact' and logged[-1]['stopped'] is None and logged[-1]['passed_light']
    q[:] = 0;e.goals = np.zeros(7);e.sequence = 0;contacts[1][(1, 2)] = 25.
    assert e.joint_move(GOAL, .5, request_id='b', primitive='move_to')['reason'] == 'arm_contact'


def test_the_program_receives_contact_from_every_arm_route():
    contact = dict(robot_part='hand', touched='kettle', force_n=3., hand_stopped_at=[0, 0, 1])
    stop = dict(ok=False, rejected=False, status='stopped', reason='arm_contact', contact=contact, receipt={})
    on = dict(embodiment='franka', dev_capabilities=dict(caps.default('franka'), contact_details=True))
    ex = type('E', (), dict(no_curobo=True, move_to=lambda self, *a, request_id: stop,
                            move_delta=lambda self, *a, request_id: stop))()
    for op in ('move_to', 'move_delta'):
        value = worker.dispatch(None, ex, dict(request_id='r', group='arm', operation=op, args=[[0, 0, 1]], kwargs={}), 'e', config=on)
        assert value['contact'] == contact and 'receipt' not in value
    assert worker._public_motion_result(stop)['contact'] == contact


def test_defaults_and_docs():
    block = caps.default('franka')
    assert block['contact_details'] is True and block['contact_force_stop'] is False  # 11-30: details ON for new runs
    on = dict(embodiment='franka', dev_capabilities=block)
    assert sdk.CONTACT_DETAILS_TEXT in sdk.capability_text(on) and sdk.CONTACT_FORCE_STOP_TEXT not in sdk.capability_text(on)
    old = dict(on, dev_capabilities={k: v for k, v in block.items() if k not in ('contact_details', 'contact_force_stop')})
    assert sdk.CONTACT_DETAILS_TEXT not in sdk.capability_text(old)  # runs created before 11-28 keep their sealed docs
    assert tools.robot_part_name('robot0_link6') == 'arm link 6'
    assert tools.robot_part_name('gripper0_right_leftfinger') == 'left finger'
    assert tools.robot_part_name('robot0_right_hand') == 'hand'


@pytest.mark.sim
def test_real_kitchen_contact_stop_names_the_part_and_the_body(tmp_path):
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.environment import tcp_pose
    from benchmarks.attention_harness.franka365.tests.test_franka_limits import sim_executor
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    env, e = sim_executor(tmp_path, 'OpenCabinet')
    e.contact_details = True
    try:
        home = tcp_pose(env)[:3, 3].copy()
        yaw = float(env.sim.data.qpos[env.sim.model.get_joint_qpos_addr(names.BASE_JOINTS[2])])
        fwd = np.array([math.cos(yaw), math.sin(yaw), 0.])
        stop = None
        for d in (.2, .3, .4, .5):
            for h in (.2, 0., -.15):
                try:r = e.move_to((home + fwd * d + [0, 0, h]).tolist(), None, .5, request_id='x')
                except RecoverablePlanRejection:continue
                if r['reason'] == 'arm_contact':stop = r;break
                e.move_to(home.tolist(), None, .5, request_id='h')
            if stop:break
    finally:
        e.close();env.close()
    assert stop is not None, 'the sweep found no contact stop in this kitchen'
    c = stop['contact']
    assert c['robot_part'] and c['touched'] and c['force_n'] > 0 and len(c['hand_stopped_at']) == 3
    logged = [json.loads(l) for l in (tmp_path / 'native-actions.jsonl').read_text().splitlines()]
    assert any(v.get('event') == 'arm_contact' and v['stopped'] == c for v in logged)


def test_a_stop_at_the_move_target_carries_the_contact_true_hint(monkeypatch):
    from benchmarks.attention_harness.franka365 import executor
    e, q, contacts = joint_mover(monkeypatch)
    contacts[0] = {(1, 2)};e.contact_details = True
    near = []
    monkeypatch.setattr(tools, 'contact_near', lambda env, pair, point, radius: near.append((pair, list(point), radius)) or point[0] > 0)
    r = e.joint_move(GOAL, .5, request_id='a', primitive='move_to', target_position=np.array([.5, .1, .9]))
    assert r['contact']['hint'] == executor.TARGET_TOUCH_HINT and 'contact=True' in r['contact']['hint']
    assert near == [((1, 2), [.5, .1, .9], tools.TARGET_TOUCH_RADIUS_M)]
    q[:] = 0;e.goals = np.zeros(7);e.sequence = 0
    r = e.joint_move(GOAL, .5, request_id='b', primitive='move_to', target_position=np.array([-.5, .1, .9]))
    assert r['reason'] == 'arm_contact' and 'hint' not in r['contact']  # touched something away from the target
    q[:] = 0;e.goals = np.zeros(7);e.sequence = 0;e.contact_details = False
    r = e.joint_move(GOAL, .5, request_id='c', primitive='move_to', target_position=np.array([.5, .1, .9]))
    assert 'contact' not in r  # switched off (every run created before 11-30): result unchanged


def test_move_to_passes_its_goal_for_the_hint(monkeypatch):
    from benchmarks.attention_harness.franka365 import executor
    seen = {}
    e = executor.FrankaExecutor.__new__(executor.FrankaExecutor)
    e.env = type('Env', (), dict(sim=type('Sim', (), dict(forward=lambda self: None))()))()
    e.check_live = lambda: None
    monkeypatch.setattr(tools, 'rotation_of', lambda q: np.eye(3))
    monkeypatch.setattr(tools, 'simple_ik', lambda env, ex, target, rot: dict(reachable=True, qpos=[0.] * 7,
                        minimum_joint_margin_rad=.1, joint_margin_limit_rad=.05, reason=None))
    e.joint_move = lambda goal, speed, **k: seen.update(k) or {}
    e.move_to([.4, .2, 1.], [0, 0, 0, 1], .5, request_id='r')
    assert list(seen['target_position']) == [.4, .2, 1.]


def test_contact_near_reads_the_pair_contact_points():
    C = lambda g1, g2, pos: type('C', (), dict(geom1=g1, geom2=g2, pos=np.array(pos)))()
    data = type('D', (), dict(contact=[C(3, 4, [0, 0, 0]), C(2, 1, [1., 0, 1.03])], ncon=2))()
    env = type('Env', (), dict(sim=type('S', (), dict(data=data))()))()
    assert tools.contact_near(env, (1, 2), [1., 0, 1.], .05)
    assert not tools.contact_near(env, (1, 2), [1., 0, 1.1], .05)
    assert not tools.contact_near(env, (1, 5), [1., 0, 1.], .05)
