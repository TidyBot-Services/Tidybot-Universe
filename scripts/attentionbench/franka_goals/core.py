"""Shared pieces for Franka goal-state teleports.

A goal function receives a freshly rebuilt scene-0 env and moves the simulator into a state that the
OFFICIAL ``env._check_success()`` accepts: it places objects in/on the target, sets fixture joints, or turns
appliances on through their own state API. ``run_goal`` then settles the world with HOLD actions (arm,
torso and base keep their pose) and checks native success again. A picture is only kept when that check is
True after settling; a task without an honest goal function simply has no entry in ``GOALS``.
"""
from __future__ import annotations

import math

import numpy as np

GOALS = {}      # task_id -> function(env) that teleports the scene into a goal state
UNAVAILABLE = {}  # task_id -> one-line reason why no honest goal state can be set


def goal(task_id):
    def register(fn):
        GOALS[task_id] = fn
        return fn
    return register


def unavailable(task_id, reason):
    UNAVAILABLE[task_id] = reason


# ---------------------------------------------------------------- stepping
def hold_action(env):
    """Zero motion: arm joints, torso and base keep the pose they have now."""
    from benchmarks.attention_harness.franka365 import names
    model, data = env.sim.model, env.sim.data
    arm = np.array([data.qpos[model.get_joint_qpos_addr(n)] for n in names.ARM_JOINTS])
    torso = float(data.qpos[model.get_joint_qpos_addr(names.TORSO_JOINT)])
    return env.robots[0].composite_controller.create_action_vector(dict(
        right=arm, right_gripper=[0.], torso=[torso], base=np.zeros(3), base_mode=-1))


def settle(env, steps=40):
    for _ in range(steps):
        env.step(hold_action(env))
    env.sim.forward()


# ---------------------------------------------------------------- objects
def body_pos(env, name):
    return np.array(env.sim.data.body_xpos[env.obj_body_id[name]]).copy()


def body_quat(env, name):
    return np.array(env.sim.data.body_xquat[env.obj_body_id[name]]).copy()


def set_pose(env, name, pos, quat=None):
    joint = env.objects[name].joints[0]
    if quat is None:
        quat = body_quat(env, name)
    env.sim.data.set_joint_qpos(joint, np.concatenate([np.asarray(pos, float), np.asarray(quat, float)]))
    env.sim.data.set_joint_qvel(joint, np.zeros(6))
    env.sim.forward()


def upright_quat(env, name):
    w, x, y, z = body_quat(env, name)
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return np.array([math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)])


def top_z(env, name):
    """World z of an object's top surface (settled)."""
    return float(body_pos(env, name)[2] + np.asarray(env.objects[name].top_offset)[2])


def bottom_dz(env, name):
    return -float(np.asarray(env.objects[name].bottom_offset)[2])


def put_on(env, name, support, dz=0.02, xy_offset=(0., 0.), upright=True):
    """Drop `name` just above the centre of object/point `support` (name or xy+z array)."""
    if isinstance(support, str):
        base = body_pos(env, support)
        z = top_z(env, support)
        xy = base[:2]
    else:
        xy, z = np.asarray(support[:2], float), float(support[2])
    quat = upright_quat(env, name) if upright else body_quat(env, name)
    set_pose(env, name, [xy[0] + xy_offset[0], xy[1] + xy_offset[1], z + bottom_dz(env, name) + dz], quat)


def fixture_open(env, fixture, frac=1.0):
    fixture.set_door_state(min=frac, max=frac, env=env)
    env.sim.forward()


def fixture_close(env, fixture):
    fixture.set_door_state(min=0.0, max=0.0, env=env)
    env.sim.forward()


def put_inside(env, name, fixture, region=0, dz=0.01, upright=True):
    """Rest object `name` on the floor of one interior region of a fixture (index or region name)."""
    sites = fixture.get_int_sites(relative=False)
    p0, px, py, pz = sites[region] if isinstance(region, str) else list(sites.values())[region]
    centre = p0 + (px - p0) / 2 + (py - p0) / 2
    put_on(env, name, [centre[0], centre[1], p0[2]], dz=dz, upright=upright)


def site_pos(env, name):
    return np.array(env.sim.data.site_xpos[env.sim.model.site_name2id(name)]).copy()


def teleport_base(env, xy, yaw, iters=8):
    """Move the Omron base so body `mobilebase0_base` sits at world xy with world yaw (arm pose unchanged)."""
    from benchmarks.attention_harness.franka365 import names
    import robosuite.utils.transform_utils as T
    model, data = env.sim.model, env.sim.data
    bid = model.body_name2id(names.MOBILE_BASE_BODY)
    addrs = [model.get_joint_qpos_addr(n) for n in names.BASE_JOINTS]

    def pose():
        env.sim.forward()
        return np.array([*data.body_xpos[bid][:2], T.mat2euler(np.array(data.body_xmat[bid]).reshape(3, 3))[2]])

    def err(target):
        e = target - pose()
        e[2] = (e[2] + np.pi) % (2 * np.pi) - np.pi
        return e

    target = np.array([xy[0], xy[1], yaw], float)
    for _ in range(iters):
        e = err(target)
        if np.linalg.norm(e[:2]) < 1e-3 and abs(e[2]) < 1e-3:
            break
        base = np.array([data.qpos[a] for a in addrs])
        jac = np.zeros((3, 3))
        for k, a in enumerate(addrs):
            data.qpos[a] = base[k] + 0.05
            d = pose() - (target - e)
            d[2] = (d[2] + np.pi) % (2 * np.pi) - np.pi
            jac[:, k] = d / 0.05
            data.qpos[a] = base[k]
        step = np.linalg.solve(jac, e)
        for k, a in enumerate(addrs):
            data.qpos[a] = base[k] + step[k]
    data.qvel[:] = 0
    env.sim.forward()


def drop_on_body(env, name, body, dz=0.08, xy_offset=(0., 0.), upright=True):
    """Drop object `name` above the origin of a simulator body (rack, tray ...)."""
    p = np.array(env.sim.data.body_xpos[env.sim.model.body_name2id(body)])
    quat = upright_quat(env, name) if upright else body_quat(env, name)
    set_pose(env, name, [p[0] + xy_offset[0], p[1] + xy_offset[1], p[2] + dz], quat)


def first_success(env, attempts, steps=30):
    """Run attempt callables in turn (each re-places things) until native success holds after settling."""
    for attempt in attempts:
        attempt()
        env.sim.forward()
        settle(env, steps)
        if env._check_success():
            return True
    return False


# ---------------------------------------------------------------- run
def run_goal(env, task_id, settle_steps=40):
    """Teleport, settle with hold actions, and return (ok, info). Never touches DEV or Eval prompts."""
    if task_id in UNAVAILABLE:
        return False, dict(reason=UNAVAILABLE[task_id])
    if task_id not in GOALS:
        return False, dict(reason='no goal-state teleport written for this task')
    GOALS[task_id](env)
    env.sim.forward()
    settle(env, settle_steps)
    ok = bool(env._check_success())
    return ok, dict(native_success=ok)
