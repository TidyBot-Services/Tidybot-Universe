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


def test_owner_prespawn_requires_agent_and_nonagent_probe_is_rejected(tmp_path):
    assert owner(tmp_path, prespawn=True, agent_mode=True).prespawn
    with pytest.raises(ValueError, match='prespawn requires agent mode'):
        owner(tmp_path, prespawn=True)
    with pytest.raises(ValueError, match='Unauthorized owner'):
        owner(tmp_path).rpc('owner', 'agent_probe')


@pytest.mark.parametrize('prespawn', [False, True])
def test_owner_launch_uses_shared_environment_and_franka_module(tmp_path, monkeypatch, prespawn):
    import openarm365_dev_v2.owner as shared
    seen = {}
    def launch(argv, **kwargs):
        seen.update(kwargs, argv=argv)
        return NS(args=argv, pid=os.getpid(), stdout=io.BytesIO(), stdin=io.BytesIO(), poll=lambda:None)
    monkeypatch.setattr(shared.subprocess, 'Popen', launch)
    monkeypatch.setattr(shared.selectors, 'DefaultSelector', lambda: NS(register=lambda *a: None))
    monkeypatch.setenv('PYTHONPATH', '/untrusted')
    monkeypatch.setenv('CUROBO_UNTRUSTED', 'hidden')
    monkeypatch.setenv('FAKE_SECRET', 'hidden')
    service = owner(tmp_path, agent_mode=True, source_root=Path.cwd(), prespawn=prespawn)
    messages = iter([dict(kind='prespawned'), dict(kind='ready')] if prespawn else [dict(kind='ready')])
    service.read = lambda: next(messages)
    try:
        assert service.start() == dict(kind='prespawned' if prespawn else 'ready')
        if prespawn:
            assert service.ready is None
            deadline = time.monotonic() + 5
            with pytest.raises(ValueError, match='extend'):
                service.bind(service.deadline + 1)
            assert service.bind(deadline) == dict(kind='ready')
            assert json.loads(service.process.stdin.getvalue()) == dict(kind='bind', deadline=deadline)
            with pytest.raises(RuntimeError, match='unbound'):
                service.bind(deadline)
    finally:
        service.log.close()
    assert seen['argv'][:5] == ['sim-python', '-B', '-u', '-m', FrankaOwner.worker_module]
    assert '--agent-mode' in seen['argv'] and ('--prespawn' in seen['argv']) == prespawn
    assert seen['cwd'] == Path.cwd()
    assert seen['env']['PYTHONPATH'] == str(Path.cwd())
    assert seen['env']['MUJOCO_GL'] == 'egl'
    assert not {'CUROBO_UNTRUSTED', 'FAKE_SECRET'} & seen['env'].keys()
    assert json.loads((tmp_path/'worker-launch.json').read_text())['argv'] == seen['argv']


@pytest.mark.parametrize('prespawn', [False, True])
def test_runner_uses_franka_hooks_and_shared_execution(tmp_path, monkeypatch, prespawn):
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
            self.config = Path(kwargs['config'])
            self.ledger=[]; self.sent={}; self.unresolved=set()
        def start(self):
            assert not prespawn, 'a prestarted owner must never be started twice'
            return dict(initial_observation=observation, instruction='Open the cabinet.', capabilities={})
        def bind(self, deadline):
            seen.bound_deadline = deadline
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
    pre = None
    if prespawn:
        episode = request.artifact_root/'franka365-dev-aaaaaaaaaaaa'
        episode.mkdir(parents=True)
        (episode/'config.json').write_bytes(path.read_bytes())
        pre = dict(episode=episode, owner=FakeOwner(config=episode/'config.json'),
                   spawn_started=time.monotonic()-40, prespawned_at=time.monotonic()-10)
        # The inherited runner must reject mismatches before binding.
        from dataclasses import replace
        with pytest.raises(ValueError, match='not in this execution directory'):
            runner.execute(replace(request, artifact_root=tmp_path/'other'), prespawned=pre)
        (episode/'config.json').write_text('{}')
        with pytest.raises(ValueError, match='config differs'):
            runner.execute(request, prespawned=pre)
        (episode/'config.json').write_bytes(path.read_bytes())
    before = time.monotonic()
    result = runner.execute(request, prespawned=pre)
    assert result['status'] == 'completed' and checked == [config]*(3 if prespawn else 1)
    assert (result['robot'], result['execution_arm'], result['instruction_source']) == ('PandaOmron','single','scene')
    assert seen.policy['context']['robot'] == 'PandaOmron'
    if not prespawn:
        assert seen.owner_kwargs['source_root'] == str(Path.cwd()) and seen.owner_kwargs['agent_mode']
    else:
        assert before+29 < seen.bound_deadline <= time.monotonic()+30
        assert pre['owner'].cancel_check == runner.cancel_event.is_set
    episode = Path(result['artifact_dir'])
    context = json.loads((episode/'recording_context.json').read_text())
    assert (context['run_id'],context['attempt_id'],context['camera_name']) == ('run:test','attempt:test:0','robot0_agentview_center')
    views = json.loads((episode/'camera_views.json').read_text())['views']
    assert set(views) == {'external', 'left_wrist', 'side', 'top'}
    assert views['external']['name'] == 'robot0_agentview_center'
    assert views['left_wrist']['label'] == 'Wrist'
    trace = json.loads((episode/'trace.json').read_text())
    assert (trace['robot'], trace['execution_arm'],trace['instruction_source']) == ('PandaOmron','single','scene')
    receipt = json.loads((episode/'sandbox_receipt.json').read_text())
    assert receipt['sdk_call_budget'] == dict(limit=10, requested=1, dispatched=1)
    if prespawn:
        assert receipt['prespawn']['used'] is True
        assert receipt['prespawn']['started_before_bind_seconds'] >= 40
        assert episode == pre['episode']
    else:
        assert 'prespawn' not in receipt
    with pytest.raises(ValueError, match='agent mode'):
        runner.policy_runtime(False)
