"""Offline capability, coordinate, RPC and observation contracts; one sim build."""
import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from benchmarks.attention_harness.franka365 import names
from benchmarks.attention_harness.franka365.base_motion import base_joint_delta
from benchmarks.attention_harness.franka365.sdk import OPERATIONS, SDK, SDK_PROMPT
from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy
from benchmarks.attention_harness.franka365.agent_sdk import build_sdk
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError


def test_sdk_table_prompt_and_validator():
    assert set(OPERATIONS) == {'sensors', 'arm', 'gripper', 'base', 'yolo'}
    assert set(SDK['operations']) == set(OPERATIONS)
    assert SDK['arm_dof'] == 7
    for group, ops in OPERATIONS.items():
        for op in ops:
            validate_generated_policy(f'from robot_sdk import {group}\n{group}.{op}()')
    for code in ('from robot_sdk import left_arm', 'from robot_sdk import bimanual',
                 'from robot_sdk import arm\narm.set_qpos([])', 'import os'):
        with pytest.raises(GeneratedPolicyError):
            validate_generated_policy(code)
    for camera in SDK['cameras']:
        assert camera in SDK_PROMPT
    assert 'xyzw' in SDK_PROMPT and '0..0.04' in SDK_PROMPT
    assert 'left_arm' not in SDK_PROMPT and 'right_arm' not in SDK_PROMPT


def test_sdk_event_shapes():
    events = []
    class Owner:
        value = None
        def rpc(self, *request):
            self.request = request
            if isinstance(self.value, Exception):
                raise self.value
            return self.value
    owner = Owner()
    sdk = build_sdk(owner, events.append)
    assert sdk.arm.move_joints([0.] * 7) == dict(ok=True, rejected=False)
    assert events[-1]['status'] == 'completed'
    assert owner.request == ('arm', 'move_joints', ([0.] * 7,), {})
    owner.value = dict(ok=False, rejected=True, reason='ik_failed', diagnostics={})
    value = sdk.arm.move_delta(dz=.01)
    assert value['rejected'] and value['reason'] == 'ik_failed'
    assert value['diagnostics']['diagnostics_complete'] is False
    assert events[-1]['status'] == 'rejected'
    owner.value = RuntimeError('OutcomeUnknown')
    with pytest.raises(RuntimeError):
        sdk.gripper.open()
    assert events[-1]['error'] == dict(type='RuntimeError', message='OutcomeUnknown')


def test_name_binding_and_measured_finger_signs():
    assert list(names.JOINT_NAMES[n] for n in names.ARM_JOINTS) == list(names.CUROBO_ARM_JOINTS)
    assert len(names.ARM_JOINTS) == len(set(names.ARM_JOINTS)) == 7
    assert names.JOINT_SIGNS['gripper0_right_finger_joint1'] == 1
    assert names.JOINT_SIGNS['gripper0_right_finger_joint2'] == -1
    assert names.GRIP_SITE == 'gripper0_right_grip_site'


@pytest.mark.parametrize('yaw,turn', [(0., .1), (1.2, -.3), (-2., .2)])
def test_base_origin_displacement_accounts_for_yaw_pivot(yaw, turn):
    initial = np.array([0., 0., .6])
    before = np.array([.5, -.1, .6 + yaw])
    delta = np.array([.05, -.02, turn])
    dq = base_joint_delta(delta, before, initial)
    r0 = Rotation.from_euler('z', yaw).as_matrix()
    r1 = Rotation.from_euler('z', yaw + turn).as_matrix()
    pivot = np.asarray(names.BASE_YAW_PIVOT_XYZ)
    # MuJoCo body-origin position: slide + pivot - rotated(pivot).
    p0 = np.r_[before[:2], 0.] + pivot - r0 @ pivot
    p1 = np.r_[(before + dq)[:2], 0.] + pivot - r1 @ pivot
    np.testing.assert_allclose(p1 - p0, r0 @ [delta[0], delta[1], 0.], atol=1e-12)
    pure_yaw = base_joint_delta([0., 0., turn], before, initial)
    assert np.linalg.norm(pure_yaw[:2]) > .01


def fake_robot():
    class Model:
        def site_name2id(self, name):
            assert name == names.GRIP_SITE
            return 0
        def body_name2id(self, name):
            assert name == names.MOBILE_BASE_BODY
            return 0
    data = NS(site_xpos=np.array([[1., 2., 3.]]), site_xmat=np.eye(3)[None],
              body_xpos=np.array([[.1, .2, .3]]), body_xmat=np.eye(3)[None], qpos=np.array([.03, -.03]))
    env = NS(sim=NS(model=Model(), data=data, forward=lambda: None))
    executor = NS(planner=NS(state=lambda: np.arange(7, dtype=float)), finger_addresses=[0, 1],
                  gripper_width=lambda: .06, sequence=0)
    return env, executor


def test_observation_shape_and_upstream_success_only():
    from benchmarks.attention_harness.franka365.worker import observe, native_evaluation
    env, executor = fake_robot()
    result = observe(env, executor, 'episode')
    assert result['episode_id'] == 'episode' and result['sequence'] == 0
    robot = result['robot']
    assert len(robot['robot0_joint_pos']) == 7
    assert robot['robot0_eef_pos'] == [1., 2., 3.]
    assert robot['robot0_eef_quat'] == [0., 0., 0., 1.]
    assert robot['robot0_gripper_qpos'] == [.03, -.03]
    assert robot['gripper_width'] == .06
    assert set(robot['base_pose']) == {'position', 'quaternion_xyzw'}
    env._attentionbench_success = lambda: True
    env._check_success = lambda: False
    assert native_evaluation(env) == dict(evaluated=True, native_success=False)
    json.dumps(result, allow_nan=False)


def test_planner_binding_and_world_pose_request_without_cuda(tmp_path):
    from benchmarks.attention_harness.franka365.planner import FrankaPlanner
    planner = object.__new__(FrankaPlanner)
    planner.env = NS(sim=NS(forward=lambda: None, model=NS(site_name2id=lambda name: 0, body_name2id=lambda name: {'mobilebase0_base': 0, 'robot0_link0': 1}[name]),
                            data=NS(site_xpos=np.zeros((1,3)), site_xmat=np.eye(3).reshape(1,9), body_xpos=np.array([[2., 0., 0.], [2., 0., .7]]),
                                    body_xmat=np.array([np.eye(3), np.eye(3)]))))
    planner.names = list(names.CUROBO_ARM_JOINTS)
    planner.select_contact_target = lambda position: None
    planner.plan = lambda path, extra, active, epoch, **kwargs: (path, extra, active, epoch)
    path, body, active, epoch = planner.plan_pose([2.4, 0., 1.], np.eye(3), epoch='test')
    assert path == '/plan/ik_path' and active == list(names.CUROBO_ARM_JOINTS) and epoch == 'test'
    np.testing.assert_allclose(body['targets'][names.TOOL_FRAME]['position'], [.4, 0., .3])
    assert body['targets'][names.TOOL_FRAME]['quaternion_wxyz'] == [1., 0., 0., 0.]
    assert planner.plan_joints([0.] * 7, epoch='test')[0] == '/plan/joint'


def test_asset_closure_is_frozen_and_rejects_external_config():
    from curobo_v2.robot_assets import robot_manifest, FRANKA_CONFIG
    root = Path(__file__).resolve().parents[4]
    manifest = robot_manifest(root, FRANKA_CONFIG)
    assert FRANKA_CONFIG in manifest
    assert any(name.endswith('franka_panda_omron.urdf') for name in manifest)
    assert any('/meshes/collision/' in name for name in manifest)
    assert any('/meshes/visual/' in name for name in manifest)
    assert all(len(digest) == 64 for digest in manifest.values())
    with pytest.raises(ValueError):
        robot_manifest(root, '/tmp/arbitrary.yml')


@pytest.mark.sim
def test_scene_joint_controller_observation_and_base_geometry(tmp_path):
    from benchmarks.attention_harness.franka365.scenes import sample_scenes
    from benchmarks.attention_harness.franka365.environment import create_env, mount_pose, CAMERAS
    from benchmarks.attention_harness.franka365.world import snapshot, robot_geom_ids
    from benchmarks.attention_harness.franka365.sensors import camera_frame
    record = sample_scenes('OpenCabinet', 1)[0]
    env = create_env(record, camera_width=64, camera_height=48)
    try:
        controller = env.robots[0].composite_controller.part_controllers
        assert controller['right'].input_type == controller['torso'].input_type == 'absolute'
        assert type(controller['right']).__name__ == 'JointPositionController'
        assert type(controller['base']).__name__ == 'LegacyMobileBaseJointVelocityController'
        assert set(CAMERAS) <= set(env.sim.model.camera_names)
        np.testing.assert_allclose(env.sim.get_state().flatten(), record['initial_state'], atol=0., rtol=0.)
        np.testing.assert_allclose(mount_pose(env), names.body_pose(env.sim, names.ARM_MOUNT_BODY))
        world = snapshot(env)
        robot_ids = robot_geom_ids(env.sim.model)
        assert {row['geom_id'] for row in world['excluded_robot_geoms']} == robot_ids
        assert not robot_ids & {row['geom_id'] for row in world['inventory']}
        # Probe kinematics on a copied native data object, never executing an
        # unplanned arm target or advancing the live environment.
        import mujoco
        data = mujoco.MjData(env.sim.model._model)
        data.qpos[:] = env.sim.data.qpos
        mujoco.mj_forward(env.sim.model._model, data)
        bid = env.sim.model.body_name2id(names.MOBILE_BASE_BODY)
        r0, p0 = data.xmat[bid].reshape(3, 3).copy(), data.xpos[bid].copy()
        addresses = [env.sim.model.get_joint_qpos_addr(n) for n in names.BASE_JOINTS]
        before = data.qpos[addresses].copy()
        data.qpos[addresses] += base_joint_delta([.05, 0., .1], before, before)
        mujoco.mj_forward(env.sim.model._model, data)
        np.testing.assert_allclose(data.xpos[bid] - p0, r0 @ [.05, 0., 0.], atol=1e-7)
        assert camera_frame(env, CAMERAS[2])['encoding'] == 'png'
        # No planner substitute is used for arm motion. This state-only test
        # double lets us exercise the real hold/gripper/base controllers offline.
        import yaml
        import time
        from curobo_v2.trajectory import TrajectoryLedger
        from curobo_v2.robot_assets import FRANKA_CONFIG
        from benchmarks.attention_harness.franka365.executor import FrankaExecutor
        root = Path(__file__).resolve().parents[4]
        config = root / FRANKA_CONFIG
        spec = yaml.safe_load(config.read_text())
        spec['robot_cfg']['kinematics']['urdf_path'] = str(config.parent / spec['robot_cfg']['kinematics']['urdf_path'])
        arm_addresses = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
        planner = NS(state=lambda: np.asarray(env.sim.data.qpos[arm_addresses]),
                     names=list(names.CUROBO_ARM_JOINTS), execution_settings=None, spec=spec,
                     ledger=TrajectoryLedger(), prepared=set(), world_snapshot=lambda: snapshot(env),
                     client=NS(attest=lambda: None))
        executor = FrankaExecutor(env, planner, evidence=tmp_path, deadline=time.monotonic()+60,
                                  cancel_check=lambda: False)
        try:
            result = executor.gripper_move_to(.08, request_id='offline-open')
            assert result['status'] == 'completed'
            assert executor.gripper_width() > .075
            result = executor.gripper_move_to(0., request_id='offline-close')
            assert result['status'] == 'completed'
            assert executor.gripper_width() < .005
            from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
            state = env.sim.get_state().flatten().copy()
            sequence = executor.sequence
            with pytest.raises(RecoverablePlanRejection, match='base_path_rejected'):
                executor.base_move(.05, 0., .1, request_id='offline-blocked-base')
            np.testing.assert_array_equal(env.sim.get_state().flatten(), state)
            assert executor.sequence == sequence and not executor.failed
            result = executor.base_move(-.05, 0., .1, request_id='offline-base')
            assert result['status'] == 'completed'
            assert np.linalg.norm(result['base_error'][:2]) <= .005
            assert abs(result['base_error'][2]) <= .005
        finally:
            executor.close()
    finally:
        env.close()


def test_pipe_receipt_replay_and_conflicting_request_id(tmp_path, monkeypatch):
    import io
    import threading
    import time
    from benchmarks.attention_harness.franka365 import worker
    env, executor = fake_robot()
    env.sim.get_state = lambda: NS(flatten=lambda: np.zeros(2))
    executor.execution_settings = None
    env._check_success = lambda: False
    monkeypatch.setattr(worker.select, 'select', lambda streams, *rest: (streams, [], []))
    request = dict(request_id='one', group='sensors', operation='get_observation', args=[], kwargs={})
    stop = dict(request_id='stop', group='owner', operation='stop', args=[], kwargs={})
    stream = io.StringIO('\n'.join(json.dumps(r) for r in (request, request, stop)) + '\n')
    sent = []
    worker.serve_requests(stream, sent.append, env, executor, 'episode', tmp_path,
                          threading.Event(), time.monotonic()+5, lambda *a, **kw: None)
    assert len(sent) == 2 and sent[0] == sent[1]
    assert sent[0]['kind'] == 'response' and sent[0]['ok'] is True
    assert sent[0]['sequence'] == sent[0]['start_sequence'] == 0
    assert len((tmp_path / 'rpc-receipts.jsonl').read_text().splitlines()) == 1
    changed = dict(request, operation='get_joint_positions')
    stream = io.StringIO('\n'.join(json.dumps(r) for r in (request, changed)) + '\n')
    with pytest.raises(RuntimeError, match='different payload'):
        worker.serve_requests(stream, lambda _: None, env, executor, 'episode', tmp_path,
                              threading.Event(), time.monotonic()+5, lambda *a, **kw: None)


def test_smoke_fails_nonzero_and_keeps_json_on_exception(tmp_path, monkeypatch, capsys):
    import sys
    from benchmarks.attention_harness.franka365 import smoke_robot, planner
    monkeypatch.setitem(sys.modules, 'benchmarks.attention_harness.franka365.scenes',
                        NS(sample_scenes=lambda *a, **kw: []))
    def fail(*args, **kwargs):
        raise RuntimeError('deliberate smoke startup failure')
    monkeypatch.setattr(planner, 'deployment', fail)
    output = tmp_path / 'smoke'
    assert smoke_robot.main(['--out', str(output)]) == 1
    summary = json.loads((output / 'summary.json').read_text())
    assert summary['status'] == 'failed'
    assert summary['error'] == 'RuntimeError: deliberate smoke startup failure'
    assert json.loads(capsys.readouterr().out) == summary


def test_finger_lock_snaps_only_tiny_overshoot():
    from benchmarks.attention_harness.franka365.planner import FrankaPlanner
    snap = FrankaPlanner.finger_lock
    assert snap(0.04000268) == 0.04 and snap(-2e-6) == 0.0 and snap(0.02) == 0.02
    assert snap(0.0415) == 0.0415 and snap(-0.002) == -0.002  # real violations still reach the service check
