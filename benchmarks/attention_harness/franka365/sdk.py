"""Policy-facing Franka operation table and prompt, independent of OpenArm."""
from .environment import CAMERAS

OPERATIONS = {
    'sensors': {'get_observation', 'get_joint_positions', 'get_eef_pose',
                'get_gripper_width', 'get_base_pose', 'get_camera_frame'},
    'arm': {'move_joints', 'move_to_pose', 'move_delta'},
    'gripper': {'open', 'close', 'move_to'},
    'base': {'move_delta'},
    'yolo': {'segment_camera_3d', 'segment_camera', 'to_world'},
}
SDK = dict(robot='PandaOmron', groups=list(OPERATIONS),
           operations={group: sorted(ops) for group, ops in OPERATIONS.items()},
           cameras=list(CAMERAS), arm_dof=7, quaternion='xyzw', pose_frame='world',
           gripper_width_range_m=[0., .08], finger_travel_range_m=[0., .04],
           yolo=dict(operations=['segment_camera_3d', 'segment_camera', 'to_world'],
                     cameras=['overview', 'right_wrist', *CAMERAS],
                     frame='camera_optical', width=640, height=480))
SDK_PROMPT = '''Use only `from robot_sdk import sensors, arm, gripper, base, yolo`.
PandaOmron has one 7-dof Panda arm, one parallel gripper, and a mobile base.
arm.move_joints(q7) takes seven absolute joint angles in radians.
arm.move_to_pose(pos, quat) takes a world position in metres and a unit xyzw quaternion.
arm.move_delta(dx=0, dy=0, dz=0, rotation_delta=None) translates in world axes
(each component at most 0.30 m); rotation_delta is a world rotation vector in
radians (each component at most 0.5). Omit it to keep the current orientation.
cuRobo performs IK and collision-free planning; the base and torso stay still
while the arm follows the planned joint trajectory.
gripper.open(), gripper.close(), gripper.move_to(width) command total aperture
in metres, 0..0.08 (each Panda finger travels 0..0.04).
base.move_delta(dx, dy, dyaw) moves in the current base XY frame, with yaw in
radians; maximum translation 0.60 m and yaw 0.60 rad per call. The whole robot
path is checked, including the Omron offset yaw pivot. The arm and torso hold.
sensors.get_observation() returns robot0_joint_pos, robot0_eef_pos,
robot0_eef_quat (xyzw), robot0_gripper_qpos, gripper_width, and base_pose.
Individual readings: get_joint_positions(), get_eef_pose(), get_gripper_width(),
get_base_pose(). get_camera_frame(camera_name) returns camera_name, data_base64 (PNG),
width, height, encoding='png'. Available cameras:
robot0_agentview_left, robot0_agentview_right, robot0_agentview_center,
robot0_eye_in_hand. Motion calls block and return None on completion.
Camera frames default to 640x480 (the configured camera_width/camera_height).
yolo.segment_camera_3d(text_prompt, camera_id=None, confidence=0.3,
save_visualization=True, depth_region_size=5, mask_format="npz") returns
SegmentationValue3D with detections, class_names, image_shape, intrinsics,
inference_time and total_masks. Detections have class_name, confidence,
bbox [x1,y1,x2,y2] in pixels, area, has_mask, mask, pixel_center,
position_3d [x,y,z] and depth_meters in camera OPTICAL metres
(x right, y down, z forward). Use yolo.to_world(detection, camera_id) before
WORLD motion; pass the camera that captured the detection and convert before moving.
yolo.segment_camera(text_prompt, camera_id=None, confidence=0.3,
save_visualization=True, mask_format="none") returns SegmentationValue (2D).
Both results support get_by_class(name), class_names, get_masks(),
get_mask_for(name), get_combined_mask(threshold=0.5); the 3D result also supports
get_closest(class_name=None). These are pure local result helpers, not yolo methods.
Masks use mask_format="npz", "raw" or "none"; decoded masks are (480,640)
float32 arrays, combined masks are uint8, and missing masks return None.
YOLO cameras: robot0_agentview_left, robot0_agentview_right,
robot0_agentview_center, robot0_eye_in_hand; overview (default) aliases
robot0_agentview_center, right_wrist aliases robot0_eye_in_hand. All YOLO
renders are 640x480, independent of the raw camera-frame configuration.
Look with semantic classes separated by commas, e.g.
yolo.segment_camera_3d('drawer handle, apple', 'overview'). Objects and visible
fixtures/parts use semantic labels, never internal task role names. Matching is
exact after article/plural normalisation or frozen common synonyms.
If empty, try another camera, move the base safely during an execution, or ask for help.
Calls are read-only and never step physics. Records carry source vision,
provider oracle, frame camera_optical and an annotated_frame audit reference.
Only visible detections are public; hidden poses, fixture joint/door states and
unmatched inventories are unavailable. Robot observations remain proprioception only.
Recoverable refusals return {ok: False, rejected: True, reason, diagnostics};
fatal execution or transport errors raise. Never bypass a rejected motion.
'''


def prompt(config):
    """Document the frozen motion envelope, including explicitly short runs."""
    if config.get('arm_motion', 'short') == 'long':
        return SDK_PROMPT
    return SDK_PROMPT.replace('0.30 m)', '0.05 m)').replace(
        'maximum translation 0.60 m and yaw 0.60 rad',
        'maximum translation 0.20 m and yaw 0.30 rad')
