"""Offline Dev vision gates, zero-step observe, citations and image accounting."""
import io
import json
import time
from types import SimpleNamespace as NS

import numpy as np
from PIL import Image
import pytest

from benchmarks.attention_harness.dev_agent_config import dev_vision_enabled
from benchmarks.attention_harness.dev_agent_eval import validate, evidence_paths, evaluation_prompt
from benchmarks.attention_harness.dev_agent_image_usage import refresh_dev_usage, bridge_images
from benchmarks.attention_harness.dev_agent_workspace import Workspace, atomic_write, encode
from benchmarks.attention_harness.tests.test_dev_agent_d1 import CONFIG, broker, request, settled, SOURCE


@pytest.mark.parametrize('robot',['openarm','franka'])
@pytest.mark.parametrize('policy',['agent-policy-v1','agent-policy-v2'])
@pytest.mark.parametrize('model,enabled',[('gpt-6.1-sol',True),('parcc/GLM',False)])
def test_tool_text_gate_both_robots(tmp_path,robot,policy,model,enabled):
    config=dict(CONFIG,embodiment=robot,agent_policy_version=policy,dev_model=model)
    ws=Workspace(tmp_path/'agent').prepare(dict(task_prompt='Move safely.'),config)
    text=(ws.ws/'docs/tools.md').read_text()
    assert dev_vision_enabled(config) is enabled
    assert ('view_image' in text) is enabled
    assert ('At most 5 images per try' in text) is enabled
    assert ('probes/pNNNNNN/images/' in text) is enabled
    if enabled:
        assert all(key in text for key in ('physical_sequence','trace_seconds','sim_seconds','evidence_frames'))


def test_descriptor_gate():
    assert dev_vision_enabled()
    assert dev_vision_enabled(dict(credential='lab',provider='openai',model='gpt-6.1-sol'))
    assert dev_vision_enabled(dict(agent_provider=dict(roles=dict(dev=dict(credential='mine',provider='parcc',model='parcc/Qwen')))))
    assert not dev_vision_enabled(dict(credential='mine',provider='parcc',model='parcc/GLM'))
    assert not dev_vision_enabled(dict(credential='mine',provider='openai',model='custom',vision=False))


@pytest.mark.parametrize('robot',['openarm','franka'])
@pytest.mark.parametrize('vision',[True,False])
def test_observe_saves_only_when_enabled_and_never_steps(tmp_path,robot,vision):
    from benchmarks.attention_harness.dev_agent_adapters import Prober
    from openarm365_dev_v2.agent_probe import probe as openarm_probe, state_fingerprint
    from benchmarks.attention_harness.franka365.agent_probe import probe as franka_probe
    calls=[]
    def forbidden(*a,**kw):pytest.fail('physics step/reset forbidden')
    data=NS(qpos=np.zeros(2),qvel=np.zeros(2),ctrl=np.zeros(2),time=0.)
    def render(w,h,*,camera_name,depth):
        calls.append(camera_name)
        if camera_name in ('robot0_eye_in_hand','gripper0_left_eye_in_hand'):raise RuntimeError('camera unavailable')
        return np.zeros((h,w,3),dtype=np.uint8)
    env=NS(sim=NS(data=data,render=render,step=forbidden,forward=forbidden),step=forbidden,reset=forbidden)
    executor=NS(sequence=0,physics_steps=0,held=None)
    before=state_fingerprint(env,executor)
    class Owner:
        def __init__(self,**kw):self.deadline=kw['deadline']
        def start(self):return {}
        def stop(self):pass
        def rpc(self,group,operation,kwargs):
            observe=lambda:dict(robot={},instruction='Move safely.',instruction_source='scene')
            if robot!='franka':observe=lambda:dict(robot={},perception={},instruction='Move safely.',instruction_source='scene')
            if robot=='franka':return franka_probe(env,executor,observe,**kwargs)
            return openarm_probe(env,executor,NS(),observe,kwargs)
    config=dict(CONFIG,embodiment=robot,dev_vision_enabled=vision)
    ws=Workspace(tmp_path/'agent').prepare(dict(task_prompt='Move safely.'),config)
    p=Prober(config,sim_python='/unused',private_dir=ws.private,owner_factory=Owner,vision=vision)
    b=broker(ws,prober=p)
    try:
        b.accept(request());value=settled(b)['result']
        assert state_fingerprint(env,executor)==before and executor.physics_steps==0
        assert len(calls)==((4 if robot=='franka' else 3) if vision else 0)
        paths=value.get('images',[])
        assert len(paths)==((3 if robot=='franka' else 2) if vision else 0)
        for name in paths:
            assert name.startswith('probes/p000001/images/')
            with Image.open(ws.ws/name) as image:assert image.format=='JPEG'
        if vision:
            assert value['image_errors'][0]['message']=='camera unavailable'
            from benchmarks.attention_harness.run_usage import token_usage
            assert token_usage(ws.private)['dev_observe_images_saved']==len(paths)
        else:
            assert 'images' not in value
            assert not (ws.ws/'probes/p000001/images').exists()
    finally:b.close();p.spawner.shutdown()


def test_observe_keeps_camera_errors_if_observation_projection_fails(tmp_path,monkeypatch):
    from openarm365_dev_v2 import perception_boundary
    def fail(*a):raise ValueError('invalid observation')
    monkeypatch.setattr(perception_boundary,'public_probe_reply',fail)
    test_observe_saves_only_when_enabled_and_never_steps(tmp_path,'openarm',True)


VERDICT=dict(passed=False,reason='Missed grasp.',evidence=[],advice='Approach lower.')


def test_eval_citations_publish_rewritten_paths_and_old_verdicts(tmp_path):
    from benchmarks.attention_harness.dev_agent_adapters import FakeExecutor
    assert validate(dict(VERDICT))==VERDICT
    citations=[dict(scene=None,frame='frames/overview-000001.jpg',index=1,note='Missed grasp.'),
               dict(scene=2,frame='frames/missing.jpg',index=None,note='Missing.'),
               dict(scene=None,frame='frames/../../task.json',index=None,note='Invalid.')]
    assert validate(dict(VERDICT,evidence_frames=citations))['evidence_frames']==citations
    class Executor(FakeExecutor):
        def execute(self,*a,**kw):
            from openarm365_dev_v2.tests.fakes import vision_observation
            return dict(super().execute(*a,**kw),initial_observation=vision_observation(),final_observation=vision_observation(),frames=[dict(filename='frames/overview-000001.jpg',
                view='overview',index=1,sim_seconds=0.,physical_sequence=0,data=b'jpeg')])
    class Eval:
        def evaluate(self,*a,**kw):return dict(VERDICT,evidence_frames=citations)
        def cancel(self):pass
    ws=Workspace(tmp_path/'agent').prepare(dict(task_prompt='Move safely.'),CONFIG)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    b=broker(ws,executor=Executor(unsafe_test_transport=True),evaluator=Eval())
    try:
        b.accept(request(op='submit',payload=dict(entry='work/main.py')))
        assert settled(b)['status']=='completed'
        value=json.loads((ws.ws/'versions/v0001/eval.json').read_bytes())
        found,missing,invalid=value['evidence_frames']
        assert found['frame']=='executions/e000001/frames/overview-000001.jpg'
        assert (ws.ws/found['frame']).is_file() and found['exists']
        assert missing['raw_frame']==missing['frame']=='frames/missing.jpg' and not missing['exists']
        assert not invalid['exists']
        prefix='versions/v0001/scenes/scene-2/'
        ws.publish(prefix+'frames/overview-000001.jpg',b'jpeg')
        value=evidence_paths(ws,dict(VERDICT,evidence_frames=citations[:1]),prefix,2)
        ws.publish(prefix+'eval.json',value)
        assert value['evidence_frames'][0]['frame']==prefix+citations[0]['frame']
        assert value['evidence_frames'][0]['scene']==2
        assert evidence_paths(ws,value,prefix,2)==value
    finally:b.close()


@pytest.mark.parametrize('change',[dict(scene=True),dict(scene=4),dict(index='1'),dict(note=None)])
def test_eval_citation_validation(change):
    row=dict(scene=1,frame='frames/a.jpg',index=0,note='Grasp.');row.update(change)
    with pytest.raises(ValueError,match='schema_invalid'):validate(dict(VERDICT,evidence_frames=[row]))


def test_evidence_notes_keep_existing_eval_redaction(monkeypatch):
    from benchmarks.attention_harness import dev_agent_success as module
    monkeypatch.setattr(module,'redact',lambda text,*a:text.replace('0.123','[region]'))
    row=dict(scene=1,frame='frames/overview-000123-sim-0.123s.jpg',index=123,note='Boundary 0.123')
    value=module.dev_view(dict(VERDICT,evidence_frames=[row]),dict(schema='test'))
    assert value['evidence_frames'][0]['note']=='Boundary [region]'
    assert value['evidence_frames'][0]['frame']==row['frame']


def test_eval_prompt_runtime_addition_keeps_frozen_prompt_and_strict_schema():
    from benchmarks.attention_harness.dev_agent_prompts import EVAL_PROMPT, manifest_fields
    from benchmarks.attention_harness.dev_agent_eval import SCHEMA
    import hashlib
    assert 'evidence_frames' not in EVAL_PROMPT  # frozen, hash-checked identity untouched
    assert manifest_fields()['eval_agent_prompt_sha256']==hashlib.sha256(EVAL_PROMPT.encode()).hexdigest()
    assert '"evidence_frames": [{"scene"' in evaluation_prompt(EVAL_PROMPT)
    assert 'Return "evidence_frames": []' in evaluation_prompt(EVAL_PROMPT,False)
    # Strict structured output: every property is required at each object level.
    assert set(SCHEMA['required'])==set(SCHEMA['properties'])
    frames=SCHEMA['properties']['evidence_frames']['items']
    assert set(frames['required'])==set(frames['properties'])


def test_usage_counts_views_incrementally_and_prefers_reported(tmp_path,monkeypatch):
    from benchmarks.attention_harness.run_usage import token_usage
    monkeypatch.setenv('CODEX_HOME',str(tmp_path/'codex'))
    private=tmp_path/'private';events=private/'turns/t000001/events.jsonl';events.parent.mkdir(parents=True)
    image=tmp_path/'frame.jpg';Image.new('RGB',(640,480)).save(image)
    call=dict(type='item.completed',item=dict(type='function_call',name='view_image',call_id='a',arguments=json.dumps(dict(path=str(image)))))
    events.write_text(json.dumps(call)+'\n')
    usage=refresh_dev_usage(private,tmp_path,'thread')
    assert usage['dev_images_viewed']==1 and usage['dev_image_tokens']==425
    assert usage['dev_image_tokens_method']=='estimated'
    assert refresh_dev_usage(private,tmp_path,'thread')==usage
    with events.open('a') as stream:stream.write(json.dumps(dict(type='turn.completed',usage=dict(input_tokens_details=dict(image_tokens=123))))+'\n')
    usage=refresh_dev_usage(private,tmp_path,'thread')
    assert usage['dev_image_tokens_reported']==123 and usage['dev_image_tokens']==123
    assert token_usage(private)['dev_images_viewed']==1


def test_usage_rollout_fallback_and_bridge_inputs(tmp_path,monkeypatch):
    import base64
    monkeypatch.setenv('CODEX_HOME',str(tmp_path/'codex'))
    private=tmp_path/'private';private.mkdir()
    sessions=tmp_path/'codex/sessions';sessions.mkdir(parents=True)
    thread='01a1ffa5-b8f5-7f02-beee-666f32208aba'
    (sessions/f'rollout-test-{thread}.jsonl').write_text(json.dumps(dict(type='response_item',payload=dict(
        type='function_call',name='functions.view_image',call_id='a',arguments='{}')))+'\n')
    assert refresh_dev_usage(private,tmp_path,thread)['dev_images_viewed']==1
    output=io.BytesIO();Image.new('RGB',(512,512)).save(output,format='JPEG')
    url='data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()
    body=dict(input=[dict(type='function_call_output',call_id='a',output=[dict(type='input_image',image_url=url)])])
    metrics=bridge_images(body)
    assert metrics['image_inputs']==1 and metrics['image_tokens_estimated']==255
    log=private/'parcc-bridge/calls.jsonl';log.parent.mkdir()
    log.write_text(json.dumps(dict(metrics,role='dev',usage=dict(prompt_tokens_details=dict(image_tokens=99))))+'\n')
    usage=refresh_dev_usage(private,tmp_path,thread)
    assert usage['dev_images_viewed']==1 and usage['dev_image_tokens_reported']==99


def test_session_writes_image_usage(tmp_path,monkeypatch):
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import fake_session
    monkeypatch.setenv('CODEX_HOME',str(tmp_path/'codex'))
    ws=Workspace(tmp_path/'agent').prepare(dict(task_prompt='Move safely.'),CONFIG)
    Image.new('RGB',(512,512)).save(ws.ws/'scratch/frame.jpg')
    event=dict(type='item.completed',item=dict(type='function_call',name='view_image',call_id='a',
        arguments=json.dumps(dict(path='scratch/frame.jpg'))))
    session=fake_session(ws,['emit('+repr(event)+')'])
    list(session.start('Inspect frame.'))
    value=json.loads((ws.private/'turns/t000001/usage.json').read_text())
    assert value['image_usage']['dev_images_viewed']==1
    assert value['image_usage']['dev_image_tokens_estimated']==255


def test_dev_bridge_receives_vision_flag(tmp_path,monkeypatch):
    from benchmarks.attention_harness import dev_agent_session as module
    seen=[]
    def bridge(*a,**kw):seen.append(kw['vision']);return NS(base_url='http://unused')
    monkeypatch.setattr(module,'ChatBridge',bridge);monkeypatch.setattr(module,'ParccBridge',bridge)
    command=lambda *a:['codex','exec','-m','model','-c','model_reasoning_effort="high"','-C',str(tmp_path)]
    provider=NS(spec=None,secret=None,token='fake',token_env='TOKEN',vision=True)
    module.CodexAgentSession(tmp_path,tmp_path,provider=provider,command_factory=command).command(False)
    module.CodexAgentSession(tmp_path,tmp_path,model='parcc/GLM',command_factory=command).command(False)
    assert seen==[True,False]


def test_three_scene_citations_and_resume_message(tmp_path):
    from benchmarks.attention_harness.dev_agent_cross_seed import Confirm, SCENES_V3_TEXT
    from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
    from benchmarks.attention_harness.dev_agent_loop import drive
    from benchmarks.attention_harness.dev_agent_adapters import FakeProber
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor, fake_session
    from openarm365_dev_v2.tests.fakes import vision_observation
    name='frames/overview-000001.jpg'
    def result():
        return dict(status='completed',stdout='',stderr='',trace=[],state_log=[],diagnostics=[],
            initial_observation=vision_observation(),final_observation=vision_observation(),
            frames=[dict(filename=name,view='overview',index=1,sim_seconds=0.,physical_sequence=0,data=b'jpeg')])
    class Physical(Executor):
        def execute(self,*a,**kw):return dict(super().execute(*a,**kw),**result())
    class Eval:
        quota=None;usage=None
        def evaluate(self,*a,**kw):
            return dict(VERDICT,evidence_frames=[dict(scene=None,frame=name,index=1,note='Grasp.')])
        def cancel(self):pass
    def runner(config,source,directory):
        return dict(outcome='fail',status='completed',trace=[],seconds=.01,execution_result=result())
    ws=Workspace(tmp_path/'agent').prepare(dict(task_prompt='Move safely.'),CONFIG,scenes=SCENES_V3_TEXT)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',help_limit=0,budget=dict(versions=2,wall_seconds=1200))
    block=dict(extra=2,required=3,visibility='scenes-v3',candidates=[104,105],
        configs={str(seed):dict(CONFIG,seed=seed,task_prompt='Move safely.') for seed in (104,105)})
    confirm=Confirm(block,ws.private/'cross-seed',runner,ledger=ledger)
    session=fake_session(ws,["tool('submit')", "assert 'versions/v0001/scenes/scene-2/frames/' in prompt"])
    drive(ws,session,ledger,executor=Physical(),prober=FakeProber(),evaluator=Eval(),cross_seed=confirm,
        scene_prober_factory=lambda seed:FakeProber(),scene_evaluator_factory=lambda seed:(Eval(),'none'),
        own_config=dict(CONFIG,seed=101,task_prompt='Move safely.'))
    top=json.loads((ws.ws/'versions/v0001/eval.json').read_text())
    assert [row['scene'] for row in top['evidence_frames']]==[1,2,3]
    for row in top['evidence_frames']:
        assert row['exists'] and (ws.ws/row['frame']).is_file()
        scene=json.loads((ws.ws/f'versions/v0001/scenes/scene-{row["scene"]}/eval.json').read_text())
        assert scene['evidence_frames']==[row]
    assert any('versions/v0001/scenes/scene-2/frames/' in msg for msg in session.messages[1:])


def test_usage_counts_view_image_inside_codex_exec_tool(tmp_path,monkeypatch):
    # Codex 0.165 Dev (real run 11-23): view_image is called from the JS exec custom tool.
    monkeypatch.setenv('CODEX_HOME',str(tmp_path/'codex'))
    private=tmp_path/'private';events=private/'turns/t000001/events.jsonl';events.parent.mkdir(parents=True)
    image=tmp_path/'probes/p000001/images/robot0_eye_in_hand.jpg';image.parent.mkdir(parents=True);Image.new('RGB',(640,480)).save(image)
    source='image((await tools.view_image({path:"%s"})).image_url); image((await tools.view_image({path:"%s"})).image_url)'%(image,image)
    events.write_text(json.dumps(dict(type='response_item',payload=dict(type='custom_tool_call',name='exec',call_id='c1',input=source)))+'\n')
    usage=refresh_dev_usage(private,tmp_path,None)
    assert usage['dev_images_viewed']==2 and usage['dev_image_tokens']==850
