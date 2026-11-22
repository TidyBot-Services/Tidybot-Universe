"""Per-task interaction checklists for stage-2 screening (rules of 2026-10-30, option B).

Each task is turned into the ordered steps its success condition needs, read from
the task code and its reset state (see SCREENING-LOGIC.md section 9):
  grasp(obj)                      pick an object (rim grasp if wide and hollow)
  place(target)                   carry it to a target point
  part(fixture, pattern)          touch a fixture's interaction part (handle/button/knob)
Targets are evaluated on the reset scene; later object moves are approximated with
offsets (e.g. meat goes where the pan will be).
"""
import re
import numpy as np

# D1: only interaction parts are exempt from planner collision (never door panels or bodies).
PART_RE = re.compile(r'door_handle|_handle_g|^handle|handle_main|start_button|stop_button|button|knob_|switch|'
                     r'lever_handle|spout|pitcher_handle')
HOLLOW_RE = re.compile(r'bowl|mug|cup|pan|pot|kettle|colander|plate|dish|container|basket|pitcher|tray|wok|jug')
FIXED_TYPES = ('Counter', 'Wall', 'Floor')
ENCLOSED_TYPES = ('HingeCabinet', 'SingleCabinet', 'Microwave', 'ToasterOven', 'Dishwasher', 'Oven', 'Fridge')


def grasp(obj):
    return dict(type='grasp', obj=obj)


def place(kind, *args, dz=0.):
    return dict(type='place', to=(kind,) + args, dz=dz)


def part(fixture, pattern):
    return dict(type='part', fixture=fixture, pattern=pattern)


def handles(fixture, env):
    """Both doors of a double cabinet, else the single door handle."""
    f = getattr(env, fixture)
    names = [env.sim.model.geom_id2name(g) or '' for g in range(env.sim.model.ngeom)]
    pre = f.name + '_'
    if any(n.startswith(pre + 'left_door_handle') for n in names):
        return [part(fixture, r'^left_door_handle_g'), part(fixture, r'^right_door_handle_g')]
    return [part(fixture, r'^door_handle')]


def nearest_burner(env):
    sim = env.sim
    from openarm365_dev_v2.environment import mount_pose
    base = mount_pose(env)[:3, 3]
    best = None
    for loc in ('front_left', 'front_right', 'rear_left', 'rear_right'):
        name = f'{env.stove.name}_burner_on_{loc}_place_site'
        try:
            p = sim.data.site_xpos[sim.model.site_name2id(name)]
        except Exception:
            continue
        d = float(np.linalg.norm(p[:2] - base[:2]))
        if best is None or d < best[0]:
            best = (d, loc)
    return best[1] if best else 'front_left'


def steps_for(env, task):
    T = task
    if T == 'OpenCabinet': return handles('fxtr', env)
    if T == 'OpenDrawer': return [part('drawer', r'^door_handle')]
    if T == 'SlideDishwasherRack': return [part('dishwasher', 'RACK')]
    if T == 'CloseBlenderLid': return [part('blender', r'^auxiliary_main_group_handle_main$')]
    if T == 'OpenStandMixerHead': return [part('stand_mixer', r'^button_head_lock_main$')]
    if T == 'TurnOnMicrowave': return [part('microwave', r'^start_button$')]
    if T == 'TurnOffStove': return [part('stove', rf'^knob_{env.knob}_main$')]
    if T == 'TurnOnSinkFaucet': return [part('sink', r'^handle_main$')]
    if T == 'TurnOnElectricKettle': return [part('electric_kettle', r'^switch_main$')]
    if T == 'RinseSinkBasin': return [part('sink', r'^handle_main$'), part('sink', r'^spout_main$')]
    if T == 'PickPlaceCounterToCabinet': return [grasp('obj'), place('region', 'cab', 'level0')]
    if T == 'PickPlaceDrawerToCounter': return [grasp('obj'), place('counter', 'obj')]
    if T == 'PickPlaceToasterToCounter': return [grasp('obj'), place('obj', 'plate')]
    if T == 'CategorizeCondiments':
        return [grasp('obj1'), place('near', 'cab_obj1'), grasp('obj2'), place('near', 'cab_obj2')]
    if T == 'WeighIngredients': return [grasp('obj'), place('obj', 'digital_scale')] + handles('cab', env)
    if T == 'ArrangeTea':
        return [grasp('obj'), place('obj', 'container'), grasp('obj2'), place('obj', 'container')] + handles('cab', env)
    if T == 'HeatKebabSandwich':
        return [grasp('baguette'), place('region', 'toaster_oven', 'rack0'), grasp('kebab'),
                place('region', 'toaster_oven', 'rack0'), part('toaster_oven', r'^door_handle_main$'),
                part('toaster_oven', r'^knob_time_main$')]
    if T == 'LoadDishwasher':
        return [grasp('dish0'), place('region', 'dishwasher', 'rack1'), grasp('dish1'),
                place('region', 'dishwasher', 'rack1'), part('dishwasher', r'^door_handle')]
    if T == 'PrepareCoffee':
        return [grasp('obj'), place('site', 'coffee_machine', 'receptacle_place_site'),
                part('coffee_machine', r'^start_button')]
    if T == 'SearingMeat':
        site = f'burner_on_{env.knob}_place_site'
        pan_h = float(env.objects['pan'].size[2])
        return [grasp('pan'), place('site', 'stove', site), grasp('meat'), place('site', 'stove', site, dz=pan_h)]
    if T == 'StackBowlsCabinet':
        return [grasp('bowl1'), place('region', 'cabinet', 'level0'), grasp('bowl2'),
                place('region', 'cabinet', 'level0', dz=.08)]
    if T == 'KettleBoiling':
        loc = nearest_burner(env)
        return [grasp('obj'), place('site', 'stove', f'burner_on_{loc}_place_site'), part('stove', rf'^knob_{loc}_main$')]
    if T == 'PreSoakPan':
        return [grasp('obj1'), place('region', 'sink', 'basin'), grasp('obj2'), place('region', 'sink', 'basin'),
                part('sink', r'^handle_main$')]
    if T == 'WashFruitColander':
        return [grasp('fruit0'), place('obj', 'colander'), grasp('fruit1'), place('obj', 'colander'),
                grasp('colander'), place('water'), part('sink', r'^handle_main$')]
    if T == 'WashLettuce': return [grasp('lettuce'), place('water'), part('sink', r'^handle_main$')]
    if T == 'PanTransfer':
        return [grasp('vegetable_container'), place('obj', 'plate', dz=.10), place('home', 'vegetable_container')]
    if T == 'CuttingToolSelection':
        tool = env._CUTTING_MAP[env.food]
        return [grasp(tool), place('obj', 'food_container')]
    if T == 'CoffeeSetupMug':
        if env.behavior == 'counter_to_machine':
            return [grasp('obj'), place('site', 'coffee_machine', 'receptacle_place_site')]
        return [grasp('obj'), place('counter', 'obj')]
    if T == 'WaffleReheat':
        return [grasp('waffle'), place('obj', 'waffle_container'), part('microwave', r'^door_handle_main$'),
                grasp('waffle_container'), place('region', 'microwave', 'tray'), part('microwave', r'^start_button$')]
    raise KeyError(f'no checklist for {task}')


NEAR_REACH = .12


def enclosing_fixture(env, name):
    """v3.2: (key, fixture) of the enclosed task fixture holding object `name`, else None."""
    import robocasa.utils.object_utils as OU
    for k, f in task_fixtures(env).items():
        if type(f).__name__ in ENCLOSED_TYPES:
            try:
                if OU.obj_inside_of(env, name, f): return k, f
            except Exception:
                pass
    return None


def task_fixtures(env):
    """D2: fixtures the task references (its own attributes and fixture_refs), minus counters/walls/floor."""
    from robocasa.models.fixtures import Fixture
    fx = {k: v for k, v in vars(env).items() if isinstance(v, Fixture) and k != 'init_robot_base_ref'}
    for k, v in (getattr(env, 'fixture_refs', None) or {}).items():
        v = v[0] if isinstance(v, (tuple, list)) else v
        if isinstance(v, Fixture) and k != 'init_robot_base_ref':
            fx.setdefault(k, v)
    return {k: v for k, v in fx.items() if type(v).__name__ not in FIXED_TYPES}


def exempt_geoms(env, task):
    """Geom ids of the interaction parts of the task's fixtures (planner collision exemption, D1+D2)."""
    m = env.sim.model
    ids = set()
    for k, f in task_fixtures(env).items():
        pre = f.name + '_'
        for g in range(m.ngeom):
            n = m.geom_id2name(g) or ''
            if n.startswith(pre) and 'reg_' not in n and PART_RE.search(n[len(pre):]):
                ids.add(g)
        if task == 'SlideDishwasherRack' and type(f).__name__ == 'Dishwasher':
            jid = m.joint_name2id(f._joint_names['rack'])
            bid = m.jnt_bodyid[jid]
            ids |= {g for g in range(m.ngeom) if m.geom_bodyid[g] == bid}
    return ids


def part_point(env, fixture, pattern, task):
    """Center of the interaction part's geoms (world)."""
    m, d = env.sim.model, env.sim.data
    f = getattr(env, fixture)
    pre = f.name + '_'
    if pattern == 'RACK':
        jid = m.joint_name2id(f._joint_names['rack'])
        bid = m.jnt_bodyid[jid]
        ids = [g for g in range(m.ngeom) if m.geom_bodyid[g] == bid and 'reg_' not in (m.geom_id2name(g) or '')]
    else:
        ids = [g for g in range(m.ngeom) if (m.geom_id2name(g) or '').startswith(pre)
               and 'reg_' not in (m.geom_id2name(g) or '') and re.search(pattern, (m.geom_id2name(g) or '')[len(pre):])]
    if not ids:
        return None
    return np.mean([d.geom_xpos[g] for g in ids], axis=0)


OPEN_RAD = .05


def part_normal(env, fixture, pattern):
    """v3.1: outward normal (world, horizontal) of the open, vertically hinged door carrying the part, else None.
    The side is the one facing away from the fixture once the door is rotated back to closed."""
    m, d = env.sim.model, env.sim.data
    f = getattr(env, fixture)
    pre = f.name + '_'
    ids = [g for g in range(m.ngeom) if (m.geom_id2name(g) or '').startswith(pre)
           and 'reg_' not in (m.geom_id2name(g) or '') and re.search(pattern, (m.geom_id2name(g) or '')[len(pre):])]
    if pattern == 'RACK' or not ids:
        return None
    b, js = int(m.geom_bodyid[ids[0]]), []
    while b > 0 and not js:
        js = [j for j in range(m.njnt) if m.jnt_bodyid[j] == b and m.jnt_type[j] == 3]
        if not js: b = int(m.body_parentid[b])
    if not js:
        return None
    j = js[0]
    q, k, anchor = float(d.qpos[m.jnt_qposadr[j]]), np.array(d.xaxis[j], float), np.array(d.xanchor[j], float)
    if abs(q) < OPEN_RAD or abs(k[2]) < .9:
        return None
    v = np.mean([d.geom_xpos[g] for g in ids], axis=0) - anchor
    n = np.cross(k, v); n[2] = 0.
    if np.linalg.norm(n) < 1e-6:
        return None
    n /= np.linalg.norm(n)
    rot = lambda x, t: x * np.cos(t) + np.cross(k, x) * np.sin(t) + k * (k @ x) * (1 - np.cos(t))
    return n if rot(n, -q) @ (anchor + rot(v, -q) - np.array(f.pos, float)) > 0 else -n


def surface_z(env, xy, z_from=1.35):
    import mujoco
    gid = np.array([-1], dtype=np.int32)
    dist = mujoco.mj_ray(env.sim.model._model, env.sim.data._data, np.array([xy[0], xy[1], z_from]),
                         np.array([0., 0., -1.]), None, 1, -1, gid)
    return None if dist < 0 else z_from - dist


def place_point(env, to, dz, mount):
    """World point for a place step (the object is released ~12 cm above this support)."""
    sim = env.sim
    kind = to[0]
    if kind == 'obj':
        o = env.objects[to[1]]
        c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)]
        return c + [0, 0, float(o.size[2]) / 2 + .12 + dz]
    if kind == 'home':
        o = env.objects[to[1]]
        c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)]
        return c + [0, 0, .12 + dz]
    if kind == 'region':
        f = getattr(env, to[1])
        pts = np.array(f.get_int_sites(all_points=True, relative=False)[to[2]])
        c = pts.mean(axis=0)
        if type(f).__name__ in ENCLOSED_TYPES:  # just inside the opening (front face toward the robot)
            fwd = mount[:3, 0] / np.linalg.norm(mount[:3, 0])
            proj = (pts - c) @ fwd
            c = c + fwd * (proj.min() + .07)
            return np.array([c[0], c[1], pts[:, 2].min() + .07 + dz])
        return np.array([c[0], c[1], pts[:, 2].min() + .10 + dz])
    if kind == 'site':
        f = getattr(env, to[1])
        p = sim.data.site_xpos[sim.model.site_name2id(f'{f.name}_{to[2]}')]
        return p + [0, 0, .10 + dz]
    if kind == 'water':
        p = sim.data.site_xpos[sim.model.site_name2id(env.sink.water_site.get('name'))]
        return p + [0, 0, .02 + dz]
    if kind == 'near':
        o = env.objects[to[1]]
        c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)]
        fwd = mount[:3, 0]
        held = enclosing_fixture(env, to[1])
        if held is not None:  # v3.2: counterpart inside a cabinet: enclosed-region rule, within the 15 cm success radius
            u = fwd / np.linalg.norm(fwd)
            for pts in map(np.array, held[1].get_int_sites(all_points=True, relative=False).values()):
                if pts[:, 2].min() - .02 <= c[2] <= pts[:, 2].max():
                    p = c + u * max(((pts - c) @ u).min() + .07, -NEAR_REACH)
                    return np.array([p[0], p[1], pts[:, 2].min() + .07 + dz])
        xy = c[:2] - .07 * fwd[:2] / np.linalg.norm(fwd[:2])
        z = surface_z(env, xy, z_from=c[2] + .05)
        return np.array([xy[0], xy[1], (c[2] if z is None else z) + .12 + dz])
    if kind == 'counter':
        o = env.objects[to[1]]
        c = sim.data.body_xpos[sim.model.body_name2id(o.root_body)]
        fwd = mount[:3, 0] / np.linalg.norm(mount[:3, 0])
        side = np.cross([0, 0, 1.], fwd)
        lateral = (c - mount[:3, 3]) @ side
        xy = (mount[:3, 3] + .45 * fwd + lateral * side)[:2]
        z = surface_z(env, xy)
        return None if z is None else np.array([xy[0], xy[1], z + .12 + dz])
    raise KeyError(kind)


def object_category(env, name):
    for c in env.object_cfgs:
        if c.get('name') == name:
            return str((c.get('info') or {}).get('cat', ''))
    return ''
