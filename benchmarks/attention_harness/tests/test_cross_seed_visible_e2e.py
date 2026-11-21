"""One offline submit through Broker, Confirm, scene Eval and policy boundary."""
import json
import re
from pathlib import Path
import shutil
import tempfile

from benchmarks.attention_harness.dev_agent_attention import Helper
from benchmarks.attention_harness.dev_agent_cross_seed import Confirm, REASON_TEXT
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.tests.cross_seed_fakes import VisibleSceneRunner
from benchmarks.attention_harness.tests.test_dev_agent_d2 import ws, Executor, fake_session  # noqa: F401
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import CONFIG
from openarm365_dev_v2.tests.fakes import vision_observation


class VisionExecutor(Executor):
    def execute(self, *args, **kwargs):
        return dict(super().execute(*args, **kwargs),
                    initial_observation=vision_observation(),final_observation=vision_observation())


class SceneEval:
    def __init__(self,quota):self.quota=quota;self.usage={'input_tokens':7,'output_tokens':2};self.usage_counted=False
    def evaluate(self, execution, *, deadline, source_prefix, eval_root, hide_seed):
        assert hide_seed and source_prefix.endswith(('scene-2/','scene-3/'))
        failed=source_prefix.endswith('scene-2/')
        return dict(status='completed',passed=not failed,
                    reason='Base route is blocked.' if failed else 'Task completed.',
                    advice='Move around the obstacle.' if failed else 'No change needed.',evidence=[])
    def cancel(self):pass


class OwnEval:
    def evaluate(self, execution, *, deadline):
        return dict(status='completed',passed=True,reason='Own scene passed.',advice='No change needed.',evidence=[])
    def cancel(self):pass


def test_visible_scenes_eval_policy_and_no_seed_leak(ws, capsys):
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',help_limit=2,budget=dict(versions=1,wall_seconds=1200))
    runner=VisibleSceneRunner()
    block=dict(extra=2,required=3,visibility='full-v2',candidates=[104,105],configs={'104':{'seed':104},'105':{'seed':105}})
    confirm=Confirm(block,ws.private/'cross-seed',runner,ledger=ledger)
    helper=Helper(ws,ledger,policy='reactive_help',config=CONFIG,agent_policy_version='agent-policy-v2',
                  ask_provider=lambda *a,**kw:dict(feedback='Use a clear base path.',usage={}))
    class Quota:
        def __init__(self):self.usages=[]
        def spent(self,usage):self.usages.append(usage)
    quota=Quota()
    session=fake_session(ws,["tool('submit')"])
    drive(ws,session,ledger,executor=VisionExecutor((1,)),prober=FakeProber(),evaluator=OwnEval(),helper=helper,
          agent_policy_version='agent-policy-v2',cross_seed=confirm,scene_evaluator_factory=lambda seed:(SceneEval(quota),'none'))
    root=ws.ws/'versions/v0001'
    for name in ('trace.json','diagnose.json','eval.json','frames.json'):
        assert (root/'scenes/scene-2'/name).is_file(),name
    scenes=json.loads((root/'scenes.json').read_text())
    message=json.loads((root/'continue.json').read_text())['message']
    responses=[json.loads(p.read_text()) for p in (ws.ws/'rpc/responses').glob('*.json')]
    submitted=next(r['result'] for r in responses if r.get('op')=='submit' and r.get('status')=='completed')
    assert submitted['scenes']==scenes and submitted['message']==message
    assert scenes['verdict']=='failed' and scenes['scenes_passed']==2
    assert scenes['scenes'][1]['reason_code']=='base_path_rejected'
    assert REASON_TEXT['base_path_rejected'] in message and 'Move around the obstacle.' in message
    assert 'scene 1) only' in message
    assert helper.state['cumulative_failed_versions']==1
    assert helper.state['retry_failures']==1
    assert len(quota.usages)==2
    private=json.loads((ws.private/'cross-seed/v0001.json').read_text())
    assert [r['eval_usage'] for r in private['runs']]==quota.usages
    assert helper.state['versions']['v0001']['decision']['action'] in ('pending_ask','request')
    assert json.loads((ws.private/'versions/v0001.json').read_text())['policy_verdict']=='failed'
    assert not any(re.search(r'"seed"\s*:\s*(104|105)\b',p.read_text(errors='ignore'))
                   for p in ws.ws.rglob('*') if p.is_file())
    assert not any(p.name in ('104','105') for p in ws.ws.rglob('*'))
    retained=Path(tempfile.mkdtemp(prefix='attentionbench-cross-seed-visible-e2e-'))/'agent'
    shutil.copytree(ws.root,retained)
    print('FAKE_E2E_WORKSPACE='+str(retained))
