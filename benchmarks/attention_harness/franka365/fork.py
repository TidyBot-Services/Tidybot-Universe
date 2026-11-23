"""Franka continuation identity: frozen scenes and settings, with fresh accounting."""
import copy
import hashlib
from pathlib import Path

# Manifest selections also contain derived configuration. Only these client
# options belong to the source condition; never feed its agent blocks back into
# the generic one-call normalizer. Run limits are defaults, not frozen accounting.
SOURCE_OPTIONS = frozenset({
    'dev_model', 'eval_model', 'advisor_model', 'dev_reasoning_effort',
    'quota_stop_percent', 'dev_context_profile', 'model_source', 'budget_tier',
    'agent_policy_version', 'planner_source',
})
RUN_DEFAULTS = frozenset({'agent_limits', 'wall_limit'})


def origin(record):
    from ..dev_fork import _json
    manifest = _json(record['source_manifest'])
    config = _json(record['source_config'])
    if manifest.get('embodiment') != 'franka' or config.get('embodiment') != 'franka':
        raise ValueError('a continued run keeps the source embodiment')
    from .selection import normalize
    normalize(manifest['selection'])
    if manifest.get('dev_mode') != 'agent':raise ValueError('Franka continuation requires an agent source')
    primary = manifest['configs'][f"{record['task_id']}:{record['seed']}"]
    if config != primary:
        raise ValueError('Franka source config differs from its frozen manifest')
    block = manifest.get('cross_seed') or {}
    if block.get('visibility') != 'scenes-v3' or set(block.get('configs', {})) != {'1', '2'}:
        raise ValueError('Franka source requires three frozen scenes')
    from .scene_files import read_scene
    for i, row in enumerate([config, block['configs']['1'], block['configs']['2']]):
        if (row.get('embodiment') != 'franka' or row['task_id'] != config['task_id']
                or row['base_seed'] != config['base_seed'] or row['scene_index'] != i
                or row['dev_lock'] != manifest['identity_lock'] or row['planner'] != config['planner']):
            raise ValueError('Franka source scene identity mismatch')
        scene_fields = {'scene_ref', 'scene_index', 'task_prompt'}
        if {k: v for k, v in row.items() if k not in scene_fields} != {k: v for k, v in config.items() if k not in scene_fields}:
            raise ValueError('Franka source scene settings differ')
        read_scene(row['scene_ref'], task_env=config['official_env'], base_seed=config['base_seed'], scene_index=i)
    return manifest, config


def selection(selection, record):
    """Keep the source condition, with fresh identity, help and budget accounting."""
    manifest, config = origin(record)
    value = {k: v for k, v in selection.items() if k not in SOURCE_OPTIONS}
    value.update({k: copy.deepcopy(v) for k, v in manifest['selection'].items() if k in SOURCE_OPTIONS})
    for field in RUN_DEFAULTS:
        if field not in value and field in manifest['selection']:
            value[field] = copy.deepcopy(manifest['selection'][field])
    # The SDK execution deadline is part of the frozen scene/planner contract.
    value['attempt_wall_seconds'] = config['attempt_wall_seconds']
    value['arm_motion'] = config.get('arm_motion', 'short')
    value['cross_seed'] = {'extra': 2}
    return value


def base_config(record, lock, scene_ref):
    from openarm365_dev_v2.dev_config import validate_franka_config
    _, config = origin(record)
    config = copy.deepcopy(config)
    # Creation binds these from the new request, including an explicitly chosen
    # provider. A source provider must not survive only inside the new configs.
    for field in ('eval_agent', 'advisor_proxy', 'agent_provider'):
        config.pop(field, None)
    config.update(dev_lock=copy.deepcopy(lock), scene_ref=copy.deepcopy(scene_ref))
    return validate_franka_config(config)


def sample(record, directory):
    """Copy identical scene bytes into the new manifest's containment boundary; never draw."""
    manifest, config = origin(record)
    from ..dev_v2_loop import immutable
    refs = [config['scene_ref']] + [manifest['cross_seed']['configs'][str(i)]['scene_ref'] for i in (1, 2)]
    scenes = []
    for i, ref in enumerate(refs):
        raw = Path(ref['uri']).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref['sha256']:
            raise ValueError('Franka scene digest drift')
        # immutable accepts text and preserves its bytes, including the final newline.
        scenes.append(immutable(Path(directory) / 'scenes' / f'scene-{i}.json', raw.decode('utf-8')))
    return dict(scenes=scenes, planner=copy.deepcopy(config['planner']))


def checks(source, target, *, carry, executed, valid):
    from ..dev_fork import check, DevConflict
    from ..dev_tasks import dev_sdk_seal, SDK_SEAL_KEYS
    rows = []
    if not valid:check(rows, 'block', 'source_valid', "This attempt's code never passed the validator.")
    if carry == 'feedback' and not executed:check(rows, 'block', 'source_executed', 'This attempt has no execution result to carry over.')
    fields = ('embodiment', 'task_id', 'official_env', 'task_prompt', 'seed', 'base_seed', 'scene_index', 'robot', 'execution_arm')
    same = all(source.get(k) == target.get(k) for k in fields) and source['scene_ref']['sha256'] == target.get('scene_ref', {}).get('sha256')
    check(rows, 'ok' if same else 'block', 'scene', 'Same Franka task and frozen pretrain scene.' if same else 'The Franka task or scene differs from the source run.')
    current = dev_sdk_seal(target)
    same = all(source.get(k) == target.get(k) == current.get(k) for k in SDK_SEAL_KEYS)
    check(rows, 'ok' if same else 'block', 'sdk', 'The SDK text the AI sees is the same as in the source attempt.' if same else 'The frozen Franka SDK changed; this attempt cannot be continued.')
    fields = ('planner', 'planner_lock_sha256', 'sdk_call_limit', 'attempt_wall_seconds', 'horizon', 'control_freq', 'arm_motion')
    same = all(source.get(k) == target.get(k) for k in fields)
    check(rows, 'ok' if same else 'block', 'franka_settings', 'Franka planner and execution budgets match the source run.' if same else 'Franka planner or execution budgets differ from the source run.')
    # Report code drift without applying OpenArm planner snapshot/default assumptions.
    from ..dev_fork import _json
    lock = _json(dict(uri=source['dev_lock']['path'], sha256=source['dev_lock']['sha256']))
    planner_ref = lock.get('planner_lock') or {}
    try:
        from ..dev_fork import _checked
        _checked(dict(uri=planner_ref['path'], sha256=source['planner_lock_sha256']))
        if planner_ref['sha256'] != source['planner_lock_sha256']:raise ValueError('planner lock differs')
    except (OSError, ValueError, KeyError, DevConflict):
        check(rows, 'block', 'planner_lock', 'The frozen Franka planner lock is unavailable or changed.')
    changed = any(not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest() != digest
                  for p, digest in lock.get('files', {}).items())
    changed = changed or any(sorted(str(p.absolute()) for p in Path(folder).rglob('*.py') if '__pycache__' not in p.parts) != files
                             for folder, files in lock.get('source_sets', {}).items())
    check(rows, 'warn' if changed else 'ok', 'frozen_code', 'Runtime code changed after the source run.' if changed else 'Frozen runtime code matches the source run.')
    check(rows, 'warn', 'excluded', 'Excluded from comparison.', 'A run that continues earlier work reuses its attention and time, so it never enters result tables.')
    return rows
