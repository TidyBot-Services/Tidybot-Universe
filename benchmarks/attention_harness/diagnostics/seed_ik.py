"""Stage B of the 11-22 seed screen (GPU, cuRobo IK, no robot command): judge the jobs seed_jobs.py wrote.

A seed is feasible when every step of the task checklist has at least one (base pose, tool-pose sequence) whose every waypoint
has a collision-free joint-limit-clean endpoint IK. The base poses, orientations and pre-contact -> contact sequences are the
10-30 screen's (stage A); the collision world drops the task fixtures' interaction parts and every movable object, like the
10-30 rules (D1+D2, movable_objects exemption). The base is placed directly; the path to it is not checked. Endpoint IK only:
no path, no carried-object collision, no physics.

Verdicts: feasible / infeasible:<hard reason> (an object wider than the gripper with no narrow slice) / pending:<why>.
Anything not found, timed out or errored is pending, never infeasible (standards/seed-screening.md).
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import time
from pathlib import Path
from types import SimpleNamespace

from .scene_screen import SeedTimeout, seed_deadline, solve_pose

STEP_SECONDS = 600.
SEED_SECONDS = 1800.
MAX_TRIES = 160          # IK solves per step: past this the step is pending, not a failure


def retry(row):
    """Rows that say nothing about the seed: timeouts, tool errors, GPU out-of-memory."""
    return row['verdict'] in ('pending:timeout', 'pending:ik_error', 'pending:prepare_error') or 'OutOfMemory' in (row.get('error') or '')


def parse_seeds(raw):
    values = tuple(int(p) for p in raw.split(','))
    if not values or any(s < 101 or s > 125 for s in values):
        raise argparse.ArgumentTypeError('only development seeds 101-125 are allowed')
    return values


def geom_of(box):
    return int(box['name'].split(':', 2)[1])


def quat_wxyz(rotation):
    from scipy.spatial.transform import Rotation
    x, y, z, w = Rotation.from_matrix(rotation).as_quat()
    return [float(w), float(x), float(y), float(z)]


def target_in_planner(reach, transform, waypoint, delta):
    """Waypoint (world position, world rotation) as the planner sees it after the base moved by delta (dx, dy, yaw)."""
    import numpy as np
    t = np.asarray(transform)
    point = reach.shifted_point((t @ np.r_[waypoint['p'], 1.])[:3].tolist(), tuple(delta))
    q = quat_wxyz(t[:3, :3] @ np.asarray(waypoint['R']))
    half = -delta[2]/2
    q = list(reach.quat_mul((math.cos(half), 0., 0., math.sin(half)), tuple(q)))
    return {'position': point, 'quaternion_wxyz': q}


def judge_step(reach, ctxs, job, step, deadline, excluded):
    """Return (passed, detail). Pairs are in the stage A order (deepest in the arm's workspace first)."""
    transform = job['world']['planner_from_world']
    base_world = [c for c in ctxs['left'][4] if geom_of(c) not in excluded]
    current, tried, solved = None, 0, 0
    for pair in step['pairs']:
        if time.monotonic() > deadline:
            return None, dict(reason='step_timeout', tried=tried)
        if tried >= MAX_TRIES:
            return None, dict(reason='try_cap', tried=tried)
        adapter, core, body, tool, _, _, _ = ctxs[pair['side']]
        delta = tuple(pair['delta'])
        if current != (pair['side'], delta):
            moved = reach.shifted_world(base_world, delta)
            adapter.push_world(body['env_id'], moved)
            core.set_collision_world(moved)
            core.set_attachment(None)
            current = (pair['side'], delta)
        for seq in pair['seqs']:
            ok = True
            for waypoint in seq['waypoints']:
                tried += 1
                if not solve_pose(core, body, tool, target_in_planner(reach, transform, waypoint, delta)):
                    ok = False
                    break
            if ok:
                return True, dict(base=pair['label'], delta=list(delta), side=pair['side'], orientation=seq['name'], tried=tried)
    return False, dict(reason='no_ik_solution', tried=tried, pairs=len(step['pairs']))


def screen_seed(args, job_path):
    from . import reachability_map as reach
    job = json.loads(job_path.read_text())
    task, seed = job['task'], job['seed']
    started = time.monotonic()
    base_row = dict(task=task, seed=seed, host=socket.gethostname(), physics_steps=0)
    if job.get('error'):
        return dict(base_row, verdict='infeasible:reset_error' if 'FatalError' in job['error'] else 'pending:job_error', error=job['error'])
    ctxs = {}
    try:
        for side in ('left', 'right'):
            other = 'right' if side == 'left' else 'left'
            names = {n: v for n, v in zip(job['joint_names'], job['q0'])}
            locked = {n: v for n, v in job['locked_joints'].items() if not n.startswith(f'openarm_{side}_joint')}
            locked.update({n: v for n, v in names.items() if n.startswith(f'openarm_{other}_joint')})
            variant = dict(job, locked_joints=locked)
            reach_args = SimpleNamespace(robot_config=args.robot_config, assets_dir=args.assets_dir, fixture=job_path,
                                         side=side, exclude_object=False, seed=seed)
            adapter, core, _, body, world, tool, _ = reach.prepare(reach_args, variant)
            ctxs[side] = (adapter, core, body, tool, world, job['world']['planner_from_world'], reach_args.chassis_binding)
    except Exception as exc:
        text = f'{type(exc).__name__}: {exc}'
        return dict(base_row, verdict='pending:arm_start_collision' if 'collid' in text.lower() else 'pending:prepare_error', error=text,
                    seconds=time.monotonic()-started)
    excluded = set(job['exempt_geoms']) | set(job['movable_geoms'])
    steps, hard = [], None
    for index, step in enumerate(job['steps']):
        if step.get('hard'):
            hard = step['note']
            steps.append(dict(index=index, step=step['step'], passed=False, hard=True, note=step['note']))
            break
        if not step['pairs']:
            steps.append(dict(index=index, step=step['step'], passed=False, note=step.get('note')))
            break
        passed, detail = judge_step(reach, ctxs, job, step, min(time.monotonic()+STEP_SECONDS, started+SEED_SECONDS), excluded)
        steps.append(dict(index=index, step=step['step'], passed=bool(passed), **detail))
        print(json.dumps(dict(task=task, seed=seed, step=index, kind=step['step']['type'], passed=passed, **detail), ensure_ascii=False), flush=True)
        if not passed:
            break
    if hard:
        verdict = 'infeasible:too_wide_to_grasp'
    elif len(steps) == len(job['steps']) and all(s['passed'] for s in steps):
        verdict = 'feasible'
    else:
        failed = next(s for s in steps if not s['passed'])
        verdict = 'pending:' + ('timeout' if failed.get('reason') in ('step_timeout', 'try_cap') else
                                'no_base_pose' if failed.get('note') else f"step{failed['index']}_{failed['step']['type']}_no_ik")
    return dict(base_row, verdict=verdict, steps=steps, seconds=time.monotonic()-started)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--tasks', required=True)
    p.add_argument('--seeds', type=parse_seeds, default=tuple(range(101, 126)))
    p.add_argument('--robot-config', required=True, type=Path)
    p.add_argument('--assets-dir', required=True, type=Path)
    p.add_argument('--redo', action='store_true', help='recompute seeds already in the result file')
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for task in args.tasks.split(','):
        path = args.out/f'seed-{task}.json'
        done = {r['seed']: r for r in json.loads(path.read_text())['rows']} if path.exists() else {}
        for seed in args.seeds:
            job_path = args.jobs/f'{task}-{seed}.json'
            if not job_path.exists() or (seed in done and not args.redo and not retry(done[seed])):
                continue
            try:
                with seed_deadline(SEED_SECONDS + 300):
                    row = screen_seed(args, job_path)
            except SeedTimeout:
                row = dict(task=task, seed=seed, host=socket.gethostname(), verdict='pending:timeout')
            except Exception as exc:
                row = dict(task=task, seed=seed, host=socket.gethostname(), verdict='pending:ik_error', error=f'{type(exc).__name__}: {exc}')
            done[seed] = row
            print(json.dumps(dict(event='seed_done', task=task, seed=seed, verdict=row['verdict'], seconds=round(row.get('seconds', 0), 1),
                                  error=row.get('error')), ensure_ascii=False), flush=True)
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(dict(stage='seed-ik', task=task, rows=[done[k] for k in sorted(done)]), ensure_ascii=False, indent=1))
            tmp.replace(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
