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


MASK_TEXT = '''Masks use mask_format="npz", "raw" or "none"; decoded masks are (480,640)
float32 arrays, combined masks are uint8, and missing masks return None.
'''
# 11-25 (owner): the old sentence promised numpy arrays, but every array method is rejected by the validator.
MASK_TEXT_20261125 = '''Masks use mask_format="npz", "raw" or "none"; a decoded mask is a 480x640 grid
(row = pixel y, column = pixel x; 1.0 inside the object), combined masks hold 0/1,
and missing masks return None. Array methods (.sum(), .nonzero(), .tolist(), ...)
are rejected like any other method call. What works: m.shape, m[y][x] or m[y, x],
comparisons such as m[y][x] > 0.5, max(m[y]) for one row, sum(sum(m > 0.5)) for the
pixel count, and loops over rows. bbox, pixel_center and position_3d are usually enough.
'''


UNCAPPED_RULE = ('No per-call size cap: a move is refused only by a physical check, with a named reason '
                 '(official_ik_non_success / ik_joint_margin_below_execution_limit / ik_path_joint_jump = unreachable '
                 'goal, base_path_rejected = base sweep collision, a collision or derivative-limit planner reason), '
                 'or stops on a measured joint-velocity / limit check (MotionAborted). Inputs must be finite; '
                 'numeric sanity bounds: arm 2 m / pi rad, base 10 m / 2 pi rad.')
UNCAPPED_TEXT = (
    ('(each component at most 0.30 m); rotation_delta is a world rotation vector in\n'
     'radians (each component at most 0.5). Omit it to keep the current orientation.\n',
     '(any size; one move is planned and executed as one collision-checked motion); rotation_delta is a\n'
     'world rotation vector in radians (any size). Omit it to keep the current orientation.\n'),
    ('radians; maximum translation 0.60 m and yaw 0.60 rad per call. The whole robot\n'
     'path is checked, including the Omron offset yaw pivot. The arm and torso hold.\n',
     'radians, any size per call. The whole robot path is checked, including the Omron offset\n'
     'yaw pivot. The arm and torso hold.\n' + UNCAPPED_RULE + '\n'),
)


# 11-27: the old sentence said motion calls return None; every one returns a dict, and several readings had no
# documented shape (agents indexed get_eef_pose()[0] or read .position off a dict). Shapes measured from 11-26 traces.
MOTION_RETURNS_OLD = 'Motion calls block and return None on completion.'
MOTION_RETURNS_20261127 = (
    'Motion calls block until done and return a dict: {ok, rejected} for gripper calls and base.move_delta, '
    '{ok, rejected, status, reason} for arm calls and base.navigate_to. Every return value is plain JSON '
    '(dict, list, float), so read fields with ["key"], not attributes. Readings: get_eef_pose() and get_base_pose() '
    'return {"position": [x, y, z], "quaternion_xyzw": [x, y, z, w]} (WORLD); get_joint_positions() a list of 7 '
    'floats; get_gripper_width() a float in metres; yolo.to_world(...) a list [x, y, z]; yolo.measure(...) a dict '
    '(or None) and base.placements(...) a list of dicts with the keys named below.')

# 11-27 (owner): a held object out of two-finger contact for 50 ms no longer ends the practice.
DROPPED_TEXT = ('While the hand holds an object, an arm or base motion whose grip loses two-finger contact for 50 ms '
                'stops and returns {"ok": false, "status": "dropped", "reason": "held_object_lost"}; the arm is held '
                'still, the hand counts as empty and the program continues, so check the result after a carry.')

# 11-27 (owner): a measured joint-velocity overshoot no longer ends the practice (the transport made MotionAborted fatal).
VELOCITY_STOPPED_TEXT = ('A motion that overshoots a measured joint-velocity limit stops, the arm is held at rest and '
                         're-checked, and it returns {"ok": false, "status": "stopped", "reason": "velocity_limit"}; the '
                         'program continues (slow down with speed=, or move a shorter way).')
MOTION_ABORTED_OLD = 'or stops on a measured joint-velocity / limit check (MotionAborted).'
MOTION_ABORTED_20261127C = ('or stops on a measured joint-velocity check (status "stopped", reason "velocity_limit"; '
                            'a joint-limit breach still ends the practice).')



def limits_text_20261127d(config):
    """11-27 (owner, items 2-6). The bounds named here are the ones the executor enforces for this run."""
    long = (config or {}).get('arm_motion', 'short') == 'long'
    return ('A motion held back before its goal (the arm stays more than ' + ('12' if long else '4') + ' mrad from it) '
            'stops and returns {"ok": false, "status": "stopped", "reason": "endpoint_not_reached"}; the program continues. '
            'arm.move_to(..., contact=True) is a contact motion (press, push, insert): new contact does not stop it; '
            'every other check still applies. A held object may shift up to ' + ('25 mm / 0.25 rad' if long else
            '10 mm / 0.1 rad') + ' in the hand before the practice fails. A base move that starts with the arm or hand '
            'within 3 mm of something may still move away from it (never closer).')


# 11-27 (owner: "我同意"): no limit on how far a held object shifts or turns in the hand; only a drop ends the carry.
HELD_ENVELOPE_SENTENCE_D = 'in the hand before the practice fails.'
HELD_SHIFT_TEXT_E = ('A held object may shift or turn in the hand without limit; only losing two-finger contact for '
                     '50 ms ends the carry (status "dropped").')

# 11-27 (owner: "按照你的推荐来"): base settle / endpoint, joint position limit and a two-object grasp no longer end the
# practice; the arm may sway while the base moves.
MOTION_ABORTED_20261127F = ('or stops on a measured joint-velocity or joint-position-limit check (status "stopped", '
                            'reason "velocity_limit" or "joint_limit"; the arm is brought back just inside its range).')
MOTION_STOPS_TEXT_F = ('A base move (base.move_delta, base.navigate_to) that does not settle in time or ends more than '
                       '5 mm / 5 mrad from its target stops and returns {"ok": false, "status": "stopped", "reason": '
                       '"base_not_settled" or "endpoint_not_reached"}; the program continues from where the base is. '
                       'Closing on two objects at once holds the one nearest the grip point.')


def limits_text_20261127e(config):
    """Revision 27e: 27d's text with the held-object envelope sentence replaced (the executor no longer has one)."""
    text = limits_text_20261127d(config)
    start = text.index(' A held object may shift up to ')
    end = text.index(HELD_ENVELOPE_SENTENCE_D, start) + len(HELD_ENVELOPE_SENTENCE_D)
    return text[:start] + ' ' + HELD_SHIFT_TEXT_E + text[end:]

def prompt(config):
    """Document the frozen motion envelope, including explicitly short runs."""
    text = SDK_PROMPT
    from ..dev_capability_switches import enabled as capability_enabled
    if capability_enabled(config, 'uncapped_moves'):
        # 11-25 (owner in person, item 13): no per-call size cap; the physical checks bound each move.
        for old, new in UNCAPPED_TEXT:
            if old not in text:raise ValueError('uncapped_moves: SDK text changed')
            text = text.replace(old, new)
    elif config.get('arm_motion', 'short') != 'long':
        text = text.replace('0.30 m)', '0.05 m)').replace(
            'maximum translation 0.60 m and yaw 0.60 rad',
            'maximum translation 0.20 m and yaw 0.30 rad')
    from ..dev_capability_switches import enabled as _enabled
    if _enabled(config, 'no_curobo'):
        if CUROBO_SENTENCE not in text:raise ValueError('no_curobo: SDK text changed')
        text = text.replace(CUROBO_SENTENCE, NO_CUROBO_SENTENCE)
    from ..dev_tasks import sdk_docs_revised
    if sdk_docs_revised(config):
        if MASK_TEXT not in text:raise ValueError('sdk_docs_revision: mask text changed')
        text = text.replace(MASK_TEXT, MASK_TEXT_20261125)
    if sdk_docs_revised(config, '2026-11-27'):
        if MOTION_RETURNS_OLD not in text:raise ValueError('sdk_docs_revision: motion return text changed')
        text = text.replace(MOTION_RETURNS_OLD, MOTION_RETURNS_20261127)
    if sdk_docs_revised(config, '2026-11-27b'):
        text = text.replace(MOTION_RETURNS_20261127, MOTION_RETURNS_20261127 + ' ' + DROPPED_TEXT)
    if sdk_docs_revised(config, '2026-11-27c'):
        text = text.replace(MOTION_RETURNS_20261127, MOTION_RETURNS_20261127 + ' ' + VELOCITY_STOPPED_TEXT)
        text = text.replace(MOTION_ABORTED_OLD, MOTION_ABORTED_20261127C)
    if sdk_docs_revised(config, '2026-11-27f'):
        text = text.replace(MOTION_RETURNS_20261127, MOTION_RETURNS_20261127 + ' ' + limits_text_20261127e(config)
                            + ' ' + MOTION_STOPS_TEXT_F)
        text = text.replace(MOTION_ABORTED_20261127C, MOTION_ABORTED_20261127F)  # only where the primitives text is
    elif sdk_docs_revised(config, '2026-11-27e'):
        text = text.replace(MOTION_RETURNS_20261127, MOTION_RETURNS_20261127 + ' ' + limits_text_20261127e(config))
    elif sdk_docs_revised(config, '2026-11-27d'):
        text = text.replace(MOTION_RETURNS_20261127, MOTION_RETURNS_20261127 + ' ' + limits_text_20261127d(config))
    from openarm365_dev_v2.python_extras import enabled as extras
    if extras(config):
        # item 8 (owner 11-25): python_extras ON; docs/tools.md "Policy source rules" lists the exact names.
        first = 'Use only `from robot_sdk import sensors, arm, gripper, base, yolo`.\n'
        if first not in text:raise ValueError('python_extras: import text changed')
        text = text.replace(first, first + PYTHON_EXTRAS_TEXT, 1)
    return text + capability_text(config)


# ---- 11-25 (owner, items 5-7): switchable motion tools. Configs without dev_capabilities keep the table above. ----
PRIMITIVE_OPERATIONS = {'arm': {'move_to'}, 'base': {'navigate_to'}, 'gripper': {'grasp'}, 'yolo': {'measure'}}
PLACEMENT_OPERATIONS = {'base': {'placements'}}
BASE_PROBES = ('observe', 'segment_camera_3d')
MOTION_PROBES = ('ik_check', 'plan_dry_run')
PLACEMENT_PROBES = ('base_placement',)


def operations(config=None):
    """The policy SDK table for this run: the frozen table plus every switched-on capability."""
    from ..dev_capability_switches import enabled
    table = {group: set(ops) for group, ops in OPERATIONS.items()}
    for name, extra in (('base_placement', PLACEMENT_OPERATIONS), ('motion_primitives', PRIMITIVE_OPERATIONS)):
        if enabled(config, name):
            for group, ops in extra.items():
                table[group] |= ops
    return table


def probes(config=None):
    """Probes the Franka broker serves for this run (published in task.json for docs/devtool.py)."""
    from ..dev_capability_switches import enabled
    # no_curobo (owner A/B, item 14): ik_check / plan_dry_run are cuRobo IK/planning, so they are hidden.
    motion = MOTION_PROBES if enabled(config, 'motion_probes') and not enabled(config, 'no_curobo') else ()
    return BASE_PROBES + motion + (PLACEMENT_PROBES if enabled(config, 'base_placement') else ())


# Verified from robosuite panda_gripper.xml: grip_site sits in `eef` (identity in right_gripper); the finger
# bodies are rotated +90 deg about z and slide along their y, i.e. along the TCP x axis.
GRIPPER_FRAME = dict(tcp='gripper0_right_grip_site', approach_axis='tcp +z', closing_axis='tcp x',
                     pad_past_tcp_m=.0044, fingertip_past_tcp_m=.013, top_down_quaternion_xyzw='[cos(yaw/2), sin(yaw/2), 0, 0]')


def metadata(config=None):
    """SDK metadata (sealed): the frozen SDK dict unless a capability is on."""
    table = operations(config)
    if table == {group: set(ops) for group, ops in OPERATIONS.items()} and probes(config) == BASE_PROBES:
        return SDK
    value = dict(SDK, operations={group: sorted(ops) for group, ops in table.items()}, probes=list(probes(config)))
    value['yolo'] = dict(SDK['yolo'], operations=sorted(table['yolo']))
    value['gripper_frame'] = dict(GRIPPER_FRAME)
    from ..dev_capability_switches import enabled
    if enabled(config, 'no_curobo'):
        value['motion_layer'] = dict(no_curobo=True, ik='kinematic damped least squares (MuJoCo), joint limits with margin',
                                     controller='robosuite joint-position, straight joint-space path, stops on new contact')
    return value


GRIPPER_FRAME_TEXT = '''Gripper frame: get_eef_pose()/move_to_pose use the TCP (grip site, between the finger pads).
Its +z axis is the approach direction (out of the hand toward the fingertips); both fingers close
along its x axis; y = z cross x. The finger pads reach ~0.5 cm, the finger tips ~1.3 cm past the TCP along +z. A top-down
grasp whose fingers close along WORLD direction yaw (radians from world +x) has
x = (cos yaw, sin yaw, 0), y = (sin yaw, -cos yaw, 0), z = (0, 0, -1), i.e. quaternion
xyzw = (cos(yaw/2), sin(yaw/2), 0, 0). Close across the object's SHORT side.
'''
MOTION_PROBES_TEXT = '''Planning probes (read-only, reset scene, never step physics; docs/tools.md has the CLI):
ik_check {"target": {"position": [x,y,z], "quaternion_xyzw": [x,y,z,w]}, optional "base_offset":
{"dx","dy","dyaw"}} asks cuRobo IK whether the TCP pose is reachable, collision-free, with the
execution joint margin, from the reset base (or the base moved by base_offset, probe-only, at most
0.6 m / 0.9 rad, path-checked in per-call steps). plan_dry_run {"action": {"group": "arm"|"base",
"operation": "move_delta"|"move_to_pose"|"move_joints", "args": [...], "kwargs": {...}}, optional
"base_offset"} plans the action exactly as an execution would, without moving.
'''
PLACEMENT_TEXT = '''Base placement: base.placements(position, quaternion_xyzw=None, top=5) and the base_placement
probe {"target": {"position": [x,y,z], optional "quaternion_xyzw"}, optional "top"} return up to
`top` (1..8) feasible base poses for a WORLD TCP target, best first. Each has base_pose {x, y, yaw}
(WORLD), delta {dx, dy, dyaw} from the current base in the current base frame (as base.move_delta
takes it; may need several calls), minimum_joint_margin_rad, travel_m, base_clearance_m, steps.
A pose is listed only if the base path to it is collision-checked clear (the same check as every
base call) and the arm reaches the target from it (kinematic IK, joint limits with the execution
margin). collision_free_goal says whether cuRobo's collision-checked IK also accepts that arm goal
(often false for low grasps right above a surface: its collision padding). Omit quaternion_xyzw for
a top-down target with the fingers closing across the robot-to-target direction. Read-only.
'''
PRIMITIVES_TEXT = '''Light motion primitives (no cuRobo trajectory per step; joint-limit, velocity, drift,
held-object and endpoint checks still apply; use arm.move_to_pose/move_delta when the path itself
must avoid obstacles):
arm.move_to(position, quaternion_xyzw=None, speed=0.5) solves a kinematic IK once for the TCP goal
(joint limits with the execution margin; no collision model) and drives the robosuite joint-position
controller straight there in joint space (peak joint speed = speed x half the joint velocity limit). Omitted quaternion keeps the
current orientation. It stops at the first new contact of an arm or hand link with the scene
(fingers touching a movable object do not stop it) and returns {ok, status: "reached" or
"stopped", reason}. Best for short clear moves: final approach, lift, retreat.
base.navigate_to(position, quaternion_xyzw=None) drives the base, in collision-checked
base.move_delta steps, to the best pose base.placements(...) finds for that TCP target (give the
grasp point itself, not a point above it); returns {ok, status, reason}.
yolo.measure(text_prompt, camera_id=None, near=None) segments the object (the one nearest WORLD
point `near` if several match) and measures its visible depth points in WORLD: position (centre),
top_z, bottom_z, size [long, short, height] in metres, grasp_yaw_rad (top-down, closing across the
short side), axis [x,y,z] (unit long axis; for a handle, the handle axis), points, camera_id.
Returns None when nothing matches or too few points are visible.
gripper.grasp(position, yaw=None, side=False, text_prompt=None) grasps at WORLD `position`. yaw None:
measure first (text_prompt names the object; else the nearest visible object). Top-down (default):
open, pre-grasp 10 cm above (cuRobo-planned; straight move_to if cuRobo refuses), straight move_to
descent, close, 10 cm move_to lift.
side=True (handles, knobs): horizontal approach from the robot toward the part, fingers closing
across the measured part axis, no lift. Returns {ok, status: "grasped"|"contact"|"missed"|"stopped",
reason, heading_used_rad}.
'''


def capability_text(config):
    from ..dev_capability_switches import enabled
    text = ''
    if enabled(config, 'motion_probes') and not enabled(config, 'no_curobo'):text += MOTION_PROBES_TEXT
    if enabled(config, 'base_placement'):text += PLACEMENT_TEXT
    if enabled(config, 'motion_primitives'):text += PRIMITIVES_TEXT
    if enabled(config, 'held_base_motion'):text += HELD_BASE_MOTION_TEXT
    if enabled(config, 'no_curobo'):
        text = no_curobo_text(text)
    if enabled(config, 'contact_force_stop'):text += CONTACT_FORCE_STOP_TEXT
    if enabled(config, 'contact_details'):text += CONTACT_DETAILS_TEXT
    return GRIPPER_FRAME_TEXT + text if text else ''


# 11-28: switchable (dev_capabilities); configs without the keys keep their sealed text.
CONTACT_DETAILS_TEXT = '''An arm move stopped by contact also says what touched:
{"ok": false, "status": "stopped", "reason": "arm_contact", "contact": {"robot_part": "arm link 6"|"hand"|
"left finger"|"right finger"|..., "touched": "<scene body name>", "force_n": <contact force, N>,
"hand_stopped_at": [x, y, z] (TCP, WORLD)}}. Use it to move that part clear of that body. When the contact
is at the move's own target (within 5 cm of its goal), "contact" also has "hint": "this contact is at the move
target; to touch a target, use contact=True".
'''
CONTACT_FORCE_STOP_TEXT = '''Contact stop threshold: a new arm or hand contact stops a move only when its force is above
10 N; a lighter touch lets the move continue.
'''


CUROBO_SENTENCE = '''cuRobo performs IK and collision-free planning; the base and torso stay still
while the arm follows the planned joint trajectory.
'''
NO_CUROBO_SENTENCE = '''No motion planner in this run (no_curobo): arm.move_delta, arm.move_to_pose and arm.move_joints
run exactly like arm.move_to: one kinematic IK solve (joint limits with margin, no collision model),
then a straight joint-space move by the robosuite joint-position controller that STOPS at the first
new contact of an arm or hand link with the scene and returns {ok, status: "reached"|"stopped",
reason}. Nothing plans around obstacles for you: move in clear straight segments (lift, then
travel, then descend). Base moves keep their full collision-checked path.
'''


def no_curobo_text(text):
    """Capability docs with every cuRobo-only behaviour removed (no_curobo)."""
    text = text.replace('''Light motion primitives (no cuRobo trajectory per step; joint-limit, velocity, drift,
held-object and endpoint checks still apply; use arm.move_to_pose/move_delta when the path itself
must avoid obstacles):
''', '''Light motion primitives (joint-limit, velocity, drift, held-object and endpoint checks apply; in this
run every arm call moves this way):
''')
    text = text.replace('open, pre-grasp 10 cm above (cuRobo-planned; straight move_to if cuRobo refuses), straight move_to\n',
                        'open, straight move_to to a pre-grasp 10 cm above, straight move_to\n')
    text = text.replace("collision_free_goal says whether cuRobo's collision-checked IK also accepts that arm goal\n"
                        '(often false for low grasps right above a surface: its collision padding). ', '')
    return text


HELD_BASE_MOTION_TEXT = '''Base motion while grasping: a held free object moves with the robot and is checked against the
scene as part of it. When both finger pads grip a drawer or door handle (gripper.close or grasp on
it), base.move_delta treats that part as attached to the gripper: the finger-vs-part contact no
longer rejects the base move, the base pulls the part along its slide or hinge, and every other robot
link against that part, and everything against the rest of the scene, is still checked. Pull along
the part's direction of travel; joint, drift and held-object checks still stop a move that strains.
'''


PYTHON_EXTRAS_TEXT = '''Also allowed: `import math` / `from math import sqrt, atan2, pi`, list append/extend/pop/index,
str lower/upper/strip/split/startswith/endswith/replace/join and '...'.format(...) on a string
literal (exact list: docs/tools.md, Policy source rules). No other module (no numpy).
'''
