"""11-25 (owner in person, item 13): dev_capabilities.uncapped_moves removes the per-call arm/base delta caps on both
embodiments (OpenArm short mode too). Off = the old caps, byte-identical docs. Offline: no simulator or planner."""
import json
import math
from types import SimpleNamespace as NS

import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, dev_sdk, dev_sdk_prompt, dev_sdk_seal
from benchmarks.attention_harness.franka365 import agent_probe as franka_probe
from benchmarks.attention_harness.franka365.tests.test_dev_integration import config, identity, scenes  # noqa: F401
from openarm365_dev import base_motion
from openarm365_dev_v2 import agent_probe as openarm_probe

FRANKA = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long',
              sdk_docs_revision=SDK_DOCS_REVISION)
# cuRobo motion layer pinned: plan_dry_run / ik_check are cuRobo probes (no_curobo is default ON since 11-26).
ON_F = dict(FRANKA, dev_capabilities=dict(caps.default('franka'), no_curobo=False))
OFF_F = dict(FRANKA, dev_capabilities=dict(caps.default('franka'), no_curobo=False, uncapped_moves=False))
OPENARM = dict(sdk_call_limit=80, horizon=2400, attempt_wall_seconds=480, sdk_docs_revision=SDK_DOCS_REVISION)
ON_O = dict(OPENARM, dev_capabilities=caps.default('openarm'))
OFF_O = dict(OPENARM, dev_capabilities=dict(caps.default('openarm'), uncapped_moves=False))


def test_switch_defaults_both_embodiments_and_old_blocks_stay_capped():
    assert caps.default('franka')['uncapped_moves'] and caps.default('openarm')['uncapped_moves']
    old = {k: True for k in caps.default('franka') if k != 'uncapped_moves'}
    assert caps.validate(old, 'franka') == old and not caps.enabled(dict(dev_capabilities=old), 'uncapped_moves')


def arm(op, dz):return dict(action=dict(group='arm', operation='move_delta', args=[0., 0., dz], kwargs={}))


def base(dx):return dict(action=dict(group='base', operation='move_delta', args=[dx, 0., 0.], kwargs={}))


def test_franka_probe_accepts_long_arm_and_base_moves_only_when_uncapped():
    franka_probe.validate('plan_dry_run', arm('move_delta', .6), config=ON_F)
    franka_probe.validate('plan_dry_run', base(1.5), config=ON_F)
    franka_probe.validate('plan_dry_run', dict(action=dict(group='arm', operation='move_delta', args=[0., 0., 0., [0., 0., 2.]], kwargs={})), config=ON_F)
    franka_probe.validate('ik_check', dict(target=dict(position=[1., 0., 1.], quaternion_xyzw=[0, 0, 0, 1.]),
                          base_offset=dict(dx=1.5, dy=0., dyaw=2.)), config=ON_F)
    for bad in (arm('move_delta', .6), base(1.5)):
        with pytest.raises(ValueError):franka_probe.validate('plan_dry_run', bad, config=OFF_F)
    with pytest.raises(ValueError):franka_probe.validate('plan_dry_run', base(12.), config=ON_F)  # sanity bound only


def test_openarm_probe_short_mode_is_uncapped_too():
    action = lambda group, args: dict(action=dict(group=group, operation='move_delta', args=args, kwargs={}))
    openarm_probe.validate('plan_dry_run', action('left_arm', [0., 0., .6]), config=ON_O)
    openarm_probe.validate('plan_dry_run', action('base', [1.5, 0., 0.]), config=ON_O)
    openarm_probe.validate('ik_check', dict(target=dict(side='left', position=[1., 0., 1.], quaternion_xyzw=[0, 0, 0, 1.]),
                           base_offset=dict(dx=1.5, dy=0., dyaw=1.2)), config=ON_O)
    with pytest.raises(ValueError, match='translation_limit'):
        openarm_probe.validate('plan_dry_run', action('left_arm', [0., 0., .06]), config=OFF_O)
    with pytest.raises(ValueError, match='probe limit 0.6 m / 0.9 rad'):
        openarm_probe.validate('ik_check', dict(target=dict(side='left', position=[1., 0., 1.], quaternion_xyzw=[0, 0, 0, 1.]),
                               base_offset=dict(dx=1.5, dy=0., dyaw=0.)), config=OFF_O)
    assert openarm_probe.probe_offset(1.5, 0., 0., uncapped=True)[0] == 8  # still checked in 0.20 m execution steps


class Recorder(Exception):pass


def test_executors_take_the_long_deltas_when_uncapped(monkeypatch):
    from benchmarks.attention_harness.franka365.executor import FrankaExecutor
    from openarm365_dev_v2.agent_executor import AgentExecutor
    import numpy as np
    for cls in (FrankaExecutor, AgentExecutor):
        ex = cls.__new__(cls)
        ex.arm_delta_limit, ex.arm_rotation_limit, ex.base_limits = .30, .5, (.6, .6)
        ex.reject = lambda reason, d=None: reason
        assert (ex.move_delta(0., 0., .6, request_id='r') if cls is FrankaExecutor else
                ex.move_delta('left', 0., 0., .6, request_id='r')) == 'action_delta_limit'
        base_motion.uncap(ex)
        assert ex.uncapped_moves and ex.arm_delta_limit == 2. and ex.base_limits == base_motion.UNCAPPED_BASE_LIMITS
    base_motion.validate_delta(1.5, 0., 0., base_motion.UNCAPPED_BASE_LIMITS)
    with pytest.raises(Exception):base_motion.validate_delta(1.5, 0., 0., (.6, .6))


def test_docs_are_sealed_on_the_switch():
    for on, off in ((ON_F, OFF_F), (ON_O, OFF_O)):
        assert dev_sdk_prompt(on) != dev_sdk_prompt(off) and dev_sdk_seal(on) != dev_sdk_seal(off)
        assert 'No per-call size cap' in dev_sdk_prompt(on) and 'No per-call size cap' not in dev_sdk_prompt(off)
        assert dev_sdk(on)['uncapped_moves']['per_call_cap'] is None and 'uncapped_moves' not in dev_sdk(off)
    assert 'each component at most 0.30 m' in dev_sdk_prompt(OFF_F) and 'each component at most 0.30 m' not in dev_sdk_prompt(ON_F)
    assert '<=0.05m' in dev_sdk_prompt(OFF_O) and '<=0.05m' not in dev_sdk_prompt(ON_O)


def test_workspace_tools_and_safety_say_uncapped(tmp_path, config):
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    on = dict(config, sdk_docs_revision=SDK_DOCS_REVISION, dev_capabilities=caps.default('franka'), agent_policy_version='agent-policy-v2')
    on.update(dev_sdk_seal(on))
    ws = Workspace(tmp_path / 'on').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), on)
    safety = json.loads((ws.canonical / 'docs/safety.json').read_text())
    assert safety['uncapped_moves'] is True and safety['translation_coordinate_m'] is None and safety['base_translation_m'] is None
    tools = (ws.canonical / 'docs/tools.md').read_text()
    assert 'no per-call size cap' in tools and 'arm coordinates <= 0.' not in tools
    from benchmarks.attention_harness.franka365.runner import FrankaRunnerV2
    assert FrankaRunnerV2.safety_limits(None, on)['arm_delta_per_axis_m'] is None
    off = dict(config, agent_policy_version='agent-policy-v2')
    ws = Workspace(tmp_path / 'off').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), off)
    assert 'uncapped_moves' not in json.loads((ws.canonical / 'docs/safety.json').read_text())
    assert FrankaRunnerV2.safety_limits(None, off)['arm_delta_per_axis_m'] in (.05, .30)
