"""Goal states for composite tasks: containers, sink, fridge, dishwasher, toaster."""
import numpy as np

from .composite_a import other_burner
from .core import (goal, body_pos, put_on, put_inside, set_pose, settle, upright_quat, top_z, bottom_dz,
                   drop_on_body, first_success, site_pos)


def put_under_water(env, name, dz=0.03):
    """Rest `name` on the basin floor straight under the running tap."""
    water = site_pos(env, env.sink.water_site.get('name'))
    floor = list(env.sink.get_int_sites(relative=False).values())[0][0][2]
    put_on(env, name, [water[0], water[1], floor], dz=dz)


def shelf_regions(env, compartment, rack_index=None):
    return list(env.fridge.get_reset_regions(env, compartment=compartment, rack_index=rack_index,
                                             reg_type=('shelf')))


@goal('make_ice_lemonade')
def make_ice_lemonade(env):
    put_on(env, 'lemon_wedge', 'glass_cup', dz=0.04)
    settle(env, 15)
    put_on(env, 'ice_cube1', 'glass_cup', dz=0.08, xy_offset=(0.01, 0.0))
    settle(env, 15)
    put_on(env, 'ice_cube2', 'glass_cup', dz=0.12, xy_offset=(-0.01, 0.0))


@goal('pan_transfer')
def pan_transfer(env):
    loc, p = other_burner(env, avoid=['plate'])
    set_pose(env, 'vegetable_container', [p[0], p[1], p[2] + bottom_dz(env, 'vegetable_container') + 0.02],
             upright_quat(env, 'vegetable_container'))
    settle(env, 20)
    put_on(env, 'vegetable', 'plate', dz=0.03)


@goal('portion_hot_dogs')
def portion_hot_dogs(env):
    for plate, bun, sausage in (('plate1', 'hotdog_bun1', 'sausage1'), ('plate2', 'hotdog_bun2', 'sausage2')):
        put_on(env, bun, plate, dz=0.03, xy_offset=(-0.05, 0.0))
        put_on(env, sausage, plate, dz=0.03, xy_offset=(0.06, 0.0))
        settle(env, 15)


@goal('weigh_ingredients')
def weigh_ingredients(env):
    put_on(env, 'obj', 'digital_scale', dz=0.03)
    settle(env, 20)
    env.cab.close_door(env)


@goal('wash_fruit_colander')
def wash_fruit_colander(env):
    env.sink.set_handle_state(env, np.random.default_rng(0), mode='on')
    put_under_water(env, 'colander')
    settle(env, 20)
    put_on(env, 'fruit0', 'colander', dz=0.04, xy_offset=(0.02, 0.0))
    put_on(env, 'fruit1', 'colander', dz=0.09, xy_offset=(-0.02, 0.0))


@goal('wash_lettuce')
def wash_lettuce(env):
    env.sink.set_handle_state(env, np.random.default_rng(0), mode='on')
    put_under_water(env, 'lettuce')
    # washed_time counts control steps with the lettuce under running water; hold-settle steps do it
    settle(env, 40)


@goal('rinse_sink_basin')
def rinse_sink_basin(env):
    sink = env.sink
    spout = f'{sink.naming_prefix}spout_joint'
    env.sink.set_handle_state(env, np.random.default_rng(0), mode='on')
    for angle in (4.2, 0.0, 1.9):  # left, centre, right (sink.get_handle_state buckets)
        env.sim.data.set_joint_qpos(spout, angle)
        env.sim.forward()
        settle(env, 3)
        env._check_success()


@goal('store_leftovers_in_bowl')
def store_leftovers_in_bowl(env):
    env.fridge.open_door(env)

    def attempt(region):
        def run():
            put_inside(env, 'bowl', env.fridge, region=region, dz=0.02)
            settle(env, 25)
            put_on(env, 'chicken_drumstick', 'bowl', dz=0.03, xy_offset=(0.02, 0.0))
            put_on(env, 'vegetable', 'bowl', dz=0.07, xy_offset=(-0.02, 0.0))
        return run
    first_success(env, [attempt(r) for r in shelf_regions(env, 'fridge')])


@goal('separate_freezer_rack')
def separate_freezer_rack(env):
    env.fridge.open_door(env)
    top = shelf_regions(env, 'freezer', -1)
    second = shelf_regions(env, 'freezer', -2)
    put_inside(env, 'veg_tupperware', env.fridge, region=top[0], dz=0.02)
    put_inside(env, 'meat_tupperware', env.fridge, region=second[0], dz=0.02)
    settle(env, 25)
    put_on(env, 'vegetable1', 'veg_tupperware', dz=0.03, xy_offset=(0.03, 0.0))
    put_on(env, 'vegetable2', 'veg_tupperware', dz=0.08, xy_offset=(-0.03, 0.0))
    put_on(env, 'meat', 'meat_tupperware', dz=0.03)


@goal('load_dishwasher')
def load_dishwasher(env):
    dw = env.dishwasher
    dw.open_door(env)
    rack = env.sim.model.body_id2name(
        env.sim.model.jnt_bodyid[env.sim.model.joint_name2id(dw._joint_names['rack'])])
    drop_on_body(env, 'dish0', rack, dz=0.10, xy_offset=(-0.08, 0.0))
    drop_on_body(env, 'dish1', rack, dz=0.10, xy_offset=(0.08, 0.0))
    settle(env, 30)
    dw.close_door(env)


@goal('get_toasted_bread')
def get_toasted_bread(env):
    toaster = env.toaster
    floors = [env.sim.model.geom_name2id(f'{toaster.naming_prefix}{s}_floor') for s in toaster._slots]
    p = env.sim.data.geom_xpos[floors[0]]
    set_pose(env, 'obj', [p[0], p[1], p[2] + bottom_dz(env, 'obj') + 0.03], upright_quat(env, 'obj'))
    settle(env, 20)
    toaster.set_lever(env, 0, 1.0)
    for _ in range(3):
        env.update_state()
    env._check_success()  # latches toaster_on while the bread sits in the lit slot
    put_on(env, 'obj', 'plate', dz=0.03)
