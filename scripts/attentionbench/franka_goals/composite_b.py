"""Goal states for composite tasks: appliances, cabinets, tables."""
import numpy as np

from .core import (goal, body_pos, put_on, put_inside, set_pose, settle, upright_quat, top_z, bottom_dz,
                   drop_on_body, first_success, site_pos)


@goal('stack_bowls_cabinet')
def stack_bowls_cabinet(env):
    env.cabinet.open_door(env)
    put_inside(env, 'bowl2', env.cabinet, dz=0.02)  # RoboCasa: the smaller bowl (bowl1) goes on top of the larger (bowl2)
    settle(env, 20)
    put_on(env, 'bowl1', 'bowl2', dz=0.03)


@goal('steam_in_microwave')
def steam_in_microwave(env):
    env.microwave.open_door(env)
    put_inside(env, 'bowl', env.microwave, dz=0.02)
    settle(env, 20)
    put_on(env, 'vegetable', 'bowl', dz=0.03)
    settle(env, 20)
    env.microwave.close_door(env)
    env.microwave._turned_on = True


@goal('waffle_reheat')
def waffle_reheat(env):
    env.microwave.open_door(env)
    put_inside(env, 'waffle_container', env.microwave, dz=0.02)
    settle(env, 20)
    put_on(env, 'waffle', 'waffle_container', dz=0.03)
    settle(env, 20)
    env.microwave.close_door(env)
    env.microwave._turned_on = True


@goal('arrange_bread_basket')
def arrange_bread_basket(env):
    ref = body_pos(env, 'dstr_dining')
    surface = ref[2] - bottom_dz(env, 'dstr_dining')
    put_on(env, 'basket', [ref[0] + 0.35, ref[1], surface], dz=0.02)
    settle(env, 30)
    put_on(env, 'bread', 'basket', dz=0.04)


@goal('arrange_tea')
def arrange_tea(env):
    def attempt(first, dx):
        second = 'obj2' if first == 'obj' else 'obj'

        def run():
            put_on(env, first, 'container', dz=0.03, xy_offset=(0.0, 0.0))
            settle(env, 20)
            put_on(env, second, 'container', dz=0.08, xy_offset=(dx, 0.0))
            settle(env, 20)
            env.cab.close_door(env)
        return run
    first_success(env, [attempt(f, dx) for f in ('obj', 'obj2') for dx in (0.08, -0.08, 0.05)])


@goal('bread_selection')
def bread_selection(env):
    put_on(env, 'croissant', 'cutting_board', dz=0.03, xy_offset=(-0.06, 0.0))
    put_on(env, 'jam', 'cutting_board', dz=0.06, xy_offset=(0.08, 0.0))


@goal('categorize_condiments')
def categorize_condiments(env):
    env.cab.open_door(env)
    refs = {name: body_pos(env, ref) for name, ref in (('obj1', 'cab_obj1'), ('obj2', 'cab_obj2'))}

    def attempt(dx, dy):
        def run():
            for name, p in refs.items():
                set_pose(env, name, [p[0] + dx, p[1] + dy, p[2] + 0.03], upright_quat(env, name))
        return run
    first_success(env, [attempt(*d) for d in ((0.11, 0), (-0.11, 0), (0, 0.11), (0, -0.11), (0.13, 0.05))])


@goal('cutting_tool_selection')
def cutting_tool_selection(env):
    tool = env._CUTTING_MAP[env.food]

    def attempt(dx, dy, upright):
        def run():
            put_on(env, tool, 'food_container', dz=0.04, xy_offset=(dx, dy), upright=upright)
        return run
    first_success(env, [attempt(*a) for a in ((0.0, 0.0, False), (0.05, 0.0, False), (0.0, 0.05, False),
                                              (0.0, 0.0, True), (-0.05, 0.0, True))])


@goal('garnish_pancake')
def garnish_pancake(env):
    put_on(env, 'strawberry', 'pancake', dz=0.03)


@goal('gather_tableware')
def gather_tableware(env):
    p = body_pos(env, 'glass1')
    set_pose(env, 'glass3', [p[0] - 0.12, p[1] + 0.02, p[2]], upright_quat(env, 'glass3'))


@goal('heat_kebab_sandwich')
def heat_kebab_sandwich(env):
    oven = env.toaster_oven
    oven.open_door(env)
    prefix = oven._get_joint_prefix()
    rack = f'{prefix}rack0'
    drop_on_body(env, 'baguette', rack, dz=0.06, xy_offset=(-0.05, 0.0))
    drop_on_body(env, 'kebab', rack, dz=0.10, xy_offset=(0.05, 0.0))
    settle(env, 30)
    oven.close_door(env)
    oven.set_time(env, 0.5)
