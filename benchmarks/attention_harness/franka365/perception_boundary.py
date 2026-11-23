"""Finite Panda proprioception only; simulator object state stays private."""
import math


def vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size or any(
            type(v) not in (int, float) or not math.isfinite(v) for v in value):
        raise ValueError('finite Franka proprioception required')
    return list(value)


def robot_values(value):
    sizes = dict(robot0_joint_pos=7, robot0_eef_pos=3, robot0_eef_quat=4, robot0_gripper_qpos=2)
    result = {key: vector(value[key], size) for key, size in sizes.items() if key in value}
    if 'gripper_width' in value:
        result['gripper_width'] = vector([value['gripper_width']], 1)[0]
    if 'base_pose' in value:
        pose = value['base_pose']
        result['base_pose'] = dict(position=vector(pose['position'], 3),
                                   quaternion_xyzw=vector(pose['quaternion_xyzw'], 4))
    return result
