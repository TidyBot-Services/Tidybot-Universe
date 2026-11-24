"""Franka creation restrictions, shared by daily and direct creation."""
import hashlib, json, secrets
from .registry import get_task

class FrankaUnsupported(ValueError):
    """An OpenArm-only feature was requested for Franka."""

def reject(config, feature):
    if (config or {}).get('embodiment') == 'franka' or (config or {}).get('robot') == 'PandaOmron':
        raise FrankaUnsupported('franka_unsupported: ' + feature)

def normalize(selection):
    embodiment = selection.get('embodiment', 'openarm')
    if embodiment not in ('openarm', 'franka'):
        raise ValueError('embodiment must be openarm or franka')
    if embodiment != 'franka':
        return {k: v for k, v in selection.items() if k != 'embodiment'} if 'embodiment' in selection else selection
    if selection.get('dev_mode') != 'agent':
        raise FrankaUnsupported('franka_requires_agent_mode')
    if selection.get('mode', 'experiment') not in ('experiment', 'interactive'):
        raise FrankaUnsupported('franka_requires_experiment_or_interactive')
    for key in ('rules_profile', 'fixture', 'bimanual_collaboration',
                'test_fixture', 'planner_features', 'memory_authority',
                'agent_validation', 'validation_experiment', 'positive_control',
                'scene_contract', 'reproducible_reset', 'configuration'):
        if key in selection:
            raise FrankaUnsupported('franka_unsupported: ' + key)
    if selection.get('memory_family') or selection.get('run_notes'):
        raise FrankaUnsupported('franka_unsupported: memory')
    if selection.get('budget_tier', 'dev') != 'dev':
        raise FrankaUnsupported('franka_requires_dev_tier')
    if selection.get('agent_policy_version', 'agent-policy-v2') != 'agent-policy-v2':
        raise FrankaUnsupported('franka_requires_agent_policy_v2')
    if 'cross_seed' in selection and selection['cross_seed'] != {'extra': 2}:
        raise FrankaUnsupported('franka_requires_three_scenes')
    if 'fork' in selection:
        from ..dev_fork import request_fields
        request_fields(selection['fork'])
    tasks = selection.get('tasks')
    seeds = selection.get('seeds', [7])
    if not isinstance(tasks, list) or len(tasks) != 1:
        raise ValueError('franka requires one official task')
    get_task(tasks[0])
    if not isinstance(seeds, list) or len(seeds) != 1 or type(seeds[0]) is not int or not 0 <= seeds[0] < 2**32:
        raise ValueError('franka requires one scene base seed in 0..2**32-1')
    if selection.get('arm_motion', 'long') not in ('short', 'long'):
        raise ValueError('arm_motion must be short or long')
    return {**selection, 'seeds': seeds, 'arm_motion': selection.get('arm_motion', 'long')}


def draw_seed(store, selection):
    """11-23 (user): every new Franka run gets a random scene seed, drawn here and never taken from the client.

    A retry with the same request key keeps the seed its first attempt drew, so one request never makes two scenes.
    A fork keeps its source's scenes (its seed comes from the fork record), and OpenArm selections are untouched."""
    if selection.get('embodiment') != 'franka' or 'fork' in selection:
        return selection
    key = selection.get('request_key')
    if isinstance(key, str) and key:
        with store.tx() as db:
            row = db.execute('SELECT payload FROM v2_experiments WHERE id=?', ('devexp-' + hashlib.sha256(key.encode()).hexdigest()[:24],)).fetchone()
        if row:
            seeds = json.loads(row[0]).get('selection', {}).get('seeds')
            if isinstance(seeds, list) and len(seeds) == 1 and type(seeds[0]) is int:
                return {**selection, 'seeds': seeds}
    return {**selection, 'seeds': [secrets.randbelow(2**32)]}
