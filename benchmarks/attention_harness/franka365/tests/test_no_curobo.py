"""11-25 owner A/B (item 14): dev_capabilities.no_curobo — Franka only, the ONLY default-off capability. When ON, no
cuRobo in the motion layer: arm calls route through move_to, ik_check / plan_dry_run are hidden, the planner service
is never started. Offline: no simulator or planner."""
import json
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, dev_sdk, dev_sdk_prompt, dev_sdk_seal
from benchmarks.attention_harness.franka365 import agent_probe, sdk, worker
from benchmarks.attention_harness.franka365.executor import FrankaExecutor
from benchmarks.attention_harness.franka365.no_curobo import NoCuroboPlanner, _NoCuroboClient
from benchmarks.attention_harness.franka365.tests.test_dev_integration import config, identity, scenes  # noqa: F401

BASE = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long',
            sdk_docs_revision=SDK_DOCS_REVISION)
DEFAULT = dict(BASE, dev_capabilities=caps.default('franka'))
ON = dict(BASE, dev_capabilities=dict(caps.default('franka'), no_curobo=True))


def test_no_curobo_is_off_by_default_and_franka_only():
    assert caps.default('franka')['no_curobo'] is False and caps.DEFAULT_OFF == {'no_curobo'}
    assert all(v for k, v in caps.default('franka').items() if k != 'no_curobo')
    assert caps.normalize(None, 'franka')['no_curobo'] is False
    assert caps.normalize({'no_curobo': True}, 'franka')['no_curobo'] is True
    assert 'no_curobo' not in caps.default('openarm')
    with pytest.raises(ValueError):caps.normalize({'no_curobo': True}, 'openarm')
    old = {k: v for k, v in caps.default('franka').items() if k != 'no_curobo'}  # blocks made before item 14
    assert caps.validate(old, 'franka') == old and not caps.enabled(dict(dev_capabilities=old), 'no_curobo')


def test_docs_and_probes_list_only_what_exists_without_curobo():
    assert 'ik_check' in sdk.probes(DEFAULT) and 'plan_dry_run' in sdk.probes(DEFAULT)
    assert sdk.probes(ON) == ('observe', 'segment_camera_3d', 'base_placement')
    for op in ('ik_check', 'plan_dry_run'):
        with pytest.raises(ValueError, match='unsupported_probe'):
            agent_probe.validate(op, dict(target=dict(position=[1., 0., 1.], quaternion_xyzw=[0, 0, 0, 1.])), config=ON)
    text = dev_sdk_prompt(ON)
    assert 'cuRobo' not in text and 'No motion planner in this run (no_curobo)' in text
    assert 'cuRobo performs IK' in dev_sdk_prompt(DEFAULT)
    assert dev_sdk_seal(ON) != dev_sdk_seal(DEFAULT)
    meta = dev_sdk(ON)
    assert meta['motion_layer']['no_curobo'] is True and meta['probes'] == list(sdk.probes(ON))
    assert 'motion_layer' not in dev_sdk(DEFAULT)


def test_workspace_tools_and_devtool_probe_list(tmp_path, config):
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    on = dict(config, sdk_docs_revision=SDK_DOCS_REVISION, agent_policy_version='agent-policy-v2',
              dev_capabilities=dict(caps.default('franka'), no_curobo=True))
    on.update(dev_sdk_seal(on))
    ws = Workspace(tmp_path / 'on').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), on)
    task = json.loads((ws.canonical / 'task.json').read_text())
    tools = (ws.canonical / 'docs/tools.md').read_text()
    assert task['probes'] == list(sdk.probes(on)) and 'ik_check' not in task['probes']
    assert 'cuRobo' not in tools and 'ik_check --target' not in tools and 'base_placement --target' in tools
    assert 'cuRobo' not in (ws.canonical / 'docs/sdk.md').read_text()


class Boom(Exception):pass


def stub_executor():
    """A no_curobo executor whose planner fails on any planning call; joint_move/move_to are recorded."""
    ex = FrankaExecutor.__new__(FrankaExecutor)
    ex.no_curobo = True
    ex.limits = np.array([[-3., 3.]] * 7)
    def refuse(*a, **k):raise Boom('cuRobo called')
    ex.planner = NS(plan_pose=refuse, plan_joints=refuse, claim=refuse, upload=refuse, client=_NoCuroboClient())
    ex.calls = []
    ex.check_live = lambda: None
    ex.reject = lambda reason, d=None: ('rejected', reason)
    ex.joint_move = lambda goal, speed, **k: ex.calls.append(('joint_move', list(goal), k['primitive'])) or dict(ok=True, status='reached')
    ex.move_to = lambda pos, quat=None, speed=.5, **k: ex.calls.append(('move_to', pos, quat)) or dict(ok=True, status='reached')
    ex.env = NS(sim=NS(forward=lambda: None));ex.arm_delta_limit, ex.arm_rotation_limit = .3, .5
    return ex


def test_arm_calls_route_through_move_to_and_never_touch_curobo(monkeypatch):
    ex = stub_executor()
    pose = np.eye(4);pose[:3, 3] = [1., 2., 3.]
    monkeypatch.setattr('benchmarks.attention_harness.franka365.executor.tcp_pose', lambda env: pose)
    assert ex.move_to_pose([1., 2., 3.], [0., 0., 0., 1.], request_id='r')['status'] == 'reached'
    assert ex.move_delta(0., 0., .1, request_id='r')['status'] == 'reached'
    assert ex.move_joints([0.] * 7, request_id='r')['status'] == 'reached'
    assert ex.move_joints([4.] + [0.] * 6, request_id='r') == ('rejected', 'joint_target_outside_limits')
    assert [c[0] for c in ex.calls] == ['move_to', 'move_to', 'joint_move']
    assert ex.calls[1][1] == pytest.approx([1., 2., 3.1])
    with pytest.raises(RuntimeError, match='not started'):_NoCuroboClient().call('/plan')


def test_worker_reports_contact_stops_for_routed_calls():
    ex = NS(no_curobo=True, move_delta=lambda *a, request_id: dict(ok=False, rejected=False, status='stopped', reason='arm_contact', receipt={}))
    value = worker.dispatch(None, ex, dict(request_id='r', group='arm', operation='move_delta', args=[0., 0., .1], kwargs={}), 'e', config=ON)
    assert value == dict(ok=False, rejected=False, status='stopped', reason='arm_contact')


def test_the_stub_planner_refuses_planning_and_starts_nothing():
    planner = NoCuroboPlanner.__new__(NoCuroboPlanner)
    for name in ('plan', 'plan_pose', 'plan_joints', 'claim', 'upload'):
        with pytest.raises(RuntimeError, match='not started'):getattr(planner, name)()
    assert planner.prepare() is None
