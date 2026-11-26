"""Official pretrain scene replay with absolute arm targets and a velocity base."""
from copy import deepcopy
import json

import numpy as np

from . import names

CAMERAS = ('robot0_agentview_left', 'robot0_agentview_right',
           'robot0_agentview_center', 'robot0_eye_in_hand')


def controller_config():
    from robosuite.controllers import load_composite_controller_config
    config = deepcopy(load_composite_controller_config(robot='PandaOmron'))
    # load_composite_controller_config flattens the arms dictionary.
    config['body_parts']['right'] = dict(
        type='JOINT_POSITION', input_type='delta', input_max=1, input_min=-1,
        output_max=.05, output_min=-.05, kp=1500, damping_ratio=1,
        impedance_mode='fixed', interpolation=None, ramp_ratio=.2,
        gripper={'type': 'GRIP'})
    config['body_parts']['base']['type'] = 'JOINT_VELOCITY_LEGACY'
    return config


def activate_absolute(env):
    for part in ('right', 'torso'):
        controller = env.robots[0].composite_controller.part_controllers[part]
        controller.input_type = 'absolute'
        controller.set_goal(np.array(env.sim.data.qpos[controller.qpos_index], copy=True))


def create_env(record, *, camera_width=640, camera_height=480, control_freq=20):
    """Rebuild a scene without changing its model, distribution, or upstream success."""
    import robocasa  # Register official tasks.
    import robosuite
    from robocasa.scripts.dataset_scripts.playback_dataset_hdf5 import reset_to
    from .tasks import TASKS_BY_ENV
    if record['robots'] != 'PandaOmron' or record['split'] != 'pretrain':
        raise ValueError('Expected a PandaOmron pretrain scene record')
    task = TASKS_BY_ENV[record['task_env_name']]
    env = robosuite.make(
        env_name=task.env_name, robots='PandaOmron', seed=record['base_seed'],
        obj_instance_split='pretrain', layout_ids=-2, style_ids=-2,
        controller_configs=controller_config(), has_renderer=False,
        has_offscreen_renderer=True, ignore_done=True, use_object_obs=True,
        use_camera_obs=False, camera_names=list(CAMERAS),
        camera_widths=camera_width, camera_heights=camera_height,
        randomize_cameras=False, generative_textures=None,
        initialization_noise=None, control_freq=control_freq, horizon=task.horizon)
    original_reset = env.reset

    def reset(*args, **kwargs):
        # Upstream reset uses zero actions to settle the kitchen. As in OpenArm,
        # zero must mean hold, never drive the absolute arm target to zero.
        if env.robots[0] is not None:
            for part in ('right', 'torso'):
                env.robots[0].composite_controller.part_controllers[part].input_type = 'delta'
        result = original_reset(*args, **kwargs)
        activate_absolute(env)
        return result

    env.reset = reset
    try:
        reset_to(env, dict(ep_meta=json.dumps(deepcopy(record['ep_meta'])),
                           model=record['model_xml'], states=np.asarray(record['initial_state'])))
        env.sim.forward()
        # 11-26 (user: the 3D kettle was 1.5 m from where the overview shows it): reset_to loads the scene record's own
        # model into env.sim, while env.model is still the kitchen robosuite.make sampled from base_seed (same layout,
        # other appliance placements). The model that runs is this one; the recording saves it (worker.py scene.xml).
        env.scene_xml = env.edit_model_xml(record['model_xml'])
        activate_absolute(env)
        for camera in CAMERAS:
            env.sim.model.camera_name2id(camera)
        env.franka_camera_size = (camera_width, camera_height)
        return env
    except BaseException:
        env.close()
        raise


def mount_pose(env):
    # Keep the measured mobile-from-arm transform explicit: robot0_base is
    # merely a container, and the torso height is part of this transform.
    return names.body_pose(env.sim, names.MOBILE_BASE_BODY) @ names.arm_mount_pose(env.sim)


def tcp_pose(env):
    sid = env.sim.model.site_name2id(names.GRIP_SITE)
    pose = np.eye(4)
    pose[:3, :3] = env.sim.data.site_xmat[sid].reshape(3, 3)
    pose[:3, 3] = env.sim.data.site_xpos[sid]
    return pose
