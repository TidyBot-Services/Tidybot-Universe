"""Eval-only per-seed simulator success criteria (standard eval-vs-native-success v1) and the Eval/native precision metric."""
import json
import time

import pytest

from benchmarks.attention_harness import dev_native_criteria as nc
from benchmarks.attention_harness import dev_agent_cross_seed as cs
from benchmarks.attention_harness.dev_agent_diagnostics import FORBIDDEN
from benchmarks.attention_harness.dev_agent_eval import Evaluator
from benchmarks.attention_harness.tests.test_dev_agent_d4 import eval_factory, seed_record, ws  # noqa: F401
from benchmarks.attention_harness.tests.c21_fixtures import base, r4_deployment, offline_dev_identity  # noqa: F401

REAL = nc.resource()
POOL = json.loads(cs.POOL_FILE.read_bytes())


def fake_entry(task='pick_place_counter_to_sink', seed=102):
    v = dict(schema=nc.SCHEMA, task_id=task, seed=seed, text=f'# 成功条件说明：{task} / seed {seed}\n1. 物体「obj」……　[画面看不出来]\n',
             success_paths=[dict(source='RoboCasa 原生成功判定', items=[dict(text='x', visibility='hidden', auto_described=True)])],
             complete=True, initial=dict(scored_success=False))
    v['sha256'] = nc.digest(v)
    return v


@pytest.fixture
def resource(tmp_path, monkeypatch):
    entries = {f'pick_place_counter_to_sink:{s}': fake_entry(seed=s) for s in (102, 104, 105, 114, 122, 123)}
    path = tmp_path/'criteria.json'
    path.write_text(json.dumps(dict(entries=entries)))
    monkeypatch.setattr(nc, 'RESOURCE', path)
    nc._cache.clear()
    yield path
    nc._cache.clear()


def test_eval_workspace_never_gets_the_simulator_criteria(ws, resource):
    """Standard eval-vs-native-success v2 (owner 11-29): Eval sees no more than Dev, so the per-seed criteria extracted
    from the simulator's success code are refused for Eval's workspace, and neither workspace contains them."""
    execution = seed_record(ws)
    criteria = nc.eval_view(nc.load('pick_place_counter_to_sink', 102))
    ev = Evaluator(ws, command_factory=eval_factory(ws), native_criteria=criteria, prompt='base')
    result = ev.evaluate(execution, deadline=time.monotonic()+30)
    assert result.get('passed') is not True
    for path in [*ws.ws.rglob('*'), *(ws.private/'eval').rglob('*')]:
        if path.is_file():
            assert path.name not in (nc.FILE_MD, nc.FILE_JSON)
    from benchmarks.attention_harness.dev_agent_eval import build_workspace
    with pytest.raises(ValueError, match='eval_native_criteria_forbidden'):
        build_workspace(ws, execution, native_criteria=criteria, eval_root='direct')


def test_loop_gives_eval_only_what_dev_reads_and_the_unconfirmed_rule():
    from pathlib import Path
    from benchmarks.attention_harness import dev_agent_loop as loop
    source = Path(loop.__file__).read_text()
    assert 'native_criteria=criteria' not in source and 'native_criteria=scene_criteria' not in source
    assert 'eval_native_criteria_rule' not in source
    assert "success_condition=dev_condition" in source and "if manifest.get('success_condition_dev_visible') else None" in source
    assert '这一项无法确认' in loop.UNCONFIRMED_RULE and 'passed' in loop.UNCONFIRMED_RULE


def test_without_criteria_eval_workspace_is_unchanged(ws):
    execution = seed_record(ws)
    Evaluator(ws, command_factory=eval_factory(ws)).evaluate(execution, deadline=time.monotonic()+30)
    assert not (ws.private/'eval/v0001/ws'/nc.FILE_MD).exists()


def test_eval_rule_demands_item_by_item_and_conservative_hidden_checks():
    for phrase in ('one by one', '这一项从画面无法确认', 'set `passed` to false', '未能自动提取', 'do not paste the file'):
        assert phrase in nc.EVAL_RULE
    assert not FORBIDDEN.search(nc.EVAL_RULE)


def test_manifest_freeze_covers_own_seed_and_every_cross_seed_candidate(resource):
    configs = {'pick_place_counter_to_sink:102': dict(task_id='pick_place_counter_to_sink', seed=102)}
    block = dict(candidates=[104, 122], configs={'104': dict(task_id='pick_place_counter_to_sink', seed=104),
                                                 '122': dict(task_id='pick_place_counter_to_sink', seed=122)})
    frozen = nc.for_manifest(configs, block)
    assert sorted(frozen) == ['pick_place_counter_to_sink:102', 'pick_place_counter_to_sink:104', 'pick_place_counter_to_sink:122']
    assert all('initial' not in v for v in frozen.values())
    manifest = dict(native_criteria=frozen)
    assert nc.for_seed(manifest, 'pick_place_counter_to_sink', 122)['seed'] == 122
    assert nc.for_seed(manifest, 'pick_place_counter_to_sink', 999) is None and nc.for_seed({}, 'x', 1) is None


def test_tampered_entry_is_refused(resource):
    raw = json.loads(resource.read_text())
    raw['entries']['pick_place_counter_to_sink:102']['text'] += '（改过）'
    resource.write_text(json.dumps(raw)); nc._cache.clear()
    with pytest.raises(ValueError, match='digest'):
        nc.load('pick_place_counter_to_sink', 102)


def test_new_agent_v2_run_freezes_criteria_and_the_eval_rule(tmp_path, offline_dev_identity, monkeypatch, resource):
    from benchmarks.attention_harness.dev_ledger import DevV2Store
    from benchmarks.attention_harness import dev_experiment as exp
    from benchmarks.attention_harness.dev_agent_policy_freeze import validate
    from benchmarks.attention_harness.tests.test_dev_agent_configuration import SELECTION
    task = SELECTION['tasks'][0]
    entries = {f'{task}:{s}': fake_entry(task, s) for s in range(101, 111)}
    resource.write_text(json.dumps(dict(entries=entries))); nc._cache.clear()
    pool = tmp_path/'pool.json'
    pool.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA, tasks={task: dict(seeds=list(range(101, 111)))})))
    monkeypatch.setattr(cs, 'POOL_FILE', pool)
    manifest = exp.verify_manifest(exp.create(DevV2Store(tmp_path/'db'), tmp_path/'runs', dict(SELECTION, agent_policy_version='agent-policy-v2')))
    seed = manifest['cells'][0]['seed']
    keys = {f'{task}:{s}' for s in [seed, *manifest['cross_seed']['candidates']]}
    assert set(manifest['native_criteria']) == keys and manifest['eval_native_criteria_rule'] == nc.EVAL_RULE
    validate(manifest)                                   # the policy seals still hold


def test_precision_counts_eval_passes_the_simulator_also_scored():
    rows = [dict(version_id='v1', eval_verdict='pass', native_success=True),
            dict(version_id='v2', eval_verdict='pass', native_success=False),
            dict(version_id='v3', eval_verdict='fail', native_success=True),
            dict(version_id='v4', eval_verdict='unavailable', native_success=None)]
    p = nc.precision(rows)
    assert (p['eval_pass'], p['eval_pass_native_success'], p['ratio']) == (2, 1, .5)
    assert p['eval_pass_native_fail'] == ['v2'] and p['eval_fail_native_success'] == 1 and p['versions'] == 4
    assert nc.precision([])['ratio'] is None


def test_drive_records_the_precision_after_every_version(ws):
    from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
    from benchmarks.attention_harness.dev_agent_loop import drive
    from benchmarks.attention_harness.dev_agent_adapters import FakeProber
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor, fake_session
    ledger = AgentLedger(ws.private/'experiment.sqlite', 'cell')
    seen = []
    session = fake_session(ws, ["tool('submit')"])
    drive(ws, session, ledger, executor=Executor((1,)), prober=FakeProber(), eval_precision=seen.append)
    saved = json.loads((ws.private/'eval-native-precision.json').read_text())
    assert seen and seen[-1] == saved and saved['versions'] == 1 and saved['metric'] == 'eval_pass_native_success_ratio'


# ------------------------------------------------------------------ the shipped resource (built by extract_native_criteria.py)
needs_resource = pytest.mark.skipif(REAL is None, reason='native-criteria resource not built')


@needs_resource
def test_every_pool_seed_of_every_live_task_has_criteria():
    missing = [f'{t}:{s}' for t, row in POOL['tasks'].items() for s in row['seeds'] if f'{t}:{s}' not in REAL['entries']]
    assert not missing, missing
    assert set(REAL['tasks']) == set(POOL['tasks'])


@needs_resource
def test_shipped_entries_verify_and_name_this_seeds_instances():
    for key, value in REAL['entries'].items():
        task, seed = key.split(':')
        v = nc.load(task, int(seed))
        assert v['text'].startswith(f'# 成功条件说明：{task} / seed {seed}')
        for o in v['objects']:
            assert f"「{o['key']}」" in v['text'] and (o['category'] or '') in v['text']
        assert v['success_paths'] and all(g['items'] for g in v['success_paths'])
        view = json.dumps(nc.eval_view(v), ensure_ascii=False)
        assert not FORBIDDEN.search(view), (key, FORBIDDEN.search(view).group())


@needs_resource
def test_hidden_checks_are_tagged():
    """Release, contact and internal state are never presented as visible."""
    for key, v in REAL['entries'].items():
        for g in v['success_paths']:
            for item in g['items']:
                for x in ([item] if 'any_of' not in item else [y for grp in item['any_of'] for y in grp]):
                    if x.get('helper') and ('far' in x['helper'] or 'contact' in x['helper'] or 'check_obj_in_receptacle' in x['helper']):
                        assert x['visibility'] == 'hidden', (key, x['helper'])
        assert '[画面看不出来' in v['text'] or v['task_id'] in ('open_cabinet', 'open_drawer', 'turn_off_stove'), key


@needs_resource
def test_extra_seed_criteria_never_reach_the_eval_workspace(ws):
    """v2: a cross-seed candidate's simulator criteria are refused for Eval just like the own seed's."""
    criteria = nc.eval_view(nc.load('pick_place_counter_to_sink', 104))
    Evaluator(ws, command_factory=eval_factory(ws), native_criteria=criteria, prompt='base').evaluate(seed_record(ws), deadline=time.monotonic()+30)
    assert not any(p.name in (nc.FILE_MD, nc.FILE_JSON) for p in (ws.private/'eval').rglob('*'))


def test_each_scene_eval_judges_only_its_own_scene():
    # 11-30: a several-scene task gets one Eval per scene (scene 1 = the own scene); none may fail for unseen scenes.
    from pathlib import Path
    from benchmarks.attention_harness import dev_agent_loop as loop
    source = Path(loop.__file__).read_text()
    assert 'only the scene' in loop.SCENE_SCOPE_RULE and '这一项无法确认' in loop.SCENE_SCOPE_RULE
    assert "+public_rule_text+SCENE_SCOPE_RULE)" in source
    assert "+(SCENE_SCOPE_RULE if manifest.get('cross_seed') and not validation else '')" in source
