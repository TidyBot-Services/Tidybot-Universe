"""Stage-2 v3 screening (rules of 2026-10-30, option B, D1-D5 approved).

Per (task, seed): build the scene, turn the task into its checklist (checklists.py),
and check every step with the real Dev planner (MujocoV2Planner, ik_path, 8 IK
candidates, joint jump 1.0 rad, movable_objects exemption) plus the approved
fixture rule: the interaction parts (handles, buttons, knobs, switches, spouts)
of the task's own fixtures are exempt from planner collision (D1 + D2).

Differences from v2 (screen_plan.py):
- motions are chained: grasp = pregrasp -> grasp, part = pre-contact (8 cm) -> contact (1 cm);
  a segment rejected because one step would turn a joint more than 1.0 rad is retried as a
  straight joint-space move (ik_path with a 3.0 rad step), standing in for the agent's
  bimanual.move_joints (cuRobo plan_cspace, no per-step limit) or many small move_delta steps;
- objects and places inside enclosed fixtures (cabinet, microwave, ...) also get horizontal approaches;
- wide hollow objects are grasped at the rim; wide solid objects fail the grasp;
- place steps target the real support (receptacle object, fixture interior, burner,
  coffee-machine spot, sink water, counter);
- base positions: start pose shifted -0.2..+0.15 m forward and up to +-1.6 m sideways, plus RoboCasa's own
  "stand in front of fixture X" pose for the step's fixture (the agent can drive and turn there);
  at most 2 pairs per (pose, back-off distance, arm) so near-body spots do not crowd out others;
- wide solid objects are grasped at their narrowest central cross-section (from the collision mesh).
Planning only: no physics execution, no door/knob dynamics, no carried-object collision.
"""
import argparse, collections, json, math, shutil, sys, time, traceback
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen_scene import make_env  # noqa: E402
import screen_plan as sp  # noqa: E402
import checklists as cl  # noqa: E402
import basepose as bp  # noqa: E402

RULES = 'stage2-v3.3-20261030'
MAX_GRIP = .075
PRECONTACT, CONTACT = .08, .01
RETRY = ('ik_path_joint_jump', 'trajectory_validation_failed', 'ik_path_no_feasible_candidate')
JOINT_MOVE_JUMP = 3.0
CSPACE_PER_STEP = 3          # IK + /plan/joint (the agent's ik_check + move_joints) is ~20 s per use
FLUSH_RE = __import__('re').compile(r'button|switch')
CONTACT_FLUSH = .025         # flush parts (buttons, switches): stop 2.5 cm short, the press is a small final move
STEP_SECONDS = 360
NORMAL_ORDER = ['normal0_nside', 'normal-20_nside', 'normal0_nup', 'normal-20_nup', 'normal30_nside',
                'normal-45_nside', 'normal30_nup', 'normal-45_nup']  # v3.1: open-door handles, pushed from outside
# v3.3 open-door handles: side push (gripper points forward, its side pushes the handle shut), standing back
SIDE_ORDER = ['ahead-20_nup', 'ahead-20_nside', 'ahead0_nup', 'ahead0_nside', 'ahead-45_nup', 'ahead-45_nside']
SIDE_CONTACT = .03
OPEN_DX = (-.5, -.4, -.3, -.2, -.1, 0.)
OPEN_AHEAD = .15  # the handle must be >= 15 cm in front of the arm mount
SEED_CAP = 2700
MAX_PAIRS, PER_KEY = 8, 2
PLACE_ORDER = ['down_0', 'down_90', 'ahead0_nside', 'ahead0_nup', 'tilt30_side', 'front30_nside',
               'ahead-20_nside', 'front0_nside']
PLACE_ORDER_ENCLOSED = ['ahead0_nside', 'ahead0_nup', 'front0_nside', 'front0_nup', 'ahead-20_nside', 'front30_nside',
                        'down_0', 'down_90']
GRASP_ORDER_ENCLOSED = ['ahead0_nside', 'front0_nside', 'ahead0_nup', 'front0_nup', 'ahead-20_nside', 'front30_nside',
                        'down_0', 'down_90']
ENCLOSED = ('HingeCabinet', 'SingleCabinet', 'Microwave', 'ToasterOven', 'Dishwasher', 'Oven', 'Fridge', 'Drawer')
START_DX = (-.2, -.1, 0., .05, .1, .15)
START_DY = tuple(round(float(x), 2) for x in np.arange(-1.6, 1.61, .1))
NAV_DX = (-.2, -.1, 0., .1)
NAV_DY = tuple(round(float(x), 2) for x in np.arange(-.4, .41, .1))
NARROW_LIMIT = .070


def make_planner(env, ev, deadline_s, exempt_ids):
    from openarm365_dev.planner import MujocoV2Planner
    from curobo_v2.client import PlanningRejected

    class ScreenPlanner(MujocoV2Planner):
        # Screening only: a plain 'no plan found' must not latch/close the service.
        def guard(self, operation):
            if self.failed: raise PlanningRejected('Authenticated 365 planner latched; reset required')
            try: return operation()
            except PlanningRejected as e:
                if str(e).startswith('cuRoboV2 planning rejected'):
                    self.client.failed = False
                    raise
                self.failed = True; self.ledger.invalidate('planner_failure'); self.owner.close('planner_failure'); raise
            except BaseException:
                self.failed = True; self.ledger.invalidate('planner_failure'); self.owner.close('planner_failure'); raise

        def upload(self):
            # The collision world only changes with the base pose (arms are not in it): reuse the last upload.
            key = tuple(np.round(self.env.sim.data.qpos[base_addrs], 5))
            if getattr(self, '_world_key', None) == key:
                return self._world_cache
            out = super().upload()
            self._world_key, self._world_cache = key, out
            return out

        def world_snapshot(self):
            # D1+D2 emulation: drop the task fixtures' interaction-part geoms from the collision world.
            w = super().world_snapshot()
            if exempt_ids:
                keep = [i for i, it in enumerate(w['inventory']) if it['geom_id'] not in exempt_ids]
                w = dict(w, cuboids=[w['cuboids'][i] for i in keep], inventory=[w['inventory'][i] for i in keep],
                         fixture_part_exempt=len(w['inventory']) - len(keep))
            return w

    base_addrs = list(bp.mobile(env)[1].values())
    planner = ScreenPlanner(env, evidence=ev, deadline=time.monotonic() + deadline_s, cancel_check=lambda: False,
                            contact_exempt_objects='movable_objects', planner_mode='ik_path', ik_candidates=8,
                            ik_max_joint_jump=1.0)
    call, warmed = planner.client.call, set()

    def cached_call(path, body=None):
        # Warm up once per (active joints, tool frames); every other call is unchanged.
        if path == '/warmup':
            key = (tuple(body.get('active_joints') or ()), tuple(body.get('tool_frames') or ()))
            if key in warmed:
                return {'status': 'warmed_up', 'screening_cached': True}
            out = call(path, body); warmed.add(key); return out
        return call(path, body)
    planner.client.call = cached_call
    return planner


class Ctx:
    def __init__(self, env, planner):
        self.env, self.planner, self.epoch = env, planner, 0
        self.reasons = collections.Counter()
        self.cspace_left = 0

    def ik_joint_move(self, pos, rot, side):
        """IK only (/plan/ik), then a collision-free joint-space plan (/plan/joint) to that posture."""
        from scipy.spatial.transform import Rotation
        from openarm365_dev_v2.environment import mount_pose
        from curobo_v2.client import PlanningRejected
        planner = self.planner
        local = np.linalg.inv(mount_pose(self.env)); p = (local @ np.r_[pos, 1])[:3]; R = local[:3, :3] @ rot
        quat = Rotation.from_matrix(R).as_quat()[[3, 0, 1, 2]].tolist()
        active = [f'openarm_{side}_joint{i}' for i in range(1, 8)]

        def op():
            planner.upload()
            b = planner.body(active)
            return planner.client.call('/plan/ik', dict(
                env_id=b['env_id'], seed_q=b['current_q'], joint_names=b['joint_names'], locked_joints=b['locked_joints'],
                active_joints=active, mask='arm_only', targets={f'openarm_{side}_hand_tcp': dict(position=p.tolist(), quaternion_wxyz=quat)}))
        self.epoch += 1
        try:
            q = np.asarray(planner.guard(op)['qpos'], float)
            resp = planner.plan_joints(q, side=side, epoch=self.epoch)
        except PlanningRejected as e:
            reason = 'cspace:' + str(e).split(': ')[-1][:70]
            self.reasons[reason] += 1
            return None, reason
        return resp, None

    def plan(self, pos, rot, side):
        from curobo_v2.client import PlanningRejected
        self.epoch += 1
        try:
            return self.planner.plan_pose(np.asarray(pos, float), rot, side=side, epoch=self.epoch), None
        except PlanningRejected as e:
            reason = str(e).split(': ')[-1][:80]
            self.reasons[reason] += 1
            return None, reason

    def apply_end(self, resp):
        import mujoco
        sim = self.env.sim
        traj = np.asarray(resp['trajectory'], float)
        names = resp.get('joint_names') or self.planner.names
        idx = {n: i for i, n in enumerate(names)}
        for n, a in zip(self.planner.names, self.planner.addresses):
            sim.data.qpos[a] = traj[-1][idx[n]]
        mujoco.mj_kinematics(sim.model._model, sim.data._data)

    def segment(self, pos, rot, side):
        """Plan one motion from the current arm state; if one step would turn a joint too far, retry as a joint move."""
        resp, reason = self.plan(pos, rot, side)
        if resp:
            self.apply_end(resp); return True, None, 0
        if reason is None or not any(r in reason for r in RETRY):
            return False, reason, 0
        self.planner.ik_max_joint_jump = JOINT_MOVE_JUMP
        try:
            resp, reason2 = self.plan(pos, rot, side)
        finally:
            self.planner.ik_max_joint_jump = 1.0
        if resp:
            self.apply_end(resp); return True, None, 1
        if self.cspace_left > 0 and reason2 and any(r in reason2 for r in RETRY):
            self.cspace_left -= 1
            resp, reason3 = self.ik_joint_move(pos, rot, side)
            if resp:
                self.apply_end(resp); return True, None, 2
            return False, reason3, 2
        return False, reason2 or reason, 1


def rim_grasps(env, name, mount):
    """Two rim points (comfortable reach first): fingers straddle the wall at its top, closing radially.

    The rim radius comes from the collision mesh (outermost points within 2 cm of the top), not from
    `horizontal_radius`, which is the bbox half-diagonal and lies outside a round rim."""
    sim = env.sim
    o = env.objects[name]
    c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)].copy()
    P = object_points(env, name)
    top = float(P[:, 2].max()) if P is not None else c[2] + float(o.size[2]) / 2
    ring = P[P[:, 2] > top - .02] if P is not None else None
    out = []
    for u in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
        u = np.array(u, float)
        r = (float(((ring[:, :2] - c[:2]) @ u[:2]).max()) if ring is not None and len(ring) >= 3
             else float(min(o.size[0], o.size[1])) / 2)
        p = np.array([c[0], c[1], top - .015]) + u * (r - .008)
        out.append((abs(float(np.linalg.norm(p[:2] - mount[:3, 3][:2])) - .45), p, u))
    out.sort(key=lambda x: x[0])
    return [(p, u) for _, p, u in out[:2]]


def object_points(env, name):
    """World vertices of the object's collision geoms (mesh vertices, primitive bounding corners)."""
    import mujoco
    m, d = env.sim.model._model, env.sim.data._data
    root = env.sim.model.body_name2id(env.objects[name].root_body)

    def under(b):
        while b > 0:
            if b == root: return True
            b = m.body_parentid[b]
        return b == root
    pts = []
    for g in range(m.ngeom):
        if not under(m.geom_bodyid[g]) or (m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0):
            continue
        R, p = d.geom_xmat[g].reshape(3, 3), d.geom_xpos[g]
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[mid]:m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
        else:
            sz = m.geom_size[g]
            e = {mujoco.mjtGeom.mjGEOM_SPHERE: (sz[0],) * 3, mujoco.mjtGeom.mjGEOM_CAPSULE: (sz[0], sz[0], sz[1] + sz[0]),
                 mujoco.mjtGeom.mjGEOM_CYLINDER: (sz[0], sz[0], sz[1])}.get(m.geom_type[g], tuple(sz[:3]))
            v = np.array([[x, y, z] for x in (-e[0], e[0]) for y in (-e[1], e[1]) for z in (-e[2], e[2])])
        pts.append(p + np.asarray(v) @ R.T)
    return np.vstack(pts) if pts else None


def narrow_grasps(env, name, mount):
    """Narrowest graspable cross-sections in the central 60% of the object, closing across the slice."""
    P = object_points(env, name)
    if P is None:
        return []
    c = P.mean(axis=0)
    found = []
    for th in range(0, 180, 15):
        t = math.radians(th)
        u, v = np.array([math.cos(t), math.sin(t), 0.]), np.array([-math.sin(t), math.cos(t), 0.])
        s, w = (P - c) @ v, (P - c) @ u
        lo, hi = s.min(), s.max()
        for k in np.arange(lo + .2 * (hi - lo), hi - .2 * (hi - lo) + 1e-9, .02):
            sel = (s >= k - .01) & (s < k + .01)
            if sel.sum() < 4:
                continue
            width = w[sel].max() - w[sel].min()
            if width <= NARROW_LIMIT:
                point = c + u * (w[sel].max() + w[sel].min()) / 2 + v * k
                point[2] = P[sel][:, 2].max() - .015
                found.append((round(float(width), 3), abs(float(k - (lo + hi) / 2)), th, point, u))
    found.sort(key=lambda x: (x[1], x[0]))
    out, seen = [], set()
    for width, _, th, point, u in found:
        if th in seen: continue
        seen.add(th); out.append((width, point, u))
        if len(out) >= 2: break
    return out


def step_sequences(env, task, step, mount):
    """Return (check_points, [(orientation_name, [(pos, rot), ...]), ...]) or (None, note)."""
    sim = env.sim
    fwd = mount[:3, 0]
    if step['type'] == 'grasp':
        name = step['obj']
        o = env.objects[name]
        c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)].copy()
        minh = float(min(o.size[0], o.size[1]))
        fx = step_fixture(env, task, step)
        enclosed = fx is not None and type(getattr(env, fx)).__name__ in ENCLOSED
        if minh <= MAX_GRIP:
            g = c + [0, 0, .005]
            fams = sp.ordered(sp.topdown(g - mount[:3, 3]), sp.GRASP_ORDER)
            seqs = [(n, [(c + [0, 0, float(o.size[2]) / 2 + .10], R), (g, R)]) for n, R in fams]
            if enclosed:  # inside a cabinet/microwave: reach in horizontally, pregrasp 10 cm back along the approach
                front = sp.ordered(sp.frontal(g - mount[:3, 3]) + sp.frontal(fwd, 'ahead'), GRASP_ORDER_ENCLOSED)
                seqs = [(n, [(g - R[:, 2] * .10, R), (g, R)]) for n, R in front] + seqs[:2]
            return [seqs[0][1][0][0], g], seqs
        cat = cl.object_category(env, name)
        if not cl.HOLLOW_RE.search(f'{name} {cat}'):
            narrow = narrow_grasps(env, name, mount)
            if not narrow:
                return None, f'too wide to grasp: {name} ({cat}) bbox {minh * 1000:.0f} mm, no central slice <= {NARROW_LIMIT * 1000:.0f} mm'
            seqs, pts = [], []
            for width, p, u in narrow:
                pre = p + [0, 0, .10]
                down = sp.basis((0, 0, -1), u)
                seqs.append((f'narrow{width * 1000:.0f}mm_down', [(pre, down), (p, down)]))
                tdir = (p - mount[:3, 3]) - u * ((p - mount[:3, 3]) @ u); tdir[2] = 0.
                if np.linalg.norm(tdir) > 1e-6:
                    tdir /= np.linalg.norm(tdir)
                    tilt = sp.basis(np.r_[.5 * tdir[:2], -math.sqrt(.75)], u)
                    seqs.append((f'narrow{width * 1000:.0f}mm_tilt30', [(pre, tilt), (p, tilt)]))
                pts += [pre, p]
            return pts[:2], seqs
        seqs, pts = [], []
        for p, u in rim_grasps(env, name, mount):
            pre = p + [0, 0, .10]
            down = sp.basis((0, 0, -1), u)
            tilt = sp.basis(np.r_[.5 * u[:2], -math.sqrt(.75)], u)
            seqs += [(f'rim_down_{u.tolist()}', [(pre, down), (p, down)]), (f'rim_tilt30_{u.tolist()}', [(pre, tilt), (p, tilt)])]
            if enclosed:  # slide along the rim horizontally
                tng = np.cross([0, 0, 1.], u)
                for sgn in (1, -1):
                    R = sp.basis(sgn * tng, u)
                    seqs.insert(0, (f'rim_tangent{sgn:+d}_{u.tolist()}', [(p - R[:, 2] * .10, R), (p, R)]))
            pts += [pre, p]
        return pts[:2], seqs
    if step['type'] == 'place':
        P = cl.place_point(env, step['to'], step['dz'], mount)
        if P is None:
            return None, f'place target not found: {step["to"]}'
        enclosed = step['to'][0] == 'region' and type(getattr(env, step['to'][1])).__name__ in ENCLOSED
        enclosed = enclosed or (step['to'][0] == 'near' and cl.enclosing_fixture(env, step['to'][1]) is not None)  # v3.2
        if enclosed:
            fams = sp.ordered(sp.frontal(P - mount[:3, 3]) + sp.frontal(fwd, 'ahead') + sp.topdown(P - mount[:3, 3]), PLACE_ORDER_ENCLOSED)
        else:
            fams = sp.ordered(sp.topdown(P - mount[:3, 3]), sp.GRASP_ORDER)
        return [P], [(n, [(P, R)]) for n, R in fams]
    if step['type'] == 'part':
        Q = cl.part_point(env, step['fixture'], step['pattern'], task)
        if Q is None:
            return None, f'interaction part not found: {step["fixture"]}:{step["pattern"]}'
        direction = Q - mount[:3, 3]
        order = sp.FIXTURE_ORDER_HIGH if direction[2] > .45 else sp.FIXTURE_ORDER
        fams = sp.ordered(sp.frontal(direction) + sp.frontal(fwd, 'ahead') + sp.topdown(), order)
        pts = [Q, Q - PRECONTACT * fwd / np.linalg.norm(fwd)]
        out = cl.part_normal(env, step['fixture'], step['pattern'])
        if out is not None:  # v3.3: an open door's handle faces sideways: push it shut from outside the door
            side = [(n, [(Q + PRECONTACT * out, R), (Q + SIDE_CONTACT * out, R)])
                    for n, R in sp.ordered(sp.frontal(fwd, 'ahead'), SIDE_ORDER)]
            normal = [(n, [(Q - R[:, 2] * PRECONTACT, R), (Q - R[:, 2] * CONTACT, R)])
                      for n, R in sp.ordered(sp.frontal(-out, 'normal'), NORMAL_ORDER)]
            return [Q, Q + PRECONTACT * out], side + normal
        near = CONTACT_FLUSH if FLUSH_RE.search(step['pattern']) else CONTACT
        return pts, [(n, [(Q - R[:, 2] * PRECONTACT, R), (Q - R[:, 2] * near, R)]) for n, R in fams]
    raise KeyError(step['type'])


def step_fixture(env, task, step):
    """The fixture a step works at (for the 'stand in front of it' base pose), or None."""
    if step['type'] == 'part':
        return step['fixture']
    if step['type'] == 'place':
        to = step['to']
        if to[0] in ('region', 'site'): return to[1]
        if to[0] == 'water': return 'sink'
        if to[0] != 'near': return None
        name = to[1]
    else:
        name = step['obj']
    import robocasa.utils.object_utils as OU
    for k, f in cl.task_fixtures(env).items():
        try:
            if OU.obj_inside_of(env, name, f): return k
        except Exception:
            pass
    return None


def open_door(env, step):
    return step['type'] == 'part' and cl.part_normal(env, step['fixture'], step['pattern']) is not None


def base_candidates(env, home, task, step):
    q0 = {k: float(home[a]) for k, a in bp.mobile(env)[1].items()}
    opened = open_door(env, step)
    cands = [('start', q0, (dx, dy)) for dx in (OPEN_DX if opened else START_DX) for dy in START_DY]
    fx = step_fixture(env, task, step)
    if fx is not None:
        try:
            qn, _ = bp.nav_joints(env, home, getattr(env, fx))
            cands += [(f'nav:{fx}', qn, (dx, dy)) for dx in (OPEN_DX if opened else NAV_DX) for dy in NAV_DY]
        except Exception:
            pass
    return cands


def choose_pairs(env, home, robot_ids, clouds, check_world, res, cands, min_ahead=None):
    from openarm365_dev_v2.environment import mount_pose
    out, poses = [], set()
    for label, q, shift in cands:
        if bp.set_base(env, home, q, shift, robot_ids):
            res['shift_rejects'] += 1; continue
        P, H = bp.pivot(env)
        key = (round(float(P[0]), 2), round(float(P[1]), 2), round(H, 2))
        if key in poses:
            continue
        poses.add(key)
        tm = np.linalg.inv(mount_pose(env))
        locs = [(tm @ np.r_[p, 1])[:3] for p in check_world]
        if min_ahead is not None and locs[0][0] < min_ahead:
            continue
        for side in ('left', 'right'):
            d = min(sp.depth(clouds[side], p) for p in locs)
            if d > 0:
                out.append((d, label, q, shift, side))
    out.sort(key=lambda x: (-x[0], math.hypot(*x[3]), x[1] != 'start'))
    chosen, count = [], collections.Counter()
    for d, label, q, shift, side in out:
        key = (label, shift[0], side)
        if count[key] >= PER_KEY:
            continue
        chosen.append((d, label, q, shift, side)); count[key] += 1
        if len(chosen) >= MAX_PAIRS:
            break
    return chosen


def run_step(ctx, env, task, step, home, addrs, robot_ids, clouds, t_end):
    from openarm365_dev_v2.environment import mount_pose
    res = dict(step=step, passed=False, tried=0, hops=0, shift_rejects=0)  # hops = joint-move retries
    q0 = {k: float(home[a]) for k, a in bp.mobile(env)[1].items()}
    bp.set_base(env, home, q0)
    pts, seqs = step_sequences(env, task, step, mount_pose(env))
    if pts is None:
        res['note'] = seqs; return res
    res['mount_frame'] = np.round((np.linalg.inv(mount_pose(env)) @ np.r_[pts[0], 1])[:3], 3).tolist()
    pairs = choose_pairs(env, home, robot_ids, clouds, pts, res, base_candidates(env, home, task, step),
                         OPEN_AHEAD if open_door(env, step) else None)
    res['pairs'] = [[d, label, sh, sd] for d, label, _, sh, sd in pairs]
    if not pairs:
        res['note'] = 'outside the kinematic workspace at every base position (no GPU call)'; return res
    before = collections.Counter(ctx.reasons)
    ctx.cspace_left = CSPACE_PER_STEP
    for _, label, q, shift, side in pairs:
        if time.monotonic() > t_end:
            res['note'] = 'step time budget exhausted'; break
        bp.set_base(env, home, q, shift, robot_ids)
        _, seqs = step_sequences(env, task, step, mount_pose(env))
        for oname, seq in seqs:
            if time.monotonic() > t_end:
                break
            res['tried'] += 1
            ok, reason = True, None
            for pos, rot in seq:
                good, reason, hops = ctx.segment(pos, rot, side)
                res['hops'] += hops
                if not good:
                    ok = False; break
            bp.set_base(env, home, q, shift, robot_ids)  # back to the reset arm pose at this base pose
            if ok:
                res.update(passed=True, base=label, shift=shift, side=side, orientation=oname); break
            res['last_error'] = reason
            if reason and 'start_state_collision' in reason:
                res.setdefault('start_collision_pairs', []).append([label, shift, side]); break
        if res['passed']:
            break
    res['reasons'] = dict(collections.Counter(ctx.reasons) - before)
    return res


def screen_seed(task, seed, out):
    from openarm365_dev_v2.environment import mount_pose  # noqa: F401
    t0 = time.monotonic()
    env = make_env(task, seed)
    sim = env.sim
    home = sim.data.qpos.copy()
    addrs = sp.base_joint_addrs(sim)
    robot_ids = sp.robot_geom_ids(sim)
    steps = cl.steps_for(env, task)
    exempt = cl.exempt_geoms(env, task)
    budget = min(SEED_CAP, STEP_SECONDS * len(steps))
    ev = out / 'evidence' / f'{task}-{seed}'
    clouds = sp.load_clouds()
    row = dict(task=task, seed=seed, rules=RULES, n_steps=len(steps), exempt_part_geoms=len(exempt), steps=[])
    # CPU pre-check: a step with no graspable shape or no kinematically reachable base/arm pair fails the seed
    from openarm365_dev_v2.environment import mount_pose
    q0 = {k: float(home[a]) for k, a in bp.mobile(env)[1].items()}
    for i, step in enumerate(steps):
        bp.set_base(env, home, q0)
        pts, seqs = step_sequences(env, task, step, mount_pose(env))
        why = seqs if pts is None else None
        if why is None and not choose_pairs(env, home, robot_ids, clouds, pts, dict(shift_rejects=0),
                                            base_candidates(env, home, task, step),
                                            OPEN_AHEAD if open_door(env, step) else None):
            why = 'outside the kinematic workspace at every base position (no GPU call)'
        if why:
            row.update(precheck_failed_step=i, precheck_note=why, feasible=False, seconds=round(time.monotonic() - t0, 1),
                       steps=[dict(step=step, passed=False, tried=0, hops=0, note=why)])
            print(json.dumps(dict(task=task, seed=seed, step=i, kind=step['type'], precheck=why), default=str), flush=True)
            env.close()
            return row
    planner = make_planner(env, ev, budget + 120, exempt)
    ctx = Ctx(env, planner)
    try:
        for i, step in enumerate(steps):
            t_end = min(time.monotonic() + STEP_SECONDS, t0 + budget)
            res = run_step(ctx, env, task, step, home, addrs, robot_ids, clouds, t_end)
            row['steps'].append(res)
            print(json.dumps(dict(task=task, seed=seed, step=i, kind=step['type'], target=step.get('obj') or step.get('fixture') or str(step.get('to')),
                                  passed=res['passed'], tried=res['tried'], hops=res['hops'], note=res.get('note'),
                                  t=round(time.monotonic() - t0)), default=str), flush=True)
            if not res['passed']:
                break
    finally:
        try: planner.close()
        except Exception: pass
        env.close()
        shutil.rmtree(ev, ignore_errors=True)  # ~1.5 MB per call; keep only the counts
    row['feasible'] = len(row['steps']) == len(steps) and all(s['passed'] for s in row['steps'])
    row['plan_calls'] = dict(ctx.reasons)
    row['seconds'] = round(time.monotonic() - t0, 1)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--seeds', required=True, help='comma list, tried in order')
    ap.add_argument('--need', type=int, default=3)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    seeds = [int(s) for s in a.seeds.split(',') if s]
    rows = []
    for seed in seeds:
        try:
            row = screen_seed(a.task, seed, a.out)
        except BaseException as e:
            row = dict(task=a.task, seed=seed, rules=RULES, feasible=False, error=f'{type(e).__name__}: {e}'[:300],
                       traceback=traceback.format_exc()[-2500:])
            print(json.dumps(dict(task=a.task, seed=seed, error=row['error'])), flush=True)
            if isinstance(e, KeyboardInterrupt): raise
        rows.append(row)
        (a.out / f'{a.task}.json').write_text(json.dumps(rows, indent=1, default=str))
        ok = sum(r.get('feasible', False) for r in rows)
        if ok >= a.need or ok + (len(seeds) - len(rows)) < a.need:
            break


if __name__ == '__main__':
    main()
