"""11-25 motion speed (owner): Franka pauses end once the robot is still; the planner model is refreshed, not rebuilt,
when only the measured finger widths change. Bounds and checks are unchanged."""
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]


def test_refresh_locks_are_exactly_the_panda_finger_locks(monkeypatch):
    import curobo_v2.identity as identity
    monkeypatch.setattr(identity, '_service_context', ({'assets_root': '/tmp'}, ''), raising=False)
    monkeypatch.setitem(sys.modules, 'torch', types.ModuleType('torch'))
    from curobo_v2.service.curobo_service import planner_core
    from curobo_v2.robot_assets import FRANKA_CONFIG
    spec = yaml.safe_load((ROOT / FRANKA_CONFIG).read_text())
    assert planner_core.MEASURED_REFRESH_LOCKS == set(spec['robot_cfg']['kinematics']['lock_joints'])
    # OpenArm locks the other arm too, so its single-arm plans keep the value-keyed cache.
    openarm = (ROOT / 'scripts/attentionbench/openarm_fixed.template.yml').read_text()
    assert 'openarm_left_finger_joint1' in openarm and 'panda_finger_joint1' not in openarm


def test_fk_reader_names_every_joint_it_unlocks(monkeypatch, tmp_path):
    seen = {}
    module = types.ModuleType('curobo.kinematics')
    module.KinematicsCfg = NS(from_data_dict=lambda data, device_cfg: seen.setdefault('cfg', data))
    module.Kinematics = lambda cfg: cfg
    monkeypatch.setitem(sys.modules, 'curobo', types.ModuleType('curobo'))
    monkeypatch.setitem(sys.modules, 'curobo.kinematics', module)
    from curobo_v2.measured_kinematics import MeasuredKinematicsInputs
    from curobo_v2.robot_assets import FRANKA_CONFIG
    config = ROOT / FRANKA_CONFIG
    robot = yaml.safe_load(config.read_text())['robot_cfg']
    robot['kinematics']['urdf_path'] = str(config.parent / robot['kinematics']['urdf_path'])
    before = yaml.safe_load(yaml.safe_dump(robot))
    MeasuredKinematicsInputs(robot, None)
    space = seen['cfg']['kinematics']['cspace']
    assert space['joint_names'][-2:] == ['panda_finger_joint1', 'panda_finger_joint2']
    assert space['default_joint_position'][-2:] == [.04, .04]
    assert len(space['null_space_weight']) == len(space['cspace_distance_weight']) == 9
    assert seen['cfg']['kinematics']['lock_joints'] == {}
    assert robot == before  # the planner's own config is untouched


def test_receipt_limits_follow_arm_motion():
    from benchmarks.attention_harness.franka365.runner import FrankaRunnerV2
    long = FrankaRunnerV2.safety_limits(None, dict(arm_motion='long'))
    assert long['arm_delta_per_axis_m'] == .30 and long['base_translation_per_call_m'] == .60
    short = FrankaRunnerV2.safety_limits(None, {})
    assert short['arm_delta_per_axis_m'] == .05 and short['base_translation_per_call_m'] == .20


@pytest.mark.sim
@pytest.mark.parametrize('motion', ['long', 'short'])
def test_gripper_hold_ends_when_fingers_stop_only_for_long(tmp_path, motion):
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.scenes import sample_scenes
    from benchmarks.attention_harness.franka365.environment import create_env
    from benchmarks.attention_harness.franka365.world import snapshot
    from benchmarks.attention_harness.franka365.executor import FrankaExecutor
    from curobo_v2.trajectory import TrajectoryLedger
    from curobo_v2.robot_assets import FRANKA_CONFIG
    env = create_env(sample_scenes('OpenCabinet', 1)[0], camera_width=64, camera_height=48)
    try:
        config = ROOT / FRANKA_CONFIG
        spec = yaml.safe_load(config.read_text())
        spec['robot_cfg']['kinematics']['urdf_path'] = str(config.parent / spec['robot_cfg']['kinematics']['urdf_path'])
        arm = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
        planner = NS(state=lambda: np.asarray(env.sim.data.qpos[arm]), names=list(names.CUROBO_ARM_JOINTS),
                     execution_settings=None, spec=spec, ledger=TrajectoryLedger(), prepared=set(),
                     world_snapshot=lambda: snapshot(env), client=NS(attest=lambda: None))
        executor = FrankaExecutor(env, planner, evidence=tmp_path, deadline=time.monotonic() + 60,
                                  cancel_check=lambda: False, arm_motion=motion)
        try:
            opened = executor.gripper_move_to(.08, request_id='open')
            closed = executor.gripper_move_to(0., request_id='close')
        finally:
            executor.close()
        assert executor.gripper_width() < .005
        steps = [r['sequence'] - r['start_sequence'] for r in (opened, closed)]
        if motion == 'short':
            assert steps == [40, 40]  # 10 ramp + the fixed 30-step hold, as before
        else:
            assert all(20 <= n < 40 for n in steps), steps  # 10 ramp + at least 10 hold, ends once still
    finally:
        env.close()
