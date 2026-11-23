"""Eval-only success criteria per (task, seed), and the Eval/native precision metric (standard eval-vs-native-success v1).

The criteria are extracted from the simulator's own success code by openarm365_dev_v2/native_criteria.py
(scripts/attentionbench/extract_native_criteria.py builds the digest-pinned resource). They are frozen into a new run's
manifest at creation, for the run's own seed and for every cross-seed candidate, and copied into the Eval workspace only:
nothing here is ever published to Dev's workspace (Dev's view follows the existing success_condition rules).
"""
import hashlib
import json
from pathlib import Path

RESOURCE = Path(__file__).resolve().parents[2]/'openarm365_dev_v2/success_conditions/native-criteria-v1.json'
SCHEMA = 'attentionbench.native-criteria.v1'
FILE_MD = 'native_criteria.md'
FILE_JSON = 'native_criteria.json'

EVAL_RULE = '''

## Simulator success criteria (native_criteria.md)
native_criteria.md (structured copy: native_criteria.json) lists, for THIS task and THIS seed, every condition the
simulator itself checks to score success, with this seed's object and fixture instances and the exact thresholds.
The simulator is the only judge of success. A `passed: true` that the simulator then scores as failure is the one error
you must avoid; a cautious `passed: false` costs nothing.
- Go through the numbered conditions one by one, and in `evidence` give one entry per condition with what you saw and
  where (frame file, state_log/trace field, stdout line). When the file lists several "成功方式", one complete set is enough.
- Conditions tagged [画面看不出来] (contact, the object having left the gripper, internal fixture state such as
  "turned on", exact distances) and [画面只能粗看] near their threshold cannot be settled from frames. Establish them only
  with numbers from the public logs; otherwise write "这一项从画面无法确认" for that condition and set `passed` to false.
  Never count such a condition as satisfied because the frames look right.
- Conditions marked 【未能自动提取】 are treated as unconfirmed.
- `passed` may be true only if every condition of one success set is established.
- In reason and advice, explain in your own words what is missing; do not paste the file or its threshold table.
'''


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


_cache = {}


def resource(path=None):
    path = Path(path or RESOURCE)
    if path not in _cache:
        _cache[path] = json.loads(path.read_bytes()) if path.is_file() else None
    return _cache[path]


def load(task_id, seed, path=None):
    """The frozen criteria for one scene, or None when the resource has no entry (or does not exist)."""
    res = resource(path)
    if not res:
        return None
    value = res['entries'].get(f'{task_id}:{seed}')
    if value is None:
        return None
    if value.get('schema') != SCHEMA or value['task_id'] != task_id or value['seed'] != seed:
        raise ValueError('native_criteria_mismatch')
    body = {k: v for k, v in value.items() if k != 'sha256'}
    if value.get('sha256') != digest(body):
        raise ValueError('native_criteria_digest')
    return value


def eval_view(value):
    """What Eval reads: the criteria, never the start-of-episode verdict."""
    return {k: v for k, v in value.items() if k not in ('initial',)}


def for_manifest(configs, cross_seed=None, path=None):
    """Creation-time freeze: {'task:seed': criteria} for every config and every cross-seed candidate seed."""
    out = {}
    rows = list(configs.values()) + list(((cross_seed or {}).get('configs') or {}).values())
    for c in rows:
        if c.get('embodiment') == 'franka':
            from .franka365.scene_files import read_scene
            from .franka365.native_criteria import extract
            scene = read_scene(c['scene_ref'], task_env=c['official_env'],
                               base_seed=c['base_seed'], scene_index=c['scene_index'])
            value = scene.get('native_criteria')
            if value is None:  # Old/forked scene records: explicit incomplete advice if source/bindings are absent.
                value = extract(scene)
            body = {k: v for k, v in value.items() if k != 'sha256'}
            if (value.get('schema') != SCHEMA or value.get('embodiment') != 'franka'
                    or value.get('sha256') != digest(body)
                    or (value.get('task_id'), value.get('seed'), value.get('scene_index'), value.get('env_class'),
                        value.get('instruction')) != (c['task_id'], c['base_seed'], c['scene_index'],
                                                      c['official_env'], scene['instruction'])):
                raise ValueError('franka_native_criteria_mismatch')
            out[f"{c['task_id']}:{c['base_seed']}:scene:{c['scene_index']}"] = dict(
                eval_view(value), scene_ref=dict(c['scene_ref']))
            continue
        value = load(c['task_id'], c['seed'], path)
        if value:
            out[f"{c['task_id']}:{c['seed']}"] = eval_view(value)
    return out


def for_seed(manifest, task_id, seed, *, scene_index=None):
    if manifest.get('embodiment') == 'franka':
        if scene_index is None:
            scene_index = 0
        return (manifest.get('native_criteria') or {}).get(f'{task_id}:{seed}:scene:{scene_index}')
    return (manifest.get('native_criteria') or {}).get(f'{task_id}:{seed}')


def write(ws, value):
    from .dev_agent_workspace import atomic_write, encode
    atomic_write(ws, FILE_JSON, encode(value))
    atomic_write(ws, FILE_MD, value['text'].encode())


# ------------------------------------------------------------------ metric
def precision(rows):
    """Of the versions Eval passed, how many the simulator also scored as success (own seed). Rows: private/versions/v*.json."""
    rows = list(rows)
    passed = [r for r in rows if r.get('eval_verdict') == 'pass']
    both = [r for r in passed if r.get('native_success') is True]
    return dict(metric='eval_pass_native_success_ratio', eval_pass=len(passed), eval_pass_native_success=len(both),
                ratio=(len(both)/len(passed)) if passed else None,
                eval_pass_native_fail=[r.get('version_id') for r in passed if r.get('native_success') is False],
                eval_fail_native_success=sum(1 for r in rows if r.get('eval_verdict') == 'fail' and r.get('native_success') is True),
                versions=len(rows))


def precision_for(private):
    rows = [json.loads(p.read_bytes()) for p in sorted(Path(private, 'versions').glob('v*.json'))]
    return precision(rows)
