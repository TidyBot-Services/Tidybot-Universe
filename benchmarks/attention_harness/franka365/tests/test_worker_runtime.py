"""Digest-bound scene loading, recording identity and read-only probe tests."""
import hashlib
import json
from types import SimpleNamespace as NS

import pytest

from benchmarks.attention_harness.franka365 import worker
from benchmarks.attention_harness.franka365.tests.test_robot_layer import fake_robot


def test_scene_ref_is_verified_and_inline_scene_stays_supported(tmp_path):
    record = dict(instruction='Open the cabinet.', robots='PandaOmron', model_xml='<mujoco/>')
    assert worker.load_scene({'scene': record}) is record
    path = tmp_path/'scene.json'; path.write_text(json.dumps(record))
    config = {'scene_ref': dict(uri=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())}
    assert worker.load_scene(config) == record
    path.write_text(json.dumps(dict(record, instruction='Changed.')))
    with pytest.raises(ValueError, match='sha256 mismatch'):
        worker.load_scene(dict(config, scene=record))
    with pytest.raises(ValueError, match='Invalid Franka scene_ref'):
        worker.load_scene({'scene_ref': {'uri': str(path)}})


def test_recording_context_defaults_and_runner_identity(tmp_path):
    default = worker.recording_context(tmp_path, {})
    assert (default['run_id'],default['attempt_id'],default['camera_name'],default['frame_stride']) == (
        'run:franka-robot','attempt:robot:0','robot0_agentview_center',4)
    context = dict(run_id='run:real', attempt_id='attempt:real:3', camera_name='robot0_eye_in_hand',
                   frame_stride=2, started_monotonic=123., origin='native_pipe://owned-franka365-v2')
    (tmp_path/'recording_context.json').write_text(json.dumps(context))
    assert worker.recording_context(tmp_path, {'run_id':'wrong'}) == context
    for field, value in [('frame_stride',0),('frame_stride',True),('frame_stride',9),('camera_name','private')]:
        (tmp_path/'recording_context.json').write_text(json.dumps(dict(context, **{field:value})))
        with pytest.raises(ValueError): worker.recording_context(tmp_path, {})


def test_probe_observe_is_public_reset_scene_and_agent_only():
    from openarm365_dev_v2.perception_boundary import public_probe_reply, public_observation
    env, executor = fake_robot()
    executor.physics_steps = 0
    env.sim.data.time = 0.
    request = dict(request_id='probe', group='owner', operation='agent_probe', args=[],
                   kwargs=dict(op='observe',payload={}))
    raw = worker.dispatch(env, executor, request, 'episode', agent_mode=True, instruction='Open the cabinet.')
    public = public_probe_reply('observe',raw)
    assert public['state_basis'] == 'reset_scene' and public['physics_steps'] == 0
    assert public['instruction_source'] == 'scene' and public['instruction'] == 'Open the cabinet.'
    assert set(public['observation']) == {'robot0_joint_pos','robot0_eef_pos','robot0_eef_quat',
                                           'robot0_gripper_qpos','gripper_width','base_pose'}
    obs = worker.observe(env, executor, 'episode')
    obs['robot']['object_pos']=[1,2,3]
    assert 'object_pos' not in public_observation(obs)['robot']
    with pytest.raises(ValueError): worker.dispatch(env,executor,request,'episode')
    executor.sequence = 1
    with pytest.raises(ValueError,match='must_be_reset'):
        worker.dispatch(env,executor,request,'episode',agent_mode=True,instruction='Open it.')


def test_probe_rejects_planning_unknown_payload_and_mutation():
    from benchmarks.attention_harness.franka365.agent_probe import validate, probe
    for op, payload in [('ik_check',{}),('plan_dry_run',{}),('observe',{'hidden':1}),('observe',[])]:
        with pytest.raises(ValueError): validate(op,payload)
    env, executor = fake_robot(); executor.physics_steps=0; env.sim.data.time=0.
    def mutate():
        env.sim.data.qpos[0] += .1
        return dict(robot={},instruction='Open it.')
    with pytest.raises(RuntimeError,match='probe_mutated_scene'):
        probe(env,executor,mutate,op='observe',payload={})


def test_native_state_projection_preserves_franka_step_and_proprioception():
    from openarm365_dev_v2.perception_boundary import public_state
    row = dict(request_id='move',physics_step=42,qpos=[0.]*7,base_qpos=[0.]*3,
               gripper_qpos=[.02,-.02], object_pos=[99.]*3, contact_geometry='private')
    assert public_state(row) == {k:v for k,v in row.items() if k not in ('object_pos','contact_geometry')}


def test_executor_control_step_writes_public_telemetry_shape():
    from benchmarks.attention_harness.franka365.executor import FrankaExecutor
    from openarm365_dev_v2.perception_boundary import public_state
    env, _ = fake_robot()
    env.step = lambda action: None
    executor = FrankaExecutor.__new__(FrankaExecutor)
    executor.env=env; executor.sequence=2; executor.physics_steps=42
    executor.active_request_id='move'; executor.finger_addresses=[0,1]
    executor.planner=NS(state=lambda: env.sim.data.qpos)
    executor.check_live=lambda: None; executor.action=lambda: []
    executor.base_state=lambda: env.sim.data.qpos
    executor.frame_callback=None
    rows=[]; executor.log=lambda name,row: rows.append((name,row))
    executor.control_step()
    name, row=rows[0]
    assert name=='native-physics.jsonl' and row['sequence']==3
    assert public_state(row)==dict(request_id='move',physics_step=42,qpos=[.03,-.03],
                                   base_qpos=[.03,-.03],gripper_qpos=[.03,-.03])


def test_franka_public_values_reject_nonfinite_or_wrong_shapes():
    from benchmarks.attention_harness.franka365.perception_boundary import robot_values
    for value in [dict(robot0_joint_pos=[0.]*6),dict(gripper_width=float('nan')),
                  dict(base_pose=dict(position=[0.,0.,0.],quaternion_xyzw=[0.,0.,float('inf'),1.]))]:
        with pytest.raises(ValueError): robot_values(value)
