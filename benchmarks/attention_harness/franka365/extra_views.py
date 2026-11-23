"""Display-only PandaOmron cameras, sharing OpenArm's encoding and timeline."""
import json
from pathlib import Path

from openarm365_dev_v2.extra_views import ExtraViews as SharedExtraViews
from openarm365_dev_v2.extra_views import finalize_extra_views as shared_finalize
from openarm365_dev_v2.extra_views import VIEWS as OPENARM_VIEWS

EXTERNAL = dict(label='Overview', name='robot0_agentview_center', width=1920, height=1080)
VIEWS = {key: OPENARM_VIEWS[key] for key in ('side', 'top')}
VIEWS['left_wrist'] = dict(label='Wrist', camera='robot0_eye_in_hand')


def look_target(env):
    """Task target in world coordinates, across official atomic/composite tasks.

    Prefer explicit targets, then task objects (never distractors), then the
    robot-facing fixture. Resolve episode metadata references too: replayed
    pretrain kitchens need not expose the OpenArm-specific sink/cab/fxtr names.
    No simulator step, scene change, or policy observation is involved.
    """
    import numpy as np
    from .names import MOBILE_BASE_BODY

    def point(value):
        try:
            result = np.asarray(value, dtype=float)
            if result.shape == (3,) and np.isfinite(result).all():
                return result.copy()
        except (TypeError, ValueError):
            pass

    def body_position(name):
        try:
            bid = env.sim.model.body_name2id(name) if isinstance(name, str) else int(name)
            if bid < 0:
                return None
            return point(env.sim.data.body_xpos[bid])
        except (AttributeError, KeyError, ValueError, IndexError, TypeError):
            return None

    try:
        meta = env.get_ep_meta()
        if not isinstance(meta, dict): meta = {}
    except Exception:
        meta = {}
    refs = {**meta.get('fixture_refs', {}), **getattr(env, 'fixture_refs', {})}

    def resolve(value, seen=()):
        if isinstance(value, (tuple, list)):
            return resolve(value[0], seen) if value else None  # fixture + reset region
        if isinstance(value, str):
            if value in seen: return None
            if value in refs:
                return resolve(refs[value], (*seen, value))
            bid = getattr(env, 'obj_body_id', {}).get(value)
            if bid is not None:
                pos = body_position(bid)
                if pos is not None: return pos
            value = getattr(env, 'objects', {}).get(value, getattr(env, 'fixtures', {}).get(value))
        if value is None: return None
        pos = body_position(getattr(value, 'root_body', ''))
        return pos if pos is not None else point(getattr(value, 'pos', None))

    for key in ('target_object', 'target_obj', 'target_fixture', 'target', 'target_ref'):
        for value in (getattr(env, key, None), refs.get(key), meta.get(key)):
            pos = resolve(value)
            if pos is not None: return pos
    configs = getattr(env, 'object_cfgs', None) or meta.get('object_cfgs', [])
    for cfg in configs:
        if not isinstance(cfg, dict): continue
        name = cfg.get('name', '')
        if not isinstance(name, str) or name.startswith('distr') or cfg.get('type') == 'distractor':
            continue
        pos = resolve(name)
        if pos is not None: return pos
    pos = resolve(getattr(env, 'init_robot_base_ref', None))
    if pos is not None: return pos
    base = body_position(MOBILE_BASE_BODY)
    if base is None:
        base = point(meta.get('init_robot_base_pos'))
    if base is None: base = np.zeros(3)
    # When only task-bound fixture references are available, the closest is the
    # robot's work area, rather than an arbitrary fixture elsewhere in the room.
    fixtures = [p for p in (resolve(v) for v in refs.values()) if p is not None]
    if fixtures:
        return min(fixtures, key=lambda p: np.linalg.norm(p[:2] - base[:2]))
    forward = np.array([1., 0., 0.])
    try:
        bid = env.sim.model.body_name2id(MOBILE_BASE_BODY)
        if bid >= 0:
            forward = np.asarray(env.sim.data.body_xmat[bid]).reshape(3, 3)[:, 0]
    except (AttributeError, KeyError, ValueError, IndexError, TypeError):
        yaw = (meta.get('init_robot_base_ori') or [0, 0, 0])[2]
        forward = np.array([np.cos(yaw), np.sin(yaw), 0.])
    target = base + .8 * forward
    target[2] = 1.0
    return target


class ExtraViews(SharedExtraViews):
    def __init__(self, env, evidence, context, episode):
        super().__init__(env, evidence, context, episode, look_target(env), views=VIEWS, external=EXTERNAL)


def finalize_extra_views(episode):
    external = dict(EXTERNAL)
    context = Path(episode) / 'recording_context.json'
    if context.is_file():
        external['name'] = json.loads(context.read_text()).get('camera_name', external['name'])
    return shared_finalize(episode, views=VIEWS, external=external)
