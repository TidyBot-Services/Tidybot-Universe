"""Finite Panda proprioception and the shared 640x480 public vision schema."""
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


def vision_record(value):
    from openarm365_dev_v2.perception_boundary import vision_record as project
    from .oracle_perception import CAMERAS
    return project(value, cameras=CAMERAS)


def public_observation(obs):
    value = dict(embodiment='franka', robot=robot_values(obs['robot']))
    if 'perception' in obs:
        record = vision_record(obs['perception'])
        if record['camera_id'] != 'overview' or record['operation'] != 'segment_camera_3d':
            raise ValueError('public snapshot requires overview 3D detections')
        value['perception'] = record
    return with_fixture_state(value, obs)


def with_fixture_state(value, obs):
    """11-30 (owner): dev_capabilities.fixture_state is public (kettle on, burner on, door open ...). The worker adds it only
    for runs with that capability; it was then dropped here, so Dev and Eval never saw it (EASY15-luna2). Screened as a
    numeric tree like every other public observation."""
    state = obs.get('fixture_state')
    if isinstance(state, dict):
        from benchmarks.attention_harness.dev_agent_diagnostics import public_observation as screen
        value['fixture_state'] = screen(state)
    return value
