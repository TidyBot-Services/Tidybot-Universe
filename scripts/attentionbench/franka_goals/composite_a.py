"""Goal states for composite tasks: serving, brewing, washing, loading."""
import numpy as np

from .core import (goal, body_pos, put_on, put_inside, set_pose, settle, site_pos, upright_quat, top_z,
                   bottom_dz, fixture_open, fixture_close)


def other_burner(env, avoid=()):
    """Burner location whose site is farthest from the named objects (so the new pan/kettle has room)."""
    sites = {loc: env.sim.data.get_site_xpos(s.get('name')).copy()
             for loc, s in env.stove.burner_sites.items() if s is not None}
    knobs = env.stove.get_knobs_state(env=env)
    pool = {loc: p for loc, p in sites.items() if loc in knobs}
    def room(loc):
        return min([np.linalg.norm(pool[loc][:2] - body_pos(env, a)[:2]) for a in avoid] or [9.])
    best = max(pool, key=room)
    return best, pool[best]


@goal('deliver_straw')
def deliver_straw(env):
    put_on(env, 'straw', 'glass_cup', dz=0.03, upright=False)


@goal('kettle_boiling')
def kettle_boiling(env):
    loc, p = other_burner(env, avoid=['stove_distr'])
    put_on(env, 'obj', [p[0], p[1], p[2]], dz=0.02)
    env.stove.set_knob_state(env, np.random.default_rng(0), loc, mode='on')
    env._goal_info = dict(getattr(env, '_goal_info', {}), burner=loc)


@goal('searing_meat')
def searing_meat(env):
    p = env.sim.data.get_site_xpos(env.stove.burner_sites[env.knob].get('name')).copy()
    set_pose(env, 'pan', [p[0], p[1], p[2] + bottom_dz(env, 'pan') + 0.02], upright_quat(env, 'pan'))
    settle(env, 20)
    put_on(env, 'meat', 'pan', dz=0.03)
    env.stove.set_knob_state(env, np.random.default_rng(0), env.knob, mode='on')


@goal('set_up_cutting_station')
def set_up_cutting_station(env):
    put_on(env, 'meat', 'receptacle', dz=0.03, xy_offset=(0.0, 0.0))
    put_on(env, 'knife', 'receptacle', dz=0.05, xy_offset=(0.0, 0.08), upright=False)


@goal('pack_identical_lunches')
def pack_identical_lunches(env):
    put_on(env, 'vegetable0', 'tupperware0', dz=0.03, xy_offset=(-0.03, 0))
    put_on(env, 'meat0', 'tupperware0', dz=0.10, xy_offset=(0.03, 0))
    put_on(env, 'vegetable1', 'tupperware1', dz=0.03, xy_offset=(-0.03, 0))
    put_on(env, 'meat1', 'tupperware1', dz=0.10, xy_offset=(0.03, 0))


@goal('pre_soak_pan')
def pre_soak_pan(env):
    env.sink.set_handle_state(env, np.random.default_rng(0), mode='on')
    put_inside(env, 'obj1', env.sink, dz=0.03)
    put_inside(env, 'obj2', env.sink, dz=0.10)


@goal('prepare_coffee')
def prepare_coffee(env):
    machine = env.coffee_machine
    p = site_pos(env, f'{machine.naming_prefix}receptacle_place_site')
    set_pose(env, 'obj', [p[0], p[1], p[2] + 0.02], upright_quat(env, 'obj'))
    machine._turned_on = True
