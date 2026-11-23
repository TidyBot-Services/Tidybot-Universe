"""Robot proprioception and the four official cameras; no task state leakage."""
import base64
import io

import numpy as np
from scipy.spatial.transform import Rotation
from . import names
from .environment import CAMERAS, tcp_pose


def base_pose(env):
    pose = names.body_pose(env.sim, names.MOBILE_BASE_BODY)
    return dict(position=pose[:3, 3].tolist(),
                quaternion_xyzw=Rotation.from_matrix(pose[:3, :3]).as_quat().tolist())


def robot_observation(env, executor):
    # forward() only refreshes derived kinematics, but it perturbs the solver warm start
    # (~1e-12); restore it so a read never changes the state fingerprint.
    warmstart = getattr(env.sim.data, 'qacc_warmstart', None)
    warmstart = None if warmstart is None else warmstart.copy()
    env.sim.forward()
    if warmstart is not None:
        env.sim.data.qacc_warmstart[:] = warmstart
    pose = tcp_pose(env)
    return dict(robot0_joint_pos=executor.planner.state().tolist(),
                robot0_eef_pos=pose[:3, 3].tolist(),
                robot0_eef_quat=Rotation.from_matrix(pose[:3, :3]).as_quat().tolist(),
                robot0_gripper_qpos=np.asarray(env.sim.data.qpos[executor.finger_addresses]).tolist(),
                gripper_width=executor.gripper_width(), base_pose=base_pose(env))


def camera_frame(env, camera_name=CAMERAS[2]):
    from PIL import Image
    if camera_name not in CAMERAS:
        raise ValueError('Unknown PandaOmron camera')
    width, height = env.franka_camera_size
    rgb = env.sim.render(width=width, height=height, camera_name=camera_name, depth=False)[::-1].copy()
    if rgb.shape != (height, width, 3) or rgb.dtype != np.uint8:
        raise ValueError('Expected native RGB frame')
    data = io.BytesIO()
    Image.fromarray(rgb).save(data, format='PNG')
    return dict(camera_name=camera_name, width=width, height=height, encoding='png',
                data_base64=base64.b64encode(data.getvalue()).decode('ascii'))


def call(env, executor, operation, *args, **kwargs):
    if operation == 'get_camera_frame':
        return camera_frame(env, *args, **kwargs)
    if args or kwargs:
        raise ValueError('Proprioception methods take no arguments')
    observation = robot_observation(env, executor)
    return {
        'get_observation': lambda: observation,
        'get_joint_positions': lambda: observation['robot0_joint_pos'],
        'get_eef_pose': lambda: dict(position=observation['robot0_eef_pos'],
                                   quaternion_xyzw=observation['robot0_eef_quat']),
        'get_gripper_width': lambda: observation['gripper_width'],
        'get_base_pose': lambda: observation['base_pose'],
    }[operation]()
