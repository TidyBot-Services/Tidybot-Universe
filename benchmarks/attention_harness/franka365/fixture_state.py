"""Public fixture state for observe() (dev_capabilities.fixture_state, owner 11-30).

After EASY15-terra the owner decided Dev and Eval must see the state the simulator judges for fixture tasks
(kettle on, burner off, faucet on, door/drawer/rack open), or neither gets feedback. Only the fixtures the task
itself names are reported (the environment's own fixture attributes), under semantic labels, never internal role
names. Every read is read-only: no physics step, no fixture update_state call.
"""
import math

# env attribute -> public label. fxtr is the door fixture of a door task (a cabinet in OpenCabinet).
ATTRIBUTES = (('electric_kettle', 'electric_kettle'), ('stove', 'stove'), ('sink', 'sink'),
              ('dishwasher', 'dishwasher'), ('drawer', 'drawer'), ('fxtr', None), ('stand_mixer', 'stand_mixer'),
              ('toaster_oven', 'toaster_oven'), ('fridge', 'fridge'), ('cabinet', 'cabinet'))
BURNER_ON_RAD = 0.35  # robocasa Stove.is_burner_on: on when 0.35 <= |angle| <= 2*pi - 0.35


def _number(value):
    if isinstance(value, bool):return value
    try:value = float(value)
    except (TypeError, ValueError):return None
    return round(value, 4) if math.isfinite(value) else None


def _short(name, prefix):
    name = str(name)
    return name[len(prefix):] if prefix and name.startswith(prefix) else name


def _doors(env, fixture):
    names = list(getattr(fixture, 'door_joint_names', None) or [])
    if not names:return None
    state = fixture.get_joint_state(env, names)
    prefix = getattr(fixture, 'naming_prefix', '') or ''
    return {_short(k, prefix): _number(v) for k, v in state.items()}


def _one(env, attr, fixture):
    out = {}
    if attr == 'electric_kettle':
        st = fixture.get_state(env)
        out.update(turned_on=bool(st.get('turned_on')), switch=_number(st.get('switch')), lid=_number(st.get('lid')))
    elif attr == 'stove':
        burners = {}
        for loc, angle in fixture.get_knobs_state(env=env).items():
            a = abs(float(angle))
            burners[loc] = dict(on=bool(BURNER_ON_RAD <= a <= 2*math.pi - BURNER_ON_RAD), knob_angle_rad=_number(angle))
        out['burners'] = burners
    elif attr == 'sink':
        st = fixture.get_handle_state(env=env)
        out.update(water_on=bool(st.get('water_on')), handle_angle_rad=_number(st.get('handle_joint')))
    elif attr in ('dishwasher', 'stand_mixer'):
        out.update({k: _number(v) for k, v in (fixture.get_state(env) or {}).items()})
    elif attr == 'drawer':
        out['open'] = {k: _number(v) for k, v in fixture.get_door_state(env=env).items()}
    if attr not in ('drawer', 'stove'):
        doors = _doors(env, fixture)
        if doors:out['doors_open'] = doors
    return out


def fixture_state(env):
    """{label: {...}} for the task's own fixtures; a fixture whose state cannot be read says so."""
    base = getattr(env, 'unwrapped', env)
    out = {}
    for attr, label in ATTRIBUTES:
        fixture = base.__dict__.get(attr) if hasattr(base, '__dict__') else None
        if fixture is None or not hasattr(fixture, 'get_joint_state'):continue
        if label is None:
            kind = type(fixture).__name__.lower()
            label = 'cabinet' if 'cabinet' in kind else 'microwave' if 'microwave' in kind else 'door'
        try:out[label] = _one(env, attr, fixture)
        except Exception as exc:  # a fixture without that joint: report it, never guess
            out[label] = dict(unavailable=type(exc).__name__)
    return out


NOTE = ('observe() and final_observation.json carry fixture_state: the state of the fixtures this task names, read '
        'from the simulator (electric_kettle.turned_on; stove.burners.<location>.on; sink.water_on; drawer.open and '
        'doors_open fractions, 0 = closed, 1 = fully open; dishwasher.rack / door, stand_mixer.head as fractions). '
        'Use it to check whether your action changed the fixture.')
