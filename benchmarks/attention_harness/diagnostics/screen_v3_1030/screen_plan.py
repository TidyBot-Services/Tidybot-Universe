"""Stage-2 GPU screening: collision-aware cuRobo planning to each task's interaction points.

For each (task, seed): build the scene (same as stage 1), then for every target
(grasped object: pregrasp+grasp; object receptacle: place-above; fixture task:
handle/button/knob point) try base shifts (chassis contact-free) x arms x
orientations and ask the real Dev planner (MujocoV2Planner, ik_path, 8
candidates, joint jump 1.0, movable_objects exemption) for a path from the
reset state. A target passes on the first planned success. Endpoint/path
reachability only: no physics execution, no grasp or task success.
"""
import argparse, json, math, re, sys, time, traceback
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen_scene import make_env  # noqa: E402

REC = re.compile(r'container|plate|basket|colander|cutting_board|scale|receptacle|tupperware')
FIXTURE_TARGETS = {
    'OpenCabinet': [r'left_door_handle_g', r'right_door_handle_g'],
    'OpenDrawer': [r'door_handle_g'],
    'TurnOnMicrowave': [r'start_button$'],
    'TurnOffStove': ['KNOB'],
    'TurnOnSinkFaucet': [r'handle_main$'],
    'RinseSinkBasin': [r'handle_main$', r'spout_main$'],
    'TurnOnElectricKettle': [r'switch_main$'],
    'CloseBlenderLid': [r'auxiliary_main_group_handle_main$'],
    'OpenStandMixerHead': [r'button_head_lock_main$'],
    'SlideDishwasherRack': [r'reg_rack'],
    'NavigateKitchen': [],
}
SHIFTS = [(0., 0.)] + sorted({(dx, dy) for dx in (0., -.1, -.2) for dy in (-.5, -.4, -.3, -.2, -.1, 0., .1, .2, .3, .4, .5)
                               if (dx, dy) != (0., 0.) and math.hypot(dx, dy) <= .6 + 1e-9},
                              key=lambda s: (math.hypot(*s), s))


VOX = 0.03  # must match screen_scene.VOX (reach_cloud.npz voxel size)


def load_clouds():
    z = np.load(Path(__file__).resolve().parent / 'reach_cloud.npz')
    return {arm: set(map(tuple, z[arm].tolist())) for arm in ('left', 'right')}


def depth(cloud, p, r=2):
    """Occupied voxels in the (2r+1)^3 neighbourhood of p: 0 = outside the arm's workspace."""
    k = np.floor(np.asarray(p) / VOX).astype(int)
    return sum((k[0] + a, k[1] + b, k[2] + c) in cloud
               for a in range(-r, r + 1) for b in range(-r, r + 1) for c in range(-r, r + 1))
GRASP_ORDER = ['down_0', 'down_90', 'tilt30_side', 'tilt50_side', 'down_45', 'down_135', 'tilt30_fwd', 'tilt50_fwd']
FIXTURE_ORDER = ['ahead0_nside', 'ahead0_nup', 'front30_nside', 'front0_nside', 'front0_nup', 'ahead30_nside',
                 'front30_nup', 'down_0', 'down_90', 'front60_nside']
FIXTURE_ORDER_HIGH = ['ahead-20_nside', 'ahead-20_nup', 'front-20_nside', 'front-20_nup', 'ahead-45_nside',
                      'front-45_nside', 'ahead0_nside', 'ahead0_nup', 'front0_nside', 'front0_nup']
# Fixtures are judged at a pre-contact pose: the planner does not exempt fixture geometry, so a pose
# touching a handle/button is always in collision (10-30 diag: blender 2 cm fails, 8 cm plans).
FIXTURE_STANDOFF = .08
MAX_PAIRS = 8
MAX_PAIRS_FIXTURE = 6


def ordered(fams, order):
    d = dict(fams)
    return [(n, d[n]) for n in order if n in d]


def basis(a, n):
    a = np.asarray(a, float); a /= np.linalg.norm(a)
    n = np.asarray(n, float); n = n - a * (n @ a); n /= np.linalg.norm(n)
    return np.column_stack([np.cross(n, a), n, a])  # local y closes, local z approaches


def topdown(pitch_toward=None):
    out = []
    for th in (0, 45, 90, 135):
        t = math.radians(th)
        out.append(('down_%d' % th, basis((0, 0, -1), (math.cos(t), math.sin(t), 0))))
    if pitch_toward is not None:
        f = np.r_[pitch_toward[:2], 0.]; f /= np.linalg.norm(f)
        for p in (30, 50):
            a = np.r_[math.sin(math.radians(p)) * f[:2], -math.cos(math.radians(p))]
            for nm, n in (('side', np.cross(a, [0, 0, 1])), ('fwd', np.cross(np.cross(a, [0, 0, 1]), a))):
                out.append((f'tilt{p}_{nm}', basis(a, n)))
    return out


def frontal(direction, tag='front'):
    f = np.r_[direction[:2], 0.]; f /= np.linalg.norm(f)
    out = []
    for p in (-45, -20, 0, 30, 60):  # negative = approach pointing upward (wall cabinets, high handles)
        a = np.r_[math.cos(math.radians(p)) * f[:2], -math.sin(math.radians(p))]
        side = np.cross(a, [0, 0, 1])
        out.append((f'{tag}{p}_nside', basis(a, side)))
        out.append((f'{tag}{p}_nup', basis(a, np.cross(side, a))))
    return out


def robot_geom_ids(sim):
    m = sim.model
    ids = set()
    for g in range(m.ngeom):
        b = m.geom_bodyid[g]
        name = m.body_id2name(b) or ''
        if name.startswith(('robot0', 'mobilebase0', 'gripper0')):
            ids.add(g)
    return ids


def base_joint_addrs(sim):
    names = [n for n in sim.model.joint_names if n.startswith('mobilebase0_joint_mobile_')]
    return {n.rsplit('_', 1)[1]: sim.model.get_joint_qpos_addr(n) for n in names}


def apply_shift(env, home, addrs, shift, robot_ids):
    sim = env.sim
    sim.data.qpos[:] = home
    if 'forward' in addrs: sim.data.qpos[addrs['forward']] += shift[0]
    if 'side' in addrs: sim.data.qpos[addrs['side']] += shift[1]
    import mujoco  # kinematics + collision only: full mj_forward can hit FactorizeHessian here
    sim.data.qvel[:] = 0
    mujoco.mj_kinematics(sim.model._model, sim.data._data)
    mujoco.mj_comPos(sim.model._model, sim.data._data)
    mujoco.mj_collision(sim.model._model, sim.data._data)
    for i in range(sim.data.ncon):
        c = sim.data.contact[i]
        a, b = c.geom1 in robot_ids, c.geom2 in robot_ids
        if a != b and c.dist < 0.003:
            m = sim.model
            other = c.geom2 if a else c.geom1
            return f'chassis/arm contact with {m.geom_id2name(other) or m.body_id2name(m.geom_bodyid[other])}'
    return None


def geom_center(sim, pattern, prefix):
    m = sim.model
    ids = [g for g in range(m.ngeom) if (m.geom_id2name(g) or '').startswith(prefix + '_')
           and re.search(pattern, (m.geom_id2name(g) or '')[len(prefix) + 1:])]
    if not ids:
        return None
    return np.mean([sim.data.geom_xpos[g] for g in ids], axis=0)


def targets_for(env, task, success_names):
    """Return list of (label, kind, world_point(s), orientation family)."""
    from robocasa.models.fixtures import Fixture
    sim = env.sim
    out = []
    if task in FIXTURE_TARGETS:
        fx = {k: v for k, v in vars(env).items() if isinstance(v, Fixture) and k not in ('init_robot_base_ref', 'counter')}
        for k, v in (env.fixture_refs or {}).items():
            v = v[0] if isinstance(v, (tuple, list)) else v
            if k not in ('init_robot_base_ref', 'counter'):
                fx.setdefault(k, v)
        for pat in FIXTURE_TARGETS[task]:
            if pat == 'KNOB':
                pat = rf'knob_{env.knob}_main$'
            pts = [(k, geom_center(sim, pat, f.name)) for k, f in fx.items()]
            pts = [(k, p) for k, p in pts if p is not None]
            if not pts:
                out.append((pat, 'missing', None))
            else:
                out.append((f'{pts[0][0]}:{pat}', 'fixture', pts[0][1]))
        return out
    named = [n for n in env.objects if n in success_names]
    for name, obj in env.objects.items():
        if 'distr' in name or 'dstr' in name or (named and name not in named):
            continue
        bid = sim.model.body_name2id(obj.root_body)
        c = sim.data.body_xpos[bid].copy()
        h = float(obj.size[2])
        if REC.search(name):
            out.append((name, 'place', c + [0, 0, h / 2 + .12]))
        else:
            out.append((name, 'grasp', (c + [0, 0, h / 2 + .10], c + [0, 0, .005])))
    return out


def try_plan(planner, pos, rot, side, epoch):
    from curobo_v2.client import PlanningRejected
    try:
        r = planner.plan_pose(np.asarray(pos, float), rot, side=side, epoch=epoch)
        return True, None if r else 'empty'
    except PlanningRejected as e:
        return False, str(e)[:160]


def screen_seed(task, seed, success_names, out, deadline_s):
    from openarm365_dev.planner import MujocoV2Planner
    from openarm365_dev_v2.environment import mount_pose
    t0 = time.monotonic()
    env = make_env(task, seed)
    sim = env.sim
    home = sim.data.qpos.copy()
    addrs = base_joint_addrs(sim)
    robot_ids = robot_geom_ids(sim)
    targets = targets_for(env, task, success_names)
    ev = out / 'evidence' / f'{task}-{seed}'
    from curobo_v2.client import PlanningRejected

    class ScreenPlanner(MujocoV2Planner):
        # Screening only: a plain 'no plan found' must not latch/close the service
        # (Dev runs restart after any failure; here we probe hundreds of poses).
        def guard(self, operation):
            if self.failed: raise PlanningRejected('Authenticated 365 planner latched; reset required')
            try: return operation()
            except PlanningRejected as e:
                if str(e).startswith('cuRoboV2 planning rejected'):
                    self.client.failed = False  # server answered 'no plan'; connection/world still valid
                    raise
                self.failed = True; self.ledger.invalidate('planner_failure'); self.owner.close('planner_failure'); raise
            except BaseException:
                self.failed = True; self.ledger.invalidate('planner_failure'); self.owner.close('planner_failure'); raise

    planner = ScreenPlanner(env, evidence=ev, deadline=time.monotonic() + deadline_s,
                              cancel_check=lambda: False, contact_exempt_objects='movable_objects',
                              planner_mode='ik_path', ik_candidates=8, ik_max_joint_jump=1.0)
    row = dict(task=task, seed=seed, base_joints=sorted(addrs), targets=[])
    clouds = load_clouds()
    epoch = 0
    try:
        for label, kind, pt in targets:
            res = dict(label=label, kind=kind, passed=False, tried=0, shift_rejects=[])
            if kind == 'missing':
                res['note'] = 'interaction geom not found'; row['targets'].append(res); continue
            anchor = pt[0] if kind == 'grasp' else pt
            apply_shift(env, home, addrs, (0., 0.), robot_ids)
            res['mount_frame'] = np.round((np.linalg.inv(mount_pose(env)) @ np.r_[anchor, 1])[:3], 3).tolist()
            # (base shift, arm) pairs whose kinematic workspace contains the target points, deepest first
            check = [anchor] + ([pt[1]] if kind == 'grasp' else [])
            pairs = []
            for shift in SHIFTS:
                why = apply_shift(env, home, addrs, shift, robot_ids)
                if why:
                    res['shift_rejects'].append([shift, why]); continue
                tm = np.linalg.inv(mount_pose(env))
                locs = [(tm @ np.r_[q, 1])[:3] for q in check]
                if kind == 'fixture':
                    locs.append(locs[0] - np.array([FIXTURE_STANDOFF, 0., 0.]))
                for side in ('left', 'right'):
                    d = min(depth(clouds[side], q) for q in locs)
                    if d > 0:
                        pairs.append((d, shift, side))
            pairs = sorted(pairs, key=lambda x: (-x[0], math.hypot(*x[1])))[:MAX_PAIRS_FIXTURE if kind == 'fixture' else MAX_PAIRS]
            res['pairs'] = [[d, sh, sd] for d, sh, sd in pairs]
            if not pairs:
                res['note'] = 'outside the kinematic workspace at every base shift (no GPU call)'
            for _, shift, side in pairs:
                if time.monotonic() - t0 > deadline_s - 30:
                    res['note'] = 'seed time budget exhausted'; break
                apply_shift(env, home, addrs, shift, robot_ids)
                mp = mount_pose(env)
                if True:
                    direction = anchor - mp[:3, 3]
                    order = FIXTURE_ORDER_HIGH if direction[2] > .45 else FIXTURE_ORDER
                    fams = (ordered(frontal(direction) + frontal(mp[:3, 0], 'ahead') + topdown(), order) if kind == 'fixture'
                            else ordered(topdown(direction), GRASP_ORDER))
                    for oname, rot in fams:
                        res['tried'] += 1; epoch += 1
                        if kind == 'grasp':
                            ok, err = try_plan(planner, pt[0], rot, side, epoch)
                            if ok:
                                epoch += 1
                                ok, err = try_plan(planner, pt[1], rot, side, epoch)
                        elif kind == 'fixture':
                            ok, err = try_plan(planner, pt - rot[:, 2] * FIXTURE_STANDOFF, rot, side, epoch)
                        else:
                            ok, err = try_plan(planner, pt, rot, side, epoch)
                        res['last_error'] = err
                        if err and 'start_state_collision' in err:
                            res.setdefault('start_collision_pairs', []).append([shift, side]); break
                        if ok:
                            res.update(passed=True, shift=shift, side=side, orientation=oname); break
                if res['passed']: break
            row['targets'].append(res)
            print(json.dumps(dict(task=task, seed=seed, target=label, passed=res['passed'], tried=res['tried'],
                                  shift=res.get('shift'), side=res.get('side'), t=round(time.monotonic() - t0))), flush=True)
            if not res['passed']:
                break  # one unreachable target already fails the seed
    finally:
        try: planner.close()
        except Exception: pass
        env.close()
        import collections, shutil
        reasons = collections.Counter()
        f = ev / 'v2_client.jsonl'
        if f.exists():
            for line in open(f):
                d = json.loads(line)
                if d['path'].startswith('/plan'):
                    reasons[(d.get('error') or 'ok').split(': ')[-1][:80]] += 1
        row['plan_calls'] = dict(reasons)
        shutil.rmtree(ev, ignore_errors=True)  # ~1.5 MB per call; keep only the counts
    row['feasible'] = bool(row['targets']) and all(t['passed'] for t in row['targets'])
    row['seconds'] = round(time.monotonic() - t0, 1)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--seeds', required=True, help='comma list, tried in order')
    ap.add_argument('--need', type=int, default=3)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--static', type=Path, required=True)
    ap.add_argument('--seed-seconds', type=float, default=900)
    a = ap.parse_args()
    st = {r['task']: r for r in json.load(open(a.static))}[a.task]
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for seed in [int(s) for s in a.seeds.split(',') if s]:
        try:
            row = screen_seed(a.task, seed, st['success_names'], a.out, a.seed_seconds)
        except BaseException as e:
            row = dict(task=a.task, seed=seed, feasible=False, error=f'{type(e).__name__}: {e}'[:300],
                       traceback=traceback.format_exc()[-2500:])
            print(json.dumps(dict(task=a.task, seed=seed, error=row['error'])), flush=True)
            if isinstance(e, KeyboardInterrupt): raise
        rows.append(row)
        (a.out / f'{a.task}.json').write_text(json.dumps(rows, indent=1, default=str))
        ok = sum(r.get('feasible', False) for r in rows)
        left = len([s for s in a.seeds.split(',') if s]) - len(rows)
        if ok >= a.need or ok + left < a.need:
            break


if __name__ == '__main__':
    main()
