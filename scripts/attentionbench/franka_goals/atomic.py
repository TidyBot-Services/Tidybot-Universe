"""Goal states for the 18 atomic official tasks."""
import numpy as np

from .core import (goal, fixture_open, fixture_close, put_on, put_inside, set_pose, body_pos, settle,
                   site_pos, teleport_base, upright_quat)


@goal('open_cabinet')
def open_cabinet(env):
    env.fxtr.open_door(env)


@goal('close_fridge')
def close_fridge(env):
    env.fxtr.close_door(env)


@goal('close_toaster_oven_door')
def close_toaster_oven_door(env):
    env.toaster_oven.close_door(env)


@goal('open_drawer')
def open_drawer(env):
    fixture_open(env, env.drawer, 1.0)


@goal('open_stand_mixer_head')
def open_stand_mixer_head(env):
    env.stand_mixer.set_head_pos(env, 1.0)


@goal('slide_dishwasher_rack')
def slide_dishwasher_rack(env):
    env.dishwasher.slide_rack(env, 1.0 if env.should_pull else 0.0)


@goal('turn_off_stove')
def turn_off_stove(env):
    env.stove.set_knob_state(env, np.random.default_rng(0), env.knob, mode='off')


@goal('turn_on_electric_kettle')
def turn_on_electric_kettle(env):
    env.electric_kettle.set_power_state(env, True)


@goal('turn_on_microwave')
def turn_on_microwave(env):
    env.microwave.close_door(env)
    env.microwave._turned_on = True


@goal('turn_on_sink_faucet')
def turn_on_sink_faucet(env):
    env.sink.set_handle_state(env, np.random.default_rng(0), mode='on')


@goal('pick_place_counter_to_cabinet')
def counter_to_cabinet(env):
    env.cab.open_door(env)
    put_inside(env, 'obj', env.cab)


@goal('pick_place_counter_to_stove')
def counter_to_stove(env):
    put_on(env, 'obj', 'container', dz=0.03)


@goal('pick_place_sink_to_counter')
def sink_to_counter(env):
    put_on(env, 'obj', 'container', dz=0.03)


@goal('pick_place_toaster_to_counter')
def toaster_to_counter(env):
    put_on(env, 'obj', 'plate', dz=0.03)


@goal('navigate_kitchen')
def navigate_kitchen(env):
    teleport_base(env, env.target_pos[:2], float(env.target_ori[2]))


@goal('coffee_setup_mug')
def coffee_setup_mug(env):
    machine = env.coffee_machine
    p = site_pos(env, f'{machine.naming_prefix}receptacle_place_site')
    set_pose(env, 'obj', [p[0], p[1], p[2] + 0.02], upright_quat(env, 'obj'))


@goal('pick_place_drawer_to_counter')
def drawer_to_counter(env):
    env.drawer.open_door(env)
    # next to the distractor that already stands on this counter, a hand width away
    p = body_pos(env, 'distr')
    put_on(env, 'obj', [p[0] + 0.0, p[1] - 0.25, p[2] - 0.02], dz=0.03)
