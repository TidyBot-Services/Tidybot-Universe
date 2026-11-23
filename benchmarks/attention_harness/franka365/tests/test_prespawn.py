"""Franka uses the OpenArm adoption/discard contracts, without launching a process."""
import json
import ast
import time
from types import SimpleNamespace as NS

import pytest

from benchmarks.attention_harness import dev_agent_adapters as adapters
from benchmarks.attention_harness.franka365 import owner, runner
from openarm365_dev_v2.tests import test_prespawn as shared


@pytest.fixture
def executor(tmp_path, monkeypatch):
    made, seen = [], []

    class Owner(shared.FakeOwner):
        def __init__(self, **kwargs):
            super().__init__(kwargs['config'])
            self.kw = kwargs
            made.append(self)

    def execute(self, request, prespawned=None):
        seen.append(prespawned)
        return dict(status='completed')

    monkeypatch.setattr(owner, 'FrankaOwner', Owner)
    monkeypatch.setattr(runner.FrankaRunnerV2, 'execute', execute)
    config = dict(embodiment='franka', budget_tier='dev', runner_boundary='dev_loop',
                  task_id='open_cabinet', seed=7, control_freq=20,
                  scene_ref=dict(uri='/frozen/scene-0.json', sha256='a'*64))
    ex = adapters.Executor(config, sim_python='not-a-real-python')
    try:
        yield NS(ex=ex, made=made, seen=seen, private=tmp_path/'private',
                 log=tmp_path/'private/prespawn-log.jsonl')
    finally:
        ex.discard_prespawn('test_cleanup')
        if ex.spawner is not None:ex.spawner.shutdown()


@pytest.mark.parametrize('case', [
    shared.test_executor_uses_the_prestarted_worker_for_the_predicted_execution,
    shared.test_executor_discards_on_another_execution_id,
    shared.test_close_discards_and_moves_the_folder_out,
    shared.test_marker_is_removed_on_use,
    shared.test_stale_folder_from_an_earlier_process_is_moved_out,
], ids=lambda case:case.__name__)
def test_same_adoption_and_cleanup_as_openarm(executor, case):
    case(executor)


@pytest.mark.parametrize('problem', ['worker_exited', 'config_changed', 'start_failed'])
def test_same_cold_fallback_as_openarm(executor, problem, monkeypatch):
    shared.test_executor_falls_back_to_a_cold_start(executor, problem, monkeypatch)


def test_same_cancel_during_start_as_openarm(executor, monkeypatch):
    shared.test_cancel_while_waiting_for_the_prestart_runs_nothing(executor, monkeypatch)


def test_same_validation_and_custom_runner_guard_as_openarm(executor):
    shared.test_executor_never_prestarts_for_memory_validation_or_custom_runners(
        NS(cfg=executor.ex.config), executor)


def test_franka_prefix_and_frozen_scene_config(executor):
    e = executor
    directory = e.private/'executions/e000001'
    assert e.ex.prespawn(directory, log=e.log)
    shared.wait_started(e.ex)
    pending = e.ex.pending
    assert pending['episode'].name.startswith('franka365-dev-')
    assert json.loads((pending['episode']/'config.json').read_bytes()) == e.ex.config
    assert e.made[0].kw['prespawn'] and e.made[0].kw['agent_mode']
    # Same seed is insufficient: a different frozen scene must discard the worker.
    e.ex.config = dict(e.ex.config, scene_ref=dict(uri='/frozen/scene-1.json', sha256='b'*64))
    e.ex.execute(b'pass\n', directory, deadline=time.monotonic()+600)
    assert e.seen == [None]
    assert ('stop', 'prespawn_discarded') in e.made[0].calls
    assert json.loads(e.log.read_text().splitlines()[-1])['reason'] == 'config_changed'


def test_running_executor_does_not_prespawn(executor):
    executor.ex.running = True
    assert executor.ex.prespawn(executor.private/'executions/e000001') is False
    assert executor.made == []


@pytest.mark.parametrize('embodiment', [None, 'openarm', 'franka'])
@pytest.mark.parametrize('v3', [None, False, True])
@pytest.mark.parametrize('enabled', [False, True])
def test_loop_enables_franka_scenes_without_changing_openarm(embodiment, v3, enabled):
    # Evaluate the actual drive keyword without starting the loop's socket preflight.
    from pathlib import Path
    from benchmarks.attention_harness import dev_agent_loop
    tree = ast.parse(Path(dev_agent_loop.__file__).read_text())
    call = next(node for node in ast.walk(tree) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == 'drive')
    expression = next(kw.value for kw in call.keywords if kw.arg == 'prespawn')
    actual = eval(compile(ast.Expression(expression), '<drive prespawn>', 'eval'), {}, dict(
        prespawn=enabled, config=dict(embodiment=embodiment),
        cross_seed=None if v3 is None else NS(v3=v3)))
    assert bool(actual) == (enabled and (embodiment == 'franka' or not v3))


@pytest.mark.parametrize('scene', [1, 2, 3])
def test_broker_adopts_primary_scene_or_discards_for_selected_scene(executor, tmp_path, scene):
    from benchmarks.attention_harness.dev_agent_adapters import FakeProber
    from benchmarks.attention_harness.dev_agent_broker import Broker, FakeEvaluator, SCHEMA
    from benchmarks.attention_harness.dev_agent_workspace import Workspace, atomic_write
    from benchmarks.attention_harness.tests.test_dev_agent_d1 import CONFIG, settled
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor as SceneExecutor, SOURCE
    ws = Workspace(tmp_path/'agent').prepare(dict(task_prompt='Open it.'), CONFIG)
    atomic_write(ws.ws, 'work/main.py', SOURCE)
    cross_seed = NS(v3=True, slots=lambda:dict(slots={'2':dict(seed=104),'3':dict(seed=105)}))
    ex = executor.ex
    broker = Broker(ws, executor=ex, prober=FakeProber(), evaluator=FakeEvaluator(),
                    agent_mode=True, prespawn=True, cross_seed=cross_seed,
                    scene_executor_factory=lambda seed:SceneExecutor())
    try:
        directory = ws.private/'executions/e000001'
        assert ex.prespawn(directory)
        shared.wait_started(ex)
        first = executor.made[0]
        broker.accept(dict(schema=SCHEMA,request_id='selected',op='run',
                           payload=dict(entry='work/main.py',scene=[scene])))
        response = settled(broker, 'selected')
        broker.pool.submit(lambda:None).result(timeout=5)  # Include settlement's next-worker scheduling.
        assert response['status'] == 'completed', response
        assert broker.failure is None and not broker.quarantined
        if scene == 1:
            assert executor.seen[0]['owner'] is first
            assert ('stop', 'normal_cleanup') in first.calls
        else:
            assert executor.seen == []
            assert ('stop', 'prespawn_discarded') in first.calls
            assert list((ws.private/'prespawn-discarded').iterdir())
        # Settlement warms the next primary-scene execution; close must reap it.
        assert ex.pending is not None
    finally:
        broker.close()
    assert ex.pending is None
    assert ('stop', 'prespawn_discarded') in executor.made[-1].calls
