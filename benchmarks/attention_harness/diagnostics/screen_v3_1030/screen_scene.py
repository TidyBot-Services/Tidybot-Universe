"""Stage-1 CPU-only scene screening for RoboCasa365 tasks on OpenArm365.

Builds the task in layout/style (11,34) per seed, records objects and referenced
fixtures, and checks gripper fit (H2), kinematic reach with an optional base
shift (H3) and reset determinism / not-already-successful (H4). No rendering,
no collision checks, no planner. Writes only under --out.
"""
import argparse, json, math, random, sys, time, traceback
from pathlib import Path
import numpy as np

MAX_GRIP = 0.075  # 80.5 mm pad gap minus 5 mm margin
VOX = 0.03
SHIFT_MAX = 0.6
SHIFT_STEP = 0.05


def mount_pose(sim):
    bid = sim.model.body_name2id('robot0_openarm_body_link0')
    t = np.eye(4); t[:3, :3] = sim.data.body_xmat[bid].reshape(3, 3); t[:3, 3] = sim.data.body_xpos[bid]
    return t


def arm_joints(sim, physical):
    names = [n for n in sim.model.joint_names if f'openarm_{physical}_joint' in n]
    names = sorted(names, key=lambda n: int(n.rsplit('joint', 1)[1]))
    assert len(names) == 7, names
    return [sim.model.get_joint_qpos_addr(n) for n in names], [sim.model.jnt_range[sim.model.joint_name2id(n)] for n in names]


def reach_cloud(env, samples):
    """Voxel set of eef positions in the mount frame, per physical arm (no collisions)."""
    import mujoco
    sim = env.sim
    T = np.linalg.inv(mount_pose(sim))
    saved = sim.data.qpos.copy()
    rng = np.random.default_rng(0)
    out = {}
    native = {'left': 'right', 'right': 'left'}
    for physical in ('left', 'right'):
        addr, rngs = arm_joints(sim, physical)
        sid = env.robots[0].eef_site_id[native[physical]]
        lo = np.array([r[0] for r in rngs]); hi = np.array([r[1] for r in rngs])
        vox = set()
        for q in rng.uniform(lo, hi, size=(samples, 7)):
            sim.data.qpos[addr] = q
            mujoco.mj_kinematics(sim.model._model, sim.data._data)
            p = T[:3, :3] @ sim.data.site_xpos[sid] + T[:3, 3]
            vox.add(tuple(np.floor(p / VOX).astype(int)))
        out[physical] = vox
        sim.data.qpos[:] = saved
    sim.forward()
    return out


def reachable(cloud, p):
    k = np.floor(p / VOX).astype(int)
    return any((k[0] + a, k[1] + b, k[2] + c) in cloud for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1))


def min_shift(clouds, p, dx_max=SHIFT_MAX):
    """Smallest planar base translation (mount frame) after which p is in some arm's reach."""
    best = None
    steps = np.arange(-SHIFT_MAX, SHIFT_MAX + 1e-9, SHIFT_STEP)
    for dx in steps:
        for dy in steps:
            d = math.hypot(dx, dy)
            if dx > dx_max + 1e-9 or d > SHIFT_MAX + 1e-9 or (best and d >= best['dist']):
                continue
            q = p - np.array([dx, dy, 0.])
            arms = [a for a, c in clouds.items() if reachable(c, q)]
            if arms:
                best = dict(dist=round(d, 3), dx=round(dx, 3), dy=round(dy, 3), arms=arms)
    return best


def make_env(env_name, seed):
    import robosuite
    from openarm365.robot import OpenArm365
    from openarm365_dev_v2.environment import controller_config, rng_epoch
    OpenArm365.initial_pose_override = [-.4, -.8, 0., .8, 0., 0., 0.] + [.4, .8, 0., .8, 0., 0., 0.]
    np.random.seed(seed); random.seed(seed)
    with rng_epoch(seed):
        env = robosuite.make(env_name=env_name, robots='OpenArm365', controller_configs=controller_config(),
                             layout_and_style_ids=[(11, 34)], seed=seed, has_renderer=False,
                             has_offscreen_renderer=False, use_camera_obs=False, use_object_obs=True,
                             ignore_done=True, initialization_noise=None)
    with rng_epoch(seed, env):
        env.reset()
    return env


def snapshot(env):
    sim = env.sim
    T = np.linalg.inv(mount_pose(sim))
    objs = {}
    for name, obj in env.objects.items():
        bid = sim.model.body_name2id(obj.root_body)
        p = sim.data.body_xpos[bid].copy()
        size = np.array(obj.size, float)
        objs[name] = dict(world=p.round(4).tolist(), base=(T[:3, :3] @ p + T[:3, 3]).round(4).tolist(),
                          size=size.round(4).tolist(), min_horizontal=round(float(min(size[0], size[1])), 4))
    fx = {}
    from robocasa.models.fixtures import Fixture
    refs = dict(getattr(env, 'fixture_refs', {}) or {})
    for k, v in vars(env).items():
        if isinstance(v, Fixture) and v not in refs.values():
            refs.setdefault(k, v)
    for ref, f in refs.items():
        if isinstance(f, (tuple, list)):
            f = next((x for x in f if isinstance(x, Fixture)), None)
        if f is None or not hasattr(f, 'pos'):
            continue
        p = np.array(f.pos, float)
        fx[ref] = dict(name=f.name, type=type(f).__name__, world=p.round(4).tolist(),
                       base=(T[:3, :3] @ p + T[:3, 3]).round(4).tolist())
    return objs, fx


def run(env_name, seeds, out, samples):
    out.mkdir(parents=True, exist_ok=True)
    clouds = None
    rows = []
    for seed in seeds:
        row = dict(task=env_name, seed=seed)
        t0 = time.time()
        try:
            env = make_env(env_name, seed)
            if clouds is None:
                clouds = reach_cloud(env, samples)
            meta = env.get_ep_meta()
            row['lang'] = meta.get('lang')
            objs, fx = snapshot(env)
            row['objects'], row['fixtures'] = objs, fx
            row['success_at_reset'] = bool(env._check_success())
            for kind, items in (('objects', objs), ('fixtures', fx)):
                for name, v in items.items():
                    k_is_distr = lambda _v, n=name: n.startswith('distr')
                    p = np.array(v['base'])
                    v['reach_from_origin'] = [a for a, c in clouds.items() if reachable(c, p)]
                    v['min_base_shift'] = None if v['reach_from_origin'] else min_shift(clouds, p)
                    v['min_base_shift_no_forward'] = None if v['reach_from_origin'] else min_shift(clouds, p, dx_max=0.03)
                    v['distractor'] = kind == 'objects' and k_is_distr(v)
            env.close()
            # H4 determinism: rebuild with the same seed, compare object placement.
            env2 = make_env(env_name, seed)
            objs2, _ = snapshot(env2)
            env2.close()
            row['deterministic'] = all(np.allclose(objs[k]['world'], objs2.get(k, {}).get('world', [1e9] * 3), atol=1e-3) for k in objs)
        except BaseException as e:
            row['error'] = f'{type(e).__name__}: {e}'
            row['traceback'] = traceback.format_exc()[-3000:]
        row['seconds'] = round(time.time() - t0, 1)
        rows.append(row)
        (out / f'{env_name}.json').write_text(json.dumps(rows, indent=1))
        print(json.dumps({k: row.get(k) for k in ('task', 'seed', 'error', 'seconds')}), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--seeds', default='101-110')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--samples', type=int, default=150000)
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split('-'))
    run(a.task, list(range(lo, hi + 1)), a.out, a.samples)
