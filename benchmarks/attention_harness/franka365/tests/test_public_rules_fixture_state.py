"""11-30 (owner): public success rules for all 15 bundle tasks; fixture state in observe() for Dev and Eval."""
import math
import re
from pathlib import Path

from benchmarks.attention_harness.franka365 import fixture_state as fs
from benchmarks.attention_harness.franka365.success_rules import RULES, rule, EVAL_RULE
from benchmarks.attention_harness import dev_capability_switches as caps

UI = Path(__file__).resolve().parents[2]/'ui'/'lite_model.js'


def bundle_tasks():
    text = UI.read_text()
    block = text[text.index('const TASK_BUNDLES = ['):]
    block = block[:block.index('];')]
    return re.findall(r"'([a-z_]+)'", ''.join(re.findall(r"tasks: \[([^\]]+)\]", block)))


def test_every_bundle_task_has_a_public_rule():
    tasks = bundle_tasks()
    assert len(tasks) == 15 and set(tasks) <= set(RULES)
    assert '0.25 m' in rule('pick_place_counter_to_stove') and 'hand' in rule('pick_place_counter_to_stove')
    assert 'turned_on' in rule('turn_on_electric_kettle') and '0.35 rad' in rule('turn_off_stove')
    for text in RULES.values():
        assert 'check_success' not in text and '/home/' not in text  # Dev's published-text screen
    assert '这一项无法确认' in EVAL_RULE


def test_new_franka_runs_get_both_switches_and_old_configs_do_not():
    block = caps.default('franka')
    assert block['public_success_rule'] and block['fixture_state']
    assert 'public_success_rule' not in caps.default('openarm')
    assert not caps.enabled({}, 'fixture_state') and not caps.enabled({'dev_capabilities': {}}, 'public_success_rule')
    assert {'public_success_rule', 'fixture_state'} <= caps.ADDED_LATER


class Kettle:
    door_joint_names = []
    def get_joint_state(self, env, names): return {}
    def get_state(self, env): return dict(switch=0.97, lid=0.0, turned_on=True)


class Stove:
    door_joint_names = []
    def get_joint_state(self, env, names): return {}
    def get_knobs_state(self, env): return dict(front_left=0.1, rear_right=1.2, front_right=2*math.pi-0.1)


class Cabinet:
    naming_prefix = 'cab_'
    door_joint_names = ['cab_leftdoor', 'cab_rightdoor']
    def get_joint_state(self, env, names): return {n: 0.93 for n in names}


class Broken:
    door_joint_names = ['x']
    def get_joint_state(self, env, names): raise KeyError('x')


class Env:
    pass


def test_fixture_state_reports_task_fixtures_under_public_labels():
    env = Env(); env.electric_kettle = Kettle(); env.stove = Stove(); env.fxtr = Cabinet(); env.sink = Broken()
    env.robots = object()  # not a fixture: ignored
    out = fs.fixture_state(env)
    assert out['electric_kettle'] == dict(turned_on=True, switch=0.97, lid=0.0)
    burners = out['stove']['burners']
    assert burners['rear_right']['on'] and not burners['front_left']['on'] and not burners['front_right']['on']
    assert out['cabinet'] == {'doors_open': {'leftdoor': 0.93, 'rightdoor': 0.93}}  # never the role name fxtr
    assert set(out['sink']) == {'unavailable'}  # a read that fails is reported, never guessed
    assert 'fxtr' not in out


def test_observe_adds_fixture_state_only_when_switched_on(monkeypatch):
    from benchmarks.attention_harness.franka365 import worker, sensors
    monkeypatch.setattr(sensors, 'robot_observation', lambda env, ex: {})
    env = Env(); env.electric_kettle = Kettle()
    class Ex: sequence = 3; perception = None
    ex = Ex()
    assert 'fixture_state' not in worker.observe(env, ex, 'e')
    ex.fixture_state_public = True
    assert worker.observe(env, ex, 'e')['fixture_state']['electric_kettle']['turned_on'] is True


def test_task_json_and_eval_prompt_wiring():
    root = Path(__file__).resolve().parents[2]
    ws = (root/'dev_agent_workspace.py').read_text()
    assert "capability_on(config, 'public_success_rule')" in ws and "task_json.update(success_rule=text" in ws
    loop = (root/'dev_agent_loop.py').read_text()
    assert "+UNCONFIRMED_RULE+public_rule_text\n" in loop and "+UNCONFIRMED_RULE+public_rule_text+SCENE_SCOPE_RULE)" in loop


ROBOT = {'robot0_eef_pos': [1, 2, 3], 'robot0_eef_quat': [0, 0, 0, 1], 'gripper_width': 0.05, 'robot0_joint_pos': [0]*7,
         'robot0_gripper_qpos': [0, 0], 'base_pose': {'position': [0, 0, 0], 'quaternion_xyzw': [0, 0, 0, 1]}}


def test_fixture_state_reaches_the_public_observation_and_observe_probe():
    # EASY15-luna2: the worker added it, the public filters dropped it, Eval wrote "no fixture_state".
    from benchmarks.attention_harness.franka365.perception_boundary import public_observation
    from openarm365_dev_v2.perception_boundary import public_probe_reply
    state = {'electric_kettle': {'turned_on': True, 'switch': 1.0, 'lid': 0.0}}
    assert public_observation(dict(embodiment='franka', robot=ROBOT, fixture_state=state))['fixture_state'] == state
    assert 'fixture_state' not in public_observation(dict(embodiment='franka', robot=ROBOT))
    reply = public_probe_reply('observe', dict(embodiment='franka', observation=ROBOT, instruction='Turn on the kettle.',
                                               instruction_source='scene', fixture_state=state))
    assert reply['fixture_state'] == state
    src = (Path(__file__).resolve().parents[1]/'agent_probe.py').read_text()
    assert "**({'fixture_state': value['fixture_state']} if 'fixture_state' in value else {})" in src
