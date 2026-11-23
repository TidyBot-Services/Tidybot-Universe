"""Offline owner/runner contracts; no simulator or planner process is launched."""
import hashlib
import io
import json
import os
from pathlib import Path
import time
from types import SimpleNamespace as NS

import pytest

from benchmarks.attention_harness.franka365.owner import FrankaOwner
from benchmarks.attention_harness.franka365.sdk import OPERATIONS
from openarm365_dev.owner import OutcomeUnknown


def owner(tmp_path, **kwargs):
    return FrankaOwner(python='sim-python', config=tmp_path/'config.json', evidence=tmp_path,
                       deadline=time.monotonic()+10, cancel_check=lambda: False, **kwargs)


@pytest.mark.parametrize('group,op', [(g, op) for g, ops in OPERATIONS.items() for op in ops]
                         + [('owner', op) for op in ('observe', 'evaluate', 'stop', 'agent_probe')])
def test_owner_uses_franka_operations_and_durable_rpc(tmp_path, group, op):
    service = owner(tmp_path, agent_mode=True)
    service.process = NS(stdin=io.BytesIO())
    service.read = lambda: dict(kind='response', request_id='same', ok=True, value={'result': 1})
    assert service.rpc(group, op, request_id='same') == {'result': 1}
    row = service.ledger[-1]
    expected = ('owner', 'yolo_' + op) if group == 'yolo' else (group, op)
    assert (row['group'], row['operation'], row['request_id']) == (*expected, 'same')
    request = json.loads((tmp_path/'owner-rpc-intents.jsonl').read_text())
    assert request == json.loads(service.process.stdin.getvalue())
    assert not service.unresolved
    with pytest.raises(ValueError, match='Conflicting request ID'):
        service.rpc(group, op, args=(1,), request_id='same')


@pytest.mark.parametrize('group,op', [('left_arm', 'move_delta'), ('bimanual', 'move_joints'),
                                    ('yolo', 'get_masks'), ('arm', 'raw_action'),
                                    ('owner', 'scene_state'), ('owner', 'yolo_to_world')])
def test_owner_rejects_other_capabilities_before_intent(tmp_path, group, op):
    service = owner(tmp_path, agent_mode=True)
    with pytest.raises(ValueError, match='Unauthorized'):
        service.rpc(group, op)
    assert service.sent == {} and not list(tmp_path.iterdir())


def test_owner_identity_mismatch_remains_unknown(tmp_path):
    service = owner(tmp_path)
    service.process = NS(stdin=io.BytesIO())
    service.read = lambda: dict(kind='response', request_id='wrong', ok=True)
    with pytest.raises(OutcomeUnknown, match='identity mismatch'):
        service.rpc('arm', 'move_delta', request_id='one')
    assert service.unresolved == {'one'} and not service.ledger


def test_owner_rejects_prespawn_and_nonagent_probe(tmp_path):
    with pytest.raises(ValueError, match='prespawn is unsupported'):
        owner(tmp_path, prespawn=True, agent_mode=True)
    with pytest.raises(ValueError, match='Unauthorized owner'):
        owner(tmp_path).rpc('owner', 'agent_probe')


def test_owner_launch_uses_shared_environment_and_franka_module(tmp_path, monkeypatch):
    import openarm365_dev_v2.owner as shared
    seen = {}
    def launch(argv, **kwargs):
        seen.update(kwargs, argv=argv)
        return NS(args=argv, pid=os.getpid(), stdout=io.BytesIO())
    monkeypatch.setattr(shared.subprocess, 'Popen', launch)
    monkeypatch.setattr(shared.selectors, 'DefaultSelector', lambda: NS(register=lambda *a: None))
    monkeypatch.setenv('PYTHONPATH', '/untrusted')
    monkeypatch.setenv('CUROBO_UNTRUSTED', 'hidden')
    monkeypatch.setenv('FAKE_SECRET', 'hidden')
    service = owner(tmp_path, agent_mode=True, source_root=Path.cwd())
    service.read = lambda: dict(kind='ready')
    try:
        assert service.start() == dict(kind='ready')
    finally:
        service.log.close()
    assert seen['argv'][:5] == ['sim-python', '-B', '-u', '-m', FrankaOwner.worker_module]
    assert '--agent-mode' in seen['argv'] and '--prespawn' not in seen['argv']
    assert seen['cwd'] == Path.cwd()
    assert seen['env']['PYTHONPATH'] == str(Path.cwd())
    assert seen['env']['MUJOCO_GL'] == 'egl'
    assert not {'CUROBO_UNTRUSTED', 'FAKE_SECRET'} & seen['env'].keys()
    assert json.loads((tmp_path/'worker-launch.json').read_text())['argv'] == seen['argv']


def test_runner_uses_franka_hooks_and_shared_execution(tmp_path, monkeypatch):
    from benchmarks.attention_harness.formal_runner_boundary import FormalRunRequest
    from benchmarks.attention_harness.franka365 import runner as module, runtime
    from openarm365_dev_v2 import dev_config, runner as shared
    config = dict(task_id='open_cabinet', task_prompt='Open the cabinet.', seed=7, budget_tier='dev',
                  attempt_wall_seconds=30, sdk_call_limit=10, controller='native')
    path = tmp_path/'config.json'; path.write_text(json.dumps(config))
    policy = tmp_path/'policy.py'
    policy.write_text('from robot_sdk import arm, gripper, base, sensors\nsensors.get_observation()\n')
    checked = []
    # The production validator is supplied by Job B, never bypassed in runtime.
    monkeypatch.setattr(dev_config, 'validate_franka_config', lambda c: checked.append(c) or c, raising=False)
    seen = NS()
    observation = dict(embodiment='franka', robot=dict(robot0_joint_pos=[0.]*7))
    class FakeOwner:
        def __init__(self, **kwargs):
            seen.owner_kwargs = kwargs
            self.ledger=[]; self.sent={}; self.unresolved=set()
        def start(self):
            return dict(initial_observation=observation, instruction='Open the cabinet.', capabilities={})
        def rpc(self, group, op, *args, **kwargs):
            if op == 'observe': return dict(observation, sequence=0)
            if op == 'evaluate': return dict(evaluated=True, native_success=False)
            self.ledger.append(dict(request_id='fake-sensor', group=group, operation=op, ok=True))
            return [0.]*7
        def stop(self, reason):
            return dict(leader_reaped=True, process_group_gone=True, planner_process_groups_gone=True)
    monkeypatch.setattr(module, 'FrankaOwner', FakeOwner)
    def execute(**kwargs):
        seen.policy = kwargs
        kwargs['sdk'].sensors.get_observation()
        return NS(status='completed', error=None, call_count=1)
    monkeypatch.setattr(module, 'execute_agent_policy', execute)
    monkeypatch.setattr(shared, 'probe_sandbox', lambda: {'fake': True})
    monkeypatch.setattr(shared, 'finalize_recording', lambda *args: {})
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    request = FormalRunRequest(suite='robocasa365', task_id='open_cabinet', seed=7,
        policy_code_path=policy, policy_sha256=sha(policy), config_path=path, config_sha256=sha(path),
        artifact_root=tmp_path/'executions', overall_deadline_seconds=30, attempt_deadline_seconds=30,
        sdk_call_limit=10, run_id='run:test', attempt_id='attempt:test:0')
    runner = module.FrankaRunnerV2(service_source_root=str(Path.cwd()), sim_python='sim-python',
        sim_source_root=None, task_source_root=None, asset_manifest=None, agent_mode=True)
    assert runtime.runner_class() is module.FrankaRunnerV2 and runtime.owner_class() is FrankaOwner
    result = runner.execute(request)
    assert result['status'] == 'completed' and checked == [config]
    assert (result['robot'], result['execution_arm'], result['instruction_source']) == ('PandaOmron','single','scene')
    assert seen.policy['context']['robot'] == 'PandaOmron'
    assert seen.owner_kwargs['source_root'] == str(Path.cwd()) and seen.owner_kwargs['agent_mode']
    episode = Path(result['artifact_dir'])
    context = json.loads((episode/'recording_context.json').read_text())
    assert (context['run_id'],context['attempt_id'],context['camera_name']) == ('run:test','attempt:test:0','robot0_agentview_center')
    views = json.loads((episode/'camera_views.json').read_text())['views']
    assert set(views) == {'external', 'left_wrist'}
    assert views['external']['name'] == 'robot0_agentview_center'
    assert views['left_wrist']['label'] == 'Wrist'
    trace = json.loads((episode/'trace.json').read_text())
    assert (trace['robot'], trace['execution_arm'],trace['instruction_source']) == ('PandaOmron','single','scene')
    receipt = json.loads((episode/'sandbox_receipt.json').read_text())
    assert receipt['sdk_call_budget'] == dict(limit=10, requested=1, dispatched=1)
    with pytest.raises(ValueError, match='prespawn is unsupported'):
        runner.execute(request, prespawned={})
    with pytest.raises(ValueError, match='agent mode'):
        runner.policy_runtime(False)
