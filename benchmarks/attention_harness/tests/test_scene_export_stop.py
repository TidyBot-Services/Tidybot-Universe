"""Distinguish stopped scene exports from recording deadlines in scene feedback."""
import json
import time

import pytest

from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.dev_agent_broker import Broker, Budget, FakeEvaluator
from benchmarks.attention_harness.dev_agent_cross_seed import Confirm
from benchmarks.attention_harness.dev_agent_eval import unavailable
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.tests.cross_seed_fakes import VisibleSceneRunner
from benchmarks.attention_harness.tests.test_dev_agent_d2 import ws, Executor, fake_session  # noqa: F401
from openarm365_dev_v2.tests.fakes import vision_observation


@pytest.mark.parametrize('closing,expired,error_type,message', [
    (True, False, RuntimeError, 'run_stopped_during_export'),
    (True, True, RuntimeError, 'run_stopped_during_export'),
    (False, True, TimeoutError, 'recording_export_timeout'),
])
def test_broker_scene_export_stop_and_deadline(ws, closing, expired, error_type, message):
    broker = Broker(ws, executor=Executor(), prober=FakeProber(), evaluator=FakeEvaluator(),
                    budget=Budget(), agent_mode=True)
    result = VisibleSceneRunner()({'seed': 105}, b'code', ws.private/'scene')['execution_result']
    broker.budget.deadline = time.monotonic() + (-1 if expired else 60)
    if closing:
        broker.closing.set()
    try:
        with pytest.raises(error_type, match='^' + message + '$'):
            broker._execution('scene-2', b'code', result, base='versions/v0001/scenes/scene-2/',
                              history=False, scene=True, scene_number=2)
    finally:
        broker.close()


@pytest.mark.parametrize('error,reason,advice', [
    (RuntimeError('run_stopped_during_export'),
     'The run was stopped before this scene finished recording.', 'None: the run was stopped.'),
    (TimeoutError('recording_export_timeout'),
     'Scene publication failed: TimeoutError: recording_export_timeout', 'Inspect the scene publication error.'),
])
def test_scene_export_error_publishes_unavailable_eval(ws, monkeypatch, error, reason, advice):
    ledger = AgentLedger(ws.private/'experiment.sqlite', 'cell', budget=dict(versions=1, wall_seconds=1200))
    block = dict(extra=2, required=3, visibility='full-v2', candidates=[104, 105],
                 configs={str(seed): dict(seed=seed) for seed in (104, 105)})
    confirm = Confirm(block, ws.private/'cross-seed', VisibleSceneRunner(), ledger=ledger)
    publish = ws.publish

    def fail_frame_export(path, value):
        if '/scenes/' in path and '/frames/' in path:
            raise error
        return publish(path, value)

    def scene_evaluator(seed):
        pytest.fail('A scene with a publication error must not be evaluated.')

    class VisionExecutor(Executor):
        def execute(self, *args, **kwargs):
            return dict(super().execute(*args, **kwargs),
                        initial_observation=vision_observation(), final_observation=vision_observation())

    monkeypatch.setattr(ws, 'publish', fail_frame_export)
    drive(ws, fake_session(ws, ["tool('submit')"]), ledger, executor=VisionExecutor((1,)),
          prober=FakeProber(), cross_seed=confirm, scene_evaluator_factory=scene_evaluator)

    root = ws.ws/'versions/v0001'
    scenes = json.loads((root/'scenes.json').read_text())['scenes'][1:]
    assert len(scenes) == 2
    for number, scene in enumerate(scenes, 2):
        assert scene['publish_error'] == type(error).__name__ + ': ' + str(error)
        assert scene['eval'] == 'unavailable'
        assert scene['eval_rule'] == 'none'
        assert scene['eval_reason'] == reason
        assert scene['eval_advice'] == advice
        assert json.loads((root/f'scenes/scene-{number}/eval.json').read_text()) == unavailable('v0001', reason)
