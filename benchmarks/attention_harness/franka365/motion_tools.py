"""Franka motion tools (11-25, owner-approved items 5-7; each switchable via dev_capabilities).

- IK: ik_reach = one cuRobo /plan/ik solve (collision-free goal, execution joint margin; the ik_check probe);
  simple_ik = kinematic damped-least-squares IK on a copy of the MuJoCo data (move_to, placements);
- ranked base placements for a WORLD TCP target (whole base path collision-checked, IK from the pose);
- vision measurement of an object (segmentation + rendered depth, the same oracle camera Dev's yolo uses);
- light primitives on FrankaExecutor: move_to (simple IK, robosuite joint-position controller straight in
  joint space, stops on a new arm/hand contact), navigate_to, grasp.

Nothing here changes physics, the success check, or any existing execution check: primitive motion runs through
FrankaExecutor.control_step, so the step2 monitor (joint limits/velocity, held-object envelope)
applies unchanged, base motion goes through FrankaExecutor.base_move (exact path check), and planned approaches
use the existing cuRobo move_to_pose.
"""
import math
import time

import numpy as np
from scipy.spatial.transform import Rotation

from . import names

STATE_FIELDS = ('qpos', 'qvel', 'ctrl', 'act', 'mocap_pos', 'mocap_quat', 'qacc_warmstart')
PROBE_OFFSET_TRANSLATION_M = 0.6
PROBE_OFFSET_YAW_RAD = 0.9
PLACEMENT_RADII = (0.55, 0.70, 0.45, 0.85)
PLACEMENT_BEARINGS = (0.0, -0.35, 0.35)
PLACEMENT_YAW_OFFSETS = (0.0, -0.35, 0.35, -0.7, 0.7)
PLACEMENT_MAX_TRAVEL_M = 2.5
PLACEMENT_MAX_IK = 60
PLACEMENT_SECONDS = 30.
MAX_BASE_STEPS = 10
GRASP_APPROACH_M = 0.10
GRASP_LIFT_M = 0.10
MIN_MEASURE_POINTS = 30


# ---------------------------------------------------------------- geometry

def wrap(angle):
    return float((angle + math.pi) % (2 * math.pi) - math.pi)


def top_down_rotation(yaw):
    """TCP rotation for a top-down grasp whose fingers close along WORLD direction yaw (TCP x)."""
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, s, 0.], [s, -c, 0.], [0., 0., -1.]])


def quaternion_xyzw(rotation):
    return Rotation.from_matrix(rotation).as_quat().tolist()


def finite(value, size, what):
    raw = np.asarray(value, dtype=object)
    if raw.shape != (size,) or any(isinstance(v, (bool, str)) for v in raw):
        raise ValueError(f'invalid_{what}')
    out = np.asarray(value, float)
    if not np.isfinite(out).all():
        raise ValueError(f'invalid_{what}')
    return out


# 11-27: a unit quaternion written with 4 decimals has a norm up to ~1e-4 from 1; the 1e-5 check refused them
# (21 base_placement requests on 11-26, e.g. [0.9888, 0, 0.1494, 0], norm 1.00002) and identical refusals in a row
# stop a run. Within 1e-3 the quaternion is normalised: the same rotation, so no reach, collision or physics check
# changes. Outside it the error says the norm.
QUATERNION_NORM_TOLERANCE = 1e-3


def unit_quaternion(quaternion):
    q = finite(quaternion, 4, 'quaternion')
    norm = float(np.linalg.norm(q))
    if abs(norm - 1.) > QUATERNION_NORM_TOLERANCE:
        raise ValueError(f'unit_quaternion_required: norm {norm:.5f}, allowed 0.999..1.001; divide each component by the norm')
    return q / norm


def rotation_of(quaternion):
    if quaternion is None:
        return None
    return Rotation.from_quat(unit_quaternion(quaternion)).as_matrix()


def base_world(env):
    """(x, y, yaw) of the Omron base body in WORLD."""
    pose = names.body_pose(env.sim, names.MOBILE_BASE_BODY)
    return np.array([pose[0, 3], pose[1, 3], math.atan2(pose[1, 0], pose[0, 0])])


def frame_delta(current, goal):
    """Goal base pose as base.move_delta(dx, dy, dyaw) from `current` (current base frame)."""
    c, s = math.cos(current[2]), math.sin(current[2])
    d = np.asarray(goal[:2]) - np.asarray(current[:2])
    return np.array([c * d[0] + s * d[1], -s * d[0] + c * d[1], wrap(goal[2] - current[2])])


def step_toward(current, goal, limits):
    """One per-call-sized step toward the goal pose (same direction, scaled to the base limits)."""
    delta = frame_delta(current, goal)
    translation, yaw = limits
    scale = min(1., translation / max(np.linalg.norm(delta[:2]), 1e-12), yaw / max(abs(delta[2]), 1e-12))
    return delta * min(1., scale * (1 - 1e-9))


def reached(current, goal, translation=.005, yaw=.005):
    delta = frame_delta(current, goal)
    return np.linalg.norm(delta[:2]) <= translation and abs(delta[2]) <= yaw


# ---------------------------------------------------------------- scratch state (probes, searches)

class Scratch:
    """Read-only use of the live scene: every primary state field is restored and the fingerprint verified."""

    def __init__(self, env, executor):
        self.env, self.executor = env, executor

    def __enter__(self):
        from openarm365_dev_v2.agent_probe import state_fingerprint
        data = self.env.sim.data
        self.before = state_fingerprint(self.env, self.executor)
        self.saved = {n: getattr(data, n).copy() for n in STATE_FIELDS if hasattr(data, n)}
        self.prepared = set(self.executor.planner.prepared)
        return self

    def __exit__(self, *exc):
        from openarm365_dev_v2.agent_probe import state_fingerprint
        data = self.env.sim.data
        for name, value in self.saved.items():getattr(data, name)[:] = value
        self.env.sim.forward()
        # forward may update the warm start; restore every primary field exactly.
        for name, value in self.saved.items():getattr(data, name)[:] = value
        self.executor.planner.prepared = set(self.prepared)
        if state_fingerprint(self.env, self.executor) != self.before:
            raise RuntimeError('probe_mutated_scene')
        return False

    moved = False

    def set_base(self, delta):
        """Move the base joints by one SDK base delta (no physics) and refresh kinematics."""
        from .base_motion import base_joint_delta
        ex = self.executor
        data = self.env.sim.data
        before = ex.base_state()
        target = before + base_joint_delta(np.asarray(delta, float), before, ex.base_initial)
        for address, value in zip(ex.base_addresses, target):data.qpos[address] = value
        self.env.sim.forward()
        self.moved = True


def base_path(scratch, goal, limits, *, held_body_id=None, max_steps=MAX_BASE_STEPS):
    """Check (and, in scratch, apply) the base path to a WORLD goal pose in per-call steps, exactly as
    FrankaExecutor.base_move checks each call. Returns dict(accepted, steps, clearance, reason)."""
    from openarm365_dev.base_motion import BasePathRejected, validate_delta
    from .base_motion import check_path
    from .world import snapshot
    env, ex = scratch.env, scratch.executor
    clearance, steps = None, 0
    while not reached(base_world(env), goal):
        if steps >= max_steps:
            return dict(accepted=False, steps=steps, base_clearance_m=clearance, reason='base_path_too_long')
        delta = step_toward(base_world(env), goal, limits)
        try:
            delta = validate_delta(*delta, limits=limits)
            audit = check_path(env, snapshot(env), delta, ex.base_initial, limits=limits, held_body_id=held_body_id)
        except BasePathRejected as exc:
            audit = getattr(exc, 'collision_check', None) or {}
            return dict(accepted=False, steps=steps + 1, base_clearance_m=audit.get('minimum_clearance_m'),
                        reason='base_path_rejected')
        value = (audit or {}).get('minimum_clearance_m')
        if value is not None:clearance = value if clearance is None else min(clearance, value)
        scratch.set_base(delta)
        steps += 1
    return dict(accepted=True, steps=steps, base_clearance_m=clearance, reason=None)


# ---------------------------------------------------------------- IK

def ik_reach(env, executor, position, rotation):
    """One cuRobo IK solve for a WORLD TCP pose from the current base. Never issues a trajectory.
    Returns dict(reachable, qpos, minimum_joint_margin_rad, joint_margin_limit_rad, reason, diagnostics)."""
    from curobo_v2.client import PlanningRejected
    from curobo_v2.execution_settings import minimum_arm_margin
    from openarm365_dev.planning_rejection import call_with_rejection_facts
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    from .environment import mount_pose
    planner = executor.planner
    settings = executor.execution_settings
    limit = settings.goal_joint_margin_rad if settings is not None else .02
    try:
        if tuple(planner.names) not in planner.prepared:planner.prepare()
        planner.select_contact_target(np.asarray(position, float))
        planner.upload()
        body = planner.body(planner.names)
        local = np.linalg.inv(mount_pose(env))
        goal = local[:3, :3] @ np.asarray(rotation, float)
        body['targets'] = {names.TOOL_FRAME: dict(position=(local @ np.r_[np.asarray(position, float), 1])[:3].tolist(),
                                                  quaternion_wxyz=Rotation.from_matrix(goal).as_quat()[[3, 0, 1, 2]].tolist())}
        planner.client.call('/warmup', {k: v for k, v in body.items() if k not in ('env_id', 'targets')})
        body = dict(body)
        body['seed_q'] = body.pop('current_q')
        result = (call_with_rejection_facts(planner.client, '/plan/ik', body, settings) if settings is not None
                  else planner.client.call('/plan/ik', body))
    except RecoverablePlanRejection as exc:
        public = exc.public()
        return dict(reachable=False, qpos=None, minimum_joint_margin_rad=None, joint_margin_limit_rad=limit,
                    reason=public.get('reason', 'ik_rejected'), diagnostics=public.get('diagnostics', {}))
    except PlanningRejected as exc:
        return dict(reachable=False, qpos=None, minimum_joint_margin_rad=None, joint_margin_limit_rad=limit,
                    reason='official_ik_non_success', diagnostics=dict(message=str(exc)[:300]))
    margin = minimum_arm_margin(result['qpos'], planner.names, executor.limits, planner.names)['minimum_joint_margin_rad']
    ok = margin >= limit
    return dict(reachable=ok, qpos=list(map(float, result['qpos'])), minimum_joint_margin_rad=float(margin),
                joint_margin_limit_rad=limit, reason=None if ok else 'goal_joint_margin_below_execution_limit',
                diagnostics=result)


READY_Q = (0., -.785, 0., -2.356, 0., 1.571, .785)


def simple_ik(env, executor, position, rotation, *, iterations=150, tolerance_m=.002, tolerance_rad=.02):
    """Kinematic damped-least-squares IK on a COPY of the MuJoCo data (the live state is never touched): the
    HexaShell/RPent-style "simple IK". Joint limits are respected with the execution joint margin; no collision
    model (move_to stops on the first new contact instead). Returns dict(reachable, qpos, minimum_joint_margin_rad,
    joint_margin_limit_rad, reason, position_error_m, rotation_error_rad, seconds)."""
    import mujoco
    started = time.monotonic()
    settings = executor.execution_settings
    limit = settings.goal_joint_margin_rad if settings is not None else .02
    model = env.sim.model._model
    site = env.sim.model.site_name2id(names.GRIP_SITE)
    qaddr = np.asarray(executor.planner.addresses, int)
    dofs = np.asarray([model.jnt_dofadr[env.sim.model.joint_name2id(n)] for n in names.ARM_JOINTS], int)
    low, high = executor.limits[:, 0] + limit, executor.limits[:, 1] - limit
    target_p, target_r = np.asarray(position, float), np.asarray(rotation, float)
    data = mujoco.MjData(model)
    best = None
    for seed in (np.asarray(env.sim.data.qpos[qaddr], float), np.asarray(READY_Q)):
        data.qpos[:] = env.sim.data.qpos
        q = np.clip(seed, low, high)
        for _ in range(iterations):
            data.qpos[qaddr] = q
            mujoco.mj_kinematics(model, data);mujoco.mj_comPos(model, data)
            current_r = data.site_xmat[site].reshape(3, 3)
            ep = target_p - data.site_xpos[site]
            er = Rotation.from_matrix(target_r @ current_r.T).as_rotvec()
            if np.linalg.norm(ep) <= tolerance_m and np.linalg.norm(er) <= tolerance_rad:break
            jp, jr = np.zeros((3, model.nv)), np.zeros((3, model.nv))
            mujoco.mj_jacSite(model, data, jp, jr, site)
            jac = np.vstack([jp[:, dofs], .5 * jr[:, dofs]])
            error = np.r_[ep, .5 * er]
            dq = jac.T @ np.linalg.solve(jac @ jac.T + .01 * np.eye(6), error)
            q = np.clip(q + np.clip(dq, -.2, .2), low, high)
        errors = (float(np.linalg.norm(ep)), float(np.linalg.norm(er)))
        if best is None or errors < best[1]:best = (q.copy(), errors)
        if errors[0] <= tolerance_m and errors[1] <= tolerance_rad:break
    q, (position_error, rotation_error) = best
    ok = position_error <= tolerance_m and rotation_error <= tolerance_rad
    margin = float(np.min(np.minimum(q - executor.limits[:, 0], executor.limits[:, 1] - q)))
    return dict(reachable=ok and margin >= limit - 1e-9, qpos=q.tolist(), minimum_joint_margin_rad=margin,
                joint_margin_limit_rad=limit, reason=None if ok else 'simple_ik_not_converged',
                position_error_m=position_error, rotation_error_rad=rotation_error,
                seconds=round(time.monotonic() - started, 4))


# ---------------------------------------------------------------- base placement

def candidate_poses(env, target, *, current=None):
    """Base poses (x, y, yaw) that put the target in front of the arm mount at a comfortable reach, nearest first."""
    current = base_world(env) if current is None else current
    mount = names.arm_mount_pose(env.sim)  # base -> panda_link0
    offset, mount_yaw = mount[:2, 3], math.atan2(mount[1, 0], mount[0, 0])
    face = math.atan2(target[1] - current[1], target[0] - current[0]) - mount_yaw
    yaws = [current[2]] + [wrap(face + d) for d in PLACEMENT_YAW_OFFSETS]
    out = [(0., 0., np.asarray(current, float), 'current')]
    for yaw in yaws:
        heading = yaw + mount_yaw
        for bearing in PLACEMENT_BEARINGS:
            for radius in PLACEMENT_RADII:
                direction = np.array([math.cos(heading + bearing), math.sin(heading + bearing)])
                mount_xy = np.asarray(target[:2]) - radius * direction
                c, s = math.cos(yaw), math.sin(yaw)
                origin = mount_xy - np.array([c * offset[0] - s * offset[1], s * offset[0] + c * offset[1]])
                pose = np.array([origin[0], origin[1], wrap(yaw)])
                delta = frame_delta(current, pose)
                travel = float(np.linalg.norm(delta[:2]))
                if travel > PLACEMENT_MAX_TRAVEL_M:continue
                out.append((travel + .3 * abs(delta[2]), travel, pose, 'search'))
    out.sort(key=lambda row: row[0])
    unique = []
    for row in out:
        if all(np.linalg.norm(row[2][:2] - u[2][:2]) > .03 or abs(wrap(row[2][2] - u[2][2])) > .05 for u in unique):
            unique.append(row)
    return unique


def default_rotation(env, target):
    """Top-down, fingers closing across the mount-to-target direction."""
    from .environment import mount_pose
    mount = mount_pose(env)[:3, 3]
    yaw = math.atan2(target[1] - mount[1], target[0] - mount[0]) + math.pi / 2
    return top_down_rotation(yaw)


def placements(env, executor, position, quaternion=None, *, top=5, limits=None, seconds=PLACEMENT_SECONDS, goal_check=False):
    """Ranked feasible base poses for a WORLD TCP target. Read-only (Scratch)."""
    target = finite(position, 3, 'position')
    fixed = rotation_of(quaternion)
    if type(top) is not int or not 1 <= top <= 8:
        raise ValueError('top must be an integer 1..8')
    limits = executor.base_limits if limits is None else limits
    held = executor.planner_attachment()
    started = time.monotonic()
    found, evaluated = [], 0
    current = base_world(env)
    for _, travel, pose, kind in candidate_poses(env, target, current=current):
        if len(found) >= top or evaluated >= PLACEMENT_MAX_IK or time.monotonic() - started > seconds:
            break
        with Scratch(env, executor) as scratch:
            path = base_path(scratch, pose, limits, held_body_id=held['target_id'] if held else None)
            if not path['accepted']:continue
            rotation = fixed if fixed is not None else default_rotation(env, target)
            evaluated += 1
            ik = simple_ik(env, executor, target, rotation)
            actual = base_world(env)
            if ik['reachable'] and goal_check:
                # cuRobo's collision-checked IK for the arm goal (informative: low grasps sit within its padding).
                goal = ik_reach(env, executor, target, rotation)
                ik['collision_free_goal'] = bool(goal['reachable'])
        if not ik['reachable']:continue
        delta = frame_delta(current, actual)
        found.append(dict(base_pose=dict(x=float(actual[0]), y=float(actual[1]), yaw=float(actual[2])),
                          delta=dict(dx=float(delta[0]), dy=float(delta[1]), dyaw=float(delta[2])),
                          minimum_joint_margin_rad=ik['minimum_joint_margin_rad'], travel_m=float(travel),
                          base_clearance_m=path['base_clearance_m'], steps=path['steps'],
                          tcp_quaternion_xyzw=quaternion_xyzw(rotation),
                          **({'collision_free_goal': ik['collision_free_goal']} if 'collision_free_goal' in ik else {})))
    # Rank: enough joint margin first (capped at 0.3 rad), then the shortest trip.
    found.sort(key=lambda p: (p['travel_m'] + .3 * abs(p['delta']['dyaw']) - min(p['minimum_joint_margin_rad'], .3)))
    return dict(placements=found[:top], evaluated=evaluated, elapsed_seconds=round(time.monotonic() - started, 3))


# ---------------------------------------------------------------- vision measurement

def measure(env, executor, text_prompt, camera_id=None, near=None):
    """Segment and measure one visible object from rendered depth (WORLD). None when not visible."""
    from openarm365_dev_v2.agent_probe import state_fingerprint
    from openarm365_dev_v2.oracle_perception import WIDTH, HEIGHT
    from .oracle_perception import camera_name
    if not isinstance(text_prompt, str) or not text_prompt.strip() or len(text_prompt) > 4096:
        raise ValueError('text_prompt_required')
    near = None if near is None else finite(near, 3, 'near')
    provider = executor.perception._provider
    camera_id, name = camera_name(camera_id)
    before = state_fingerprint(env, executor)
    try:
        result = provider.segment_camera_3d(text_prompt, camera_id, mask_format='raw')
        detections = [d for d in result.detections if d.mask is not None]
        if not detections:return None
        def centre(d):return np.asarray(provider.to_world(d, camera_id))
        if near is not None:
            detection = min(detections, key=lambda d: float(np.linalg.norm(centre(d) - near)))
        else:
            detection = max(detections, key=lambda d: d.area)
        from robosuite.utils.camera_utils import get_real_depth_map
        _, depth = env.sim.render(WIDTH, HEIGHT, camera_name=name, depth=True)
        depth = np.asarray(get_real_depth_map(env.sim, depth))[::-1]
        mask = np.asarray(detection.mask) > .5
        v, u = np.nonzero(mask)
        if len(u) < MIN_MEASURE_POINTS:return None
        if len(u) > 4000:
            pick = np.linspace(0, len(u) - 1, 4000).astype(int);u, v = u[pick], v[pick]
        z = depth[v, u]
        intr = provider._intrinsics(camera_id)
        optical = np.stack([(u - intr['ppx']) * z / intr['fx'], (v - intr['ppy']) * z / intr['fy'], z], axis=1)
        origin, rotation = provider._camera(camera_id)
        points = origin + optical @ rotation.T
    finally:
        if state_fingerprint(env, executor) != before:raise RuntimeError('perception_mutated_scene')
    return describe(points, detection.class_name, camera_id)


def describe(points, class_name, camera_id):
    """Centre, extents and grasp yaw of a WORLD point cloud (visible surface only)."""
    points = np.asarray(points, float)
    top, bottom = float(np.percentile(points[:, 2], 95)), float(np.percentile(points[:, 2], 5))
    xy = points[:, :2] - points[:, :2].mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov(xy.T) if len(xy) > 2 else np.eye(2))
    major = vectors[:, int(np.argmax(values))]
    minor = np.array([-major[1], major[0]])
    spans = [float(np.percentile(xy @ axis, 95) - np.percentile(xy @ axis, 5)) for axis in (major, minor)]
    centred = points - points.mean(axis=0)
    values3, vectors3 = np.linalg.eigh(np.cov(centred.T))
    axis = vectors3[:, int(np.argmax(values3))]
    if axis[np.argmax(abs(axis))] < 0:axis = -axis
    long_yaw = math.atan2(major[1], major[0])
    grasp = wrap(long_yaw + math.pi / 2)
    if grasp > math.pi / 2:grasp -= math.pi
    if grasp <= -math.pi / 2:grasp += math.pi
    centre = points.mean(axis=0)
    return dict(class_name=class_name, camera_id=camera_id, position=[float(v) for v in centre],
                top_z=top, bottom_z=bottom, size=[max(spans), min(spans), top - bottom],
                grasp_yaw_rad=grasp, axis=[float(v) for v in axis], points=int(len(points)))


# ---------------------------------------------------------------- contact guard

def robot_scene_contacts(env, allowed_bodies=frozenset()):
    """(robot geom, scene geom) pairs touching now: arm/hand/finger geoms against anything not the robot.
    Finger geoms touching a body in `allowed_bodies` are not listed."""
    model, data = env.sim.model, env.sim.data
    fingers = {model.geom_name2id(g) for pair in names.FINGER_GEOMS.values() for g in pair}
    pairs = set()
    for contact in data.contact[:data.ncon]:
        g1, g2 = int(contact.geom1), int(contact.geom2)
        b1, b2 = (model.body_id2name(int(model.geom_bodyid[g])) or '' for g in (g1, g2))
        r1, r2 = b1.startswith(('robot0_', 'gripper0_')), b2.startswith(('robot0_', 'gripper0_'))
        if r1 == r2:continue
        robot, other, other_body = (g1, g2, b2) if r1 else (g2, g1, b1)
        if other_body.startswith('mobilebase0_'):continue
        if robot in fingers and int(model.geom_bodyid[other]) in allowed_bodies:continue
        pairs.add((robot, other))
    return pairs


def robot_part_name(body):
    """'robot0_link4' -> 'arm link 4', 'gripper0_right_leftfinger' -> 'left finger', 'robot0_right_hand' -> 'hand'."""
    name = body.split('_', 1)[1] if '_' in body else body
    if name.startswith('right_'):name = name[6:]
    if name.startswith('link'):return 'arm link ' + name[4:]
    if 'leftfinger' in name or 'left_inner_finger' in name:return 'left finger'
    if 'rightfinger' in name or 'right_inner_finger' in name:return 'right finger'
    if 'hand' in name or 'gripper' in name or 'eef' in name:return 'hand'
    return name.replace('_', ' ')


def contact_forces(env, pairs):
    """{(robot geom, scene geom): normal force [N]} for `pairs` (from robot_scene_contacts; largest contact per pair)."""
    import mujoco
    model, data = env.sim.model, env.sim.data
    out = dict.fromkeys(pairs, 0.)
    wrench = np.zeros(6)
    for index, contact in enumerate(data.contact[:data.ncon]):
        g1, g2 = int(contact.geom1), int(contact.geom2)
        pair = (g1, g2) if (g1, g2) in pairs else (g2, g1) if (g2, g1) in pairs else None
        if pair is None:continue
        mujoco.mj_contactForce(model._model, data._data, index, wrench)
        out[pair] = max(out[pair], abs(float(wrench[0])))
    return out


def describe_contact(env, pair, force):
    """A contact pair in words for the program: which robot part touched which scene body, and how hard."""
    model = env.sim.model
    robot, other = pair
    body = lambda g: model.body_id2name(int(model.geom_bodyid[g])) or ''
    return dict(robot_part=robot_part_name(body(robot)), touched=body(other), force_n=round(float(force), 2))


TARGET_TOUCH_RADIUS_M = .05  # 11-30: a contact this close to a move's TCP goal is "at the target"


def contact_near(env, pair, point, radius):
    """True when a contact of `pair` (robot geom, scene geom) lies within `radius` of WORLD `point`."""
    data = env.sim.data
    point = np.asarray(point, float)
    for contact in data.contact[:data.ncon]:
        if {int(contact.geom1), int(contact.geom2)} == set(pair) and np.linalg.norm(np.asarray(contact.pos) - point) <= radius:
            return True
    return False


def movable_bodies(env):
    from .world import movable_object_roots
    model = env.sim.model
    roots = set(movable_object_roots(env).values())
    out = set()
    for body in range(model.nbody):
        b = body
        while b > 0:
            if b in roots:out.add(body);break
            b = int(model.body_parentid[b])
    return frozenset(out)
