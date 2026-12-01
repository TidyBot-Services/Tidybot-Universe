"""Read-only reset-scene probes. Planning probes (ik_check, plan_dry_run) and base_placement are served only when
the run's dev_capabilities switch them on (11-25, owner items 5-6); older runs keep observe and segment_camera_3d."""
import math


SUPPORTED_PROBES = ('observe', 'segment_camera_3d')  # dev_agent_tools.FRANKA_PROBES lists the same in Dev's CLI.
ARM_ACTIONS = {('arm', 'move_delta'), ('arm', 'move_to_pose'), ('arm', 'move_joints'), ('base', 'move_delta')}
ACTION_NAMES = {'move_delta': ('dx', 'dy', 'dz', 'rotation_delta'), 'move_to_pose': ('pos', 'quat'),
                'move_joints': ('q7',)}


def supported(config=None):
    from .sdk import probes
    return probes(config)


def _vector(value, n):
    if not isinstance(value, list) or len(value) != n or any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
        raise ValueError('finite_vector_required')


def _target(target, *, quaternion_required):
    if not isinstance(target, dict) or 'position' not in target or set(target) - {'position', 'quaternion_xyzw', 'side'}:
        raise ValueError('invalid_target')
    if target.get('side', 'right') != 'right':
        raise ValueError('invalid_target')  # one Panda arm; OpenArm-style "side" may only say right
    _vector(target['position'], 3)
    if 'quaternion_xyzw' in target:
        from .motion_tools import unit_quaternion
        _vector(target['quaternion_xyzw'], 4)
        target['quaternion_xyzw'] = unit_quaternion(target['quaternion_xyzw']).tolist()  # 11-27: normalised, see helper
    elif quaternion_required:
        raise ValueError('invalid_target')


def action_arguments(action):
    group, operation = action['group'], action['operation']
    names = ('dx', 'dy', 'dyaw') if group == 'base' else ACTION_NAMES[operation]
    args, kwargs = action['args'], action['kwargs']
    if len(args) > len(names) or set(kwargs) - set(names) or set(names[:len(args)]) & set(kwargs):
        raise ValueError('invalid_action_args')
    values = dict(zip(names, args));values.update(kwargs)
    return values


def arm_limits(config):
    from openarm365_dev_v2.agent_probe import arm_limits as limits
    return limits(config)


def validate(op, payload, *, config=None):
    if op not in supported(config):
        raise ValueError('unsupported_probe')
    if not isinstance(payload, dict):
        raise ValueError('probe payload must be a mapping')
    if op == 'observe':
        if payload:
            raise ValueError('observe takes no arguments')
        return
    if op == 'segment_camera_3d':
        from .oracle_perception import camera_name
        if set(payload) - {'text_prompt', 'camera_id'} or not isinstance(payload.get('text_prompt'), str):
            raise ValueError('text_prompt_required')
        if len(payload['text_prompt']) > 4096:
            raise ValueError('invalid_text_prompt')
        camera_name(payload.get('camera_id'))
        return
    allowed = {'ik_check': {'target', 'base_offset'}, 'plan_dry_run': {'action', 'base_offset'},
               'base_placement': {'target', 'top'}}[op]
    if set(payload) - allowed:
        raise ValueError('invalid_probe_arguments')
    if 'base_offset' in payload:
        offset = payload['base_offset']
        if not isinstance(offset, dict) or set(offset) != {'dx', 'dy', 'dyaw'}:
            raise ValueError('invalid_base_offset: base_offset takes dx, dy (metres) and dyaw (radians), missing ones are 0, e.g. {"dx": -0.21, "dy": 0, "dyaw": 0}')
        _vector([offset[k] for k in ('dx', 'dy', 'dyaw')], 3)
        from openarm365_dev_v2.agent_probe import probe_offset, uncapped_config
        probe_offset(offset['dx'], offset['dy'], offset['dyaw'], uncapped=uncapped_config(config))
    if op == 'ik_check':
        _target(payload.get('target'), quaternion_required=True)
    elif op == 'base_placement':
        _target(payload.get('target'), quaternion_required=False)
        if 'top' in payload and (type(payload['top']) is not int or not 1 <= payload['top'] <= 8):
            raise ValueError('top must be an integer 1..8')
    else:
        action = payload.get('action')
        if not isinstance(action, dict) or set(action) != {'group', 'operation', 'args', 'kwargs'}:
            raise ValueError('invalid_action')
        if (action['group'], action['operation']) not in ARM_ACTIONS:
            raise ValueError('unsupported_action')
        if not isinstance(action['args'], list) or not isinstance(action['kwargs'], dict):
            raise ValueError('invalid_action_args')
        values = action_arguments(action)
        long = (config or {}).get('arm_motion') == 'long'
        if action['group'] == 'base':
            if set(values) != {'dx', 'dy', 'dyaw'}:
                raise ValueError('base_args_required')
            _vector([values[k] for k in ('dx', 'dy', 'dyaw')], 3)
            from openarm365_dev_v2.agent_probe import base_limit, uncapped_config, UNCAPPED_BASE
            base_limit(values['dx'], values['dy'], values['dyaw'], 'base action',
                       UNCAPPED_BASE if uncapped_config(config) else (.60, .60) if long else None)
        elif action['operation'] == 'move_delta':
            delta = [values.get(k, 0.) for k in ('dx', 'dy', 'dz')]
            _vector(delta, 3)
            if values.get('rotation_delta') is not None:
                _vector(values['rotation_delta'], 3)
                if any(abs(v) > arm_limits(config)[1] for v in values['rotation_delta']):
                    raise ValueError('rotation_limit')
            if any(abs(v) > arm_limits(config)[0] for v in delta):
                raise ValueError('translation_limit')
        elif action['operation'] == 'move_to_pose':
            if set(values) != {'pos', 'quat'}:
                raise ValueError('invalid_action_args')
            _target(dict(position=values['pos'], quaternion_xyzw=values['quat']), quaternion_required=True)
        else:
            if set(values) != {'q7'}:
                raise ValueError('invalid_action_args')
            _vector(values['q7'], 7)


def probe(env, executor, observe, *, op, payload, vision=False, config=None):
    from openarm365_dev_v2.agent_probe import state_fingerprint
    validate(op, payload, config=config)
    if executor.sequence != 0 or executor.physics_steps != 0:
        raise ValueError('probe_owner_must_be_reset')
    if op in ('ik_check', 'plan_dry_run', 'base_placement'):
        return planning_probe(env, executor, op, payload)
    before = state_fingerprint(env, executor)
    try:
        if op == 'segment_camera_3d':
            from openarm365_dev_v2.worker import perception_call
            return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                        perception=perception_call(executor.perception, op, kwargs=payload))
        value = observe()
        from ..dev_agent_vision import camera_images
        return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                    observation=value['robot'], instruction=value['instruction'], instruction_source='scene',
                    **(camera_images(env,franka=True) if vision else {}),
                    **({'perception': value['perception']} if 'perception' in value else {}),
                    **({'fixture_state': value['fixture_state']} if 'fixture_state' in value else {}))  # 11-30: public for runs with it
    finally:
        if state_fingerprint(env, executor) != before:
            raise RuntimeError('probe_mutated_scene')


def planning_probe(env, executor, op, payload):
    """ik_check / plan_dry_run / base_placement on the reset scene. Every state field is restored (Scratch)."""
    import numpy as np
    from scipy.spatial.transform import Rotation
    from benchmarks.attention_harness.dev_agent_diagnostics import project_planner_result
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    from openarm365_dev.base_motion import BasePathRejected
    from . import motion_tools as tools
    from .environment import tcp_pose
    base = dict(state_basis='reset_scene', physics_steps=0)
    if op == 'base_placement':
        target = payload['target']
        found = tools.placements(env, executor, target['position'], target.get('quaternion_xyzw'), top=payload.get('top', 5),
                                 goal_check=not getattr(executor, 'no_curobo', False))
        return dict(base, planning_accepted=bool(found['placements']), **found)
    planner = executor.planner
    with tools.Scratch(env, executor) as scratch:
        if 'base_offset' in payload:
            offset = payload['base_offset']
            current = tools.base_world(env)
            c, s = math.cos(current[2]), math.sin(current[2])
            goal = np.array([current[0] + c * offset['dx'] - s * offset['dy'],
                             current[1] + s * offset['dx'] + c * offset['dy'], tools.wrap(current[2] + offset['dyaw'])])
            path = tools.base_path(scratch, goal, executor.base_limits)
            base['base_offset'] = dict(offset)
            base['base_clearance'] = dict(accepted=path['accepted'], minimum_clearance_m=path['base_clearance_m'],
                                          checked_steps=path['steps'], reason=path['reason'])
            if not path['accepted']:
                return dict(base, planning_accepted=False, rejected=True, reason='base_path_rejected')
        try:
            if op == 'ik_check':
                target = payload['target']
                solved = tools.ik_reach(env, executor, target['position'], Rotation.from_quat(target['quaternion_xyzw']).as_matrix())
                margin = dict(minimum_joint_margin_rad=solved['minimum_joint_margin_rad'],
                              joint_margin_limit_rad=solved['joint_margin_limit_rad'])
                if not solved['reachable']:
                    return dict(base, planning_accepted=False, rejected=True, reason=solved['reason'], goal_margin=margin,
                                diagnostics=project_planner_result(solved['diagnostics']))
                return dict(base, planning_accepted=True, goal_margin=margin,
                            diagnostics=project_planner_result(solved['diagnostics']))
            action = payload['action'];values = action_arguments(action)
            if action['group'] == 'base':
                from openarm365_dev.base_motion import validate_delta
                from .base_motion import check_path
                from .world import snapshot
                result = check_path(env, snapshot(env), validate_delta(values['dx'], values['dy'], values['dyaw'],
                                    limits=executor.base_limits), executor.base_initial, limits=executor.base_limits)
                return dict(base, planning_accepted=True, diagnostics=project_planner_result(result))
            planner.agent_probe_only = True
            env.sim.forward()
            if action['operation'] == 'move_joints':
                result = planner.plan_joints(np.asarray(values['q7'], float), epoch=executor.epoch)
            else:
                if action['operation'] == 'move_delta':
                    pose = tcp_pose(env)
                    rotation = Rotation.from_rotvec(values.get('rotation_delta') or [0., 0., 0.]).as_matrix() @ pose[:3, :3]
                    position = pose[:3, 3] + np.asarray([values.get(k, 0.) for k in ('dx', 'dy', 'dz')], float)
                else:
                    position = np.asarray(values['pos'], float)
                    rotation = Rotation.from_quat(values['quat']).as_matrix()
                result = planner.plan_pose(position, rotation, epoch=executor.epoch)
            # The same drive feasibility check FrankaExecutor.apply runs before moving.
            from curobo_v2.command_curve import sample_for_original_drive
            dt, settle = float(env.control_timestep), 30
            count = math.ceil(result['time_from_start_seconds'][-1] / dt) + settle
            kin = planner.spec['robot_cfg']['kinematics']['cspace']
            sample_for_original_drive(result, joint_names=planner.names, maximum_speed=executor.max_speed,
                                      position_limits=executor.limits, max_acceleration=kin['max_acceleration'],
                                      max_jerk=kin['max_jerk'], dt=dt, step_budget=count, settle_steps=settle)
            return dict(base, planning_accepted=True, diagnostics=project_planner_result(result))
        except BasePathRejected as exc:
            return dict(base, planning_accepted=False, rejected=True, reason='base_path_rejected',
                        diagnostics=project_planner_result(getattr(exc, 'collision_check', {})))
        except RecoverablePlanRejection as exc:
            return dict(base, planning_accepted=False, **exc.public())
        finally:
            planner.agent_probe_only = False
