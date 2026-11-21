"""Offline scene-language plumbing; no native process or model is started."""
import hashlib
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from openarm365_dev_v2 import runner as runner_module
from openarm365_dev_v2.scene_instruction import scene_instruction, public_instruction
from openarm365_dev_v2.tests.fakes import vision_observation
from benchmarks.attention_harness.dev_agent_adapters import Executor
from benchmarks.attention_harness.dev_agent_broker import Broker
from benchmarks.attention_harness.dev_agent_cross_seed import Confirm, make_run_one, strip_seed
from benchmarks.attention_harness.dev_agent_eval import build_workspace
from benchmarks.attention_harness.dev_agent_workspace import Workspace, INSTRUCTION_TEXT
from benchmarks.attention_harness.dev_feedback_projection import project_messages
from benchmarks.attention_harness.v2_evaluator import build_eval_evidence

PROMPT = 'Pick the object from the counter and place it in the cabinet.'
LANG = {101: 'Pick the kettle, from the counter, and place it in the cabinet.',
        104: 'Pick the mug; place it in the cabinet.',
        105: 'Pick the bowl (on the counter) and place it in the cabinet.'}
CONFIG = dict(budget_tier='dev', runner_boundary='dev_loop', task_id='fake',
              task_prompt=PROMPT, seed=101, sdk_call_limit=320, horizon=9600, attempt_wall_seconds=1920,
              controller='BASIC', safety_limits={}, control_freq=20)


@pytest.mark.parametrize('lang', [None, '', '   ', 42, [], {}, 'x'*401, 'Pick\nthe mug.',
    'Pick\rthe mug.', 'Pick\tthe mug.', 'Pick\x00the mug.', 'Pick\x7fthe mug.',
    'Pick\u2028the mug.', 'Pick\u2029the mug.', 'Pick\u200bthe mug.',
    'Place at 0.5 m.', 'Pick object １２.', 'Pick object ².'])
def test_invalid_scene_language_uses_frozen_prompt(lang):
    assert scene_instruction(NS(get_ep_meta=lambda: {'lang': lang}), CONFIG) == dict(
        instruction=PROMPT, instruction_source='task_prompt')


@pytest.mark.parametrize('meta', [None, {}, {'other': 'no lang'}])
def test_missing_scene_language(meta):
    assert scene_instruction(NS(get_ep_meta=lambda: meta), CONFIG)['instruction'] == PROMPT


def test_scene_language_preserves_punctuation_and_boundary_guards():
    text = 'Pick the kettle (on the counter); then place it in the cabinet.'
    value = scene_instruction(NS(get_ep_meta=lambda: {'lang': text}), CONFIG)
    assert value == dict(instruction=text, instruction_source='scene')
    assert public_instruction(value) == value
    assert public_instruction(dict(value, instruction='Use /tmp/private.')) == {}
    assert public_instruction(dict(value, instruction='native_success secret')) == {}
    assert public_instruction(dict(value, instruction='Move to 1,2,3.')) == {}
    assert public_instruction(dict(value, instruction_source='untrusted')) == {}
    # The new semantic field never changes the numeric observation filter.
    from benchmarks.attention_harness.dev_agent_diagnostics import public_observation
    assert public_observation(text) == '[withheld]'
    long_text = 'Pick the kettle. ' + 'a'*383
    assert len(long_text)==400
    assert scene_instruction(NS(get_ep_meta=lambda:{'lang':long_text}), CONFIG)['instruction']==long_text


@pytest.fixture
def fake_native(monkeypatch):
    """Real runner/Executor and serialization, fake reset env, owner and sandbox."""
    contexts = []
    class Owner:
        def __init__(self, **kw):
            self.config=kw['config'];self.evidence=kw['evidence']
            self.ledger=[];self.sent={};self.unresolved=set();self.bound=False
        def start(self):
            c=json.loads(Path(self.config).read_text())
            fields=scene_instruction(NS(get_ep_meta=lambda: {'lang': LANG[c['seed']]}), c)
            (self.evidence/'reset_receipt.json').write_text(json.dumps(fields))
            return dict(initial_observation=vision_observation(),capabilities={},**fields)
        def bind(self, deadline):
            self.bound=True
            return self.start()
        def rpc(self, group, op, *args, **kw):
            if op=='observe':return vision_observation()
            if op=='evaluate':return dict(evaluated=True,native_success=True)
            raise AssertionError((group,op))
        def stop(self, *args):
            return dict(leader_reaped=True,process_group_gone=True,planner_process_groups_gone=True)
    def policy(**kw):
        contexts.append(kw['context'])
        assert kw['context']['instruction'] in LANG.values()
        return NS(status='completed',error=None,call_count=0)
    monkeypatch.setattr('benchmarks.attention_harness.replay_trim.build_safe',lambda *a: None)
    monkeypatch.setattr(runner_module, 'NativeOwner', Owner)
    monkeypatch.setattr(runner_module.OpenArm365DevRunnerV2, 'load_config',
                        lambda self, r: json.loads(r.config_path.read_text()))
    monkeypatch.setattr(runner_module, 'probe_sandbox', lambda: {'fake':True})
    monkeypatch.setattr(runner_module, 'finalize_recording', lambda *a: {})
    monkeypatch.setattr('openarm365_dev_v2.extra_views.finalize_extra_views', lambda *a: None)
    monkeypatch.setattr('openarm365_dev_v2.agent_sandbox.execute_agent_policy', policy)
    return Owner, contexts


def workspace(tmp_path):
    return Workspace(tmp_path/'agent').prepare(dict(task_id='fake',task_prompt=PROMPT), CONFIG)


def publisher(ws):
    return NS(workspace=ws,budget=NS(deadline=time.monotonic()+30),
              closing=threading.Event(),agent_policy_version='agent-policy-v2',_history=lambda *a:None)


def test_main_and_extra_scenes_use_real_executor_runner_and_own_eval_text(tmp_path, fake_native):
    _, contexts = fake_native
    ws=workspace(tmp_path); broker=publisher(ws)
    source=b"print(context['instruction'])\n"
    executor=Executor(CONFIG,sim_python='unused')
    directory=ws.private/'executions/e000001';directory.mkdir(parents=True)
    main=executor.execute(source,directory,deadline=time.monotonic()+30)
    Broker._execution(broker,'e000001',source,main)
    ws.publish('versions/v0001/bundle.py',source)
    own_eval=build_workspace(ws,dict(version_id='v0001',execution_id='e000001'))
    assert json.loads((own_eval/'task.json').read_text())['instruction']==LANG[101]
    block=dict(extra=2,required=3,visibility='full-v2',candidates=[104,105],
               configs={str(seed):dict(CONFIG,seed=seed) for seed in (104,105)})
    confirm=Confirm(block,ws.private/'cross-seed',make_run_one(sim_python='unused'))
    def publish_scene(vid, scene, code, result):
        Broker._execution(broker,'e000001',code,result,
                          base=f'versions/{vid}/scenes/scene-{scene}/',history=False,scene=True)
    result=confirm.confirm('v0001',source,on_scene=publish_scene)
    assert result['state']=='solved'
    assert [c['instruction'] for c in contexts]==list(LANG.values())
    assert all(c['task_prompt']==PROMPT for c in contexts)
    for scene, seed in enumerate((104,105),2):
        prefix=f'versions/v0001/scenes/scene-{scene}/'
        record=json.loads((ws.ws/prefix/'result.json').read_text())
        assert record['instruction']==LANG[seed] and record['instruction_source']=='scene'
        assert strip_seed(dict(record,seed=seed,nested={'scene_reset_seed':seed}))==dict(record,nested={})
        eval_ws=build_workspace(ws,dict(version_id='v0001',execution_id='e000001'),
                                source_prefix=prefix,eval_root=f'scene-{scene}',hide_seed=True)
        task=json.loads((eval_ws/'task.json').read_text())
        assert task['instruction']==LANG[seed] and task['task_prompt']==PROMPT
        assert 'seed' not in json.dumps(task)
    record=json.loads((ws.ws/'executions/e000001/result.json').read_text())
    assert record['instruction']==LANG[101]
    from benchmarks.attention_harness.dev_agent_view import artifact
    raw, _ = artifact(dict(dev_mode='agent',artifact_dir=str(tmp_path)),
                      'executions/e000001/result.json')
    assert raw['instruction']==LANG[101]
    episode=executor.episode
    for name in ('trace.json','result.json','reset_receipt.json'):
        assert json.loads((episode/name).read_text())['instruction']==LANG[101]
    assert build_eval_evidence(episode,CONFIG)['task']['instruction']==LANG[101]
    # Public feedback compaction cannot discard the semantic metadata.
    from openarm365_dev_v2.perception_boundary import public_feedback
    feedback=public_feedback(json.loads((episode/'trace.json').read_text()))
    feedback['action_trace']=[dict(status='completed',observation={'robot0_left_joint_pos':[0]*7})]*80
    messages=[{'role':'user','content':json.dumps({'public_feedback':feedback})}]
    projected,audit=project_messages(messages,4000)
    assert audit is not None
    assert json.loads(projected[-1]['content'])['public_feedback']['instruction']==LANG[101]


def test_prespawn_binds_same_ready_instruction(tmp_path, fake_native):
    Owner, contexts=fake_native
    executor=Executor(CONFIG,sim_python='unused')
    root=tmp_path/'execution';episode=root/'worker';episode.mkdir(parents=True)
    config=episode/'config.json';config.write_text(json.dumps(CONFIG))
    source=root/'policy.py';source.write_text('pass\n')
    owner=Owner(config=config,evidence=episode)
    request=NS(task_id='fake',seed=101,entry_lock=None,sdk_call_limit=40,
               effective_attempt_deadline_seconds=10,artifact_root=root,
               policy_code_path=source,config_path=config,policy_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
               config_sha256=hashlib.sha256(config.read_bytes()).hexdigest(),run_id='fake',attempt_id='attempt:fake:0')
    runner=executor.runner_factory(service_source_root=None,sim_python='unused',sim_source_root=None,
                                   task_source_root=None,asset_manifest=None,agent_mode=True)
    result=runner.execute(request,prespawned=dict(episode=episode,owner=owner,spawn_started=time.monotonic()))
    assert result['status']=='completed' and owner.bound
    assert result['instruction']==contexts[0]['instruction']==LANG[101]


def test_observe_probe_public_projection_keeps_scene_text(monkeypatch):
    from openarm365_dev_v2.agent_probe import probe
    from openarm365_dev_v2.perception_boundary import public_probe_reply
    monkeypatch.setattr('openarm365_dev_v2.agent_probe.state_fingerprint',lambda *a:'same')
    fields=scene_instruction(NS(get_ep_meta=lambda:{'lang':LANG[104]}),CONFIG)
    value=probe(NS(),NS(sequence=0,physics_steps=0,held=None),None,
                lambda:dict(robot={},perception={},**fields),dict(op='observe',payload={}))
    assert public_probe_reply('observe',value)['instruction']==LANG[104]


def test_workspace_lookup_sentence_and_frozen_sdk_prompt_unchanged(tmp_path):
    ws=workspace(tmp_path)
    assert json.loads((ws.ws/'task.json').read_text())['instruction']==INSTRUCTION_TEXT
    assert INSTRUCTION_TEXT in (ws.ws/'docs/sdk.md').read_text()
    assert "context['instruction']" in INSTRUCTION_TEXT and 'never hard-code' in INSTRUCTION_TEXT


def test_fake_agent_paths_supply_instruction(tmp_path, fake_native):
    from benchmarks.attention_harness.dev_agent_adapters import FakeExecutor, FakeProber
    _, contexts=fake_native
    (tmp_path/'policy-stdout.txt').write_text('')
    (tmp_path/'policy-stderr.txt').write_text('')
    result=FakeExecutor(instruction=LANG[104]).execute(b'pass\n',tmp_path,deadline=time.monotonic()+10)
    assert contexts[0]['instruction']==result['instruction']==LANG[104]
    probe=FakeProber(instruction=LANG[104]).probe('observe',{},deadline=time.monotonic()+10)
    assert probe['instruction']==LANG[104]
