"""Policy-facing Franka operation table and prompt, independent of OpenArm."""
from .environment import CAMERAS

OPERATIONS = {
    'sensors': {'get_observation', 'get_joint_positions', 'get_eef_pose',
                'get_gripper_width', 'get_base_pose', 'get_camera_frame'},
    'arm': {'move_joints', 'move_to_pose', 'move_delta'},
    'gripper': {'open', 'close', 'move_to'},
    'base': {'move_delta'},
}
SDK = dict(robot='PandaOmron', groups=list(OPERATIONS),
           operations={group: sorted(ops) for group, ops in OPERATIONS.items()},
           cameras=list(CAMERAS), arm_dof=7, quaternion='xyzw', pose_frame='world',
           gripper_width_range_m=[0., .08], finger_travel_range_m=[0., .04])
SDK_PROMPT = '''Use only `from robot_sdk import sensors, arm, gripper, base`.
PandaOmron has one 7-dof Panda arm, one parallel gripper, and a mobile base.
arm.move_joints(q7) takes seven absolute joint angles in radians.
arm.move_to_pose(pos, quat) takes a world position in metres and a unit xyzw quaternion.
arm.move_delta(dx=0, dy=0, dz=0, rotation_delta=None) translates in world axes
(each component at most 0.05 m); rotation_delta is a world rotation vector in
radians (each component at most 0.5). Omit it to keep the current orientation.
cuRobo performs IK and collision-free planning; the base and torso stay still
while the arm follows the planned joint trajectory.
gripper.open(), gripper.close(), gripper.move_to(width) command total aperture
in metres, 0..0.08 (each Panda finger travels 0..0.04).
base.move_delta(dx, dy, dyaw) moves in the current base XY frame, with yaw in
radians; maximum translation 0.20 m and yaw 0.30 rad per call. The whole robot
path is checked, including the Omron offset yaw pivot. The arm and torso hold.
sensors.get_observation() returns robot0_joint_pos, robot0_eef_pos,
robot0_eef_quat (xyzw), robot0_gripper_qpos, gripper_width, and base_pose.
Individual readings: get_joint_positions(), get_eef_pose(), get_gripper_width(),
get_base_pose(). get_camera_frame(camera_name) returns camera_name, data_base64 (PNG),
width, height, encoding='png'. Available cameras:
robot0_agentview_left, robot0_agentview_right, robot0_agentview_center,
robot0_eye_in_hand. Motion calls block and return None on completion.
Recoverable refusals return {ok: False, rejected: True, reason, diagnostics};
fatal execution or transport errors raise. Never bypass a rejected motion.
'''
