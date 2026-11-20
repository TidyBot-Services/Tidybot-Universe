"""Endpoint IK screen for the cross-seed pool (11-21), any New-run task. Reads the fixtures written by
task_screen.py (`--fixture-dir`), uses the same cuRobo planner core, GPU, no robot command, dev seeds 101-125 only.

A seed is feasible when every goal point is reachable by the left arm with a collision-free, joint-limit-clean
(joint 7 margin >= 0.10 rad) endpoint IK from some base position within 0.60 m of the start (chassis path clear),
for some tool orientation. Goal points: every task object (grasp centre; its own collision removed), and at least
one of the task fixture's required interaction parts (the touched part's own collision removed, like the runtime
exemption). Endpoint only: no path, no carry, no native success. A start pose that already collides is infeasible.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path
from types import SimpleNamespace

from .scene_screen import SeedTimeout, seed_deadline, solve_pose, joint_margin, J7_MARGIN_MIN_RAD

DISTANCES_M = (0.0, 0.15, 0.30, 0.45, 0.60)
AXES = {'forward': (1., 0., 0.), 'forward_down_45': (0.7071067811865476, 0., -0.7071067811865476),
        'vertical_down': (0., 0., -1.)}
ROLLS_DEG = (0, 90, 180, 270)
POINT_SECONDS = 400.
# Tasks whose objects must be picked up; for the others (switches, doors, drawers, the blender lid) an object in the scene is incidental.
OBJECT_TASKS = frozenset({'coffee_setup_mug', 'prepare_coffee', 'kettle_boiling', 'arrange_tea', 'categorize_condiments',
                          'weigh_ingredients', 'heat_kebab_sandwich', 'pick_place_counter_to_cabinet'})


def parse_seeds(raw):
    values = tuple(int(p) for p in raw.split(','))
    if not values or any(s < 101 or s > 125 for s in values):
        raise argparse.ArgumentTypeError('only development seeds 101-125 are allowed')
    return values


def base_shifts(point_base):
    """Base moves (dx, dy, yaw), in the start base frame, towards the point; yaw 0 and yaw facing the point."""
    px, py = point_base[0], point_base[1]
    norm = math.hypot(px, py) or 1.
    ux, uy = px/norm, py/norm
    face = max(-0.6, min(0.6, math.atan2(py, px)))
    out = []
    for d in DISTANCES_M:
        for yaw in dict.fromkeys((0., face)):
            out.append((round(d*ux, 4), round(d*uy, 4), round(yaw, 4)))
    return list(dict.fromkeys(out))


def geom_of(box):
    return int(box['name'].split(':', 2)[1])


def reach_point(reach, ctxs, kp, deadline):
    for side, ctx in ctxs.items():          # either arm may do the task: left first, right only if left fails
        result = reach_point_arm(reach, ctx, kp, deadline)
        result['arm'] = side
        if result.get('reachable') is not False:
            return result
    return dict(result, arm='left+right')


def reach_point_arm(reach, ctx, kp, deadline):
    import numpy as np
    adapter, core, body, tool, world, transform, binding = ctx
    exclude = set(kp['exclude_geoms'])
    ik_world = [c for c in world if geom_of(c) not in exclude]
    base = (np.asarray(transform) @ np.r_[kp['point_world'], 1.])[:3].tolist()
    stand = kp.get('standoff_m', 0.)
    if stand:                               # pre-contact point: back off from the part towards the mount, same height
        norm = math.hypot(base[0], base[1]) or 1.
        base = [base[0]-stand*base[0]/norm, base[1]-stand*base[1]/norm, base[2]]
    attempts, chassis_blocked = 0, 0
    for shift in base_shifts(base):
        if time.monotonic() > deadline:
            return dict(reachable=None, reason='point_timeout', attempts=attempts)
        # The start itself is judged by the reset stage (its 2 mm rule); this checker's 20 mm rule would reject a robot that
        # legitimately starts 2-20 mm from a fixture, so the unmoved base is never filtered here.
        chassis = (dict(path_clear=True, endpoint_clear=True) if shift == (0., 0., 0.) else reach.chassis_check(world, binding, shift))
        if not (chassis['path_clear'] and chassis['endpoint_clear']):
            chassis_blocked += 1
            continue
        moved = reach.shifted_world(ik_world, shift)
        adapter.push_world(body['env_id'], moved)
        core.set_collision_world(moved)
        core.set_attachment(None)
        point = reach.shifted_point(base, shift)
        for name, axis in AXES.items():
            for roll in ROLLS_DEG:
                attempts += 1
                target = {'position': point, 'quaternion_wxyz': list(reach.orientation_for_axis(axis, roll))}
                solutions = solve_pose(core, body, tool, target)
                margins = [joint_margin(q, core.joint_names, core.limits, tool.replace('hand_tcp', 'joint7')) for q in solutions]
                margins = [m for m in margins if m >= J7_MARGIN_MIN_RAD]
                if margins:
                    return dict(reachable=True, shift=list(shift), orientation=f'{name}_roll_{roll}',
                                j7_margin_rad=max(margins), attempts=attempts)
    return dict(reachable=False, reason='no_ik_solution', attempts=attempts, chassis_blocked_shifts=chassis_blocked)


def seed_verdict(points):
    if any(p['result'].get('reachable') is None for p in points):
        return 'unknown:timeout'
    required = [p for p in points if p['group'] == 'all']
    anyof = [p for p in points if p['group'].startswith('any:')]
    if any(not p['result']['reachable'] for p in required):
        return 'infeasible:object_not_reachable'
    if anyof and not any(p['result']['reachable'] for p in anyof):
        return 'infeasible:fixture_part_not_reachable'
    if not points:
        return 'unknown:no_goal_points'
    return 'feasible'


def screen_seed(args, task, seed):
    from . import reachability_map as reach
    path = args.fixtures/f'{task}-{seed}.json'
    fixture = json.loads(path.read_text())
    if fixture['seed'] != seed or fixture['physics_steps'] != 0:
        raise ValueError('fixture seed or zero-step contract differs')
    ctxs = {}
    started = time.monotonic()
    try:
        for side in ('left', 'right'):
            other = 'right' if side == 'left' else 'left'
            names = {n: v for n, v in zip(fixture['joint_names'], fixture['q0'])}
            locked = {n: v for n, v in fixture['locked_joints'].items() if not n.startswith(f'openarm_{side}_joint')}
            locked.update({n: v for n, v in names.items() if n.startswith(f'openarm_{other}_joint')})
            variant = dict(fixture, locked_joints=locked)
            reach_args = SimpleNamespace(robot_config=args.robot_config, assets_dir=args.assets_dir, fixture=path,
                                         side=side, exclude_object=False, seed=seed)
            adapter, core, _, body, world, tool, _ = reach.prepare(reach_args, variant)
            ctxs[side] = (adapter, core, body, tool, world, fixture['world']['planner_from_world'], reach_args.chassis_binding)
    except Exception as exc:                # check_selection refuses a start pose that already collides
        return dict(task=task, seed=seed, verdict='infeasible:arm_start_collision',
                    error=f'{type(exc).__name__}: {exc}', seconds=time.monotonic()-started, physics_steps=0)
    points = []
    for kp in fixture['keypoints']:
        if kp['kind'] == 'object' and task not in OBJECT_TASKS:
            continue
        # Stop early once an 'any' group already has a reachable member.
        if kp['group'].startswith('any:') and any(p['group'] == kp['group'] and p['result'].get('reachable') for p in points):
            continue
        result = None
        for stand in ((0.08, 0.04, 0.12) if kp['kind'] == 'fixture_part' else (0.,)):
            result = reach_point(reach, ctxs, dict(kp, standoff_m=stand), time.monotonic()+POINT_SECONDS)
            result['standoff_m'] = stand
            if result.get('reachable') is not False:
                break
        points.append(dict(kind=kp['kind'], name=kp['name'], group=kp['group'], point_world=kp['point_world'], result=result))
        print(json.dumps(dict(task=task, seed=seed, point=kp['name'], **result), ensure_ascii=False), flush=True)
    return dict(task=task, seed=seed, verdict=seed_verdict(points), points=points,
                seconds=time.monotonic()-started, physics_steps=0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixtures', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--tasks', required=True)
    p.add_argument('--seeds', type=parse_seeds, default=tuple(range(101, 126)))
    p.add_argument('--robot-config', required=True, type=Path)
    p.add_argument('--assets-dir', required=True, type=Path)
    p.add_argument('--stop-after-feasible', type=int, default=0, help='per task, stop once this many seeds are feasible (seeds go in a fixed shuffled order)')
    p.add_argument('--seed-timeout-seconds', type=float, default=1200.)
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for task in args.tasks.split(','):
        path = args.out/f'ik-{task}.json'
        done = {r['seed']: r for r in json.loads(path.read_text())['rows']} if path.exists() else {}
        order = list(args.seeds)
        random.Random(20261121).shuffle(order)
        for seed in order:
            if args.stop_after_feasible and sum(r['verdict'] == 'feasible' for r in done.values()) >= args.stop_after_feasible:
                break
            if seed in done and done[seed]['verdict'] != 'unknown:timeout' or not (args.fixtures/f'{task}-{seed}.json').exists():
                continue
            try:
                with seed_deadline(args.seed_timeout_seconds):
                    row = screen_seed(args, task, seed)
            except SeedTimeout:
                row = dict(task=task, seed=seed, verdict='unknown:timeout', seconds=args.seed_timeout_seconds, physics_steps=0)
            except Exception as exc:
                row = dict(task=task, seed=seed, verdict='unknown:ik_error', error=f'{type(exc).__name__}: {exc}', physics_steps=0)
            done[seed] = row
            print(json.dumps(dict(event='seed_done', task=task, seed=seed, verdict=row['verdict'],
                                  seconds=round(row.get('seconds', 0), 1), error=row.get('error')), ensure_ascii=False), flush=True)
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(dict(stage='ik', task=task, rows=[done[k] for k in sorted(done)]), ensure_ascii=False, indent=1))
            tmp.replace(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
