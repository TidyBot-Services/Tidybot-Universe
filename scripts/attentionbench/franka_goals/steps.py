"""Step lists for the Franka task cards: plain words, and what each step marks in the picture.

mv(obj, text, dst=None, src=None): move an object. Circle at the object's start (or `src`), dashed goal region
  at `dst` (a reference) or, by default, at the object's box after the goal state.
part(at, text) / press(at, text): circle at a door, handle, knob or button (a reference, see marks.corners).
References: ('obj', name) | ('fx', env attribute) | ('geom', env attribute, name parts...) | ('site_of', attr, suffix).
A `$knob` / `$burner` name part is filled from the scene / the goal function.
Words in [o:...] are orange (the thing to move or press), [b:...] blue (where it goes).
Tasks not listed here (navigate_kitchen, close_blender_lid) have no marks.
"""


def mv(obj, text, dst=None, src=None):
    return dict(kind='move', obj=obj, text=text, dst=dst, src=src)


def part(at, text):
    return dict(kind='part', at=at, text=text)


def press(at, text):
    return dict(kind='press', at=at, text=text)


STEPS = {
    # ---- atomic: one mark each
    'close_fridge': [part(('fx', 'fxtr'), 'Close the [o:fridge doors]')],
    'close_toaster_oven_door': [part(('geom', 'toaster_oven', 'door_handle'), 'Close the [o:toaster oven door]')],
    'coffee_setup_mug': [mv('obj', 'Put the [o:mug] under the [b:coffee outlet]',
                            dst=('site_of', 'coffee_machine', 'receptacle_place_site'))],
    'open_cabinet': [part(('fx', 'fxtr'), 'Open the [o:cabinet door]')],
    'open_drawer': [part(('fx', 'drawer'), 'Open the [o:drawer]')],
    'open_stand_mixer_head': [part(('fx', 'stand_mixer'), 'Lift the [o:mixer head]')],
    'pick_place_counter_to_cabinet': [mv('obj', 'Put the [o:item] in the [b:cabinet]', dst=('fx', 'cab'))],
    'pick_place_counter_to_stove': [mv('obj', 'Put the [o:item] in the [b:pan]', dst=('obj', 'container'))],
    'pick_place_drawer_to_counter': [mv('obj', 'Put the [o:item] on the [b:counter]')],
    'pick_place_sink_to_counter': [mv('obj', 'Put the [o:item] in the [b:container]', dst=('obj', 'container'))],
    'pick_place_toaster_to_counter': [mv('obj', 'Put the [o:item] on the [b:plate]', dst=('obj', 'plate'))],
    'slide_dishwasher_rack': [part(('fx', 'dishwasher'), 'Slide the [o:rack]')],
    'turn_off_stove': [part(('geom', 'stove', 'knob', '$knob'), 'Turn the [o:knob] off')],
    'turn_on_electric_kettle': [part(('geom', 'electric_kettle', 'switch'), 'Switch the [o:kettle] on')],
    'turn_on_microwave': [press(('geom', 'microwave', 'start_button'), 'Press the [o:start button]')],
    'turn_on_sink_faucet': [part(('geom', 'sink', 'handle'), 'Turn on the [o:faucet]')],
    # ---- composite
    'deliver_straw': [mv('straw', 'Put the [o:straw] in the [b:glass]', dst=('obj', 'glass_cup'))],
    'get_toasted_bread': [
        mv('obj', 'Put the [o:bread] in the [b:toaster]', dst=('fx', 'toaster')),
        part(('geom', 'toaster', 'lever_handle'), 'Push the toaster [o:lever] down'),
        mv('obj', 'Put the toast on the [b:plate]', src=('fx', 'toaster'))],
    'kettle_boiling': [
        mv('obj', 'Put the [o:kettle] on a free [b:burner]'),
        part(('geom', 'stove', 'knob', '$burner'), 'Turn that burner’s [o:knob] on')],
    'load_dishwasher': [
        mv('dish0', 'Put the first [o:dish] in the [b:dishwasher]', dst=('fx', 'dishwasher')),
        mv('dish1', 'Put the second [o:dish] in the [b:dishwasher]', dst=('fx', 'dishwasher')),
        part(('fx', 'dishwasher'), 'Close the [o:dishwasher]')],
    'pack_identical_lunches': [
        mv('vegetable0', 'Put a [o:vegetable] in the first [b:container]', dst=('obj', 'tupperware0')),
        mv('meat0', 'Put a [o:meat] in the same [b:container]', dst=('obj', 'tupperware0')),
        mv('vegetable1', 'Put a [o:vegetable] in the second [b:container]', dst=('obj', 'tupperware1')),
        mv('meat1', 'Put a [o:meat] in the same [b:container]', dst=('obj', 'tupperware1'))],
    'pre_soak_pan': [
        mv('obj1', 'Put the [o:pan] in the [b:sink]', dst=('fx', 'sink')),
        mv('obj2', 'Put the [o:sponge] in the [b:sink]', dst=('fx', 'sink')),
        part(('geom', 'sink', 'handle'), 'Turn on the [o:faucet]')],
    'prepare_coffee': [
        mv('obj', 'Put the [o:mug] under the [b:coffee outlet]',
           dst=('site_of', 'coffee_machine', 'receptacle_place_site')),
        press(('geom', 'coffee_machine', 'start_button_1'), 'press the [o:start button]')],
    'rinse_sink_basin': [
        part(('geom', 'sink', 'handle'), 'Turn on the [o:faucet]'),
        part(('geom', 'sink', 'spout'), 'Swing the [o:spout] left, centre and right')],
    'scrub_cutting_board': [
        mv('sponge', 'Put the [o:sponge] on the [b:cutting board]', dst=('obj', 'cutting_board')),
        part(('obj', 'cutting_board'), 'Scrub the [o:board], then let go')],
    'searing_meat': [
        mv('pan', 'Put the [o:pan] on the [b:burner]'),
        mv('meat', 'Put the [o:meat] in the pan'),
        part(('geom', 'stove', 'knob', '$knob'), 'Turn the [o:knob] on')],
    'set_up_cutting_station': [
        mv('meat', 'Put the [o:meat] on the [b:cutting board]', dst=('obj', 'receptacle')),
        mv('knife', 'Put the [o:knife] on the [b:cutting board]', dst=('obj', 'receptacle'))],
    'stack_bowls_cabinet': [
        part(('fx', 'cabinet'), 'Open the [o:cabinet]'),
        mv('bowl1', 'Put the first [o:bowl] in the [b:cabinet]', dst=('fx', 'cabinet')),
        mv('bowl2', 'Stack the second [o:bowl] inside it', dst=('obj', 'bowl1'))],
    'steam_in_microwave': [
        mv('vegetable', 'Put the [o:vegetable] in the [b:bowl]', dst=('obj', 'bowl')),
        mv('bowl', 'Put the [o:bowl] in the [b:microwave]', dst=('fx', 'microwave')),
        part(('geom', 'microwave', 'door_handle'), 'Close the [o:door]'),
        press(('geom', 'microwave', 'start_button'), 'Press the [o:start button]')],
    'stir_vegetables': [
        mv('veg1', 'Put the [o:vegetables] in the [b:pot]', dst=('obj', 'pot')),
        mv('spatula', 'Stir them lightly with the [o:spatula]', dst=('obj', 'pot'))],
    'store_leftovers_in_bowl': [
        mv('chicken_drumstick', 'Put the [o:chicken] in the [b:bowl]', dst=('obj', 'bowl')),
        mv('vegetable', 'Put the [o:vegetable] in the [b:bowl]', dst=('obj', 'bowl')),
        part(('fx', 'fridge'), 'Open the [o:fridge]'),
        mv('bowl', 'Put the [o:bowl] on a [b:fridge shelf]', dst=('fx', 'fridge'))],
    'wash_lettuce': [
        part(('geom', 'sink', 'handle'), 'Turn on the [o:faucet]'),
        mv('lettuce', 'Hold the [o:lettuce] under the running water')],
    'arrange_bread_basket': [
        mv('bread', 'Put the [o:bread] in the [b:basket]', dst=('obj', 'basket')),
        mv('basket', 'Put the [o:basket] on the [b:dining counter]')],
    'arrange_tea': [
        mv('obj', 'Put the [o:kettle] on the [b:tray]', dst=('obj', 'container')),
        mv('obj2', 'Put the [o:mug] on the [b:tray]', dst=('obj', 'container')),
        part(('fx', 'cab'), 'Close the [o:cabinet doors]')],
    'bread_selection': [
        mv('croissant', 'Put the [o:croissant] on the [b:cutting board]', dst=('obj', 'cutting_board')),
        mv('jam', 'Put the [o:jam] on the [b:cutting board]', dst=('obj', 'cutting_board'))],
    'categorize_condiments': [
        mv('obj1', 'Put the [o:bottle] next to its [b:matching container]'),
        mv('obj2', 'Put the [o:shaker] next to its [b:matching container]')],
    'cutting_tool_selection': [mv('$tool', 'Put the right [o:tool] on the [b:cutting board]',
                                  dst=('obj', 'food_container'))],
    'garnish_pancake': [mv('strawberry', 'Put the [o:strawberry] on the [b:pancake]', dst=('obj', 'pancake'))],
    'gather_tableware': [mv('glass3', 'Gather the [o:glasses] together, away from the [b:bowl]',
                            dst=('obj', 'glass1'))],
    'heat_kebab_sandwich': [
        mv('baguette', 'Put the [o:bread] in the [b:toaster oven]', dst=('fx', 'toaster_oven')),
        mv('kebab', 'Put the [o:kebab] in the [b:toaster oven]', dst=('fx', 'toaster_oven')),
        part(('geom', 'toaster_oven', 'door_handle'), 'Close the [o:door]'),
        part(('geom', 'toaster_oven', 'knob_time'), 'Start the [o:timer]')],
    'make_ice_lemonade': [
        mv('lemon_wedge', 'Put the [o:lemon wedge] in the [b:glass]', dst=('obj', 'glass_cup')),
        mv('ice_cube1', 'Put an [o:ice cube] in the [b:glass]', dst=('obj', 'glass_cup'))],
    'pan_transfer': [
        mv('vegetable', 'Tip the [o:vegetables] onto the [b:plate]', dst=('obj', 'plate')),
        mv('vegetable_container', 'Put the [o:pan] back on the [b:stove]')],
    'portion_hot_dogs': [
        mv('hotdog_bun1', 'Put a [o:bun] on the first [b:plate]', dst=('obj', 'plate1')),
        mv('sausage1', 'Put a [o:sausage] on the same [b:plate]', dst=('obj', 'plate1')),
        mv('hotdog_bun2', 'Put a [o:bun] on the second [b:plate]', dst=('obj', 'plate2')),
        mv('sausage2', 'Put a [o:sausage] on the same [b:plate]', dst=('obj', 'plate2'))],
    'recycle_bottles_by_type': [
        mv('bottle_plastic_middle', 'Move the middle [o:plastic bottle] next to the plastic [b:group]',
           dst=('obj', 'bottle_plastic1')),
        mv('bottle_glass_middle', 'Move the middle [o:glass bottle] next to the glass [b:group]',
           dst=('obj', 'bottle_glass1'))],
    'separate_freezer_rack': [
        mv('meat', 'Put the [o:meat] in its [b:container]', dst=('obj', 'meat_tupperware')),
        mv('vegetable1', 'Put the [o:vegetables] in the other [b:container]', dst=('obj', 'veg_tupperware')),
        mv('veg_tupperware', 'Put the vegetable container on the [b:top rack]', dst=('fx', 'fridge')),
        mv('meat_tupperware', 'Put the meat container on the [b:second rack]', dst=('fx', 'fridge'))],
    'waffle_reheat': [
        mv('waffle', 'Put the [o:waffle] in the [b:bowl]', dst=('obj', 'waffle_container')),
        mv('waffle_container', 'Put the [o:bowl] in the [b:microwave]', dst=('fx', 'microwave')),
        press(('geom', 'microwave', 'start_button'), 'Close the door and press [o:start]')],
    'wash_fruit_colander': [
        mv('fruit0', 'Put the [o:fruit] in the [b:colander]', dst=('obj', 'colander')),
        mv('colander', 'Put the [o:colander] under the [b:tap]'),
        part(('geom', 'sink', 'handle'), 'Turn on the [o:faucet]')],
    'weigh_ingredients': [
        mv('obj', 'Put the [o:container] on the [b:scale]', dst=('obj', 'digital_scale')),
        part(('fx', 'cab'), 'Close the [o:cabinet]')],
}
