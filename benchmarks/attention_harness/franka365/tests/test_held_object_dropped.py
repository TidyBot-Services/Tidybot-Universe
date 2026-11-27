"""11-27 (owner): a held object counts as dropped only after a whole control step (50 ms) without two-finger contact,
and a drop returns {"status": "dropped"} to the program instead of ending the practice.

On 11-26 ~103 of 129 "contact lost" kills had the object still in the hand: a grazing finger read zero force on one
2 ms substep. Unit part: fake contacts and sim clock through the real planner_attachment / _motion code."""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import executor as ex_mod
from benchmarks.attention_harness.franka365.executor import FrankaExecutor, HeldObjectDropped


def executor(monkeypatch, contact_script):
    """contact_script(time) -> True when both fingers touch the held object at that sim time."""
    e = FrankaExecutor.__new__(FrankaExecutor)
    clock = NS(time=0.)
    e.env = NS(sim=NS(data=clock), control_timestep=.05)
    e.held = dict(holder='right', target_id=7);e.held_transform = np.eye(4);e.held_missing_since = None
    e.execution_settings = None
    import openarm365_dev.attachment as att
    monkeypatch.setattr(att, 'bilateral_contacts', lambda env, finger_geoms: dict(right={7} if contact_script(clock.time) else set()))
    monkeypatch.setattr(att, 'object_pose', lambda env, bid: np.eye(4))
    monkeypatch.setattr(ex_mod, 'tcp_pose', lambda env: np.eye(4))
    import curobo_v2.attachment as catt
    monkeypatch.setattr(catt, 'effective_held_envelope', lambda settings: (.010, .10))
    return e, clock


def run(e, clock, seconds, dt=.002):
    for _ in range(round(seconds / dt)):
        clock.time = round(clock.time + dt, 6)
        e.planner_attachment()


def test_a_few_substeps_without_contact_are_not_a_drop(monkeypatch):
    # contact flickers off for 20 ms at a time (the 11-26 pattern): never 50 ms in a row
    e, clock = executor(monkeypatch, lambda t: (t * 1000) % 60 >= 20)
    run(e, clock, 1.0)
    assert e.held is not None


def test_fifty_ms_without_contact_is_a_drop(monkeypatch):
    e, clock = executor(monkeypatch, lambda t: t < .1)
    with pytest.raises(HeldObjectDropped):
        run(e, clock, 1.0)
    assert .148 <= clock.time <= .152  # contact gone at 0.1 s, drop declared one control step later


def test_contact_coming_back_resets_the_count(monkeypatch):
    e, clock = executor(monkeypatch, lambda t: not (.1 <= t < .14 or .15 <= t < .19))
    run(e, clock, 0.5)
    assert e.held_missing_since is None


def test_a_drop_in_a_motion_returns_dropped_and_the_practice_goes_on(monkeypatch):
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.failed = e.moving = e.recovering = False;e.sequence = 3;e.base_command = np.zeros(3)
    e.held = dict(holder='right', target_id=7);e.held_transform = np.eye(4);e.held_missing_since = .1
    e.check_live = lambda: None;e.epoch = 'x';e.logged = []
    e.log = lambda name, value: e.logged.append(value['event'])
    e.planner = NS(ledger=NS(invalidate=lambda reason: None))
    e.recover = lambda: (setattr(e, 'failed', False), True)[1]
    def carry():raise HeldObjectDropped('lost')
    assert e._motion(carry) == dict(ok=False, rejected=False, status='dropped', reason='held_object_lost')
    assert e.held is None and e.failed is False and e.logged == ['native_failure', 'held_object_dropped']


def test_a_drop_whose_recovery_fails_still_fails_the_practice(monkeypatch):
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.failed = e.moving = e.recovering = False;e.sequence = 3;e.base_command = np.zeros(3)
    e.held = dict(holder='right', target_id=7);e.held_transform = np.eye(4);e.held_missing_since = .1
    e.check_live = lambda: None;e.epoch = 'x';e.log = lambda name, value: None
    e.planner = NS(ledger=NS(invalidate=lambda reason: None))
    e.recover = lambda: False
    def carry():raise HeldObjectDropped('lost')
    with pytest.raises(HeldObjectDropped):e._motion(carry)
    assert e.failed is True


def test_a_shift_in_the_hand_is_no_failure(monkeypatch):
    # 11-27 (owner: "我同意"): the held-object envelope is gone (test_held_slip); a shifted object stays held
    e, clock = executor(monkeypatch, lambda t: True)
    moved = np.eye(4);moved[0, 3] = .011
    import openarm365_dev.attachment as att
    monkeypatch.setattr(att, 'object_pose', lambda env, bid: moved)
    run(e, clock, .002)
    assert e.held is not None and e.held_shift[0] == pytest.approx(.011)


@pytest.mark.sim
def test_real_scene_a_lost_object_returns_dropped_and_the_next_move_works(tmp_path):
    import time
    from pathlib import Path
    import yaml
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.scenes import sample_scenes
    from benchmarks.attention_harness.franka365.environment import create_env, tcp_pose
    from benchmarks.attention_harness.franka365.world import snapshot
    from curobo_v2.trajectory import TrajectoryLedger
    from curobo_v2.robot_assets import FRANKA_CONFIG
    root = Path(__file__).resolve().parents[4]
    env = create_env(sample_scenes('PickPlaceCounterToStove', 1)[0], camera_width=64, camera_height=48)
    try:
        config = root / FRANKA_CONFIG
        spec = yaml.safe_load(config.read_text())
        spec['robot_cfg']['kinematics']['urdf_path'] = str(config.parent / spec['robot_cfg']['kinematics']['urdf_path'])
        arm = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
        planner = NS(state=lambda: np.asarray(env.sim.data.qpos[arm]), names=list(names.CUROBO_ARM_JOINTS), addresses=arm,
                     execution_settings=None, spec=spec, ledger=TrajectoryLedger(), prepared=set(),
                     world_snapshot=lambda: snapshot(env), client=NS(attest=lambda: None))
        e = FrankaExecutor(env, planner, evidence=tmp_path, deadline=time.monotonic() + 300,
                           cancel_check=lambda: False, arm_motion='long', no_curobo=True)
        try:
            # Pretend the hand holds the task object although the fingers are nowhere near it: contact is absent from
            # the first substep, so the move must stop one control step in and say "dropped".
            obj = next(iter(env.obj_body_id.values()))
            e.held = dict(holder='right', target_id=obj)
            from openarm365_dev.attachment import object_pose
            e.held_transform = np.linalg.inv(tcp_pose(env)) @ object_pose(env, obj)
            home = tcp_pose(env)[:3, 3]
            start = e.sequence
            result = e.move_to((home + [0, 0, .05]).tolist(), None, .5, request_id='carry')
            assert result['status'] == 'dropped' and result['ok'] is False and e.held is None
            assert e.sequence - start <= 4  # stopped about one control step after contact went missing
            after = e.move_to((home + [0, 0, .03]).tolist(), None, .5, request_id='next')
            assert after['status'] in ('reached', 'stopped')  # the practice goes on
        finally:
            e.close()
    finally:
        env.close()
