"""Task-agnostic reset screen for the cross-seed pool (11-21). Read-only: one reset per (task, seed), no physics step,
no GPU planner, no model call. Dev seeds 101-125 only (held-out 1001+ refused).

Per seed it records: the reset result, the fixture class against the task's reset contract, the chassis start
clearance (same exact checker the sink screen uses), the width of every graspable object against the 80.5 mm
gripper opening, and the 5 known start-collision exclusions. IK feasibility is a separate stage.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

MAX_GRIP_WIDTH_M = 0.0805
SINK = 'pick_place_counter_to_sink'
START_MIN_M = {'sink': 0.003, 'fixture': 0.002}   # sink screen rule; R5 fixture settings base_start_clearance_m
SEEDS = tuple(range(101, 126))
# Only these tasks pick up their object with the whole geometry between the fingers; for the others (handled kettles,
# teapots, cups, drawers, doors) the whole-geometry width says nothing about graspability, so it is reported only.
WIDTH_GATED = frozenset({SINK, 'pick_place_counter_to_cabinet'})


def parse_seeds(raw):
    values = tuple(int(p) for p in raw.split(','))
    if not values or len(set(values)) != len(values) or any(s not in SEEDS for s in values):
        raise argparse.ArgumentTypeError('only distinct development seeds 101-125 are allowed')
    return values


def all_tasks():
    from curobo_v2.fixture_interaction import PILOT_TASKS
    from benchmarks.attention_harness.dev_fixture_tasks import SET_ASIDE
    return [SINK] + [t for t in PILOT_TASKS if t not in SET_ASIDE]


def verdict(row):
    """Reset-stage verdict. 'pass' only means the reset stage found nothing wrong."""
    if row.get('error'):
        return 'unknown:reset_error'
    if row.get('known_exclusion'):
        return 'infeasible:known_start_collision'
    if row.get('fixture_class_ok') is False:
        return 'infeasible:fixture_class_mismatch'
    if row.get('too_wide') and row['task'] in WIDTH_GATED:
        return 'infeasible:width_over_opening'
    if row.get('start_clearance_ok') is False:
        return 'infeasible:start_clearance_below_min'
    return 'pass'


def widths(env):
    """Narrowest horizontal width (5 degree samples) of each graspable task object, whole collision geometry."""
    from .object_proxy_measure import geom_ids_under, geom_vertices, projection_width
    import numpy as np
    out = {}
    for cfg in env.object_cfgs:
        name = cfg.get('name')
        if cfg.get('graspable') is not True or name not in env.obj_body_id:
            continue
        gids = geom_ids_under(env.sim.model, env.obj_body_id[name])
        if not gids:
            continue
        points = np.concatenate([geom_vertices(env.sim.model, env.sim.data, g) for g in gids])
        out[name] = min(projection_width(points, [math.cos(math.radians(a)), math.sin(math.radians(a)), 0.])
                        for a in range(0, 180, 5))
    return out


def fixture_class_check(env, task):
    from openarm365_dev_v2.fixture_contract import checked, resource_name
    spec = json.loads(checked(resource_name('scene_contracts', task)).read_bytes())['tasks'].get(task)
    if not spec:
        return None, None
    fx = getattr(env, spec['reference'], None)
    name = type(fx).__name__ if fx is not None else None
    return name, name in spec['classes']


def start_clearance(env, robot_config):
    import numpy as np
    import yaml
    from openarm365_dev.world import snapshot
    from openarm365_dev.base_motion import check_exact_base_path, BasePathRejected
    binding = yaml.safe_load(Path(robot_config).read_text())['service']['native_chassis']
    world = snapshot(env, chassis_binding=binding)
    try:
        audit = check_exact_base_path(env, world, binding, (0., 0., 0.),
                                      np.asarray(env.sim.data.qpos[env.robots[0]._ref_base_joint_pos_indexes], float))
    except BasePathRejected as exc:
        audit = exc.collision_check
    clearance = audit['start_minimum_clearance_m']
    lower = audit['required_clearance_m'] if clearance is None else clearance
    return dict(start_clearance_m=clearance, start_clearance_lower_bound_m=lower,
                start_clearance_is_lower_bound=clearance is None, start_audit_status=audit['status'],
                start_clearance_pair=audit['start_minimum_clearance_pair'])


def keypoints(env, task):
    """Goal points the IK stage must reach (world frame). Groups: 'all' = every point must be reachable,
    'any:<id>' = at least one of them. exclude = collision geom ids removed from the planner world for that point
    (the touched part or the grasped object, as the runtime exempts them)."""
    import json as _json
    import re
    import numpy as np
    from curobo_v2.fixture_interaction import PROFILE, find_fixtures, task_fixtures
    from openarm365_dev_v2 import dev_config
    from openarm365_dev_v2.fixture_contract import checked, resource_name
    from .object_proxy_measure import geom_ids_under, geom_vertices
    settings = dev_config.new_execution_settings(planner_source=dict(kind='dev-local', source_root=str(dev_config.ROOT)),
                                                 rules_profile=PROFILE)
    spec = _json.loads(checked(resource_name('scene_contracts', task)).read_bytes())['tasks'][task]
    points = []
    for fx in find_fixtures(env, settings):
        if fx['task_reference'] != spec['reference']:
            continue
        required = spec.get('required_part')
        if required:
            required = required.format(selected_knob=(fx.get('task_controls') or {}).get('selected_knob', ''))
        for part in fx['interaction_parts']:
            suffix = part['name'][len(fx['name']) + 1:]
            if required and required not in suffix:
                continue
            points.append(dict(kind='fixture_part', name=part['name'], point_world=part['center'],
                               exclude_geoms=[part['geom_id']], group='any:parts'))
    model, data = env.sim.model, env.sim.data
    for cfg in env.object_cfgs:
        name = cfg.get('name')
        # Task targets are named obj / obj2 (distractors are distr*, containers and the like); the graspable flag is unreliable.
        if not str(name).startswith('obj') or name not in env.obj_body_id:
            continue
        gids = geom_ids_under(model, env.obj_body_id[name])
        if not gids:
            continue
        pts = np.concatenate([geom_vertices(model, data, g) for g in gids])
        points.append(dict(kind='object', name=name, point_world=pts.mean(axis=0).tolist(),
                           exclude_geoms=[int(g) for g in gids], group='all'))
    return points


def build_fixture(env, task, seed, robot_config):
    """Same record shape as scene_screen's reset fixture (world snapshot, q0, locks) plus the task's goal points."""
    import yaml
    from openarm365_dev.world import snapshot
    from openarm365_dev_v2.environment import mount_pose
    binding = yaml.safe_load(Path(robot_config).read_text())['service']['native_chassis']
    world = snapshot(env, chassis_binding=binding)
    names = [f'openarm_{side}_joint{i}' for side in ('left', 'right') for i in range(1, 8)]
    model, data = env.sim.model, env.sim.data

    def joint(name):
        matched = [n for n in model.joint_names if n.endswith(name)]
        if len(matched) != 1:
            raise ValueError(f'Ambiguous or missing native joint: {name}')
        return float(data.qpos[model.get_joint_qpos_addr(matched[0])])
    lock_names = [f'openarm_{side}_finger_joint1' for side in ('left', 'right')]
    lock_names += [f'openarm_right_joint{i}' for i in range(1, 8)]
    return {'seed': seed, 'task': task, 'world': world, 'joint_names': names, 'q0': [joint(n) for n in names],
            'locked_joints': {n: joint(n) for n in lock_names}, 'mount_pose_world': mount_pose(env).tolist(),
            'keypoints': keypoints(env, task), 'physics_steps': 0}


def screen_one(task, seed, out, robot_config, fixture_dir=None):
    import os
    from curobo_v2.fixture_interaction import PROFILE
    from benchmarks.attention_harness.dev_tasks import get_task, EXPLICIT_TASKS, FIXTURE_TASKS
    from benchmarks.attention_harness.dev_fixture_tasks import exclusion
    from openarm365_dev_v2.environment import create_env
    from .object_proxy_measure import writable_mjcf_assets
    fixture = task != SINK
    official = (FIXTURE_TASKS[task] if fixture else get_task(task)).official_env
    out = Path(out)
    for key, folder in (('XDG_CACHE_HOME', 'cache'), ('NUMBA_CACHE_DIR', 'numba-cache')):
        (out/folder).mkdir(parents=True, exist_ok=True)
        os.environ[key] = str((out/folder).resolve())
    row = dict(task=task, seed=seed, fixture_profile=fixture, physics_steps=0)
    blocked = exclusion(task, seed) if fixture else None
    row['known_exclusion'] = blocked['reason'] if blocked else None
    env = None
    try:
        env = create_env(official, fixture_profile=PROFILE if fixture else None, robots='OpenArm365', seed=seed,
                         obj_instance_split='pretrain', layout_and_style_ids=[(11, 34)], camera_widths=128,
                         camera_heights=128, randomize_cameras=False, generative_textures=None,
                         control_freq=20, horizon=2400, scene_reset_seed=seed)
        with writable_mjcf_assets(out):
            env.reset()
        w = widths(env)
        row['graspable_widths_m'] = w
        row['too_wide'] = sorted(n for n, v in w.items() if v > MAX_GRIP_WIDTH_M)
        row['fixture_class'], row['fixture_class_ok'] = fixture_class_check(env, task) if fixture else (None, None)
        row.update(start_clearance(env, robot_config))
        if fixture_dir is not None:
            fixture = build_fixture(env, task, seed, robot_config)
            Path(fixture_dir).mkdir(parents=True, exist_ok=True)
            (Path(fixture_dir)/f'{task}-{seed}.json').write_text(json.dumps(fixture))
            row['keypoints'] = [(k['kind'], k['name'], k['group']) for k in fixture['keypoints']]
        minimum = START_MIN_M['fixture' if fixture else 'sink']
        row['start_min_required_m'] = minimum
        row['start_clearance_ok'] = row['start_clearance_lower_bound_m'] >= minimum and row['start_audit_status'] == 'clear'
    except Exception as exc:                                  # a failed reset is a finding, not a crash
        row['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if env is not None:
            env.close()
    row['verdict'] = verdict(row)
    return row


def table(rows):
    lines = ['| Task | Seed | 固定装置 | 起点余量 mm | 最宽物体 mm | 判定 |', '| --- | ---: | --- | ---: | ---: | --- |']
    for r in rows:
        w = max((r.get('graspable_widths_m') or {'': 0}).values()) * 1000 if r.get('graspable_widths_m') else None
        c = r.get('start_clearance_m')
        c = '—' if 'start_clearance_lower_bound_m' not in r else (f'{c*1000:.2f}' if c is not None else f"≥{r['start_clearance_lower_bound_m']*1000:.2f}")
        lines.append(f"| {r['task']} | {r['seed']} | {r.get('fixture_class') or '—'} | {c} | "
                     f"{'—' if w is None else f'{w:.1f}'} | {r['verdict']}{' ('+r['error'][:80]+')' if r.get('error') else ''} |")
    return '\n'.join(lines) + '\n'


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tasks', help='comma-separated; default all New-run tasks')
    p.add_argument('--seeds', type=parse_seeds, default=SEEDS)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--robot-config', type=Path)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--fixture-dir', type=Path, help='also write IK fixtures (world, q0, goal points) here')
    p.add_argument('--seeds-from', type=Path, help='only seeds whose reset verdict is pass in this earlier reset-*.json folder')
    p.add_argument('--rejudge', action='store_true', help='recompute verdicts of stored rows (no reset) and rewrite reset.md')
    args = p.parse_args(argv)
    tasks = args.tasks.split(',') if args.tasks else all_tasks()
    unknown = set(tasks) - set(all_tasks())
    if unknown:
        p.error('unknown task(s): ' + ', '.join(sorted(unknown)))
    if args.rejudge:
        rows = []
        for path in sorted(args.out.glob('reset-*.json')):
            data = json.loads(path.read_text())
            for r in data['rows']:
                r['verdict'] = verdict(r)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
            rows += data['rows']
        (args.out/'reset.md').write_text('# Reset 筛查（全部任务）\n\n仅 reset，physics_steps=0。\n\n' + table(rows))
        return 0
    if args.dry_run:
        print(json.dumps(dict(stage='reset', tasks=tasks, seeds=list(args.seeds), resets=len(tasks)*len(args.seeds),
                              note='no GPU, no physics step, no model call'), ensure_ascii=False))
        return 0
    if args.robot_config is None:
        p.error('--robot-config required')
    args.out.mkdir(parents=True, exist_ok=True)
    for task in tasks:
        path = args.out/f'reset-{task}.json'
        done = {r['seed']: r for r in json.loads(path.read_text())['rows']} if path.exists() else {}
        seeds = args.seeds
        if args.seeds_from:
            prior = {r['seed']: r['verdict'] for r in json.loads((args.seeds_from/f'reset-{task}.json').read_text())['rows']}
            seeds = tuple(x for x in seeds if prior.get(x) == 'pass')
        for seed in seeds:
            if seed in done and not done[seed].get('error'):
                continue
            row = screen_one(task, seed, args.out/'work', args.robot_config, args.fixture_dir)
            done[seed] = row
            print(json.dumps(dict(task=task, seed=seed, verdict=row['verdict'], error=row.get('error')), ensure_ascii=False), flush=True)
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(dict(stage='reset', task=task, rows=[done[k] for k in sorted(done)]), ensure_ascii=False, indent=1))
            tmp.replace(path)
    rows = [r for t in tasks for r in json.loads((args.out/f'reset-{t}.json').read_text())['rows']]
    (args.out/'reset.md').write_text('# Reset 筛查（全部任务）\n\n仅 reset，physics_steps=0。\n\n' + table(rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
