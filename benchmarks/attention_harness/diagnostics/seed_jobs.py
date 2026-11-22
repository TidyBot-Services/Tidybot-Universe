"""Stage A of the 11-22 seed screen (CPU only, no planner service): for each (task, seed) build the scene with the 10-30
screening code (screen_v3_1030/, vendored, unchanged), turn the task into its step checklist, and for every step list the
base poses (ranked, contact-free, "stand in front of the fixture" included) and the tool-pose sequences (pre-contact ->
contact, orientation families, open-door side push, rim grasps, enclosed approaches). The result is a job file that
seed_ik.py (stage B, cuRobo IK) judges. Reads nothing from, and writes nothing to, a running experiment.

Dev seeds 101-125 only.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import traceback
from pathlib import Path

import numpy as np

V3 = Path(__file__).resolve().parent/'screen_v3_1030'
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))


def parse_seeds(raw):
    values = tuple(int(p) for p in raw.split(','))
    if not values or any(s < 101 or s > 125 for s in values):
        raise argparse.ArgumentTypeError('only development seeds 101-125 are allowed')
    return values


def movable_geoms(env):
    """Geom ids under every movable task object (the planner exempts them from collision)."""
    model = env.sim.model._model
    roots = {env.sim.model.body_name2id(o.root_body) for o in env.objects.values()}
    out = []
    for g in range(model.ngeom):
        b = int(model.geom_bodyid[g])
        while b > 0 and b not in roots:
            b = int(model.body_parentid[b])
        if b in roots:
            out.append(g)
    return out


def world_record(env, robot_config):
    """The same record shape task_screen.build_fixture writes (world snapshot, arm start, locks), no goal points."""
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
    return {'world': world, 'joint_names': names, 'q0': [joint(n) for n in names],
            'locked_joints': {n: joint(n) for n in lock_names}, 'mount_pose_world': mount_pose(env).tolist(), 'physics_steps': 0}


def base_delta(bp, env, start):
    """Current base pose as (dx, dy, yaw) in the start base frame."""
    p0, h0 = start
    p, h = bp.pivot(env)
    c, s = math.cos(h0), math.sin(h0)
    d = p - p0
    return [round(float(c*d[0] + s*d[1]), 4), round(float(-s*d[0] + c*d[1]), 4), round(float((h - h0 + math.pi) % (2*math.pi) - math.pi), 4)]


def real_env(task, official, seed, cache):
    """The scene a real run gets: the worker's create_env call (obj_instance_split='pretrain', fixture profile for fixture tasks), then reset.
    The 10-30 screen_scene.make_env builds a different scene (no obj_instance_split) and must not be used."""
    import os
    from curobo_v2.fixture_interaction import PROFILE
    from benchmarks.attention_harness.dev_tasks import FIXTURE_TASKS
    from openarm365_dev_v2.environment import create_env
    from .object_proxy_measure import writable_mjcf_assets
    for key, folder in (('XDG_CACHE_HOME', 'cache'), ('NUMBA_CACHE_DIR', 'numba-cache')):
        (cache/folder).mkdir(parents=True, exist_ok=True)
        os.environ[key] = str((cache/folder).resolve())
    scene_kwargs = {} if official == 'PickPlaceCounterToSink' else {'scene_reset_seed': seed}
    env = create_env(official, fixture_profile=PROFILE if task in FIXTURE_TASKS else None, robots='OpenArm365', seed=seed,
                     obj_instance_split='pretrain', layout_and_style_ids=[(11, 34)], camera_widths=128, camera_heights=128,
                     randomize_cameras=False, generative_textures=None, control_freq=20, horizon=2400, **scene_kwargs)
    with writable_mjcf_assets(cache):
        env.reset()
    return env


def _install_above_region(cl, v3):
    """Open basin (sink): release 8 cm above its rim, not 10 cm above the basin floor, which makes the hand reach into the basin
    (11-22, task-screen-pp: PickPlaceCounterToSink 102, a Remote native success, had no IK solution for the place step). The
    vendored 10-30 files stay unchanged; the wrappers are installed at run time."""
    import numpy as np
    if getattr(cl, '_above_region_installed', False):
        return
    plain_point, plain_fixture = cl.place_point, v3.step_fixture

    def place_point(env, to, dz, mount):
        if to[0] == 'above_region':
            pts = np.array(getattr(env, to[1]).get_int_sites(all_points=True, relative=False)[to[2]])
            c = pts.mean(axis=0)
            return np.array([c[0], c[1], pts[:, 2].max() + .08 + dz])
        return plain_point(env, to, dz, mount)

    def step_fixture(env, task, step):
        if step['type'] == 'place' and step['to'][0] == 'above_region':
            return step['to'][1]
        return plain_fixture(env, task, step)
    cl.place_point, v3.step_fixture, cl._above_region_installed = place_point, step_fixture, True


def job_for(task, official, seed, robot_config, cache):
    import screen_plan as sp
    import screen_v3 as v3
    import checklists as cl
    _install_above_region(cl, v3)
    v3.NARROW_LIMIT = 0.0805      # standard v1.2/1.3: the hard line is the 80.5 mm gripper opening; 10-30 kept a 70 mm margin (a wrongly strict kill)
    import basepose as bp
    from openarm365_dev_v2.environment import mount_pose
    started = time.monotonic()
    env = real_env(task, official, seed, cache)
    try:
        sim = env.sim
        home = sim.data.qpos.copy()
        robot_ids = sp.robot_geom_ids(sim)
        clouds = sp.load_clouds()
        job = dict(task=task, official=official, seed=seed, **world_record(env, robot_config))
        job['movable_geoms'] = movable_geoms(env)
        job['exempt_geoms'] = sorted(int(g) for g in cl.exempt_geoms(env, official))
        q0 = {k: float(home[a]) for k, a in bp.mobile(env)[1].items()}
        bp.set_base(env, home, q0)
        start = bp.pivot(env)
        # Keep the hash-locked 10-30 checklist unchanged; sink uses its existing
        # grasp and basin-region primitives, also used by PreSoakPan.
        steps = ([cl.grasp('obj'), cl.place('above_region', 'sink', 'basin')]
                 if official == 'PickPlaceCounterToSink' else cl.steps_for(env, official))
        job['steps'] = []
        for step in steps:
            row = dict(step=step, pairs=[])
            bp.set_base(env, home, q0)
            points, seqs = v3.step_sequences(env, official, step, mount_pose(env))
            if points is None:
                row['note'] = str(seqs)
                row['hard'] = str(seqs).startswith('too wide')
                job['steps'].append(row)
                continue
            counters = dict(shift_rejects=0)
            pairs = v3.choose_pairs(env, home, robot_ids, clouds, points, counters, v3.base_candidates(env, home, official, step),
                                    v3.OPEN_AHEAD if v3.open_door(env, step) else None)
            row['shift_rejects'] = counters['shift_rejects']
            if not pairs:
                row['note'] = 'no base pose in the kinematic workspace (v3 CPU precheck)'
            for depth, label, q, shift, side in pairs:
                bp.set_base(env, home, q, shift, robot_ids)
                _, pair_seqs = v3.step_sequences(env, official, step, mount_pose(env))
                seq_rows = [dict(name=n, waypoints=[dict(p=np.asarray(pos, float).tolist(), R=np.asarray(rot, float).tolist())
                                                    for pos, rot in seq]) for n, seq in pair_seqs]
                row['pairs'].append(dict(depth=depth, label=label, side=side, delta=base_delta(bp, env, start), seqs=seq_rows))
            bp.set_base(env, home, q0)
            job['steps'].append(row)
        job['seconds'] = round(time.monotonic() - started, 1)
        return job
    finally:
        env.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tasks', required=True, help='comma list of dev task names (snake case)')
    p.add_argument('--seeds', type=parse_seeds, default=tuple(range(101, 126)))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--robot-config', type=Path, required=True)
    args = p.parse_args(argv)
    from benchmarks.attention_harness.dev_tasks import get_task, EXPLICIT_TASKS, FIXTURE_TASKS
    args.out.mkdir(parents=True, exist_ok=True)
    for task in args.tasks.split(','):
        official = (FIXTURE_TASKS[task] if task in FIXTURE_TASKS else get_task(task)).official_env
        for seed in args.seeds:
            path = args.out/f'{task}-{seed}.json'
            if path.exists():
                continue
            try:
                job = job_for(task, official, seed, args.robot_config, args.out.parent/'cache')
            except BaseException as exc:
                if isinstance(exc, KeyboardInterrupt):
                    raise
                job = dict(task=task, official=official, seed=seed, error=f'{type(exc).__name__}: {exc}'[:400],
                           traceback=traceback.format_exc()[-1500:])
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(job))
            tmp.replace(path)
            print(json.dumps(dict(task=task, seed=seed, error=job.get('error'), steps=len(job.get('steps', [])),
                                  seconds=job.get('seconds'))), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
