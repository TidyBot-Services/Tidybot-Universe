"""11-27 (owner: "1-6直接做"): Franka limits that were tighter than other works or than our own docs.

1 source size = the documented 131072 bytes (was 20000 written into the Franka validator; 58 practices on 11-26)
2 endpoint 12 mrad in long runs (owner's 11-12 OpenArm value) and a miss returns "stopped", not a failed practice
3 held object vs hand 25 mm / 0.25 rad in long runs (owner's 11-12 OpenArm value); later 11-27: no limit (test_held_slip)
4 a base move that starts with the arm within 3 mm of something may move away, never closer
5 torso height in every native-physics row
6 arm.move_to(..., contact=True): new contact does not stop the motion
plus: arm (cuRobo layer) and base results reach the program with their status (they were dropped by dispatch)."""
import json
import math
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import executor as ex_mod, worker
from benchmarks.attention_harness.franka365.executor import FrankaExecutor
from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError

AGENT = dict(embodiment='franka', dev_mode='agent', budget_tier='dev', runner_boundary='dev_loop')
PROGRAM = 'from robot_sdk import sensors, arm, gripper, base, yolo\nsensors.get_eef_pose()\n'


def test_1_source_limit_is_the_documented_one():
    padding = '# ' + 'x' * 78 + '\n'
    validate_generated_policy(PROGRAM + padding * 263, config=AGENT)            # ~21 KB, refused before 11-27
    with pytest.raises(GeneratedPolicyError, match='source size limit'):
        validate_generated_policy(PROGRAM + padding * 1640, config=AGENT)       # > 131072 bytes
    with pytest.raises(GeneratedPolicyError):
        validate_generated_policy(PROGRAM + padding * 263, config=None)         # no config keeps the old 20000


def fake(arm_motion):
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.arm_motion = arm_motion
    return e


def test_2_endpoint_bound_follows_arm_motion():
    assert fake('long').endpoint_bound() == .012 and fake('short').endpoint_bound() == .004


def test_3_held_object_shift_has_no_limit(monkeypatch):
    import openarm365_dev.attachment as att
    import curobo_v2.attachment as catt
    moved = np.eye(4);moved[0, 3] = .020  # 20 mm: inside 25 mm (long), outside 10 mm (short)
    monkeypatch.setattr(att, 'bilateral_contacts', lambda env, finger_geoms: dict(right={7}))
    monkeypatch.setattr(att, 'object_pose', lambda env, bid: moved)
    monkeypatch.setattr(ex_mod, 'tcp_pose', lambda env: np.eye(4))
    monkeypatch.setattr(catt, 'effective_held_envelope', lambda settings: (.010, .10))
    for motion, fails in (('long', False), ('short', False)):  # 11-27 owner: no held-object envelope at all
        e = fake(motion)
        e.env = NS(sim=NS(data=NS(time=0.)), control_timestep=.05)
        e.held = dict(holder='right', target_id=7);e.held_transform = np.eye(4);e.held_missing_since = None
        e.execution_settings = None
        if fails:
            with pytest.raises(RuntimeError, match='grasp envelope'):e.planner_attachment()
        else:
            assert e.planner_attachment() == dict(holder='right', target_id=7)


def joint_mover(monkeypatch, arm_motion='long'):
    """FrankaExecutor.joint_move on a scripted arm that follows its goals exactly; contacts are scripted too."""
    from benchmarks.attention_harness.franka365 import motion_tools as tools
    e = fake(arm_motion)
    q = np.zeros(7)
    e.planner = NS(state=lambda: q.copy(), names=[f'j{i}' for i in range(7)], ledger=NS(invalidate=lambda r: None), prepared=set())
    e.max_speed = {f'j{i}': 2. for i in range(7)}
    e.env = NS(control_timestep=.05, sim=NS(data=NS(qvel=np.zeros(20)), model=NS(get_joint_qvel_addr=lambda n: 0)))
    e.sequence = 0;e.failed = e.moving = e.recovering = False;e.base_command = np.zeros(3);e.goals = np.zeros(7)
    e.check_live = lambda: None;e.log = lambda name, value: None;e.receipt = lambda *a, **k: {}
    def control_step():
        e.sequence += 1
        q[:] = e.goals
    e.control_step = control_step
    contacts = [set()]
    monkeypatch.setattr(tools, 'movable_bodies', lambda env: frozenset())
    monkeypatch.setattr(tools, 'robot_scene_contacts', lambda env, allowed: contacts[0] if e.sequence > 2 else set())
    monkeypatch.setattr(tools, 'contact_forces', lambda env, pairs: {p: forces.get(p, 5.) for p in pairs})
    monkeypatch.setattr(tools, 'describe_contact', lambda env, pair, force: dict(robot_part='arm link 6', touched='cab_main', force_n=force))
    e.env.sim.model.site_name2id = lambda name: 0
    e.env.sim.data.site_xpos = np.array([[.5, .1, .9]])
    forces = {}
    contacts.append(forces)
    return e, q, contacts


def test_6_contact_true_is_not_stopped_by_new_contact(monkeypatch):
    e, q, contacts = joint_mover(monkeypatch)
    contacts[0] = {(1, 2)}  # a new arm contact from the third step on
    goal = np.full(7, .3)
    assert e.joint_move(goal, .5, request_id='a', primitive='move_to')['reason'] == 'arm_contact'
    q[:] = 0;e.goals = np.zeros(7)
    assert e.joint_move(goal, .5, request_id='b', primitive='move_to', contact=True)['status'] == 'reached'


def test_2_a_held_back_motion_returns_stopped(monkeypatch):
    e, q, contacts = joint_mover(monkeypatch)
    def held_back():
        e.sequence += 1
        q[:] = np.minimum(e.goals, .1)  # something stops joint motion at 0.1 rad
    e.control_step = held_back
    r = e.joint_move(np.full(7, .3), .5, request_id='a', primitive='move_to', contact=True)
    assert (r['ok'], r['status'], r['reason']) == (False, 'stopped', 'endpoint_not_reached')
    assert e.failed is False


@pytest.mark.parametrize('group, operation, method', [('arm', 'move_delta', 'move_delta'), ('base', 'move_delta', 'base_move')])
def test_motion_status_reaches_the_program(group, operation, method):
    calls = []
    def answer(*a, **k):
        calls.append(k['request_id'])
        return dict(ok=False, rejected=False, status='dropped', reason='held_object_lost', receipt={'x': 1})
    executor = NS(no_curobo=False, **{method: answer})
    value = worker.dispatch(None, executor, dict(group=group, operation=operation, args=[.01, 0, 0], kwargs={}, request_id='r'), None)
    assert value == dict(ok=False, rejected=False, status='dropped', reason='held_object_lost') and calls == ['r']
    executor = NS(no_curobo=False, **{method: lambda *a, **k: dict(status='completed', request_id='r')})  # the real receipt shape: None
    assert worker.dispatch(None, executor, dict(group=group, operation=operation, args=[.01, 0, 0], kwargs={}, request_id='r'), None) is None


def sim_executor(tmp_path, task='PickPlaceCounterToStove'):
    import yaml
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.scenes import sample_scenes
    from benchmarks.attention_harness.franka365.environment import create_env
    from benchmarks.attention_harness.franka365.world import snapshot
    from curobo_v2.trajectory import TrajectoryLedger
    from curobo_v2.robot_assets import FRANKA_CONFIG
    root = Path(__file__).resolve().parents[4]
    env = create_env(sample_scenes(task, 1)[0], camera_width=64, camera_height=48)
    config = root / FRANKA_CONFIG
    spec = yaml.safe_load(config.read_text())
    spec['robot_cfg']['kinematics']['urdf_path'] = str(config.parent / spec['robot_cfg']['kinematics']['urdf_path'])
    arm = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
    planner = NS(state=lambda: np.asarray(env.sim.data.qpos[arm]), names=list(names.CUROBO_ARM_JOINTS), addresses=arm,
                 execution_settings=None, spec=spec, ledger=TrajectoryLedger(), prepared=set(),
                 world_snapshot=lambda: snapshot(env), client=NS(attest=lambda: None))
    e = FrankaExecutor(env, planner, evidence=tmp_path, deadline=time.monotonic() + 600, cancel_check=lambda: False,
                       arm_motion='long', no_curobo=True)
    return env, e


@pytest.mark.sim
def test_real_scene_held_back_move_returns_stopped_next_move_works_and_torso_is_logged(tmp_path):
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.environment import tcp_pose
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    env, e = sim_executor(tmp_path)
    try:
        home = tcp_pose(env)[:3, 3].copy()
        yaw = float(env.sim.data.qpos[env.sim.model.get_joint_qpos_addr(names.BASE_JOINTS[2])])
        fwd = np.array([math.cos(yaw), math.sin(yaw), 0.])
        last = None
        # Step toward the counter (the same path on main ends in "Native joint tracking exceeds 4mrad": 30 mrad at 35 cm)
        for depth in (.1, .15, .2, .25, .3, .35, .4):
            try:last = e.move_to((home + fwd * .15 - [0, 0, depth]).tolist(), None, .5, request_id=f'd{depth}')
            except RecoverablePlanRejection:continue
            if last['status'] == 'stopped':break
            e.move_to(home.tolist(), None, .5, request_id=f'u{depth}')
        assert last['status'] == 'stopped' and last['reason'] in ('endpoint_not_reached', 'arm_contact')
        assert e.move_to(home.tolist(), None, .5, request_id='back')['status'] in ('reached', 'stopped')
    finally:
        e.close();env.close()
    rows = [json.loads(l) for l in (tmp_path / 'native-physics.jsonl').read_text().splitlines()]
    assert rows and all(type(r['torso_qpos']) is float for r in rows)


@pytest.mark.sim
def test_real_scene_base_may_leave_a_close_start_but_not_approach(tmp_path):
    import mujoco
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.world import snapshot
    from benchmarks.attention_harness.franka365.base_motion import check_path
    from openarm365_dev.base_motion import BasePathRejected
    env, e = sim_executor(tmp_path)
    try:
        m, d = env.sim.model._model, env.sim.data._data
        finger = env.sim.model.geom_name2id(names.FINGER_GEOMS['left'][0])
        obj = env.obj_body_id['obj']
        def under(b):
            while b > 0:
                if b == obj:return True
                b = m.body_parentid[b]
            return False
        collide = lambda g: m.geom_contype[g] or m.geom_conaffinity[g]
        ogeoms = [g for g in range(m.ngeom) if under(int(m.geom_bodyid[g])) and collide(g)]
        robot = [g for g in range(m.ngeom) if collide(g) and (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, int(m.geom_bodyid[g])) or '').startswith(('robot0_', 'gripper0_'))]
        def gap():
            mujoco.mj_forward(m, d)
            return min(mujoco.mj_geomDistance(m, d, r, g, 1., None) for r in robot for g in ogeoms)
        base = [env.sim.model.get_joint_qpos_addr(n) for n in names.BASE_JOINTS]
        yaw = float(d.qpos[base[2]]);fwd = np.array([math.cos(yaw), math.sin(yaw), 0.])
        adr = m.jnt_qposadr[m.body_jntadr[obj]]
        d.qpos[adr:adr + 3] = d.geom_xpos[finger] + fwd * .15
        for _ in range(30):  # slide the task object to a 2 mm gap in front of the hand
            g = gap()
            if abs(g - .002) < 2e-4:break
            d.qpos[adr:adr + 3] -= fwd * (g - .002)
        assert .0015 < gap() < .0025
        start = np.array(d.qpos[base])
        check_path(env, snapshot(env), np.array([-.05, 0, 0]), start)  # back away: allowed (refused on main)
        check_path(env, snapshot(env), np.array([0, .05, 0]), start)   # sideways: allowed (refused on main)
        with pytest.raises(BasePathRejected):
            check_path(env, snapshot(env), np.array([.05, 0, 0]), start)  # toward it: still refused
    finally:
        e.close();env.close()
