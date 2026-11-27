"""Offline planner parity: real request builders and geometry, no service or sim."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import names, world as fw
from benchmarks.attention_harness.franka365.planner import FrankaPlanner
from benchmarks.attention_harness.franka365.executor import FrankaExecutor
from benchmarks.attention_harness.franka365.selection import normalize
from openarm365_dev import attachment as shared_attachment
from curobo_v2.attachment import SingleArmAttachment
from curobo_v2.trajectory import TrajectoryLedger


@pytest.fixture
def kitchen(monkeypatch):
    """Robot, two independent objects, counter and an articulated fixture."""
    class Model:
        ngeom = 6
        nbody = 6
        geom_contype = geom_conaffinity = np.ones(6, int)
        geom_bodyid = np.array([1, 2, 3, 4, 5, 1])
        geom_type = np.full(6, 6)
        geom_size = np.full((6, 3), .008)
        body_parentid = np.array([0, 0, 0, 0, 0, 0])
        body_jntadr = np.array([0, 0, 0, 1, 2, 2])
        body_jntnum = np.array([0, 0, 1, 1, 0, 1])
        jnt_type = np.array([0, 0, 3])
        _model = object()
        def body_name2id(self, name):
            return 1 if name in (names.MODEL_ROOT_BODY, names.MOBILE_BASE_BODY, names.ARM_MOUNT_BODY, *names.LINK_NAMES) else -1
        def body_id2name(self, bid):
            return ['world', 'robot', 'apple', 'mug', 'counter', 'drawer'][bid]
        def geom_id2name(self, gid):
            return [names.FINGER_GEOMS['left'][0], 'apple_geom', 'mug_geom', 'counter_geom', 'drawer_geom', names.FINGER_GEOMS['right'][1]][gid]
    model = Model()
    data = NS(geom_xmat=np.tile(np.eye(3).reshape(1,9), (6,1)),
              geom_xpos=np.array([[0,0,0], [.2,0,.3], [.5,0,.3], [1,0,0], [1,0,.5], [0,0,0]]),
              body_xmat=np.tile(np.eye(3).reshape(1,9), (6,1)),
              body_xpos=np.array([[0,0,0], [0,0,0], [.2,0,.3], [.5,0,.3], [1,0,0], [1,0,.5]]),
              qpos=np.zeros(7), contact=[], _data=object(), time=0.)
    env = NS(sim=NS(model=model, data=data, forward=lambda: None),
             obj_body_id={'apple': 2, 'mug': 3, 'drawer': 5}, control_timestep=.05)
    monkeypatch.setattr(fw, 'mount_pose', lambda env: np.eye(4))
    import benchmarks.attention_harness.franka365.planner as fp
    import benchmarks.attention_harness.franka365.executor as fe
    monkeypatch.setattr(fp, 'mount_pose', lambda env: np.eye(4))
    monkeypatch.setattr(fp, 'tcp_pose', lambda env: np.eye(4))
    monkeypatch.setattr(fe, 'tcp_pose', lambda env: np.eye(4))
    monkeypatch.setattr(shared_attachment.mujoco, 'mj_contactForce',
                        lambda model, data, index, force: force.__setitem__(0, 2.), raising=False)
    monkeypatch.setattr(shared_attachment.mujoco, 'mj_geomDistance', lambda *args: .011, raising=False)
    return env


def planner_for(env, tmp_path):
    planner = object.__new__(FrankaPlanner)
    planner.env, planner.evidence = env, tmp_path
    planner.names = list(names.CUROBO_ARM_JOINTS)
    planner.tools = [names.TOOL_FRAME]
    planner.addresses = list(range(7))
    planner.lock_addresses = planner.lock_signs = {}
    planner.execution_settings = None
    planner.sequence, planner.failed = 0, False
    planner.prepared = {tuple(planner.names)}
    planner.ledger = TrajectoryLedger()
    planner.attachment_provider = lambda: None
    calls = []
    def call(path, body):
        calls.append((path, body))
        from curobo_v2.sweep import SCHEMA, CLEARANCE, input_sha256
        response = dict(status='success', trajectory=[[0.]*7, [.01]*7], joint_names=planner.names,
                        time_from_start_seconds=[0.,1.],
                        trajectory_derivatives=dict(velocity=[[0.]*7]*2,acceleration=[[0.]*7]*2))
        response['validation'] = dict(collision_free=True,joint_limits=True,world_sha256='fake-world',
                                     continuous_motion=dict(result='PASS'),
                                     continuous_geometry=dict(schema=SCHEMA,result='PASS',clearance_m=CLEARANCE,
                                         world_sha256='fake-world',input_sha256=input_sha256(response)))
        return response
    planner.client = NS(call=call, identity={'nonce': 'offline','runtime':{'generation':2}}, attest=lambda: None)
    planner.owner = NS(close=Mock())
    return planner, calls


def test_long_selection_default_and_validation():
    selection = dict(embodiment='franka', dev_mode='agent', tasks=['open_cabinet'])
    assert normalize(selection)['arm_motion'] == 'long'
    assert 'arm_motion' not in selection
    assert normalize(dict(selection, arm_motion='short'))['arm_motion'] == 'short'
    with pytest.raises(ValueError, match='arm_motion'):
        normalize(dict(selection, arm_motion='fast'))
    openarm = dict(tasks=['open_cabinet'], dev_mode='agent')
    assert normalize(openarm) is openarm


def test_real_request_builder_ik_path_and_only_one_exempt_target(kitchen, tmp_path):
    planner, calls = planner_for(kitchen, tmp_path)
    response = planner.plan_pose([.21,0,.3], np.eye(3), epoch='epoch')
    request = next(body for path, body in calls if path == '/plan/ik_path')
    assert request['ik_candidates'] == 8 and request['max_joint_jump'] == 1.0
    assert request['attachment'] is None
    assert request['env_id'] == 'franka365'
    assert request['active_joints'] == list(names.CUROBO_ARM_JOINTS)
    assert request['targets'][names.TOOL_FRAME]['position'] == [.21,0,.3]
    audit = response['contact_exemption']
    assert audit['mode'] == 'movable_objects' and audit['scope'] == 'robot_vs_single_target'
    assert audit['objects'] == [dict(name='apple', body_id=2)]
    world = next(body for path, body in calls if path == '/world/cuboids')
    assert {c['name'] for c in world['cuboids']} == {'mujoco:2:mug_geom', 'mujoco:3:counter_geom', 'mujoco:4:drawer_geom'}
    assert response['planner_mode'] == 'ik_path' and response['ik_candidates'] == 8
    # A claimed plan must use precisely the same target-filtered world.
    planner.claim(response['plan_id'], 'epoch')
    assert kitchen.obj_body_id == {'apple':2, 'mug':3, 'drawer':5}


def grasp_contacts(kitchen):
    kitchen.sim.data.contact = [NS(dist=0., geom1=0, geom2=1), NS(dist=-.0001, geom1=1, geom2=5)]


def test_measured_grasp_provider_and_complete_service_attachment(kitchen, tmp_path):
    executor = object.__new__(FrankaExecutor)
    executor.env, executor.execution_settings = kitchen, None
    executor.held = executor.held_transform = None
    assert executor.planner_attachment() is None
    grasp_contacts(kitchen)
    executor.register_grasp()
    assert executor.planner_attachment() == dict(holder='right', target_id=2)
    planner, calls = planner_for(kitchen, tmp_path)
    planner.attachment_provider = executor.planner_attachment
    planner.plan_pose([.2,0,.4], np.eye(3), epoch='carry')
    request = next(body for path, body in calls if path == '/plan/ik_path')
    assert request['attachment']['tool_frame'] == names.TOOL_FRAME
    assert request['attachment']['target_id'] == 2
    assert request['attachment']['shape_names'] == ['entity:2:shape:1']
    assert np.asarray(request['attachment']['tcp_object_transform'])[:3,3].tolist() == [.2,0,.3]
    world = next(body for path, body in calls if path == '/world/cuboids')['cuboids']
    assert len(world) == 4, 'held geometry plus other object, counter and drawer'
    attached = SingleArmAttachment(request['attachment'], world, [names.TOOL_FRAME])
    assert attached.allowed_fingers == {'panda_leftfinger', 'panda_rightfinger'}
    assert attached.sphere_count > 0 and len(attached.cuboids) == 1
    assert len(next(body for path, body in calls if path == '/warmup')['attachment']['shape_names']) == 1
    kitchen.sim.data.contact.pop()
    # 11-27 (owner): one check without contact is not a loss; a whole control step (50 ms) without it is.
    assert executor.planner_attachment() == dict(holder='right', target_id=2)
    kitchen.sim.data.time += .05
    with pytest.raises(RuntimeError, match='bilateral grasp contact lost'):
        executor.planner_attachment()


def test_one_finger_or_positive_contact_is_not_a_grasp(kitchen):
    executor = object.__new__(FrankaExecutor)
    executor.env, executor.execution_settings = kitchen, None
    executor.held = executor.held_transform = None
    grasp_contacts(kitchen)
    kitchen.sim.data.contact[1].dist = .0001
    executor.register_grasp()
    assert executor.planner_attachment() is None


@pytest.mark.parametrize('delta,rotation,accepted', [(.30,.5,True), (.30001,0.,False), (.05,.50001,False)])
def test_executor_arm_limit_checks_before_planning(monkeypatch, delta, rotation, accepted):
    from benchmarks.attention_harness.franka365 import executor as fe
    executor = object.__new__(FrankaExecutor)
    executor.arm_delta_limit = .30
    executor.env = NS(sim=NS(forward=lambda: None))
    executor.reject = lambda reason: reason
    executor.move_to_pose = Mock(return_value='planned')
    monkeypatch.setattr(fe, 'tcp_pose', lambda env: np.eye(4))
    result = executor.move_delta(dx=delta, rotation_delta=[rotation,0,0], request_id='request')
    assert result == ('planned' if accepted else 'action_delta_limit')
    assert executor.move_to_pose.called == accepted


@pytest.mark.parametrize('delta,accepted', [((.60,0,.60),True), ((.601,0,0),False), ((.5,.5,0),False), ((0,0,.601),False)])
def test_executor_base_limit_reaches_shared_full_path_check(kitchen, monkeypatch, delta, accepted):
    import benchmarks.attention_harness.franka365.executor as fe
    executor = object.__new__(FrankaExecutor)
    executor.env, executor.base_limits = kitchen, (.60,.60)
    executor.planner_attachment = lambda: None
    executor.base_state = lambda: np.zeros(3)
    executor.base_initial, executor.sequence = np.zeros(3), 0
    executor.check_live = lambda: None
    executor.reject = lambda reason: reason
    class ReachedSweep(Exception): pass
    def sweep(env, world, got, initial, **kwargs):
        assert kwargs['limits'] == (.60,.60)
        assert len(world['cuboids']) == 4, 'base must retain every object'
        np.testing.assert_array_equal(got, delta)
        raise ReachedSweep
    monkeypatch.setattr(fe, 'check_path', sweep)
    if accepted:
        with pytest.raises(ReachedSweep):executor.base_move(*delta, request_id='base')
    else:
        assert executor.base_move(*delta, request_id='base') == 'base_delta_limit'


def test_tool_text_uses_frozen_execution_values():
    from benchmarks.attention_harness.dev_agent_workspace import franka_tools
    text = franka_tools(dict(sdk_call_limit=123, horizon=456, attempt_wall_seconds=789))
    assert '123 SDK calls per execution' in text
    assert '456 control steps' in text and '789 seconds per execution' in text
    assert '320 SDK calls' not in text and '1920 seconds' not in text


def test_panda_attachment_schema_and_other_tools_remain_strict(tmp_path):
    # Evaluate the actual request model declarations without importing GPU modules.
    import typing
    import pydantic
    server = Path('curobo_v2/service/curobo_service/server.py')
    tree = ast.parse(server.read_text())
    classes = [node for node in tree.body if isinstance(node,ast.ClassDef) and node.name in
               {'StrictRequest','RetainedSupportIdentity','SupportRetention','SingleAttachmentRequest'}]
    scope = {**{key:getattr(pydantic,key) for key in ('BaseModel','Field','ConfigDict','model_validator','field_validator','model_serializer')}, **vars(typing), '__name__':'offline_schema'}
    exec(compile(ast.Module(body=classes,type_ignores=[]),str(server),'exec'),scope)
    context = dict(holder='right',target_id=2,tool_frame=names.TOOL_FRAME,
                   object_pose=np.eye(4).tolist(),tcp_object_transform=np.eye(4).tolist(),
                   shape_names=['entity:2:shape:1'],support_names=[])
    assert scope['SingleAttachmentRequest'](**context).model_dump() == context
    with pytest.raises(pydantic.ValidationError):
        scope['SingleAttachmentRequest'](**dict(context,tool_frame='anything'))
    box = dict(name='entity:2:shape:1',center=[0,0,0],half_size=[.01]*3)
    with pytest.raises(ValueError,match='declared holder'):
        SingleArmAttachment(dict(context,holder='left'),[box],[names.TOOL_FRAME])


def test_panda_exact_geometry_resolves_only_its_locked_urdf():
    import yaml
    from curobo_v2.identity import IdentityError
    config_path = Path('curobo_v2/service/curobo_service/assets/franka_omron.yml').resolve()
    config = yaml.safe_load(config_path.read_text())
    declared = config['service']['exact_geometry']
    kin = config['robot_cfg']['kinematics']
    locked = str((config_path.parent / kin['urdf_path']).resolve())
    assert declared['urdf_path'] == kin['urdf_path']
    assert declared['clearance_m'] == .005
    # Execute the actual guarded path resolver, without creating a GPU planner.
    tree = ast.parse(Path('curobo_v2/service/curobo_service/planner_core.py').read_text())
    constructor = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    exact = next(n for n in constructor.body if isinstance(n, ast.If) and
                 ast.unparse(n.test) == "self.settings.get('exact_geometry')")
    resolver = ast.Module(body=[exact.body[0]], type_ignores=[])
    planner = NS(settings=config['service'], _config={'kinematics':dict(kin, urdf_path=locked)})
    scope = dict(self=planner, Path=Path, robot_cfg=str(config_path), IdentityError=IdentityError)
    exec(compile(resolver, '<exact-geometry>', 'exec'), scope)
    assert planner.settings['exact_geometry']['urdf_path'] == locked
    planner.settings['exact_geometry']['urdf_path'] = 'wrong.urdf'
    with pytest.raises(IdentityError, match='locked kinematics URDF'):
        exec(compile(resolver, '<exact-geometry>', 'exec'), scope)


def test_panda_continuous_gate_uses_only_the_two_panda_fingers():
    # Exercise the constructor's binding without building its PhysX scene.
    tree = ast.parse(Path('curobo_v2/sweep.py').read_text())
    branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and
                  ast.unparse(n.test) == "self.tools == {'right': 'panda_grip_site'}")
    code = compile(ast.Module(body=[branch],type_ignores=[]), '<sweep-fingers>', 'exec')
    gate = NS(tools={'right':names.TOOL_FRAME},allowed={'old'})
    exec(code,dict(self=gate))
    assert gate.allowed == {'panda_leftfinger','panda_rightfinger'}
    gate = NS(tools={'left':'openarm_left_hand_tcp'},allowed={'openarm_left_left_finger','openarm_left_right_finger'})
    before = gate.allowed.copy()
    exec(code,dict(self=gate))
    assert gate.allowed == before


def test_asset_settings_change_the_content_addressed_planner_key():
    from curobo_v2.robot_assets import robot_manifest, FRANKA_CONFIG
    from curobo_v2.dev_local import _key
    manifest = robot_manifest(Path.cwd(), FRANKA_CONFIG)
    old = dict(manifest, **{FRANKA_CONFIG:'0'*64})
    assert _key('same-parent',manifest) != _key('same-parent',old)
