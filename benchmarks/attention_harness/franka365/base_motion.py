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


def check_path(env, world, delta, base_initial, *, limits=None, held_body_id=None):
    return check_exact_base_path(env, world, None, delta, base_initial,
                                 robot_root_name=MODEL_ROOT_BODY, joint_delta=base_joint_delta,
                                 limits=limits, held_body_id=held_body_id)
