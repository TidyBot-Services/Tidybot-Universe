"""Task copy, bounded assets and official-demo rendering; no simulator or sockets."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from benchmarks.attention_harness.franka365.registry import TASKS
from scripts.attentionbench import franka_goals, franka_task_pictures as pictures


def assert_marks(task_id, seed):
    """Marks are projected from the scene (franka_goals.marks); numbered iff the task has several steps."""
    marks = seed['marks']
    steps = franka_goals.STEPS.get(task_id)
    if not steps or not marks:
        assert marks == [] and 'step_texts' not in seed, task_id
        return
    assert len(marks) == len(steps), task_id
    for index, mark in enumerate(marks, 1):
        assert mark['kind'] in ('move', 'press', 'part')
        assert mark.get('n') == (index if len(marks) > 1 else None)
        if 'circle' in mark:  # a step behind the Overview camera keeps its number but is not drawn
            assert mark['circle']['r'] > 0
            assert -300 < mark['circle']['cx'] < 1260 and -300 < mark['circle']['cy'] < 840, task_id
    if len(marks) > 1:
        assert len(seed['step_texts']) == len(marks)
        text = ''.join(s['text'] for s in seed['sentence'])
        assert all(symbol in text for symbol in '①②'[:len(marks)]), task_id
    else:
        assert 'step_texts' not in seed


def test_all_fifty_handwritten_cards_and_checked_in_manifest():
    copy = json.loads(pictures.TEXT_PATH.read_text())
    assert set(copy) == {t.id for t in TASKS}
    manifest = json.loads((pictures.OUT / 'manifest.json').read_text())
    assert {t['task_id'] for t in manifest['tasks']} == set(copy)
    for row in manifest['tasks']:
        text = copy[row['task_id']]
        assert text['title'] and len(text['title']) < 65
        assert text['title'] != row['env_name']
        assert ''.join(s['text'] for s in text['sentence']).endswith('.')
        assert all(s.get('mark') in (None, 'o', 'b') and s['text'] for s in text['sentence'])
        assert row['title'] == text['title'] and row['sentence'] == text['sentence']
        seed = row['seeds'][0]
        assert seed['sentence'] == text['sentence'] and seed['rule'] == row['rule']
        assert seed['start'] == f"franka/{row['task_id']}-start.jpg"
        assert_marks(row['task_id'], seed)
        assert seed['alt_start'].startswith('Example scene') and 'seed' not in seed['alt_start'].lower().replace('wipe','')
        if seed['done']:
            assert seed['goal_source']['kind'] in ('official_demonstration', 'goal_teleport')
            assert 'not this scene' in seed['alt_done'] or 'success check passes' in seed['alt_done']
            assert 'seed' not in seed['alt_done'].lower()
            assert row['task_id'] not in franka_goals.UNAVAILABLE
        else:
            assert seed['goal_reason']
    for path in [pictures.TEXT_PATH, *pictures.OUT.glob('*')]:
        if path.is_file():
            assert path.stat().st_size <= 80_000, path.name


def test_every_task_has_a_goal_teleport_or_an_honest_reason():
    ids = {t.id for t in TASKS}
    assert set(franka_goals.GOALS) | set(franka_goals.UNAVAILABLE) == ids
    assert not set(franka_goals.GOALS) & set(franka_goals.UNAVAILABLE)
    assert all(len(reason) > 20 for reason in franka_goals.UNAVAILABLE.values())
    manifest = json.loads((pictures.OUT / 'manifest.json').read_text())
    for row in manifest['tasks']:
        seed = row['seeds'][0]
        if row['task_id'] in franka_goals.UNAVAILABLE:
            assert seed['done'] is None and seed['goal_reason'] == franka_goals.UNAVAILABLE[row['task_id']]


def test_generated_manifest_budget_with_fifty_goal_examples(tmp_path):
    entries = []
    for task in TASKS:
        entry = pictures.task_entry(task, 'Example scene instruction.')
        entry['seeds'][0].update(done=f'franka/{task.id}-done.jpg',
            alt_done='Example from an official demonstration (not this scene).',
            goal_source=dict(kind='official_demonstration', episode='episode_000001', source='human', split='pretrain'))
        entries.append(entry)
    pictures.write_manifest(tmp_path, entries)
    assert (tmp_path / 'manifest.json').stat().st_size <= 80_000
    assert json.loads((tmp_path / 'manifest.json').read_text())['tasks'] == entries


def test_registry_discovery_only_existing_local_paths(tmp_path, monkeypatch):
    folder = tmp_path / 'official'
    registered = folder / 'lerobot'
    registered.mkdir(parents=True)
    (registered / 'extras').mkdir()
    (registered / 'extras/dataset_meta.json').write_text('{}')
    (folder / 'demo.hdf5').touch()
    (tmp_path / 'unregistered.hdf5').touch()
    calls = []
    def get_ds_path(task, source, split):
        calls.append((task, source, split))
        return str(registered) if split == 'pretrain' else str(tmp_path / 'missing/lerobot')
    monkeypatch.setitem(sys.modules, 'robocasa.utils.dataset_registry_utils', NS(get_ds_path=get_ds_path))
    found = list(pictures.official_datasets(TASKS[0]))
    assert [p for p, _ in found] == [registered, folder / 'demo.hdf5']
    assert len(calls) == 4


@pytest.mark.parametrize('successful', [False, True])
def test_goal_requires_native_success_and_labels_official_example(tmp_path, monkeypatch, successful):
    task = TASKS[0]
    state = dict(model='<mujoco/>', ep_meta='{}', states=[1., 2.])
    meta = dict(env_name=task.env_name, env_kwargs=dict(robots='PandaOmron'))
    events = []
    env = NS(sim=NS(forward=lambda: events.append('forward')),
        _check_success=lambda: successful, close=lambda: events.append('close'))
    def make(**kwargs):
        assert kwargs['camera_names'] == [pictures.CAMERA]
        assert (kwargs['camera_widths'], kwargs['camera_heights']) == (960, 540)
        assert kwargs['env_name'] == task.env_name
        events.append('create')
        return env
    monkeypatch.setitem(sys.modules, 'robosuite', NS(make=make))
    def reset_to(actual, final):
        assert actual is env and final is state
        events.append('restore_final')
    monkeypatch.setitem(sys.modules, 'robocasa.scripts.dataset_scripts.playback_dataset_hdf5', NS(reset_to=reset_to))
    monkeypatch.setattr(pictures, 'official_datasets', lambda task: [(tmp_path / 'demo.hdf5', dict(source='human', split='target'))])
    monkeypatch.setattr(pictures, 'demo_final_states', lambda path: [(meta, 'demo_0', state)])
    monkeypatch.setattr(pictures, 'overview_jpeg', lambda actual: b'official-final-jpeg')
    result = pictures.render_goal(task, tmp_path, True)
    assert events == ['create', 'restore_final', 'forward', 'close']
    if successful:
        assert (tmp_path / f'{task.id}-done.jpg').read_bytes() == b'official-final-jpeg'
        assert result['goal_source'] == dict(kind='official_demonstration', source='human', split='target', episode='demo_0')
        assert result['alt_done'] == 'Example from an official demonstration (not this scene).'
    else:
        assert not list(tmp_path.glob('*.jpg')) and 'done' not in result
        assert 'native success' in result['goal_reason']
    # Absent datasets always remain unavailable.
    monkeypatch.setattr(pictures, 'official_datasets', lambda task: [])
    assert pictures.render_goal(task, tmp_path, False) == dict(goal_reason='No local official demonstration dataset available.')


def test_hdf5_reader_uses_recorded_final_state(tmp_path):
    h5py = pytest.importorskip('h5py')
    path = tmp_path / 'demo.hdf5'
    meta = dict(env_name='CloseFridge', env_kwargs=dict(robots='PandaOmron'))
    with h5py.File(path, 'w') as dataset:
        data = dataset.create_group('data')
        data.attrs['env_args'] = json.dumps(meta)
        episode = data.create_group('demo_0')
        episode.attrs['model_file'] = '<mujoco/>'
        episode.attrs['ep_meta'] = json.dumps(dict(instruction='Close the fridge doors.'))
        episode.create_dataset('states', data=[[1., 2.], [3., 4.]])
    rows = list(pictures.demo_final_states(path))
    assert len(rows) == 1
    actual_meta, episode, final = rows[0]
    assert actual_meta == meta and episode == 'demo_0'
    assert final['states'].tolist() == [3., 4.]
    assert final['model'] == '<mujoco/>'
    assert json.loads(final['ep_meta'])['instruction'] == 'Close the fridge doors.'


def test_lerobot_reader_reuses_official_helpers(tmp_path, monkeypatch):
    import numpy as np
    calls = []
    meta = dict(env_name='CloseFridge', env_kwargs=dict(robots=['PandaOmron']))
    def read(index):
        calls.append(index)
        return np.array([[1., 2.], [3., 4.]])
    lu = NS(get_env_metadata=lambda path: meta,
        get_episodes=lambda path: [path / 'extras/episode_000003'],
        get_episode_states=lambda path, i: read(i),
        get_episode_model_xml=lambda path, i: '<mujoco/>',
        get_episode_meta=lambda path, i: dict(instruction='Close the fridge doors.'))
    monkeypatch.setitem(sys.modules, 'robocasa.utils', NS(lerobot_utils=lu))
    actual_meta, episode, final = list(pictures.demo_final_states(tmp_path))[0]
    assert calls == [3] and actual_meta == meta and episode == 'episode_000003'
    assert final['states'].tolist() == [3., 4.]
    assert final['model'] == '<mujoco/>'
    assert json.loads(final['ep_meta'])['instruction'] == 'Close the fridge doors.'
