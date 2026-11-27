"""11-27 (owner: "按照你的推荐来"): five Franka checks no longer end the practice.

RoboCasa/robosuite, ManiSkill, BEHAVIOR, Isaac Lab (by default), ASPIRE, CaP-X and ENPIRE end none of their episodes on
these; ASPIRE/CaP-X return a status, a real Franka recovers from a joint-limit reflex.
1 arm sway while the base moves: not checked (was 4 mrad, fatal)
2 base not settled in time: stopped / base_not_settled
3 base more than 5 mm / 5 mrad from its target: stopped / endpoint_not_reached
4 joint past its position range: stopped / joint_limit after the arm is driven back inside and re-checked
5 two objects between the pads at close: the hand holds the one nearest the grip point"""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import executor as ex_mod
from benchmarks.attention_harness.franka365.executor import FrankaExecutor, MeasuredJointLimitExceeded


def monitored(q, goals=np.zeros(7), base_moving=False, recovering=False):
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.env = NS(sim=NS(data=NS(qvel=np.zeros(20), qpos={0: 0.}), model=NS(get_joint_qvel_addr=lambda n: 0)))
    e.planner = NS(state=lambda: np.asarray(q, float), names=[f'j{i}' for i in range(7)])
    e.planner_attachment = lambda: None
    e.limits = np.array([[-1., 1.]] * 7);e.max_speed = {f'j{i}': 2. for i in range(7)}
    e.recovering, e.base_moving, e.goals = recovering, base_moving, np.asarray(goals, float)
    return e


def test_1_arm_sway_while_the_base_moves_is_no_failure():
    monitored(np.full(7, .02), base_moving=True).monitor()  # 20 mrad off its goal; 4 mrad used to raise


def test_4_a_joint_past_its_range_raises_the_recoverable_kind_and_not_while_recovering():
    q = np.zeros(7);q[3] = 1.02
    with pytest.raises(MeasuredJointLimitExceeded, match='joint limits'):monitored(q).monitor()
    monitored(q, recovering=True).monitor()
    bad = np.zeros(7);bad[0] = np.nan
    with pytest.raises(RuntimeError) as info:monitored(bad).monitor()
    assert type(info.value) is RuntimeError  # a non-finite state still ends the practice


def motion_executor():
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.failed = e.moving = e.recovering = False;e.sequence = 3;e.base_command = np.zeros(3)
    e.check_live = lambda: None;e.epoch = 'x';e.logged = []
    e.log = lambda name, value: e.logged.append(value['event'])
    e.planner = NS(ledger=NS(invalidate=lambda reason: None))
    return e


def test_4_a_joint_limit_returns_stopped_after_a_good_recovery():
    e = motion_executor();e.recover = lambda: (setattr(e, 'failed', False), True)[1]
    def press():raise MeasuredJointLimitExceeded('Measured Panda joint limits or velocity exceeded')
    assert e._motion(press) == dict(ok=False, rejected=False, status='stopped', reason='joint_limit')
    assert e.failed is False and e.logged == ['native_failure', 'joint_limit_stopped']
    e = motion_executor();e.recover = lambda: False
    with pytest.raises(MeasuredJointLimitExceeded):e._motion(press)
    assert e.failed is True


def test_4_recovery_drives_a_joint_back_inside_its_range():
    e = FrankaExecutor.__new__(FrankaExecutor)
    q = np.zeros(7);q[2] = 1.03
    state = {'q': q.copy()}
    e.limits = np.array([[-1., 1.]] * 7);e.max_speed = {f'j{i}': 2. for i in range(7)}
    e.planner = NS(state=lambda: state['q'].copy(), names=[f'j{i}' for i in range(7)], prepared=set(),
                   ledger=NS(invalidate=lambda reason: None))
    def step():state['q'] = state['q'] + .5 * (e.goals - state['q'])  # a servo closing on its goal
    e.control_step = step;e.arm_velocity = lambda: np.zeros(7);e.planner_attachment = lambda: None
    e.log = lambda name, value: None;e.sequence = 0
    assert e.recover() is True
    assert 1. - 2 * ex_mod.RECOVERY_LIMIT_MARGIN_RAD < state['q'][2] <= 1.  # driven back just inside, not further


def test_5_two_objects_between_the_pads_hold_the_nearest(monkeypatch):
    import openarm365_dev.attachment as att
    from benchmarks.attention_harness.franka365 import world
    poses = {7: [.10, 0, 0], 9: [.01, 0, 0]}  # 9 sits at the grip point, 7 (the outer bowl) 10 cm away
    def pose(env, bid):
        m = np.eye(4);m[:3, 3] = poses[bid];return m
    monkeypatch.setattr(att, 'bilateral_contacts', lambda env, finger_geoms: dict(right={7, 9}))
    monkeypatch.setattr(att, 'object_pose', pose)
    monkeypatch.setattr(world, 'movable_object_roots', lambda env: {'bowl1': 7, 'bowl2': 9})
    monkeypatch.setattr(ex_mod, 'tcp_pose', lambda env: np.eye(4))
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.env = NS(sim=NS(model=NS(body_id2name=lambda b: {7: 'bowl1', 9: 'bowl2'}[b])));e.sequence = 1;e.logged = []
    e.log = lambda name, value: e.logged.append(value)
    e.register_grasp()
    assert e.held == dict(holder='right', target_id=9)
    assert e.logged[-1]['event'] == 'ambiguous_grasp_resolved' and e.logged[-1]['touched'] == ['bowl1']


def test_docs_27f_name_the_new_stops_and_27e_is_unchanged():
    from benchmarks.attention_harness.franka365 import sdk
    from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION
    from benchmarks.attention_harness.dev_capability_switches import default
    assert SDK_DOCS_REVISION == '2026-11-27f'
    base = dict(embodiment='franka', sdk_call_limit=80, horizon=2400, attempt_wall_seconds=480, arm_motion='long',
                dev_capabilities=default('franka'))
    f = sdk.prompt(dict(base, sdk_docs_revision='2026-11-27f'))
    e = sdk.prompt(dict(base, sdk_docs_revision='2026-11-27e'))
    assert sdk.MOTION_STOPS_TEXT_F in f and sdk.MOTION_ABORTED_20261127F in f and 'still ends the practice' not in f
    assert sdk.MOTION_STOPS_TEXT_F not in e and 'a joint-limit breach still ends the practice' in e


def test_the_rules_are_gone_from_the_code():
    import inspect
    src = inspect.getsource(FrankaExecutor)
    for gone in ('Arm drift during base motion', 'Omron base failed to settle',
                 'Base tracking exceeds 5mm/5mrad endpoint bound', 'Ambiguous Panda bilateral grasp'):
        assert gone not in src


@pytest.mark.sim
@pytest.mark.parametrize('how', ['never_settles', 'cannot_reach'])
def test_real_scene_a_base_that_stops_short_returns_stopped_and_the_next_move_works(tmp_path, monkeypatch, how):
    """Real kitchen. On main both end the practice ('Omron base failed to settle' / 'Base tracking exceeds 5mm')."""
    from benchmarks.attention_harness.franka365.tests.test_franka_limits import sim_executor
    env, e = sim_executor(tmp_path)
    try:
        if how == 'never_settles':
            monkeypatch.setattr(ex_mod, 'base_is_stationary', lambda *a, **k: False)
        else:
            scale = e.base_velocity_scale;e.base_velocity_scale = scale * 50  # the base creeps: 2 % of its speed
        r = e.base_move(-.05, 0., 0., request_id='short')
        assert (r['ok'], r['status'], r['reason']) == (False, 'stopped',
                                                       'base_not_settled' if how == 'never_settles' else 'endpoint_not_reached')
        assert e.failed is False
        monkeypatch.undo()
        if how == 'cannot_reach':e.base_velocity_scale = scale
        r = e.base_move(-.03, 0., 0., request_id='next')
        assert r.get('status') == 'completed' and 'ok' not in r  # a plain completion (public result {ok: true})
    finally:
        e.close();env.close()
