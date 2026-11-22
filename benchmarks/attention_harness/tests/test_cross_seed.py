"""Cross-seed confirmation (11-20): draw, 3/3 rule, redraws, hidden details, and no budget charge."""
import json
import hashlib
import random
import re
import pytest
from benchmarks.attention_harness import dev_agent_cross_seed as cs
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.tests.test_dev_agent_d2 import ws,Executor,fake_session  # noqa: F401
from benchmarks.attention_harness.tests.c21_fixtures import base, r4_deployment, offline_dev_identity  # noqa: F401

TASK = 'pick_place_counter_to_sink'


def write_pool(tmp_path, seeds, task=TASK):
    path = tmp_path / 'pool.json'
    path.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA, tasks={task: dict(seeds=seeds)})))
    return path


def block(seeds=(104, 105, 106, 107), required=3):
    return dict(extra=2, required=required, visibility='full-v2', pool_sha256='x', candidates=list(seeds), configs={str(s): dict(seed=s) for s in seeds})


def scripted(outcomes):
    """run_one that answers per seed: 'pass' | 'fail' | 'env'."""
    calls = []
    def run_one(config, source, directory):
        calls.append((config['seed'], source))
        out = outcomes[config['seed']]
        if out == 'env':
            return dict(outcome='env_error', status='condition_invalid', trace=[], error='scene_contract_mismatch')
        trace = [dict(sequence=0, operation='get_observation', status='completed', error=None),
                 dict(sequence=1, operation='move_to_pose', status='failed', error='IK failed at 0.42 -1.92')]
        return dict(outcome=out, status='completed', trace=[] if out == 'pass' else trace)
    run_one.calls = calls
    return run_one


def test_pool_draw_is_random_but_reproducible_and_excludes_dev_seed(tmp_path):
    pool, digest = cs.load_pool(write_pool(tmp_path, list(range(101, 111))))
    a = cs.draw(pool, TASK, 101, 'k1')
    assert a == cs.draw(pool, TASK, 101, 'k1') and 101 not in a and len(a) == 4 and len(set(a)) == 4
    assert any(cs.draw(pool, TASK, 101, f'k{i}') != a for i in range(2, 8))


def test_small_pool_or_unknown_task_means_single_seed(tmp_path):
    pool, _ = cs.load_pool(write_pool(tmp_path, [101, 102]))
    assert cs.draw(pool, TASK, 101, 'k') is None and cs.draw(pool, 'other', 101, 'k') is None


def test_held_out_seed_cannot_enter_a_pool(tmp_path):
    with pytest.raises(ValueError, match='outside_dev_range'):
        cs.load_pool(write_pool(tmp_path, [101, 102, 1001]))


def tier_pool(tmp_path, *, feasible, pending, seeds=None, **other):
    row=dict(seeds=seeds if seeds is not None else feasible+pending, feasible=feasible, pending=pending,
             infeasible=[], **other)
    path=tmp_path/'pool.json'
    path.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA,screen={'standard':'standards/seed-screening.md v1.3',
                  'base_path_checked':'straight route'},tasks={TASK:row})))
    return path


def test_tiered_draw_orders_feasible_before_pending_and_redraws(tmp_path):
    path=tier_pool(tmp_path,feasible=[101,102,103,104],pending=[105,106,107,108],endpoint_ik_ok=[102,107])
    pool,_=cs.load_pool(path)
    candidates=cs.draw(pool,TASK,101,'k')
    assert set(candidates[:3])=={102,103,104} and candidates[3] in {105,106,107,108}
    assert candidates==cs.draw(pool,TASK,101,'k')
    configs={f'{TASK}:101':dict(seed=101)}
    frozen=cs.build_block(configs,TASK,101,'k',pool_path=path)
    assert frozen['tier_source']=='pool' and frozen['endpoint_ik_ok']==[102,107]
    assert frozen['tier_source_detail']=={'standard':'standards/seed-screening.md v1.3','base_path_checked':'straight route'}
    assert [frozen['tiers'][str(s)] for s in candidates]==['feasible']*3+['pending']


def test_tiered_fallback_and_pending_only_run_label(tmp_path):
    path=tier_pool(tmp_path,feasible=[101,102],pending=[103,104,105,106])
    pool,_=cs.load_pool(path)
    candidates=cs.draw(pool,TASK,101,'k')
    assert candidates[0]==102 and set(candidates[1:])<=set([103,104,105,106])
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'k',pool_path=path)
    run=scripted({s:'pass' for s in candidates})
    result=cs.Confirm(frozen,tmp_path,run).confirm('v0001',b'code')
    assert result['pending_seed_drawn'] and not result['tiers_unknown']
    assert 'pending_seed_drawn' not in cs.public_summary(result)          # Dev-visible: no tier
    assert not {'tiers','tier_source','tier_source_detail','endpoint_ik_ok'} & cs.public_summary(result).keys()
    all_pending=tier_pool(tmp_path,feasible=[],pending=[101,102,103,104,105])
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'pending',pool_path=all_pending)
    result=cs.Confirm(frozen,tmp_path,scripted({s:'pass' for s in frozen['candidates']})).confirm('v0002',b'code')
    assert result['pending_seed_drawn'] and [r['tier'] for r in result['runs']]==['pending','pending']


def test_pending_environment_error_does_not_mark_drawn(tmp_path):
    path=tier_pool(tmp_path,feasible=[],pending=[101,102,103,104,105])
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'k',pool_path=path)
    outcomes={s:'env' for s in frozen['candidates']}
    result=cs.Confirm(frozen,tmp_path,scripted(outcomes)).confirm('v0001',b'code')
    assert not result['pending_seed_drawn']


def test_redraw_uses_remaining_feasible_before_pending(tmp_path):
    path=tier_pool(tmp_path,feasible=[101,102,103,104,105],pending=[106,107])
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'k',pool_path=path)
    candidates=frozen['candidates']
    assert all(frozen['tiers'][str(s)]=='feasible' for s in candidates)
    outcomes={s:('env' if s==candidates[0] else 'pass') for s in candidates}
    result=cs.Confirm(frozen,tmp_path,scripted(outcomes)).confirm('v0001',b'code')
    assert [r['seed'] for r in result['runs']]==candidates[1:3]
    assert not result['pending_seed_drawn']


def test_untiered_draw_keeps_exact_old_shuffle_and_is_labelled(tmp_path):
    seeds=list(range(101,111))
    path=write_pool(tmp_path,seeds)
    pool,_=cs.load_pool(path)
    expected=[s for s in seeds if s!=101]
    rng=random.Random(hashlib.sha256(f'cross-seed|k|{TASK}|101'.encode()).digest())
    rng.shuffle(expected)
    assert cs.draw(pool,TASK,101,'k')==expected[:4]
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'k',pool_path=path)
    assert frozen['tier_source']=='untiered' and set(frozen['tiers'].values())=={'unknown'}
    result=cs.Confirm(frozen,tmp_path,scripted({s:'pass' for s in frozen['candidates']})).confirm('v0001',b'code')
    assert result['tiers_unknown'] and not result['pending_seed_drawn']
    assert 'tiers_unknown' not in cs.public_summary(result)


@pytest.mark.parametrize('task,rejected,old_untiered,old_tiered', [
    ('kettle_boiling', [103], [105,108,110,101], [104,101,106,103]),
    ('open_cabinet', [101,103], [104,105,108,101], [103,104,101,106]),
])
@pytest.mark.parametrize('tiered', [False, True])
def test_r5_filters_before_shuffle_and_non_r5_draw_is_unchanged(
        tmp_path, task, rejected, old_untiered, old_tiered, tiered):
    from curobo_v2.fixture_interaction import PROFILE
    seeds = list(range(110,100,-1))
    path = write_pool(tmp_path, seeds, task)
    if tiered:
        row = dict(seeds=seeds, feasible=[101,103,104,106],
                   pending=[s for s in seeds if s not in (101,103,104,106)], infeasible=[])
        path.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA, tasks={task: row})))
    pool, _ = cs.load_pool(path)
    primary = dict(task_id=task, seed=102, global_random_seed=102)
    plain = cs.build_block({f'{task}:102': primary}, task, 102, 'r5-filter', pool_path=path)
    assert plain['candidates'] == (old_tiered if tiered else old_untiered)
    assert 'r5_rejected' not in plain
    primary = dict(primary, scene_reset_seed=102, execution_settings=dict(profile=PROFILE))
    frozen = cs.build_block({f'{task}:102': primary}, task, 102, 'r5-filter', pool_path=path)
    assert frozen['r5_rejected'] == rejected
    assert set(frozen) == set(plain) | {'r5_rejected'}
    assert not set(rejected) & (set(frozen['candidates']) | set(map(int, frozen['configs'])))
    # Filter each ordered tier before consuming the shuffle RNG, including spares.
    rng = random.Random(hashlib.sha256(f'cross-seed|r5-filter|{task}|102'.encode()).digest())
    row = pool['tasks'][task]
    groups = [row['feasible'], row['pending']] if tiered else [row['seeds']]
    expected = []
    for group in groups:
        allowed = [s for s in group if s != 102 and s not in rejected]
        rng.shuffle(allowed)
        expected.extend(allowed)
    assert frozen['candidates'] == expected[:cs.EXTRA + cs.REDRAWS]


@pytest.mark.parametrize('tiered', [False, True])
def test_r5_filter_leaves_too_few_seeds(tmp_path, tiered):
    from curobo_v2.fixture_interaction import PROFILE
    task = 'open_cabinet'
    path = write_pool(tmp_path, [101,102,103,104], task)
    if tiered:
        path.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA, tasks={task: dict(
            seeds=[101,102,103,104], feasible=[101,104], pending=[102,103], infeasible=[])})))
    primary = dict(task_id=task, seed=102, execution_settings=dict(profile=PROFILE))
    assert cs.build_block({f'{task}:102': primary}, task, 102, 'small', pool_path=path) is None


def test_r5_block_records_empty_rejected_list(tmp_path):
    from curobo_v2.fixture_interaction import PROFILE
    task = 'kettle_boiling'
    path = write_pool(tmp_path, [102,104,105], task)
    primary = dict(task_id=task, seed=102, execution_settings=dict(profile=PROFILE))
    frozen = cs.build_block({f'{task}:102': primary}, task, 102, 'valid', pool_path=path)
    assert frozen['r5_rejected'] == [] and set(frozen['candidates']) == {104,105}


def test_drive_persists_tier_flags_for_cell_projection(ws, tmp_path):
    path=tier_pool(tmp_path,feasible=[],pending=[101,104,105,106,107])
    frozen=cs.build_block({f'{TASK}:101':dict(seed=101)},TASK,101,'k',pool_path=path)
    frozen['visibility']='full-v2'  # Exercise a frozen pre-v3 run.
    confirm=cs.Confirm(frozen,ws.private/'cross-seed',scripted({s:'pass' for s in frozen['candidates']}))
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',budget=dict(versions=1,wall_seconds=1200))
    marks=[]
    result=drive(ws,fake_session(ws,["tool('submit')"]),ledger,executor=Executor((1,)),prober=FakeProber(),
                 cross_seed=confirm,tier_marks=marks.append)
    assert marks==[dict(pending_seed_drawn=True,tiers_unknown=False)]
    assert result['pending_seed_drawn'] and not result['tiers_unknown']
    assert 'tier' not in json.loads((ws.ws/'versions/v0001/scenes.json').read_text())['scenes'][1]
    published=(ws.ws/'versions/v0001/cross_seed.json').read_text()
    assert 'pending' not in published and 'tier' not in published and 'feasible' not in published


@pytest.mark.parametrize('row',[
    dict(seeds=[101,102],feasible=[101],pending=[],infeasible=[]),
    dict(seeds=[101,102],feasible=[101,102],pending=[102],infeasible=[]),
    dict(seeds=[101,102],feasible=[101],pending=[102],infeasible=[102]),
    dict(seeds=[101,102],feasible=[101],pending=[1001],infeasible=[]),
    dict(seeds=[101,102],feasible=[101],pending=[102],infeasible=[],unregistered=[102]),
    dict(seeds=[101,102],feasible=[101],pending=[102],infeasible=[],endpoint_ik_ok=[103]),
])
def test_bad_tiers_raise(tmp_path,row):
    path=tmp_path/'pool.json'
    path.write_text(json.dumps(dict(schema=cs.POOL_SCHEMA,tasks={TASK:row})))
    with pytest.raises(ValueError,match='cross_seed_pool_tiers: '+TASK):cs.load_pool(path)


def test_three_of_three_solves_and_only_two_extra_runs_happen(tmp_path):
    run = scripted({104: 'pass', 105: 'pass', 106: 'fail', 107: 'fail'})
    result = cs.Confirm(block(), tmp_path, run).confirm('v0001', b'code')
    assert result['state'] == 'solved' and [r['seed'] for r in result['runs']] == [104, 105]
    assert [c[1] for c in run.calls] == [b'code', b'code']              # the same policy bytes


def test_a_failure_does_not_solve_and_feedback_hides_seed_number(tmp_path):
    result = cs.Confirm(block(), tmp_path, scripted({104: 'pass', 105: 'fail', 106: 'pass', 107: 'pass'})).confirm('v0001', b'c')
    assert result['state'] == 'failed' and result['failed'] == 1
    scenes=cs.scenes_document(result,dict(passed=True),'e000001')
    text = cs.scene_message(scenes) + json.dumps(cs.public_summary(dict(result,scenes=scenes)))
    assert 'step 2 (move_to_pose)' in text and 'IK failed' in text
    assert not re.search(r'"seed"\s*:|10[4-7]', text)


def test_environment_errors_redraw_twice_then_count_as_unverified(tmp_path):
    run = scripted({104: 'env', 105: 'env', 106: 'env', 107: 'pass'})
    result = cs.Confirm(block(), tmp_path, run).confirm('v0001', b'c')
    assert result['state'] == 'unverified' and result['redraws'] == 3 and len(run.calls) == 3
    assert 'run is marked unverified' in cs.scene_message(cs.scenes_document(result,dict(passed=True),'e000001'))
    one = cs.Confirm(block(), tmp_path, scripted({104: 'env', 105: 'pass', 106: 'pass', 107: 'pass'})).confirm('v0002', b'c')
    assert one['state'] == 'solved' and [r['seed'] for r in one['runs']] == [105, 106]


def test_exception_in_a_run_is_environment_not_code(tmp_path):
    def boom(config, source, directory):
        raise RuntimeError('simulator crashed')
    result = cs.Confirm(block(), tmp_path, boom).confirm('v0001', b'c')
    assert result['state'] == 'unverified' and result['env_errors'][0]['error'].startswith('RuntimeError')


def test_ledger_side_work_is_not_wall_time_or_idle_time(tmp_path):
    now = [1000.]
    ledger = AgentLedger(tmp_path / 'db', 'cell', clock=lambda: now[0])
    ledger.resume()
    jid = 'setup:1'
    ledger.reserve(jid, 'setup', {}); ledger.claim(jid); ledger.settle(jid, {})
    before = ledger.snapshot()
    ledger.side_begin(); now[0] += 3000
    assert ledger.snapshot()['wall_remaining'] == before['wall_remaining']
    ledger.side_end(); now[0] += 10
    after = ledger.snapshot()
    assert before['wall_remaining'] - after['wall_remaining'] == 10 and after['used'] == before['used']


def test_drive_runs_extras_before_ending_and_continues_on_failure(ws, tmp_path):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    seq = iter(['pass', 'fail', 'pass', 'pass'])                          # v1: 1 of 2 fails; v2: both pass
    base = scripted({s: 'pass' for s in (104, 105, 106, 107)})
    def run(config, source, directory):
        out = next(seq)
        return dict(base(config, source, directory), **({} if out == 'pass' else dict(outcome='fail', trace=base.calls and scripted({config['seed']: 'fail'})(config, source, directory)['trace'])))
    confirm = cs.Confirm(block(), ws.private / 'cross-seed', run, ledger=ledger)   # 3/3 rule
    session = fake_session(ws, ["tool('submit')", "Path('work/main.py').write_text(Path('work/main.py').read_text()+'\\n# v2')\ntool('submit')"])
    result = drive(ws, session, ledger, executor=Executor((1, 2)), prober=FakeProber(), cross_seed=confirm)
    row1 = json.loads((ws.private / 'versions/v0001.json').read_text())
    assert row1['native_success'] is True and row1['cross_seed']['state'] == 'failed'
    msg = json.loads((ws.ws / 'versions/v0001/continue.json').read_text())['message']
    assert 'passed on 2 of 3 scenes' in msg and 'step 2' in msg and 'scene 1) only' in msg and not re.search(r'10[4-7]', msg)
    assert result['reason'] == 'native_success'                         # only the second version is 3/3
    row2 = json.loads((ws.private / 'versions/v0002.json').read_text())
    dev_visible = ''.join(p.read_text() for p in ws.ws.rglob('cross_seed.json'))
    assert not re.search(r'"seed"\s*:|10[4-7]|"tiers"\s*:|"tier_source"\s*:', dev_visible)
    assert not (ws.ws / 'cross-seed').exists()
    full = json.loads((ws.private / 'cross-seed/v0001.json').read_text())
    assert [r['seed'] for r in full['runs']] == [104, 105]              # kept privately for the page
    assert row2['cross_seed']['state'] == 'solved'
    used = ledger.snapshot()['used']
    assert used['formal_versions'] == 2 and used['moving_executions'] == 2   # extras were never charged


def test_new_agent_v2_run_freezes_candidates_and_default_is_on(tmp_path, offline_dev_identity, monkeypatch):
    from benchmarks.attention_harness.dev_ledger import DevV2Store
    from benchmarks.attention_harness import dev_experiment as exp
    from benchmarks.attention_harness import dev_agent_success as success
    from benchmarks.attention_harness.dev_agent_policy_freeze import validate
    from benchmarks.attention_harness.tests.test_dev_agent_configuration import SELECTION
    pool = write_pool(tmp_path, list(range(101, 111)), task=SELECTION['tasks'][0])
    monkeypatch.setattr(cs, 'POOL_FILE', pool)
    original=success.for_configs;seen=[]
    def freeze_conditions(configs):
        seen.append(set(configs))
        return original(configs)
    monkeypatch.setattr(success,'for_configs',freeze_conditions)
    selection = dict(SELECTION, agent_policy_version='agent-policy-v2')
    manifest = exp.verify_manifest(exp.create(DevV2Store(tmp_path / 'db'), tmp_path / 'runs', selection))
    block = manifest['cross_seed']
    seed = manifest['cells'][0]['seed']
    assert len(block['candidates']) == 4 and seed not in block['candidates'] and set(map(int, block['configs'])) == set(block['candidates'])
    assert {f"{manifest['cells'][0]['task_id']}:{s}" for s in block['candidates']} <= seen[0]
    for s, config in block['configs'].items():
        assert config['seed'] == int(s) == config['global_random_seed'] and config['task_id'] == manifest['cells'][0]['task_id']
    validate(manifest)
    tampered = json.loads(json.dumps(manifest)); tampered['cross_seed']['candidates'] = [101, 102, 103, 104]
    with pytest.raises(ValueError, match='cross_seed_drift'):
        validate(tampered)
    off = exp.verify_manifest(exp.create(DevV2Store(tmp_path / 'db2'), tmp_path / 'runs2', dict(selection, cross_seed=None)))
    assert 'cross_seed' not in off
    with pytest.raises(ValueError, match='cross_seed must be'):
        exp.create(DevV2Store(tmp_path / 'db3'), tmp_path / 'runs3', dict(selection, cross_seed={'extra': 5}))


@pytest.mark.parametrize('task,rejected', [('kettle_boiling', [103]), ('open_cabinet', [101,103])])
def test_new_r5_agent_v2_run_freezes_cross_seed_criteria_and_conditions(tmp_path, offline_dev_identity, task, rejected):
    from benchmarks.attention_harness.dev_ledger import DevV2Store
    from benchmarks.attention_harness import dev_experiment as exp, dev_fixture_success as success
    from benchmarks.attention_harness.dev_agent_policy_freeze import validate
    from benchmarks.attention_harness.tests.test_dev_agent_configuration import SELECTION
    from curobo_v2.fixture_interaction import PROFILE, config_enabled
    selection = dict(SELECTION, tasks=[task], seeds=[102], rules_profile=PROFILE,
                     mode='interactive', budget_tier='dev', agent_policy_version='agent-policy-v2')
    manifest = exp.verify_manifest(exp.create(DevV2Store(tmp_path/'db'), tmp_path/'runs', selection))
    frozen = manifest['cross_seed']
    assert frozen['visibility'] == 'scenes-v3' and len(frozen['candidates']) == cs.EXTRA + cs.REDRAWS
    assert frozen['r5_rejected'] == rejected
    assert not set(rejected + [102]) & set(frozen['candidates'])
    assert set(map(int, frozen['configs'])) == set(frozen['candidates'])
    keys = {f'{task}:{seed}' for seed in [102, *frozen['candidates']]}
    assert set(manifest['native_criteria']) == keys
    assert set(manifest['success_conditions']) == keys
    for seed, config in frozen['configs'].items():
        assert config_enabled(config) and config['task_id'] == task
        assert config['seed'] == config['global_random_seed'] == config['scene_reset_seed'] == int(seed)
        key = f'{task}:{seed}'
        assert manifest['native_criteria'][key]['seed'] == int(seed)
        assert manifest['success_conditions'][key] == success.load(task, int(seed))
    validate(manifest)


def test_test_phase_threshold_one_solves_but_still_records_and_tells_dev_nothing(tmp_path):
    result = cs.Confirm(block(required=1), tmp_path, scripted({104: 'fail', 105: 'fail', 106: 'pass', 107: 'pass'})).confirm('v0001', b'c')
    assert result['state'] == 'solved' and result['failed'] == 2 and result['passed'] == 0 and result['required'] == 1
    assert len(result['runs']) == 2                                   # the extras still ran, for information
    assert cs.public_summary(result)['required'] == 1 and 'failures' not in cs.public_summary(result)


def test_threshold_two_needs_one_extra_pass(tmp_path):
    two = lambda out: cs.Confirm(block(required=2), tmp_path, scripted(out)).confirm('v0001', b'c')
    assert two({104: 'fail', 105: 'pass', 106: 'x', 107: 'x'})['state'] == 'solved'
    assert two({104: 'fail', 105: 'fail', 106: 'x', 107: 'x'})['state'] == 'failed'


def test_runs_frozen_before_the_threshold_keep_three_of_three(tmp_path):
    old = block(); del old['required']
    assert cs.Confirm(old, tmp_path, scripted({104: 'pass', 105: 'fail', 106: 'x', 107: 'x'})).confirm('v0001', b'c')['state'] == 'failed'


def test_new_run_freezes_the_threshold(tmp_path):
    from benchmarks.attention_harness import dev_agent_cross_seed as m
    pool, _ = m.load_pool(write_pool(tmp_path, list(range(101, 111))))
    cfgs = {f'{TASK}:101': dict(seed=101, global_random_seed=101)}
    path = write_pool(tmp_path, list(range(101, 111)))
    assert m.build_block(cfgs, TASK, 101, 'k', pool_path=path)['required'] == m.REQUIRED == 3


def test_task_json_names_the_extra_scenes_only_for_runs_that_have_them(tmp_path):
    import json
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG
    with_block, without = dict(cross_seed=block()), {}
    assert cs.scenes_for(with_block) == cs.SCENES_TEXT and cs.scenes_for(without) is None
    assert cs.scenes_for(with_block, validation=True) is None            # validation runs never run extras
    for name, manifest in (('with', with_block), ('without', without)):
        ws = Workspace(tmp_path / name).prepare({'task_prompt': 'Move safely.'}, CONFIG, scenes=cs.scenes_for(manifest))
        task = json.loads((ws.canonical / 'task.json').read_text())
        assert task['task_prompt'] == 'Move safely.'
        assert (task.get('scenes') == cs.SCENES_TEXT) is (name == 'with') and ('scenes' in task) is (name == 'with')
        assert 'seed' not in json.dumps(task).lower().replace('scenes', '')
    from benchmarks.attention_harness.dev_agent_diagnostics import safe_text
    assert '2 other scenes' in cs.SCENES_TEXT and 'versions/<version_id>/scenes/' in cs.SCENES_TEXT


def test_task_json_says_targets_may_be_out_of_view_for_every_agent_run(tmp_path):
    """standards/advisor-hints.md v1 (11-22 user): the note is in task.json with or without extra scenes."""
    import json
    from benchmarks.attention_harness.dev_agent_workspace import Workspace, PERCEPTION_NOTE
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG
    assert "outside the cameras' current view" in PERCEPTION_NOTE and 'move the base or an arm' in PERCEPTION_NOTE
    for name, manifest in (('v2', dict(cross_seed=block())), ('v3', dict(cross_seed=dict(block(), visibility='scenes-v3'))), ('none', {})):
        ws = Workspace(tmp_path / name).prepare({'task_prompt': 'Move safely.'}, CONFIG, scenes=cs.scenes_for(manifest))
        assert json.loads((ws.canonical / 'task.json').read_text())['perception_note'] == PERCEPTION_NOTE


def run_drive(ws, outcomes_by_call, successes, required=3):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    seq = iter(outcomes_by_call)
    base = scripted({s: 'pass' for s in (104, 105, 106, 107)})
    def run(config, source, directory):
        out = next(seq)
        r = base(config, source, directory)
        return r if out == 'pass' else dict(r, outcome='fail', trace=scripted({config['seed']: 'fail'})(config, source, directory)['trace'])
    confirm = cs.Confirm(block(required=required), ws.private / 'cross-seed', run, ledger=ledger)
    recorded = []
    bests = []
    session = fake_session(ws, ["tool('submit')", "Path('work/main.py').write_text(Path('work/main.py').read_text()+'\\n# v2')\ntool('submit')",
                                "Path('work/main.py').write_text(Path('work/main.py').read_text()+'\\n# v3')\ntool('submit')"])
    result = drive(ws, session, ledger, executor=Executor(successes), prober=FakeProber(), cross_seed=confirm,
                   first_success=recorded.append, scene_best=bests.append)
    run_drive.bests = bests
    return result, ledger, recorded


def test_first_success_is_recorded_and_the_run_goes_on_with_feedback(ws):
    result, ledger, recorded = run_drive(ws, ['pass', 'fail', 'pass', 'pass'], successes=(1, 2))
    assert [r['version_id'] for r in recorded] == ['v0001']                       # once, at the first success
    first = json.loads((ws.private / 'first-success.json').read_text())
    assert first['version_id'] == 'v0001' and 'attention' in first and first['at'] > 0
    msg = json.loads((ws.ws / 'versions/v0001/continue.json').read_text())['message']
    assert 'passed on 2 of 3 scenes' in msg and not re.search(r'10[4-7]', msg)   # no leak
    assert result['first_success']['version_id'] == 'v0001'


def test_later_three_of_three_ends_the_run_and_best_scene_is_recorded(ws):
    result, ledger, recorded = run_drive(ws, ['pass', 'fail', 'pass', 'pass'], successes=(1, 2))
    assert result['reason'] == 'native_success' and result['state'] == 'completed'
    assert result['best_scene'] == dict(version_id='v0002', passed_of=3, total=3)


def test_budget_end_keeps_solved_with_best_k_of_3(ws, monkeypatch):
    # every confirmation fails one extra scene; the run never reaches 3 of 3 and ends on the version budget
    from benchmarks.attention_harness import dev_agent_ledger as dl
    result, ledger, recorded = run_drive(ws, ['pass', 'fail'] * 6, successes=(1, 2, 3, 4, 5, 6))
    assert result['reason'] != 'native_success'
    assert result['first_success']['version_id'] == 'v0001'
    assert result['best_scene']['passed_of'] == 2 and result['best_scene']['total'] == 3
    from benchmarks.attention_harness import home_status as home
    row = dict(state='failed', reason=result['reason'], first_success=result['first_success'], best_scene=result['best_scene'])
    assert home.solved(row) and 'best 2 of 3 scenes' in home.plain_reason(row)


def test_best_scene_reads_the_rows():
    rows = [dict(version=1, version_id='v0001', native_success=True, cross_seed=dict(passed=0)),
            dict(version=2, version_id='v0002', native_success=False),
            dict(version=3, version_id='v0003', native_success=True, cross_seed=dict(passed=1)),
            dict(version=4, version_id='v0004', native_success=True, cross_seed=dict(passed=1))]
    assert cs.best_scene(rows) == dict(version_id='v0003', passed_of=2, total=3)
    assert cs.best_scene([dict(version=1, version_id='v0001', native_success=False)]) is None


def test_pool_contract_accepts_the_other_hosts_fingerprint_for_seeds_that_differ():
    from openarm365_dev_v2 import scene_contract as sc
    pool, _ = cs.load_pool()
    ref = cs.contract_ref(pool)                                   # digest-pinned by the pool file
    sink = 'pick_place_counter_to_sink'
    for seed in pool['tasks'][sink]['seeds']:
        if not cs.contract_covers(ref, sink, seed):
            continue                    # 11-22: seeds without a fingerprint are in the pool and run unchecked
        ids = [v for v, _ in sc.accepted_fingerprints(ref, sink, seed)]
        assert ids[0] == 'reference' and (ids == ['reference', 'qifei-20261120']) is (seed in (102, 114))
    entry = sc.seed_entry(sc.load_contract(ref), sink, 102)
    assert entry['host_variants'][0]['normalized_sha256'] != entry['normalized_sha256']


def test_best_scene_is_reported_after_every_confirmation_while_the_run_goes_on(ws):
    result, ledger, recorded = run_drive(ws, ['pass', 'fail', 'fail', 'fail'], successes=(1, 2))
    assert run_drive.bests[0] == dict(version_id='v0001', passed_of=2, total=3)           # 1 own + 1 extra
    assert run_drive.bests[-1]['passed_of'] == 2 and len(run_drive.bests) == 2             # one per confirmation


# ---- 11-20: replays of the other scenes (operator page) ----
def make_scene_cell(tmp_path):
    import json as _json
    cell = {'artifact_dir': str(tmp_path)}
    base = tmp_path/'agent/private'
    runs = []
    for seed, outcome in ((105, 'pass'), (122, 'fail')):
        episode = base/'cross-seed/v0003'/str(seed)/'openarm365-dev-abc123'
        episode.mkdir(parents=True)
        (episode/'advisor_replay.mp4').write_bytes(b'video-%d' % seed)
        (episode/'camera_recording.json').write_text(_json.dumps({'video_saved': True, 'replay_timing': {'basis': 'relative'}}))
        (episode/'camera_views.json').write_text(_json.dumps({'views': {}}))
        runs.append({'seed': seed, 'tier': 'feasible' if seed == 105 else 'pending', 'outcome': outcome, 'reason': None if outcome == 'pass' else 'a robot step was rejected, at step 5 (move_delta)',
                     'seconds': 12.4, 'status': 'completed', 'trace': [{'operation': 'move_delta', 'source': 'robot', 'status': 'completed', 'timestamp': 1.0, 'timestamp_basis': 'relative'}]})
    (base/'cross-seed/v0003.json').write_text(_json.dumps({'runs': runs}))
    return cell


def test_scenes_of_lists_each_other_scene_with_its_seed_and_replay(tmp_path):
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    rows = p.scenes_of(make_scene_cell(tmp_path))['v0003']
    assert [(r['execution_id'], r['seed'], r['passed'], r['label']) for r in rows] == [('x0003-1', 105, True, 'Other scene 1'), ('x0003-2', 122, False, 'Other scene 2')]
    assert [r['tier'] for r in rows] == ['feasible', 'pending']
    assert rows[1]['reason'].endswith('(move_delta)') and rows[0]['video'].startswith('agent-view/replays/x0003-1/')


def test_full_v2_scene_projection_includes_eval_and_failure_detail(tmp_path):
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    cell=make_scene_cell(tmp_path)
    path=tmp_path/'agent/private/cross-seed/v0003.json'
    value=json.loads(path.read_text())
    value['runs'][1].update(failed_step=3,operation='move_delta',reason=cs.REASON_TEXT['base_path_rejected'],
                            eval='failed',eval_reason='Base route blocked.',eval_rule='none')
    path.write_text(json.dumps(value))
    scene=p.scenes_of(cell)['v0003'][1]
    assert (scene['failed_step'],scene['operation'],scene['eval'],scene['eval_rule'])==(3,'move_delta','failed','none')
    assert scene['eval_reason']=='Base route blocked.' and scene['reason']==cs.REASON_TEXT['base_path_rejected']


def test_scene_replay_has_the_try_shape_and_serves_the_video_by_digest(tmp_path):
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    cell = make_scene_cell(tmp_path)
    data = p.scene_replay(cell, 'x0003-2')
    assert set(data) == {'recording', 'views', 'replays', 'sdk_events', 'error'} and len(data['sdk_events']) == 1 and 'move_delta' in data['error']
    assert p.scene_replay(cell, 'x0003-1')['error'] is None
    digest = data['replays']['advisor_replay.mp4']['sha256']
    path, mime = p.evidence(cell, f'replays/x0003-2/{digest}/advisor_replay.mp4')
    assert mime == 'video/mp4' and path.read_bytes() == b'video-122'
    assert p.evidence(cell, 'compat/x0003-2/replay.json')[1] == 'application/json'


def test_scene_ids_cannot_leave_their_folder_or_name_a_missing_run(tmp_path):
    import pytest
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    cell = make_scene_cell(tmp_path)
    for name in ('compat/x0003-3/replay.json', 'compat/x0009-1/replay.json', 'replays/x0003-1/' + '0' * 64 + '/advisor_replay.mp4',
                 'replays/x0003-1/../../e000001/aaaa', 'compat/x0003-0/replay.json'):
        with pytest.raises(FileNotFoundError):
            p.evidence(cell, name)


def test_trim_links_of_an_extra_scene_carry_its_own_id(tmp_path, monkeypatch):
    from benchmarks.attention_harness import dev_agent_ui_projection as p, replay_trim
    cell = make_scene_cell(tmp_path)
    value = dict(schema=replay_trim.SCHEMA, params=dict(gap_s=1, hold_s=1), original_duration_seconds=9.0, trimmed_duration_seconds=4.0, skipped_seconds=5.0,
                 breaks=[], frames=[dict(trace=0.0, trim=0.0, orig=0.0)], videos={'overview': dict(sha256='a' * 64)})
    monkeypatch.setattr(replay_trim, 'load_verified', lambda folder: value)
    trim = p.trim_for(cell, 'x0003-2')
    assert trim['videos']['overview']['uri'] == f"agent-view/replays/x0003-2/{'a' * 64}/trim/overview.mp4"


def test_raised_ceiling_is_test_only_and_scales_executions_and_probes(tmp_path, monkeypatch):
    import pytest
    from benchmarks.attention_harness import dev_agent_config as config
    from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
    budget = dict(versions=20, wall_seconds=43200)
    assert config.agent_limits(budget) == budget                                  # the ceiling is 20 versions, 12 hours
    with pytest.raises(ValueError, match='agent_limits_exceed_envelope'):
        config.agent_limits(dict(versions=21, wall_seconds=43200))
    ledger = AgentLedger(tmp_path / 'r.db', 'c', help_limit=1, budget=budget)
    assert (ledger.limits['formal_versions'], ledger.limits['eval_runs'], ledger.limits['moving_executions'], ledger.limits['read_only_probes'], ledger.wall_seconds) == (20, 20, 80, 600, 43200)


def test_scenes_of_a_planned_cell_without_a_folder_is_empty():
    from benchmarks.attention_harness.dev_agent_ui_projection import scenes_of
    assert scenes_of({'key': 'k'}) == {}


def test_reason_text_covers_executor_and_planner_rejection_literals():
    root=cs.Path(__file__).resolve().parents[3]/'openarm365_dev_v2'
    codes=set()
    for name in ('agent_executor.py','agent_planner.py','agent_probe.py'):
        source=(root/name).read_text()
        codes.update(re.findall(r"(?:reject\(|reason\s*=\s*|reason\s*:\s*)['\"]([a-z][a-z0-9_]+)['\"]",source))
    planner=cs.Path(__file__).resolve().parents[3]/'curobo_v2'
    for name in ('service/curobo_service/planner_core.py','sweep.py','proxy_departure.py',
                 'fixture_telemetry.py','service/curobo_service/geometry.py'):
        source=(planner/name).read_text()
        codes.update(re.findall(r"(?:last_failure\s*=\s*|reason\s*=\s*|reason['\"]\s*:\s*)['\"]([a-z][a-z0-9_]+)['\"]",source))
    assert codes <= set(cs.REASON_TEXT),sorted(codes-set(cs.REASON_TEXT))
    step,operation,code,sentence,detail=cs.failure_detail(
        {'first_failure':{'index':0,'result':{'reason':'future_rejection'}}},
        [dict(sequence=2,operation='move_delta',status='rejected',result=dict(rejected=True,reason='future_rejection'))],
        'completed')
    assert (step,operation,code)==(3,'move_delta','future_rejection')
    assert sentence=='The robot step was rejected (code: future_rejection).'


def test_existing_private_receipt_prevents_scene_rerun(ws):
    from benchmarks.attention_harness.dev_agent_workspace import atomic_write,encode
    receipt=dict(state='failed',version_id='v0001',runs=[dict(seed=104,outcome='fail',status='completed',
        reason=cs.REASON_TEXT['base_path_rejected'],reason_code='base_path_rejected',failed_step=3,operation='move_delta',
        eval='failed',eval_reason='Blocked.',eval_advice='Use another route.',eval_rule='none'),
        dict(seed=105,outcome='pass',status='completed',eval='passed',eval_reason='Done.',eval_advice='',eval_rule='none')],
        env_errors=[],redraws=0,extra=2,required=3,passed=1,failed=1,seconds=1)
    atomic_write(ws.private,'cross-seed/v0001.json',encode(receipt))
    calls=[]
    confirm=cs.Confirm(block(),ws.private/'cross-seed',lambda *args:calls.append(args))
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',budget=dict(versions=1,wall_seconds=1200))
    session=fake_session(ws,["tool('submit')"])
    drive(ws,session,ledger,executor=Executor((1,)),prober=FakeProber(),cross_seed=confirm)
    assert calls==[]
    assert json.loads((ws.ws/'versions/v0001/scenes.json').read_text())['scenes'][1]['reason_code']=='base_path_rejected'


def test_legacy_cross_seed_block_keeps_v1_workspace_shape(ws):
    old=block();old.pop('visibility')
    run=scripted({104:'fail',105:'pass',106:'pass',107:'pass'})
    ledger=AgentLedger(ws.private/'experiment.sqlite','cell',budget=dict(versions=1,wall_seconds=1200))
    confirm=cs.Confirm(old,ws.private/'cross-seed',run,ledger=ledger)
    session=fake_session(ws,["tool('submit')"])
    drive(ws,session,ledger,executor=Executor((1,)),prober=FakeProber(),cross_seed=confirm)
    assert (ws.ws/'versions/v0001/cross_seed.json').exists()
    assert not (ws.ws/'versions/v0001/scenes.json').exists()
    assert not (ws.ws/'versions/v0001/scenes').exists()


def test_shipped_pool_file_is_valid_and_has_no_sink_fingerprint_restriction():
    pool, digest = cs.load_pool(cs.POOL_FILE.with_name('cross-seed-pool-20261122b.json'))   # the live pool (11-22); load_pool checks schema and the 101-125 range
    assert len(digest) == 64 and pool['screen']['settings_sha256'] == pool['screen']['settings']['sha256']
    assert pool['regression']['all_pass'] and not pool['regression']['failed'] and pool['regression']['total'] == 15
    assert pool['screen']['standard'].endswith('v1.6') and pool['screen']['base_path_checked']
    sink = pool['tasks']['pick_place_counter_to_sink']                  # 11-22: no fingerprint concept; every seed is tiered by the standard
    assert not sink.get('unregistered') and sink['seeds'] == sorted(sink['feasible'] + sink['pending']) and len(sink['seeds']) >= 20
    for task, row in pool['tasks'].items():
        assert row['seeds'] == sorted(set(row['seeds'])), task
        if 'feasible' in row:                                       # pool = feasible + pending, never an infeasible seed
            assert set(row['seeds']) == set(row['feasible']) | set(row['pending']), task
            assert not set(row['seeds']) & set(row['infeasible']), task
    assert cs.eligible(pool, 'weigh_ingredients', 102)              # a task with a real pool draws other seeds


def test_seeds_without_a_fingerprint_join_pending_and_run_without_a_contract():
    """11-22 (user: the fingerprint is not needed): unregistered seeds are drawable; their config has no scene contract."""
    pool, _ = cs.load_pool()
    sink = pool['tasks']['pick_place_counter_to_sink']
    assert not sink['unregistered'] and 101 in sink['feasible'] and 101 in sink['seeds'] and 117 not in sink['seeds'] and len(sink['seeds']) == 24   # 22b pool: 101 feasible without a fingerprint, 117 proven infeasible
    ref = cs.contract_ref(pool)
    assert cs.contract_covers(ref, 'pick_place_counter_to_sink', 104) and not cs.contract_covers(ref, 'pick_place_counter_to_sink', 101)


# ---- 11-23: old runs record paths under qifei's renamed data root (ab-campus-data -> ab-live-data) ----
def test_replay_video_of_an_old_run_is_served_through_the_declared_alias_only(tmp_path, monkeypatch):
    import pytest
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    from benchmarks.attention_harness import frame_cleanup as cleanup
    real = tmp_path/'ab-live-data'; real.mkdir()
    make_scene_cell(real/'harness/runs/devexp-x')
    alias = tmp_path/'ab-campus-data'; alias.symlink_to(real.name)
    cell = {'artifact_dir': str(alias/'harness/runs/devexp-x')}   # the path the old run recorded
    digest = p.scene_replay(cell, 'x0003-2')['replays']['advisor_replay.mp4']['sha256']
    name = f'replays/x0003-2/{digest}/advisor_replay.mp4'
    monkeypatch.delenv(cleanup.DATA_ROOT_ALIAS_ENV, raising=False)
    with pytest.raises(FileNotFoundError, match='unavailable'):p.evidence(cell, name)   # 11-23: 404 on every old replay
    monkeypatch.setenv(cleanup.DATA_ROOT_ALIAS_ENV, f'{alias}/harness={real}/harness')
    path, mime = p.evidence(cell, name)
    assert mime == 'video/mp4' and path.read_bytes() == b'video-122' and path.is_relative_to(real)
    # Any other symlink is still refused: an undeclared link to the same data, and a link inside the run.
    other = tmp_path/'other-link'; other.symlink_to(real.name)
    with pytest.raises(FileNotFoundError, match='unavailable'):p.evidence({'artifact_dir': str(other/'harness/runs/devexp-x')}, name)
    seed_dir = real/'harness/runs/devexp-x/agent/private/cross-seed/v0003/122'
    moved = tmp_path/'moved'; seed_dir.rename(moved); seed_dir.symlink_to(moved)
    with pytest.raises(FileNotFoundError, match='unavailable'):p.evidence(cell, name)
