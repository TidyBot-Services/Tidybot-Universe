"""11-24: tries that failed early keep their records, are not Eval'd, and a failed Advisor answer costs no help."""
import json
from benchmarks.attention_harness.dev_agent_broker import FakeEvaluator
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import Rig, Executor


class EarlyFailure(Executor):
    """A try that stops early: optional observations, the final one without perception."""
    def __init__(self, *, initial=True):super().__init__();self.initial=initial
    def execute(self, source, directory, *, deadline):
        value=super().execute(source, directory, deadline=deadline)
        value['final_observation']={'robot':value['final_observation']['robot']}
        if not self.initial:value.update(initial_observation={},final_observation={},frames=[])
        return value


class CountingEvaluator(FakeEvaluator):
    calls=0
    def evaluate(self, execution, *, deadline):
        CountingEvaluator.calls+=1;return super().evaluate(execution, deadline=deadline)


def test_final_observation_without_perception_keeps_artifacts(tmp_path):
    r=Rig(tmp_path);r.executor=r.broker.executor=EarlyFailure()
    try:
        result=r.call('run')['result']
        assert result['outcome'].get('error')!='artifacts_unavailable' and result['artifacts']
        root=r.ws.canonical/'executions'/'e000001'
        assert 'perception' not in json.loads((root/'final_observation.json').read_text())
        assert (root/'summary.json').is_file() and (root/'frames.json').is_file()
        assert not list((r.ws.private/'step-errors').glob('*'))
    finally:r.close()


def test_try_that_never_ran_is_not_evaluated(tmp_path):
    r=Rig(tmp_path);r.executor=r.broker.executor=EarlyFailure(initial=False)
    r.broker.evaluator=CountingEvaluator();CountingEvaluator.calls=0
    try:
        response=r.submit();assert response['status']=='completed'
        verdict=response['result']['eval']
        assert verdict['status']=='not_evaluated' and verdict['error']=='try_did_not_run' and verdict['passed'] is None
        assert CountingEvaluator.calls==0 and r.ledger.snapshot()['used']['eval_runs']==0
        assert not (r.ws.canonical/'executions/e000001/initial_observation.json').exists()
        assert (r.ws.canonical/'executions/e000001/result.json').is_file()
    finally:r.close()


def test_failed_advisor_answer_charges_no_help(tmp_path):
    r=Rig(tmp_path,'agent_initiated_help')
    try:
        assert r.submit()['status']=='completed'
        r.advisor.error=True
        result=r.call('ask_help',{'question':'Why did it fail?'})['result']
        assert result['status']=='unavailable' and result['help_count']==0 and result['hint_human_seconds']==0
        assert 'no help was charged' in result['message']
        snap=r.ledger.snapshot()
        assert snap['used']['help']==0 and snap['attention']['help_count']==0 and snap['attention']['hint_human_seconds']==0
        job=next(j for j in r.ledger.jobs() if j['kind']=='help')
        assert job['state']=='settled' and job['uncharged_resources']=={'help':1}
    finally:r.close()
