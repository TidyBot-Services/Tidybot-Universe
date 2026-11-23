"""PandaOmron bindings. Arm plans are in the arm mount, never the mobile frame."""

import numpy as np

ARM_JOINTS = tuple(f"robot0_joint{i}" for i in range(1, 8))
CUROBO_ARM_JOINTS = tuple(f"panda_joint{i}" for i in range(1, 8))
JOINT_NAMES = dict(zip(ARM_JOINTS, CUROBO_ARM_JOINTS))
JOINT_NAMES.update({
    "gripper0_right_finger_joint1": "panda_finger_joint1",
    "gripper0_right_finger_joint2": "panda_finger_joint2",
})
# Right finger uses a negative sim coordinate but a positive cuRobo opening.
JOINT_SIGNS = {name: (-1 if name.endswith("finger_joint2") else 1) for name in JOINT_NAMES}
# add_mobile_base relocates link0 under manipulator_mount; robot0_base is
# a model container, not the physical arm mount in this robosuite version.
LINK_NAMES = {f"robot0_link{i}": f"panda_link{i}" for i in range(8)}
LINK_NAMES.update({
    "robot0_right_hand": "panda_hand",
    "gripper0_right_right_gripper": "panda_gripper",
    "gripper0_right_leftfinger": "panda_leftfinger",
    "gripper0_right_rightfinger": "panda_rightfinger",
    "gripper0_right_eef": "panda_grip_site",
})
# Official Panda collision geoms, including fingertip pads, under PandaOmron's prefix.
FINGER_GEOMS = {finger: tuple('gripper0_right_' + name for name in (
    f'finger{index}_collision', f'finger{index}_pad_collision'))
    for index, finger in enumerate(('left', 'right'), 1)}
GRIP_SITE = "gripper0_right_grip_site"
TOOL_FRAME = "panda_grip_site"
SITE_NAMES = {GRIP_SITE: TOOL_FRAME}
ARM_MOUNT_BODY = "robot0_link0"
MODEL_ROOT_BODY = "robot0_base"
MOBILE_BASE_BODY = "mobilebase0_base"
BASE_JOINTS = tuple(f"mobilebase0_joint_mobile_{axis}" for axis in ("forward", "side", "yaw"))
TORSO_JOINT = "mobilebase0_joint_torso_height"
# omron_mobile_base.xml: yaw rotates about a point 0.21 m behind the base origin.
BASE_YAW_PIVOT_XYZ = (-0.21, 0.0, 0.0)


def body_pose(sim, body_name: str) -> np.ndarray:
    """World-from-body homogeneous transform, measured from the current sim."""
    body_id = sim.model.body_name2id(body_name)
    pose = np.eye(4)
    pose[:3, :3] = sim.data.body_xmat[body_id].reshape(3, 3)
    pose[:3, 3] = sim.data.body_xpos[body_id]
    return pose


def arm_mount_pose(sim) -> np.ndarray:
    """Mobile-base-from-panda_link0, including the current torso height.

    Measure again after base/torso movement; do not guess a fixed mount offset.
    Hold base and torso still while planning/executing the seven arm joints.
    """
    return np.linalg.inv(body_pose(sim, MOBILE_BASE_BODY)) @ body_pose(sim, ARM_MOUNT_BODY)
