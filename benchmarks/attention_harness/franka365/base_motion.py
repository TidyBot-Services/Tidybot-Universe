"""Omron origin displacement, including its offset yaw pivot."""
import numpy as np
from scipy.spatial.transform import Rotation
from openarm365_dev.base_motion import check_exact_base_path, validate_delta
from .names import BASE_YAW_PIVOT_XYZ, MODEL_ROOT_BODY


def base_joint_delta(delta, before, base_initial):
    """Current-base XY displacement of the base origin -> native slides/yaw.

    Native hinge rotation alone shifts the origin by p-R(dyaw)p. Add the
    opposite slide shift so an SDK pure rotation keeps the base origin fixed.
    The exact path checker interpolates these same native coordinates.
    """
    rotation = Rotation.from_euler('z', float(before[2] - base_initial[2])).as_matrix()
    yaw = Rotation.from_euler('z', float(delta[2])).as_matrix()
    pivot = np.asarray(BASE_YAW_PIVOT_XYZ)
    shift = np.array([delta[0], delta[1], 0.]) + yaw @ pivot - pivot
    slides = rotation @ shift
    return np.array([slides[0], slides[1], delta[2]])


def check_path(env, world, delta, base_initial, *, limits=None, held_body_id=None, attached_pairs=None):
    return check_exact_base_path(env, world, None, delta, base_initial,
                                 robot_root_name=MODEL_ROOT_BODY, joint_delta=base_joint_delta,
                                 limits=limits, held_body_id=held_body_id, close_start_may_leave=True,
                                 **({'attached_pairs': attached_pairs} if attached_pairs else {}))


def articulated_part(model, body):
    """The moving fixture part a geom's body belongs to: the nearest ancestor (or itself) with a hinge or slide
    joint, e.g. a drawer box or a door. None for static geometry."""
    import mujoco
    while body > 0:
        for j in range(int(model.body_jntadr[body]), int(model.body_jntadr[body]) + int(model.body_jntnum[body])):
            if int(model.jnt_type[j]) in (int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE)):
                return body
        body = int(model.body_parentid[body])
    return None


def gripper_geoms(model):
    """Every geom of the hand. 11-27: RoboCasa scenes have unnamed bodies (body_id2name -> None); the unguarded name
    crashed every gripper open/close/move_to near a grasped fixture in turn_off_stove (17 practices, 11-26)."""
    return [g for g in range(model.ngeom) if (model.geom_id2name(g) or '').startswith('gripper0_')
            or (model.body_id2name(int(model.geom_bodyid[g])) or '').startswith('gripper0_')]


def fixture_grasp(env, movable_bodies=frozenset()):
    """(part body, {(robot gripper geom, part geom)}) when BOTH Panda fingers press (force > 0) on the same
    articulated fixture part, else None. Free objects are excluded (they use the held-object path)."""
    import mujoco
    from openarm365_dev.world import is_descendant
    from .names import FINGER_GEOMS
    sim = env.sim;model = sim.model
    finger_of = {model.geom_name2id(g): finger for finger, pair in FINGER_GEOMS.items() for g in pair}
    touching = {}
    for index in range(sim.data.ncon):
        c = sim.data.contact[index]
        force = np.zeros(6);mujoco.mj_contactForce(model._model, sim.data._data, index, force)
        if force[0] <= 0:continue
        for fg, og in ((int(c.geom1), int(c.geom2)), (int(c.geom2), int(c.geom1))):
            if fg not in finger_of or og in finger_of:continue
            body = int(model.geom_bodyid[og])
            if (model.body_id2name(body) or '').startswith(('robot0_', 'gripper0_', 'mobilebase0_')):continue
            if any(is_descendant(model, body, m) for m in movable_bodies):continue
            part = articulated_part(model._model, body)
            if part is not None:touching.setdefault(part, set()).add(finger_of[fg])
    parts = [p for p, fingers in touching.items() if fingers == set(FINGER_GEOMS)]
    if len(parts) != 1:return None
    part = parts[0]
    gripper = gripper_geoms(model)
    geoms = [g for g in range(model.ngeom) if is_descendant(model, int(model.geom_bodyid[g]), part)]
    return part, frozenset((r, o) for r in gripper for o in geoms)
