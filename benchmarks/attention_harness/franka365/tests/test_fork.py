"""Offline Franka continuation through the real daily/create/verify paths."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from benchmarks.attention_harness import daily_dev_v2 as daily, dev_experiment as exp, dev_fork
from benchmarks.attention_harness.dev_ledger import DevV2Store
from benchmarks.attention_harness.dev_loop import immutable
from benchmarks.attention_harness.franka365 import scene_files
from benchmarks.attention_harness.franka365.selection import normalize, FrankaUnsupported
from benchmarks.attention_harness.franka365.tests.test_dev_integration import SELECTION, identity, scenes

REQUEST = dict(experiment_id='devexp-'+'a'*24, cell='b'*64, version=2, carry='feedback')


def test_selection_fork_and_memory_are_independent():
    assert normalize(dict(SELECTION, fork=REQUEST))['fork'] == REQUEST
    for change in ({'carry': 'memory'}, {'version': True}, {'extra': 1}):
        with pytest.raises(ValueError):normalize(dict(SELECTION, fork=dict(REQUEST, **change)))
    for field in ('run_notes', 'memory_family', 'memory_authority', 'planner_features', 'scene_contract', 'arm_motion'):
        with pytest.raises(FrankaUnsupported):normalize(dict(SELECTION, fork=REQUEST, **{field: True}))


@pytest.fixture
def source(tmp_path, identity, monkeypatch):
    _, planner = identity
    from benchmarks.attention_harness.franka365.tests.test_dev_integration import ref
    planner_ref = ref(Path(planner['lock_path']), {'planner': 'offline'})
    original_make = exp.make_lock
    def make(path, **kwargs):
        pin = original_make(path, **kwargs)
        value = json.loads(Path(pin['path']).read_bytes())
        value['planner_lock'] = dict(path=planner_ref['uri'], sha256=planner_ref['sha256'])
        Path(pin['path']).chmod(0o644)
        pin = ref(Path(pin['path']), value)
        return dict(path=pin['uri'], sha256=pin['sha256'])
    monkeypatch.setattr(exp, 'make_lock', make)
    root = tmp_path/'daily'
    bridge = daily.DailyDevV2(root, [], per_run_budget=True, memory=dict(
        base_url='http://127.0.0.1:8878', store_id='unused', namespace='unused'))
    monkeypatch.setattr(scene_files, 'generate', lambda directory, task, seed, runtime: dict(
        scenes=scenes(Path(directory)/'scenes', task, seed), planner=planner))
    def create(command, **kwargs):
        assert command[:4] == [sys.executable, '-B', '-m', 'benchmarks.attention_harness.dev_experiment']
        arg = lambda name: command[command.index(name)+1]
        exp.create(DevV2Store(arg('--store')), arg('--artifacts'), json.loads(Path(arg('--selection')).read_bytes()))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(daily.subprocess, 'run', create)
    result = bridge.create(dict(selection=dict(SELECTION, seeds=[19], goal_key='franka-source-goal',
        help_budget=3, agent_limits=dict(versions=4, wall_seconds=2400)), start=False))
    store = DevV2Store(root/result['experiment_id']/'ledger.sqlite3')
    result = exp.snapshot(store, result['experiment_id'])
    manifest = exp.verify_manifest(result)
    cell = result['cells'][0]
    directory = Path(result['artifact_dir'])/'cells'/cell['key']
    immutable(directory/'config.json', manifest['configs']['open_cabinet:19'])
    store.update_cell(cell['key'], state='failed', artifact_dir=str(directory))
    for n in (1, 2, 3):
        path = directory/f'v{n}'
        code = immutable(path/'policy.py', f'# source attempt {n}\ndef policy(sdk):\n    pass\n')
        immutable(path/'help.json', dict(delivered=True, content=f'hint {n}'))
        store.version(cell['key'], dict(version=n, source=code, valid=True, formal_eligible=False, summary=f'change {n}', reason=f'reason {n}',
            agent=dict(execution_id=f'e{n:06d}', native_success=False, eval=dict(passed=False, reason=f'eval {n}', advice=f'advice {n}'))))
    # A fork must never ask the sampler, scene contract or Memory for anything.
    monkeypatch.setattr(scene_files, 'generate', lambda *a, **k: pytest.fail('fork redrew scenes'))
    import openarm365_dev_v2.scene_contract as contract
    import benchmarks.attention_harness.memory_run_notes as notes
    monkeypatch.setattr(contract, 'registered_contract_ref', lambda: pytest.fail('OpenArm scene contract'))
    monkeypatch.setattr(notes, 'events', lambda *a, **k: pytest.fail('Franka read Memory notes'))
    request = dict(experiment_id=result['experiment_id'], cell=cell['key'], version=2, carry='feedback')
    selection = dict(SELECTION, request_key='franka-child-001', goal_key='franka-child-goal',
                     seeds=[19], mode='interactive', fork=request)
    return SimpleNamespace(bridge=bridge, root=root, store=store, manifest=manifest, result=result,
                           request=request, selection=selection)


@pytest.mark.parametrize('carry', ['feedback', 'code'])
def test_franka_daily_fork_preserves_identity_and_publishes_cut_history(source, carry, tmp_path):
    s = source
    selection = dict(s.selection, fork=dict(s.request, carry=carry))
    preview, mime = s.bridge.get(f"/api/dev-v2/experiments/{s.result['experiment_id']}/fork-preview?cell={s.request['cell']}&version=2&carry={carry}")
    assert mime == 'application/json' and not preview['blocked'] and preview['embodiment'] == 'franka'
    created = s.bridge.create(dict(selection=selection, start=False))
    created = exp.snapshot(DevV2Store(s.root/created['experiment_id']/'ledger.sqlite3'), created['experiment_id'])
    manifest = exp.verify_manifest(created)
    assert manifest['selection']['embodiment'] == manifest['execution_profile'] == 'franka'
    assert manifest['selection']['mode'] == 'interactive'
    assert not created['cells'][0]['experiment_eligible']
    assert manifest['initial_sources']['open_cabinet']['source'].startswith('# source attempt 2\n')
    assert manifest['fork']['checks'] == preview['checks']
    for field in ('agent_budget', 'cell_budget', 'goal_limits', 'wall_limit', 'agent_limits'):
        assert manifest[field] == s.manifest[field]
    old = [s.manifest['configs']['open_cabinet:19']] + list(s.manifest['cross_seed']['configs'].values())
    new = [manifest['configs']['open_cabinet:19']] + list(manifest['cross_seed']['configs'].values())
    for before, after in zip(old, new):
        assert {k: v for k, v in before.items() if k not in ('scene_ref', 'dev_lock')} == {
            k: v for k, v in after.items() if k not in ('scene_ref', 'dev_lock')}
        assert before['scene_ref']['sha256'] == after['scene_ref']['sha256']
        assert Path(before['scene_ref']['uri']).read_bytes() == Path(after['scene_ref']['uri']).read_bytes()
        assert Path(after['scene_ref']['uri']).is_relative_to(Path(created['artifact_dir']))
    assert not {'scene_contract', 'reproducible_reset', 'memory_authority', 'memory_family', 'run_notes'} & manifest['selection'].keys()
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    workspace = Workspace(tmp_path/'fresh-agent')
    dev_fork.publish_history(workspace, manifest)
    if carry == 'feedback':
        history = dev_fork._json(manifest['fork']['history'])
        assert [row['version'] for row in history] == [1, 2]
        text = (workspace.ws/'docs/previous-run.md').read_text()
        assert 'advice 2' in text and 'hint 1' in text and 'change 3' not in text
    else:
        assert manifest['fork']['history'] is None and not (workspace.ws/'docs/previous-run.md').exists()
    assert s.bridge.create(dict(selection=selection, start=False))['experiment_id'] == created['experiment_id']
    assert s.store.cell(s.request['cell'])['state'] == 'failed'


@pytest.mark.parametrize('change', [dict(tasks=['open_drawer']), dict(seeds=[7]), dict(embodiment='openarm'), dict(mode='experiment')])
def test_franka_fork_refuses_different_identity(source, change):
    with pytest.raises(ValueError):source.bridge.create(dict(selection=dict(source.selection, **change), start=False))


def test_franka_checks_block_sdk_scene_and_planner_changes(source):
    config = source.manifest['configs']['open_cabinet:19']
    for change, check_id in ((dict(dev_sdk_sha256='0'*64), 'sdk'),
                              (dict(planner_lock_sha256='0'*64), 'franka_settings'),
                              (dict(scene_ref=dict(config['scene_ref'], sha256='0'*64)), 'scene')):
        target = copy.deepcopy(config); target.update(change)
        rows = dev_fork.checks(config, None, target, carry='feedback', executed=True, valid=True)
        assert any(r['id'] == check_id and r['level'] == 'block' for r in rows)


def test_franka_fork_refuses_corrupt_extra_scene_before_creation(source):
    ref = source.manifest['cross_seed']['configs']['2']['scene_ref']
    path = Path(ref['uri']);path.chmod(0o644);path.write_text('{}\n')
    with pytest.raises(ValueError, match='digest drift'):
        source.bridge.create(dict(selection=source.selection, start=False))


def test_franka_preview_reports_frozen_code_drift(source, tmp_path):
    config = copy.deepcopy(source.manifest['configs']['open_cabinet:19'])
    runtime = tmp_path/'old-runtime.py';runtime.write_text('# changed\n')
    from benchmarks.attention_harness.franka365.tests.test_dev_integration import ref
    lock = ref(tmp_path/'old-lock.json', dict(files={str(runtime): '0'*64},
        planner_lock=json.loads(Path(config['dev_lock']['path']).read_bytes())['planner_lock']))
    config['dev_lock'] = dict(path=lock['uri'], sha256=lock['sha256'])
    rows = dev_fork.checks(config, None, config, carry='code', executed=True, valid=True)
    assert any(r['id'] == 'frozen_code' and r['level'] == 'warn' for r in rows)
    assert not any(r['level'] == 'block' for r in rows)


def test_franka_code_only_does_not_need_incoming_help(source):
    source_cell = source.store.cell(source.request['cell'])
    (Path(source_cell['artifact_dir'])/'v1/help.json').unlink()
    args = (source.root, source.request['experiment_id'], source.request['cell'], 2)
    assert dev_fork.preview(*args, 'feedback')['blocked']
    assert not dev_fork.preview(*args, 'code')['blocked']


def test_franka_preview_blocks_planner_lock_drift(source):
    config = source.manifest['configs']['open_cabinet:19']
    Path(config['planner']['lock_path']).write_text('{}\n')
    args = (source.root, source.request['experiment_id'], source.request['cell'], 2)
    preview = dev_fork.preview(*args)
    assert preview['blocked']
    assert any(r['id'] == 'planner_lock' and r['level'] == 'block' for r in preview['checks'])
