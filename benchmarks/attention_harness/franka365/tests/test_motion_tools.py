"""11-25 (owner items 5-7): Franka planning probes, base placement and light primitives, all switchable.

Offline: no simulator, renderer or planner. Configs without dev_capabilities must keep every byte they had."""
import json
import math
from types import SimpleNamespace as NS

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from benchmarks.attention_harness.dev_capability_switches import default
from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, dev_sdk, dev_sdk_prompt, dev_sdk_seal
from benchmarks.attention_harness.franka365 import agent_probe, motion_tools as tools, sdk, worker
from benchmarks.attention_harness.franka365.tests.test_dev_integration import config, identity, scenes  # noqa: F401
from benchmarks.attention_harness import dev_agent_source_rules as rules
from openarm365_dev_v2.agent_policy import validate_source

BASE = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long')
ON = dict(BASE, sdk_docs_revision=SDK_DOCS_REVISION, dev_capabilities=default('franka'))
OFF = dict(ON, dev_capabilities={k: False for k in default('franka')})
SDK_LINE = 'from robot_sdk import sensors, arm, gripper, base, yolo\n'
PRIMITIVES = ("m = yolo.measure('apple')\narm.move_to([0.5, 0, 1])\nbase.navigate_to([1, 1, 1])\n"
              "gripper.grasp([0.5, 0, 0.9])\nps = base.placements([1, 1, 1])\n")


def accepted(code, config):
    try:validate_source(code, config=config)
    except Exception:return False
    return True


def test_old_and_switched_off_configs_keep_their_sdk_surface_and_text():
    for config in (BASE, OFF):
        assert sdk.operations(config) == sdk.OPERATIONS and sdk.probes(config) == sdk.BASE_PROBES
        assert sdk.metadata(config) is sdk.SDK and dev_sdk(config)['operations'] == sdk.SDK['operations']
        assert 'Gripper frame' not in dev_sdk_prompt(config) and not accepted(SDK_LINE + PRIMITIVES, config)
    assert dev_sdk_prompt(dict(BASE, sdk_docs_revision=SDK_DOCS_REVISION)) == dev_sdk_prompt(OFF)


def test_switched_on_capabilities_extend_table_docs_seal_and_rules():
    table = sdk.operations(ON)
    assert {'move_to'} <= table['arm'] and {'navigate_to', 'placements'} <= table['base']
    assert 'grasp' in table['gripper'] and 'measure' in table['yolo']
    assert sdk.probes(ON) == ('observe', 'segment_camera_3d', 'ik_check', 'plan_dry_run', 'base_placement')
    text = dev_sdk_prompt(ON)
    for phrase in ('Gripper frame', 'close\nalong its x axis', 'ik_check', 'base.placements', 'arm.move_to', 'gripper.grasp', 'yolo.measure'):
        assert phrase in text
    assert dev_sdk_seal(ON) != dev_sdk_seal(OFF)
    assert dev_sdk(ON)['probes'] == list(sdk.probes(ON)) and dev_sdk(ON)['gripper_frame']['closing_axis'] == 'tcp x'
    assert accepted(SDK_LINE + PRIMITIVES, ON)
    assert 'move_to' in rules.rules_text(ON) and 'navigate_to' in rules.rules_text(ON)
    # One switch alone adds only its own surface.
    only = dict(ON, dev_capabilities=dict(OFF['dev_capabilities'], base_placement=True))
    assert sdk.operations(only)['base'] == {'move_delta', 'placements'} and 'move_to' not in sdk.operations(only)['arm']
    assert sdk.probes(only) == ('observe', 'segment_camera_3d', 'base_placement')


def test_probe_validation_follows_the_switches():
    target = dict(position=[1., 2., .9], quaternion_xyzw=[0., 0., 0., 1.])
    for op, payload in (('ik_check', dict(target=target)), ('base_placement', dict(target=dict(position=[1., 2., .9]))),
                        ('plan_dry_run', dict(action=dict(group='arm', operation='move_delta', args=[0., 0., -.05], kwargs={})))):
        agent_probe.validate(op, payload, config=ON)
        for config in (BASE, OFF):
            with pytest.raises(ValueError, match='unsupported_probe'):agent_probe.validate(op, payload, config=config)
    bad = [('ik_check', dict(target=dict(position=[1., 2., .9]))),  # ik needs an orientation
           ('ik_check', dict(target=dict(target, side='left'))),
           ('ik_check', dict(target=target, base_offset=dict(dx=.7, dy=0., dyaw=0.))),
           ('base_placement', dict(target=dict(position=[1., 2.]))), ('base_placement', dict(target=target, top=9)),
           ('plan_dry_run', dict(action=dict(group='arm', operation='move_delta', args=[0., 0., -.31], kwargs={}))),
           ('plan_dry_run', dict(action=dict(group='gripper', operation='close', args=[], kwargs={}))),
           ('plan_dry_run', dict(action=dict(group='base', operation='move_delta', args=[.7, 0., 0.], kwargs={}))),
           ('plan_dry_run', dict(action=dict(group='arm', operation='move_joints', args=[[0.] * 6], kwargs={})))]
    for op, payload in bad:
        # per-call size caps apply when uncapped_moves (item 13) is off; test_uncapped_moves covers it on
        with pytest.raises(ValueError):agent_probe.validate(op, payload, config=dict(ON, dev_capabilities=dict(default('franka'), uncapped_moves=False)))
    agent_probe.validate('ik_check', dict(target=target, base_offset=dict(dx=.4, dy=.2, dyaw=.8)), config=ON)
    agent_probe.validate('plan_dry_run', dict(action=dict(group='arm', operation='move_to_pose',
                         args=[[.5, 0., 1.], [0., 0., 0., 1.]], kwargs={})), config=ON)


def test_top_down_grasp_frame_and_quaternion():
    for yaw in (0., .7, -1.2, 2.5):
        r = tools.top_down_rotation(yaw)
        assert np.allclose(r[:, 0], [math.cos(yaw), math.sin(yaw), 0.]) and np.allclose(r[:, 2], [0., 0., -1.])
        assert np.isclose(np.linalg.det(r), 1.) and np.allclose(r.T @ r, np.eye(3))
        assert np.allclose(np.abs(tools.quaternion_xyzw(r)), np.abs([math.cos(yaw / 2), math.sin(yaw / 2), 0., 0.]))


def test_base_frame_delta_and_steps_reach_the_goal_within_limits():
    current, goal = np.array([1., 2., .3]), np.array([2.2, 1.1, -.9])
    pose, steps = current.copy(), 0
    while not tools.reached(pose, goal):
        delta = tools.step_toward(pose, goal, (.6, .6))
        assert np.linalg.norm(delta[:2]) <= .6 + 1e-9 and abs(delta[2]) <= .6 + 1e-9
        c, s = math.cos(pose[2]), math.sin(pose[2])
        pose = np.array([pose[0] + c * delta[0] - s * delta[1], pose[1] + s * delta[0] + c * delta[1], tools.wrap(pose[2] + delta[2])])
        steps += 1
        assert steps < tools.MAX_BASE_STEPS
    assert steps == 3


def test_measure_description_closes_across_the_short_side():
    rng = np.random.default_rng(0)
    yaw = .6
    local = rng.uniform([-.08, -.02, 0.], [.08, .02, .12], size=(800, 3))  # 16 x 4 x 12 cm box
    c, s = math.cos(yaw), math.sin(yaw)
    points = local @ np.array([[c, s, 0.], [-s, c, 0.], [0., 0., 1.]]) + [1., .5, .9]
    d = tools.describe(points, 'box', 'overview')
    assert abs(tools.wrap(d['grasp_yaw_rad'] - (yaw + math.pi / 2)) % math.pi) < .05 or abs(abs(tools.wrap(d['grasp_yaw_rad'] - (yaw + math.pi / 2))) - math.pi) < .05
    assert -math.pi / 2 < d['grasp_yaw_rad'] <= math.pi / 2
    assert .13 < d['size'][0] < .17 and .02 < d['size'][1] < .05 and .09 < d['size'][2] < .12
    assert np.allclose(d['position'], [1., .5, .96], atol=.01) and d['points'] == 800
    assert abs(abs(np.dot(d['axis'], [c, s, 0.])) - 1) < .05


def fake_env(base_xy=(0., 0.), yaw=0., mount=(.1, 0.)):
    pose = np.eye(4)
    pose[:3, :3] = Rotation.from_euler('z', yaw).as_matrix();pose[:2, 3] = base_xy
    link0 = pose @ np.array([[1, 0, 0, mount[0]], [0, 1, 0, mount[1]], [0, 0, 1, .8], [0, 0, 0, 1.]])
    bodies = {'mobilebase0_base': pose, 'robot0_link0': link0}
    model = NS(body_name2id=lambda n: list(bodies).index(n))
    data = NS(body_xpos=[b[:3, 3] for b in bodies.values()], body_xmat=[b[:3, :3].ravel() for b in bodies.values()])
    return NS(sim=NS(model=model, data=data))


def test_placement_candidates_put_the_target_in_front_of_the_mount():
    env = fake_env()
    target = np.array([2., 1., .9])
    rows = tools.candidate_poses(env, target)
    assert rows[0][3] == 'current' and rows[0][0] == 0.
    for cost, travel, pose, kind in rows[1:]:
        c, s = math.cos(pose[2]), math.sin(pose[2])
        mount = pose[:2] + [c * .1, s * .1]
        assert min(abs(np.linalg.norm(target[:2] - mount) - r) for r in tools.PLACEMENT_RADII) < 1e-6
        assert travel <= tools.PLACEMENT_MAX_TRAVEL_M
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)


class FakeExecutor:
    def __init__(self):self.calls = []
    def placements(self, *args, **kwargs):self.calls.append(('placements', args));return [dict(base_pose=dict(x=1., y=2., yaw=0.))]
    def move_to(self, *args, request_id, **kwargs):
        self.calls.append(('move_to', args));return dict(ok=True, rejected=False, status='reached', reason=None, receipt={'private': 1})
    def grasp(self, *args, request_id, **kwargs):
        self.calls.append(('grasp', args));return dict(ok=False, rejected=False, status='missed', reason=None, heading_used_rad=.1)
    def measure(self, *args, **kwargs):self.calls.append(('measure', args));return dict(position=[1., 2., 3.])


def test_worker_dispatch_serves_primitives_only_when_switched_on():
    ex = FakeExecutor()
    request = lambda g, o, *a: dict(request_id='r', group=g, operation=o, args=list(a), kwargs={})
    assert worker.dispatch(None, ex, request('base', 'placements', [1, 2, 3]), 'e', config=ON) == [dict(base_pose=dict(x=1., y=2., yaw=0.))]
    assert worker.dispatch(None, ex, request('arm', 'move_to', [1, 2, 3]), 'e', config=ON) == dict(ok=True, rejected=False, status='reached', reason=None)
    assert worker.dispatch(None, ex, request('gripper', 'grasp', [1, 2, 3]), 'e', config=ON)['heading_used_rad'] == .1
    assert worker.dispatch(None, ex, request('yolo', 'measure', 'apple'), 'e', config=ON) == dict(position=[1., 2., 3.])
    for config in (None, BASE, OFF):
        for group, op in (('base', 'placements'), ('arm', 'move_to'), ('gripper', 'grasp'), ('yolo', 'measure')):
            with pytest.raises(ValueError, match='Unauthorized'):
                worker.dispatch(None, ex, request(group, op, [1, 2, 3]), 'e', config=config)


def test_owner_public_operations_come_from_the_config_file(tmp_path):
    from benchmarks.attention_harness.franka365.owner import FrankaOwner
    for config, has in ((ON, True), (BASE, False)):
        path = tmp_path / ('on.json' if has else 'off.json');path.write_text(json.dumps(config))
        owner = FrankaOwner.__new__(FrankaOwner);owner.config = path
        assert ('move_to' in owner.public_operations['arm']) is has
    owner = FrankaOwner.__new__(FrankaOwner);owner.config = tmp_path / 'missing.json'
    assert owner.public_operations is sdk.OPERATIONS


def test_devtool_offers_only_the_listed_probes(tmp_path, monkeypatch):
    import subprocess, sys
    from pathlib import Path
    from benchmarks.attention_harness import dev_agent_tools
    assert dev_agent_tools.FRANKA_PROBES == agent_probe.SUPPORTED_PROBES == sdk.BASE_PROBES
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs/devtool.py').write_bytes(Path(dev_agent_tools.__file__).read_bytes())
    def choices(task):
        (tmp_path / 'task.json').write_text(json.dumps(task))
        out = subprocess.run([sys.executable, str(tmp_path / 'docs/devtool.py'), '--help'], capture_output=True, text=True)
        start = out.stdout.index('{submit');return out.stdout[start:out.stdout.index('}', start)]  # the op choices
    off = choices(dict(embodiment='franka'))
    assert 'ik_check' not in off and 'base_placement' not in off
    on = choices(dict(embodiment='franka', probes=list(sdk.probes(ON)) + ['teleport']))
    assert 'ik_check' in on and 'plan_dry_run' in on and 'base_placement' in on and 'teleport' not in on


def test_workspace_publishes_probe_list_and_tools_only_for_switched_on_runs(tmp_path, config):
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    on = dict(config, sdk_docs_revision=SDK_DOCS_REVISION, dev_capabilities=default('franka'), agent_policy_version='agent-policy-v2')
    on.update(dev_sdk_seal(on))
    off = dict(config, agent_policy_version='agent-policy-v2')
    ws = Workspace(tmp_path / 'on').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), on)
    task = json.loads((ws.canonical / 'task.json').read_text());tools_md = (ws.canonical / 'docs/tools.md').read_text()
    assert task['probes'] == list(sdk.probes(on))
    assert 'base_placement --target JSON' in tools_md and 'Planning probes are unsupported' not in tools_md
    assert 'arm.move_to' in (ws.canonical / 'docs/sdk.md').read_text()
    ws = Workspace(tmp_path / 'off').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), off)
    assert 'probes' not in json.loads((ws.canonical / 'task.json').read_text())
    assert 'Planning probes are unsupported' in (ws.canonical / 'docs/tools.md').read_text()
