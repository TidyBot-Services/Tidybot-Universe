"""Shared public projections. Legacy raw poses are never a fallback."""
import math
import re

from .oracle_perception import CAMERAS, ROLE, normalize

ROBOT_KEY = re.compile(r'robot0_(?:left|right)_(?:eef_pos|eef_quat|joint_pos|gripper_qpos)$')


def robot_values(value):
    result = {}
    for key, vector in value.items():
        if not ROBOT_KEY.fullmatch(key): continue
        size = 4 if key.endswith('_eef_quat') else 7 if key.endswith('_joint_pos') else 2 if key.endswith('_gripper_qpos') else 3
        if not isinstance(vector, (list, tuple)) or len(vector) != size or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in vector):
            raise ValueError('finite robot proprioception required')
        result[key] = list(vector)
    return result


def vision_record(value, *, cameras=CAMERAS):
    if not isinstance(value, dict) or value.get('source') != 'vision' or value.get('provider') != 'oracle':
        raise ValueError('public observation requires vision/oracle detections')
    if value.get('frame') != 'camera_optical' or value.get('camera_id') not in cameras:
        raise ValueError('public observation requires a Dev optical camera')
    result = value['result']
    three_d = value.get('operation', 'segment_camera_3d') != 'segment_camera'
    fields = ('class_name', 'confidence', 'bbox', 'area', 'has_mask', 'mask') + (
        ('position_3d', 'depth_meters', 'pixel_center') if three_d else ('mask_shape',))
    rows = []
    for row in result['detections']:
        if set(row) != set(fields) or not isinstance(row['class_name'], str) or not row['class_name'].strip() or ROLE.fullmatch(normalize(row['class_name'])):
            raise ValueError('invalid public detection schema')
        for key, size in ([('bbox', 4), ('position_3d', 3), ('pixel_center', 2)] if three_d else [('bbox', 4)]):
            if not isinstance(row[key], list) or len(row[key]) != size or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in row[key]):
                raise ValueError('finite detection vector required')
        if type(row['confidence']) not in (int, float) or row['confidence'] != 1.0 or three_d and (row['depth_meters'] != row['position_3d'][2] or row['depth_meters'] <= 0):
            raise ValueError('invalid oracle confidence/depth')
        if type(row['area']) not in (int, float) or not math.isfinite(row['area']) or not 40 <= row['area'] <= 640 * 480:
            raise ValueError('invalid visible mask area')
        if type(row['has_mask']) is not bool or row['has_mask'] != (row['mask'] is not None):
            raise ValueError('invalid mask availability')
        # Public logs omit masks; full SDK calls retain decoded arrays over RPC.
        projected = {k: row[k] for k in fields} | {'mask': None, 'has_mask': False}
        if not three_d: projected['mask_shape'] = None
        rows.append(projected)
    result_fields = {'detections', 'image_shape', 'inference_time', 'total_masks',
                     'intrinsics' if three_d else 'classes'}
    if set(result) != result_fields or result['image_shape'] != [480, 640, 3]:
        raise ValueError('invalid public segmentation result schema')
    if type(result['inference_time']) not in (int, float) or not math.isfinite(result['inference_time']) or result['inference_time'] < 0:
        raise ValueError('invalid inference time')
    if type(result['total_masks']) is not int or result['total_masks'] != sum(r['has_mask'] for r in result['detections']):
        raise ValueError('invalid total_masks')
    metadata = dict(image_shape=[480, 640, 3], inference_time=result['inference_time'], total_masks=0)
    if three_d:
        intrinsics = result['intrinsics']
        if not isinstance(intrinsics, dict) or set(intrinsics) != {'fx', 'fy', 'ppx', 'ppy', 'width', 'height', 'depth_scale'} or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in intrinsics.values()):
            raise ValueError('invalid camera intrinsics')
        if intrinsics['fx'] <= 0 or intrinsics['fy'] <= 0 or (intrinsics['width'], intrinsics['height']) != (640, 480):
            raise ValueError('invalid camera intrinsics')
        metadata['intrinsics'] = dict(intrinsics)
    else:
        if not isinstance(result['classes'], list) or any(not isinstance(c, str) for c in result['classes']):
            raise ValueError('invalid queried classes')
        # Queries may contain private internal role names. Public evidence only
        # needs the visible semantic classes, never an unmatched inventory.
        metadata['classes'] = list(dict.fromkeys(r['class_name'] for r in rows))
    annotation = value.get('annotated_frame', {})
    file = annotation.get('file', '')
    camera_pattern = '|'.join(re.escape(camera) for camera in cameras)
    if not re.fullmatch(r'perception/\d{6}-(?:' + camera_pattern + r')\.jpg', file):
        raise ValueError('invalid annotated frame path')
    digest = annotation.get('sha256', '')
    if not re.fullmatch(r'[a-f0-9]{64}', digest): raise ValueError('invalid annotation digest')
    return dict(source='vision', provider='oracle', frame='camera_optical', camera_id=value['camera_id'],
                operation='segment_camera_3d' if three_d else 'segment_camera', result=dict(detections=rows, **metadata), annotated_frame={'file': file, 'sha256': digest})


def public_observation(obs):
    if obs.get('embodiment') == 'franka':
        from benchmarks.attention_harness.franka365.perception_boundary import public_observation as franka_observation
        return franka_observation(obs)
    record = vision_record(obs['perception'])
    if record['camera_id'] != 'overview' or record['operation'] != 'segment_camera_3d':
        raise ValueError('public snapshot requires overview 3D detections')
    return dict(robot=robot_values(obs['robot']), perception=record)


def public_state(row):
    """Proprioceptive telemetry only; attachment and fixture state stay private."""
    keys = {'request_id', 'physics_step', 'qpos', 'qvel', 'base_qpos', 'gripper_qpos',
            'gripper_qvel', 'tcp', 'mimic_error_m', 'mimic_bound_m', 'joint_tracking_error_rad'}
    return {k: v for k, v in row.items() if k in keys}


def public_feedback(trace, *, base_yaw_visible=False):
    """Preserve call order and timestamps; never project legacy object poses."""
    from benchmarks.attention_harness.dev_loop import public_feedback as legacy_feedback, event_projection
    value = legacy_feedback(dict(status=trace.get('status'), error=trace.get('error'), sdk_events=[]),
                            base_yaw_visible=base_yaw_visible)
    for event in public_sdk_events(trace.get('sdk_events', [])):
        if event.get('source') == 'yolo' or event.get('operation') == 'find_fixtures':
            row = {k: event[k] for k in ('source', 'operation', 'status', 'timestamp', 'timestamp_basis', 'error') if k in event}
            if 'result' in event: row['result'] = event['result']
        else:
            row = event_projection(event, base_yaw_visible=base_yaw_visible)
            if row is not None:
                if event.get('status') == 'rejected': row['status'] = 'rejected'
                if 'result' in event: row['result'] = event['result']
                arguments = event.get('arguments', {})
                if set(arguments) == {'args', 'kwargs'}: row['arguments'] = arguments
        if row is not None: value['action_trace'].append(row)
    from .scene_instruction import public_instruction
    value.update(public_instruction(trace))
    value['action_trace'] = value['action_trace'][-40:]
    return value


def public_success_condition(condition):
    """Keep the task rule; fixed fixture geometry and raw-state paths stay private."""
    value = dict(schema='attentionbench.vision-success-rule.v1',
                task_id=condition['task_id'],
                task_rule=condition.get('task_rule', condition['task_id'].replace('_', ' ')),
                evidence_rule=('Establish every task requirement from camera detections and images, with robot '
                    'proprioception for release/retreat. Occluded objects and fixture joint/door states are '
                    'unavailable. If any requirement cannot be established, passed must be false.'))
    if 'rule' in condition and 'gripper_far_m' in condition['rule']:
        value['gripper_far_m'] = condition['rule']['gripper_far_m']
    if 'predicates' in condition:
        # Operators/thresholds remain requirements. Access paths and scene
        # references are omitted, and unobservable predicates stay unobservable.
        value['combination'] = 'all'
        value['requirements'] = [{k: p[k] for k in ('id', 'kind', 'op', 'value', 'threshold_m', 'observable', 'reason') if k in p}
                                 for p in condition['predicates']]
    return value



VISION_SUCCESS_RULE = '''
Use the semantic success rule and the supplied vision evidence. Detections are
camera-optical measurements at capture time; an absent detection means unknown.
Fixture joint/door states and interior geometry are unavailable. Every requirement
must be established by public evidence; missing evidence requires passed:false.
Never invent a pose, an open fraction, or a hidden measurement.
'''


def public_probe_reply(op, reply):
    from benchmarks.attention_harness.dev_agent_diagnostics import public_observation as screen
    if op == 'observe':
        from .scene_instruction import public_instruction
        if reply.get('embodiment') == 'franka':
            from benchmarks.attention_harness.franka365.perception_boundary import robot_values as franka_values
            value = dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                         **public_instruction(reply), observation=franka_values(reply['observation']))
            if 'perception' in reply:
                from benchmarks.attention_harness.franka365.perception_boundary import vision_record as franka_record
                value['perception'] = franka_record(reply['perception'])
            from benchmarks.attention_harness.franka365.perception_boundary import with_fixture_state
            return with_fixture_state(value, reply)
        return dict(state_basis='reset_scene', physics_steps=0, **public_instruction(reply),
                    observation=robot_values(reply['observation']),
                    perception={'source': 'vision', 'provider': 'oracle', 'values': {}})
    if op == 'segment_camera_3d' and reply.get('embodiment') == 'franka':
        from benchmarks.attention_harness.franka365.perception_boundary import vision_record as franka_record
        return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                    perception=franka_record(reply['perception']))
    if op in ('segment_camera_3d', 'find_fixtures'):
        return dict(state_basis='reset_scene', physics_steps=0, perception=vision_record(reply['perception']))
    # Planning diagnostics keep the existing recursive allowlist, including base
    # clearance evidence; they never inherit arbitrary observation/state trees.
    from benchmarks.attention_harness.dev_agent_diagnostics import project_planner_result
    value = {k: screen(v) for k, v in reply.items() if k in {
        'state_basis', 'physics_steps', 'planning_accepted', 'rejected', 'reason',
        'unsupported_scope', 'base_offset', 'base_clearance',
        # 11-25 Franka motion tools: ranked base poses and the IK goal's joint margin (numbers only).
        'placements', 'goal_margin', 'evaluated', 'elapsed_seconds'}}
    if 'diagnostics' in reply: value['diagnostics'] = project_planner_result(reply['diagnostics'])
    return value


def public_sdk_events(events):
    """Do not export private fixture/attachment receipts through action logs."""
    output = []
    for event in events:
        group, op = event.get('source'), event.get('operation')
        if op == 'find_objects': continue
        row = {k: event[k] for k in ('source', 'operation', 'arguments', 'status', 'error',
                'physical_arm', 'timestamp', 'timestamp_basis', 'policy_line', 'policy_stack') if k in event}
        if event.get('embodiment') == 'franka':
            row['embodiment'] = 'franka'
        result = event.get('result')
        if group == 'yolo' or group == 'sensors' and op == 'find_fixtures':
            if op in ('segment_camera', 'segment_camera_3d', 'find_fixtures') and result is not None:
                if event.get('embodiment') == 'franka':
                    from benchmarks.attention_harness.franka365.perception_boundary import vision_record as franka_record
                    row['result'] = franka_record(result)
                else:
                    row['result'] = vision_record(result)
            elif op == 'to_world' and result is not None:
                if not isinstance(result, list) or len(result) != 3 or any(
                        type(v) not in (int, float) or not math.isfinite(v) for v in result):
                    raise ValueError('finite world result required')
                row['result'] = result
        elif group == 'sensors' and op == 'get_observation':
            if event.get('embodiment') == 'franka':
                from benchmarks.attention_harness.franka365.perception_boundary import robot_values as franka_values
                row['result'] = franka_values(result or {})
            else:
                row['result'] = robot_values(result or {})
        elif isinstance(result, dict):
            row['result'] = public_action_result(result)
        output.append(row)
    return output


def public_action_result(value):
    """Only control feedback/proprioception, never simulator contact geometry."""
    if value is None: return dict(ok=True, rejected=False)
    if not isinstance(value, dict): raise TypeError('action result must be a mapping')
    from benchmarks.attention_harness.dev_agent_diagnostics import project_planner_result
    keys = ('ok', 'rejected', 'reason', 'status', 'command', 'physical_side', 'target_width_m',
            'measured_finger_positions_m', 'settle_steps', 'empty_close',
            'heading_used_rad', 'headings_tried_rad', 'heading_candidates')
    result = {k: value[k] for k in keys if k in value}
    if 'diagnostics' in value: result['diagnostics'] = project_planner_result(value['diagnostics'])
    return result
