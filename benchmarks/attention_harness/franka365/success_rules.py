"""Public success rules of the 15 bundle tasks (dev_capabilities.public_success_rule, owner 11-30).

Each text restates, in plain words and with its thresholds, the RoboCasa `_check_success` the simulator runs for the
task (robocasa/environments/kitchen/..., fixtures in robocasa/models/fixtures). It names no per-scene instance or
coordinate and is not a verdict: the simulator still decides. "Hand" is the gripper's end-effector point
(observe()['robot']['robot0_eef_pos']); "fixture_state" is observe()['fixture_state'] (dev_capabilities.fixture_state).
Owner 11-30: "this must be in the public rule; go through all 15 tasks and add it where missing".
"""

HAND_FAR = ('At the end, the hand must be more than {d} m from {what} (the object released and the hand moved away; '
            'only lifting a few centimetres is not enough).')

RULES = {
    # Easy
    'pick_place_counter_to_stove': (
        'Success needs ALL of: (1) the food touches the pan; (2) the food centre is within 0.07 m of the pan centre '
        'horizontally; (3) ' + HAND_FAR.format(d='0.25', what='the food centre')),
    'turn_on_electric_kettle': (
        'Success: the electric kettle is turned on. It turns on (and stays on) once its power switch is pressed '
        'to at least 95% of its travel. Check fixture_state.electric_kettle.turned_on (switch = switch travel 0-1).'),
    'turn_off_stove': (
        'Success: the burner named in the instruction is off, i.e. its knob is back within 0.35 rad of the off '
        'position (a burner counts as on when the knob angle is between 0.35 rad and 2*pi - 0.35 rad). Check '
        'fixture_state.stove.burners.<location>.on and knob_angle_rad.'),
    'slide_dishwasher_rack': (
        'Success: if the instruction says to pull the rack out, the dishwasher rack is at least 95% out '
        '(fixture_state.dishwasher.rack >= 0.95); if it says to push the rack in, at most 5% out (rack <= 0.05).'),
    'stack_bowls_cabinet': (
        'Success needs ALL of: (1) each bowl lies entirely inside the cabinet interior (every corner of its bounding '
        'box inside, up to 0.05 m overhang); (2) one bowl sits in the other (they touch and their centres are within '
        '0.7 x the lower bowl\'s radius horizontally); (3) ' + HAND_FAR.format(d='0.25', what='each bowl centre')),
    # Medium
    'open_drawer': (
        'Success: the drawer named in the instruction is at least 95% open (every value in '
        'fixture_state.drawer.open >= 0.95, 0 = closed, 1 = fully open).'),
    'open_cabinet': (
        'Success: every door of the cabinet is at least 90% open (every value in fixture_state.cabinet.doors_open '
        '>= 0.90, 0 = closed, 1 = fully open).'),
    'open_stand_mixer_head': (
        'Success: the stand mixer head is more than 99% open (fixture_state.stand_mixer.head > 0.99).'),
    'coffee_setup_mug': (
        'Success needs ALL of: (1) the mug centre is within 0.04 m horizontally and 0.10 m vertically of the coffee '
        'machine\'s cup spot under the dispenser; (2) ' + HAND_FAR.format(d='0.25', what='the mug centre')),
    'searing_meat': (
        'Success needs ALL of: (1) the pan stands on the stove within 0.15 m of the burner named in the '
        'instruction, and that burner is on (fixture_state.stove.burners.<location>.on); (2) the meat touches the '
        'pan and its centre is within 0.07 m of the pan centre horizontally; (3) '
        + HAND_FAR.format(d='0.25', what='the meat centre')),
    # Hard
    'turn_on_sink_faucet': (
        'Success: water flows, i.e. the faucet handle is turned between 0.40 rad and pi rad from off '
        '(fixture_state.sink.water_on, handle_angle_rad).'),
    'close_toaster_oven_door': (
        'Success: the toaster oven door is fully closed: at most 0.5% open (every value in '
        'fixture_state.toaster_oven.doors_open <= 0.005).'),
    'scrub_cutting_board': (
        'Success needs ALL of: (1) while the sponge is held, it touches the cutting board at at least 5 different '
        'spots (spots 0.02 m or more apart); (2) those spots span at least 0.10 m on the board; (3) '
        + HAND_FAR.format(d='0.15', what='the sponge centre')),
    'load_dishwasher': (
        'Success needs ALL of: (1) both dishes touch the dishwasher rack; (2) the dishwasher door is closed, at most '
        '5% open (fixture_state.dishwasher.door <= 0.05 when reported, or doors_open).'),
    'separate_freezer_rack': (
        'Success needs ALL of: (1) the meat is in the meat container and both vegetables are in the vegetable '
        'container (each touching it, centre within 0.7 x the container radius horizontally); (2) the vegetable '
        'container touches the highest freezer rack and the meat container the second highest; (3) '
        + HAND_FAR.format(d='0.25', what='each container centre')),
}

DEV_NOTE = ("task.json success_rule is the simulator's own success check for this task, in plain words. "
            'It is the rule, not a verdict; the simulator still decides.')

EVAL_RULE = '''

## The task's success rule
task.json success_rule restates the simulator's own success check for this task, with its thresholds. Judge this
execution against every part of it. Where the public records give a number for a part (robot.robot0_eef_pos for
the hand, fixture_state for fixture states, perception records for object positions), use the number. Where no
public record settles a part, write "这一项无法确认" for it and set `passed` to false.
'''


def rule(task_id):
    return RULES.get(task_id)
