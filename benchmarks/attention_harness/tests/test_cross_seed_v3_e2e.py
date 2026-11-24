"""Offline v3 run: visible scenes, selected practice, two formal versions."""
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

import pytest

from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.dev_agent_broker import Broker, Budget, FakeEvaluator, SCHEMA
from benchmarks.attention_harness.dev_agent_attention import Helper
from benchmarks.attention_harness.dev_agent_cross_seed import Confirm, SCENES_V3_TEXT, scenes_document, scene_message
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger, LedgerBudget
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.dev_agent_workspace import Workspace, atomic_write
from benchmarks.attention_harness.tests.cross_seed_fakes import VisibleSceneRunner
from benchmarks.attention_harness.tests.test_cross_seed_visible_e2e import VisionExecutor, OwnEval
from benchmarks.attention_harness.tests.test_dev_agent_d2 import SOURCE, fake_session
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import CONFIG


class SceneRunner(VisibleSceneRunner):
    def __call__(self,config,source,directory):
        time.sleep(.015)
        row=super().__call__(config,source,directory)
        if len(self.calls)>2 and row['outcome']=='fail':
            row['outcome']='pass';row['trace']=[]
        return row


class SlowExecutor(VisionExecutor):
    def execute(self,*args,**kwargs):
        time.sleep(.015)
        return super().execute(*args,**kwargs)


class Eval:
    count=0
    def __init__(self,seed):self.seed=seed;self.quota=None;self.usage={'input_tokens':7,'output_tokens':2}
    def evaluate(self,execution,*,deadline,source_prefix,eval_root,hide_seed):
        type(self).count+=1
        time.sleep(1.)                 # far above the execution sleeps, so a charged Eval cannot hide in the bound
        failed=self.seed==104 and execution['version_id']=='v0001'
        return dict(status='completed',passed=not failed,reason='Base route is blocked.' if failed else 'Task completed.',
                    advice='Move around the obstacle.' if failed else 'No change needed.',evidence=[])
    def cancel(self):pass


class CountingOwnEval(OwnEval):
    count=0
    def evaluate(self,*args,**kwargs):
        type(self).count+=1
        return super().evaluate(*args,**kwargs)


def test_cross_seed_v3_two_submits_and_selected_try(capsys):
    root=Path(tempfile.mkdtemp(prefix='attentionbench-cross-seed-v3-e2e-'))/'agent'
    ws=Workspace(root).prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',help_limit=2,budget=dict(versions=2,wall_seconds=1200))
    block=dict(extra=2,required=3,visibility='scenes-v3',candidates=[104,105,106,107],
               configs={str(s):dict(CONFIG,seed=s,task_prompt='Move safely.') for s in (104,105,106,107)},
               tiers={str(s):'feasible' for s in (104,105,106,107)})
    runner=SceneRunner();confirm=Confirm(block,ws.private/'cross-seed',runner,ledger=ledger)
    helper=Helper(ws,ledger,policy='retry_k_then_ask',parameters={'k':2},config=CONFIG,agent_policy_version='agent-policy-v2',
                  ask_provider=lambda *a,**kw:dict(feedback='Try another route.',usage={}))
    session=fake_session(ws,["assert all(Path(f'docs/scenes/scene-{k}/instruction.txt').is_file() and Path(f'docs/scenes/scene-{k}/initial_observation.json').is_file() for k in (1,2,3)); tool('run','--no-eval','--scene','2')",
        "tool('submit')",
        "Path('work/main.py').write_text(Path('work/main.py').read_text()+'\\n# v2')\ntool('submit')"])
    Eval.count=0;CountingOwnEval.count=0
    result=drive(ws,session,ledger,executor=SlowExecutor((1,2)),prober=FakeProber(),evaluator=CountingOwnEval(),helper=helper,
                 agent_policy_version='agent-policy-v2',cross_seed=confirm,
                 scene_prober_factory=lambda seed:FakeProber('Move safely.'),
                 scene_executor_factory=lambda seed:SlowExecutor((1,)),
                 scene_evaluator_factory=lambda seed:(Eval(seed),'none'),own_config=dict(CONFIG,seed=101,task_prompt='Move safely.'))
    for k in (1,2,3):
        assert (ws.ws/f'docs/scenes/scene-{k}/instruction.txt').is_file()
        assert (ws.ws/f'docs/scenes/scene-{k}/initial_observation.json').is_file()
    assert len(json.loads((ws.ws/'task.json').read_text())['scene_files'])==3
    from benchmarks.attention_harness.dev_agent_workspace import PERCEPTION_NOTE
    assert json.loads((ws.ws/'task.json').read_text())['perception_note']==PERCEPTION_NOTE
    slots=json.loads((ws.private/'scenes.json').read_text())
    assert [slots['slots'][str(k)]['seed'] for k in (2,3)]==[104,105]
    attempts=[json.loads(p.read_text()) for p in sorted((ws.private/'versions').glob('v*.json'))]
    assert [r['scenes_passed'] for r in attempts]==[2,3]
    for vid in ('v0001','v0002'):
        for number in (2,3):
            base=ws.ws/f'versions/{vid}/scenes/scene-{number}'
            assert json.loads((base/'result.json').read_text())['scene']==number
            assert json.loads((base/'execution.json').read_text())['scene']==number
    assert attempts[0]['scenes_verdict']=='failed' and attempts[1]['scenes_verdict']=='passed'
    assert result['reason']=='native_success' and result['first_success']['version_id']=='v0002'
    assert Eval.count==4 and CountingOwnEval.count==2
    assert helper.state['cumulative_failed_versions']==1
    practice=[json.loads(p.read_text()) for p in (ws.ws/'executions').glob('e*/result.json') if json.loads(p.read_text()).get('scene')==2]
    assert len(practice)==1
    assert .04<=ledger.snapshot()['side_seconds']<.8   # 6 executions; 4 scene Evals would add >=2 s
    for p in ws.ws.rglob('*'):
        if p.is_file():assert not re.search(rb'(?<![0-9])(?:104|105)(?![0-9])',p.read_bytes()),p
    retained=Path(tempfile.mkdtemp(prefix='attentionbench-cross-seed-v3-retained-'))/'agent'
    shutil.copytree(ws.root,retained)
    print('FAKE_E2E_WORKSPACE='+str(retained))


@pytest.mark.parametrize('extra_artifacts',['available','none','missing','empty'])
def test_multi_scene_try_registers_each_execution(tmp_path,monkeypatch,extra_artifacts):
    ws=Workspace(tmp_path/'agent').prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell')
    block=dict(visibility='scenes-v3',candidates=[104,105],
               configs={str(s):dict(CONFIG,seed=s) for s in (104,105)})
    confirm=Confirm(block,ws.private/'cross-seed',VisibleSceneRunner(),ledger=ledger)
    slots=confirm.slots()
    for slot in slots['slots'].values():slot['verified']=True
    confirm.save_slots(slots)
    helper=Helper(ws,ledger,policy='autonomous',config=CONFIG,agent_policy_version='agent-policy-v2')
    broker=Broker(ws,executor=SlowExecutor((1,)),prober=FakeProber(),evaluator=FakeEvaluator(),
                  helper=helper,budget=LedgerBudget(ledger),agent_mode=True,agent_policy_version='agent-policy-v2',
                  cross_seed=confirm,scene_executor_factory=lambda seed:SlowExecutor((1,)))
    if extra_artifacts!='available':
        execute=broker._execution
        def artifacts(eid,*args,**kwargs):
            value=execute(eid,*args,**kwargs)
            if kwargs.get('scene_number')==3:
                if extra_artifacts=='none':return None
                if extra_artifacts=='missing':value.pop('artifacts')
                else:value['artifacts']={}
            return value
        monkeypatch.setattr(broker,'_execution',artifacts)
    try:
        broker.accept(dict(schema=SCHEMA,request_id='multi',op='run',payload=dict(entry='work/main.py',scene=[1,3])))
        deadline=time.monotonic()+10
        while broker.active is not None and time.monotonic()<deadline:time.sleep(.01)
        assert broker.active is None,'broker did not settle'
        response=json.loads((ws.ws/'rpc/responses/multi.json').read_text())
        assert response['status']=='completed'
        assert len(response['execution_ids'])==2
        scenes=response['result']['scenes']
        assert [row['scene'] for row in scenes]==[1,3]
        for number,eid,row in zip((1,3),response['execution_ids'],scenes):
            assert row['execution_id']==eid and 'error' not in row
            base=ws.ws/'executions'/eid
            if number==3 and extra_artifacts!='available':
                assert row['outcome']['status']=='failed' and row['outcome']['completed'] is False
                assert eid not in helper.state['executions']
                assert not (base/'evidence.json').exists()
                continue
            assert row['outcome']==json.loads((base/'result.json').read_text())
            assert row['outcome']['scene']==number
            assert json.loads((base/'evidence.json').read_text())['execution_id']==eid
            assert eid in helper.state['executions']
            metadata=json.loads((base/'execution.json').read_text())
            assert metadata['scene']==number and metadata['artifacts']['result.json']
        assert len(helper.state['executions'])==(2 if extra_artifacts=='available' else 1)
    finally:broker.close()


def test_scene_validation_and_repeatable_practice(tmp_path):
    ws=Workspace(tmp_path/'agent').prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    block=dict(visibility='scenes-v3',candidates=[104,105],configs={str(s):dict(CONFIG,seed=s) for s in (104,105)})
    confirm=Confirm(block,ws.private/'cross-seed',lambda *a:None)
    slots=confirm.slots()
    for slot in slots['slots'].values():slot['verified']=True
    confirm.save_slots(slots)
    broker=Broker(ws,executor=SlowExecutor((1,)),prober=FakeProber(),evaluator=FakeEvaluator(),agent_mode=True,
                  budget=Budget(),cross_seed=confirm,scene_prober_factory=lambda seed:FakeProber(),
                  scene_executor_factory=lambda seed:SlowExecutor((1,)))
    def request(rid,op,payload):return dict(schema=SCHEMA,request_id=rid,op=op,payload=payload)
    try:
        bad=broker.accept(request('bad','run',dict(entry='work/main.py',scene=[2,4])))
        assert bad['error']=='invalid_request' and broker.budget.counts['executions']==0
        bad_probe=broker.accept(request('badprobe','observe',dict(scene=[2])))
        assert bad_probe['error']=='invalid_request' and broker.budget.counts['probes']==0
        response=broker.accept(request('good','run',dict(entry='work/main.py',scene=[1,2,3])))
        while broker.active is not None:time.sleep(.01)
        response=json.loads((ws.ws/'rpc/responses/good.json').read_text())
        assert response['status']=='completed' and len(response['execution_ids'])==3
        assert broker.budget.counts['executions']==3
        assert len((ws.ws/'history/executions.jsonl').read_text().splitlines())==3
        for number,eid in enumerate(response['execution_ids'],1):
            assert json.loads((ws.ws/'executions'/eid/'result.json').read_text())['scene']==number
            assert json.loads((ws.ws/'executions'/eid/'execution.json').read_text())['scene']==number
    finally:broker.close()


def test_reset_and_mid_run_environment_redraws(tmp_path):
    ws=Workspace(tmp_path/'agent').prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    block=dict(visibility='scenes-v3',candidates=[104,105,106,107],
               configs={str(s):dict(CONFIG,seed=s,task_prompt=f'Move object {s}.') for s in (104,105,106,107)})
    # The initial reset on 104 fails; slot 2 takes spare 106.
    class Reset(FakeProber):
        def __init__(self,seed):super().__init__('Move safely.');self.seed=seed
        def probe(self,op,payload,*,deadline):
            if self.seed==104:raise RuntimeError('simulator reset failed')
            return super().probe(op,payload,deadline=deadline)
    calls=[]
    def run_one(config,source,directory):
        calls.append(config['seed'])
        if config['seed']==106:return dict(outcome='env_error',status='condition_invalid',trace=[],error='scene_contract_mismatch')
        return dict(outcome='pass',status='completed',trace=[])
    confirm=Confirm(block,ws.private/'cross-seed',run_one)
    confirm.bootstrap_scenes(ws,dict(CONFIG,seed=101,task_prompt='Move safely.'),FakeProber(),lambda seed:Reset(seed))
    assert confirm.slots()['slots']['2']['seed']==106
    assert confirm.slots()['slots']['2']['replaced']==1
    assert confirm.slots()['slots']['3']['seed']==105
    result=confirm.confirm_v3('v0001',b'code',on_replace=lambda number,seed:confirm.refresh_slot(ws,number,lambda s:Reset(s)))
    assert calls==[106,105] and result['runs'][0]['outcome']=='env_error'
    assert result['replaced']==[2] and confirm.slots()['slots']['2']['seed']==107
    assert confirm.slots()['slots']['2']['replaced']==2
    assert (ws.ws/'docs/scenes/scene-2/initial_observation.json').is_file()
    assert 'Scene 2 was replaced by a new scene' in scene_message(scenes_document(result,{},'e000001',own_native='failed',v3=True),v3=True)


def test_own_scene_failure_still_evaluates_other_scenes(tmp_path):
    ws=Workspace(tmp_path/'agent').prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    atomic_write(ws.ws,'work/main.py',SOURCE)
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',budget=dict(versions=1,wall_seconds=1200))
    block=dict(visibility='scenes-v3',candidates=[104,105],
               configs={str(s):dict(CONFIG,seed=s,task_prompt='Move safely.') for s in (104,105)})
    runner=VisibleSceneRunner()
    def passing(config,source,directory):
        time.sleep(.015)
        row=runner(config,source,directory)
        return dict(row,outcome='pass',trace=[])
    confirm=Confirm(block,ws.private/'cross-seed',passing,ledger=ledger)
    Eval.count=0;CountingOwnEval.count=0
    result=drive(ws,fake_session(ws,["tool('submit')"]),ledger,executor=SlowExecutor(()),prober=FakeProber(),
                 evaluator=CountingOwnEval(),cross_seed=confirm,
                 scene_prober_factory=lambda seed:FakeProber(),
                 scene_executor_factory=lambda seed:SlowExecutor((1,)),
                 scene_evaluator_factory=lambda seed:(Eval(seed),'none'),own_config=dict(CONFIG,seed=101,task_prompt='Move safely.'))
    row=json.loads((ws.private/'versions/v0001.json').read_text())
    scenes=json.loads((ws.ws/'versions/v0001/scenes.json').read_text())
    assert row['native_success'] is False and row['scenes_passed']==2 and row['scenes_verdict']=='failed'
    assert scenes['scenes'][0]['native']=='failed' and scenes['scenes'][0]['files'].startswith('executions/')
    assert 'Scene 1: failed' in json.loads((ws.ws/'versions/v0001/continue.json').read_text())['message']
    assert CountingOwnEval.count==1 and Eval.count==2
    assert .04<=ledger.snapshot()['side_seconds']<.8   # 3 executions; 2 scene Evals would add >=1 s
    assert not (ws.private/'first-success.json').exists() and result['reason']!='native_success'


def test_remote_scene_executions_overlap_but_publication_stays_in_scene_order(tmp_path):
    import threading
    for parallel in (False,True):
        active=[];overlap=[];published=[];gate=threading.Barrier(2);lock=threading.Lock()
        block=dict(visibility='scenes-v3',candidates=[104,105],configs={str(s):dict(seed=s) for s in (104,105)})
        def run_one(config,source,directory):
            seed=config['seed']
            with lock:active.append(seed);overlap.append(len(active))
            if parallel:gate.wait(5)
            time.sleep(.04 if seed==104 else .01)  # Scene 3 finishes first on Remote.
            with lock:active.remove(seed)
            return dict(outcome='fail',status='completed',trace=[])
        confirm=Confirm(block,tmp_path/str(parallel),run_one)
        slots=confirm.slots()
        for slot in slots['slots'].values():slot['verified']=True
        confirm.save_slots(slots)
        result=confirm.confirm_v3('v1',b'code',parallel=parallel,on_scene=lambda vid,number,*args:published.append(number))
        assert max(overlap)==(2 if parallel else 1)
        assert published==[2,3] and [r['seed'] for r in result['runs']]==[104,105]
        assert all(r['reason']=='The task was not completed in this scene.' for r in result['runs'])


def test_remote_thread_exceptions_redraw_in_scene_order(tmp_path):
    replaced=[]
    block=dict(visibility='scenes-v3',candidates=[104,105,106,107],configs={str(s):dict(seed=s) for s in (104,105,106,107)})
    def run_one(*args):raise RuntimeError('reset failed')
    confirm=Confirm(block,tmp_path,run_one)
    slots=confirm.slots()
    for slot in slots['slots'].values():slot['verified']=True
    confirm.save_slots(slots)
    result=confirm.confirm_v3('v1',b'code',parallel=True,on_replace=lambda number,seed:replaced.append((number,seed)) or True)
    assert replaced==[(2,106),(3,107)] and result['replaced']==[2,3]
    assert all(r['outcome']=='env_error' and r['error']=='RuntimeError: reset failed' for r in result['runs'])


def test_environment_error_without_spare_is_reverified_next_version(tmp_path):
    # 11-24: one env_error with no spare seed left slot 2 unverified forever (scene_unverified on every later version).
    ws=Workspace(tmp_path/'agent').prepare({'task_prompt':'Move safely.'},CONFIG,scenes=SCENES_V3_TEXT)
    block=dict(visibility='scenes-v3',candidates=[104,105],configs={str(s):dict(CONFIG,seed=s,task_prompt='Move safely.') for s in (104,105)})
    calls=[];flaky=[True]
    def run_one(config,source,directory):
        calls.append(config['seed'])
        if config['seed']==104 and flaky.pop() if flaky else False:
            return dict(outcome='env_error',status='exception',trace=[],error='RuntimeError: simulator crashed')
        return dict(outcome='pass',status='completed',trace=[])
    confirm=Confirm(block,ws.private/'cross-seed',run_one)
    confirm.bootstrap_scenes(ws,dict(CONFIG,seed=101,task_prompt='Move safely.'),FakeProber(),lambda seed:FakeProber('Move safely.'))
    refresh=lambda number,seed:confirm.refresh_slot(ws,number,lambda s:FakeProber('Move safely.'))
    first=confirm.confirm_v3('v0001',b'code',on_replace=refresh)
    assert first['runs'][0]['outcome']=='env_error' and confirm.slots()['slots']['2']['verified'] is False
    second=confirm.confirm_v3('v0002',b'code',on_replace=refresh)
    assert second['reverified']==[2] and calls==[104,105,104,105]
    assert [r['outcome'] for r in second['runs']]==['pass','pass'] and second['state']=='solved'
    # Bounded: a slot that keeps failing stops being re-checked after REVERIFY_LIMIT attempts.
    from benchmarks.attention_harness.dev_agent_cross_seed import REVERIFY_LIMIT
    slots=confirm.slots();slots['slots']['2'].update(verified=False,reverify_attempts=REVERIFY_LIMIT);confirm.save_slots(slots)
    third=confirm.confirm_v3('v0003',b'code',on_replace=refresh)
    assert 'reverified' not in third and third['runs'][0]['error']=='scene_unverified'
