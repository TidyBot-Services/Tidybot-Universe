"""11-25 (owner, item 9): reviewed per-task skill notes for Franka, delivered only when `skill_notes` is on."""
import copy
import json

import pytest

from benchmarks.attention_harness.franka365 import skill_notes as notes
from benchmarks.attention_harness.franka365.tests.test_dev_integration import config, identity  # noqa: F401
from benchmarks.attention_harness.dev_agent_workspace import Workspace

SAMPLES = ('open_drawer', 'pick_place_counter_to_cabinet', 'stack_bowls_cabinet')


def sample(task):
    return json.loads((notes.DIRECTORY / f'{task}.json').read_text())


@pytest.mark.parametrize('task', SAMPLES)
def test_every_note_on_disk_passes_the_leak_check(task):
    assert notes.check(sample(task))['task_id'] == task
    assert {p.stem for p in notes.DIRECTORY.glob('*.json')} >= set(SAMPLES)
    for path in notes.DIRECTORY.glob('*.json'):notes.check(json.loads(path.read_text()))


@pytest.mark.parametrize('field,text,rule', [
    ('grasp', 'Grasp at world [1.2, 0.4, 0.9].', 'number'),
    ('approach', 'Stop when the drawer passes the success threshold.', 'success-check internal'),
    ('approach', 'Watch the door_open_fraction.', 'success-check internal'),
    ('base_placement', 'Stand 30 cm from the counter.', 'measurement'),
    ('base_placement', 'In layout seven the drawer is on the left.', 'scene identity'),
    ('grasp', 'Grasp the stack_one_left_group handle.', 'scene identity'),
    ('approach', 'The reward rises when the hand is close.', 'harness screen'),
    ('approach', 'Use the native_success result.', None),
    ('approach', 'Use the oracle pose.', 'scene identity'),
    ('approach', 'Same as seed one.', 'coordinate or seed'),
])
def test_the_leak_check_names_what_it_rejected(field, text, rule):
    note = sample('open_drawer');note[field] = text
    with pytest.raises(notes.SkillNoteRejected) as caught:notes.check(note)
    if rule:assert rule in str(caught.value)


def test_steps_and_pitfalls_are_checked_too():
    note = sample('stack_bowls_cabinet');note['pitfalls'] = note['pitfalls'] + ['Bowl rim is at height 0.92.']
    with pytest.raises(notes.SkillNoteRejected, match=r'pitfalls\[5\]'):notes.check(note)


def test_only_reviewed_notes_are_delivered():
    assert notes.load('open_drawer') is None  # draft until the owner reviews it
    assert notes.load('open_drawer', reviewed_only=False)['review']['status'] == 'draft'
    note = sample('open_drawer');note['review'] = dict(note['review'], status='reviewed')
    with pytest.raises(notes.SkillNoteRejected, match='reviewer'):notes.check(note)
    note['review'].update(reviewer='owner', reviewed_at='2026-11-25')
    assert notes.check(note)
    assert notes.load('close_fridge') is None


def reviewed(monkeypatch, tmp_path):
    for task in SAMPLES:
        note = sample(task);note['review'] = dict(note['review'], status='reviewed', reviewer='owner', reviewed_at='2026-11-25')
        (tmp_path / f'{task}.json').write_text(json.dumps(note))
    monkeypatch.setattr(notes, 'DIRECTORY', tmp_path)


def prepare(tmp_path, config, on):
    c = copy.deepcopy(config)
    c['dev_capabilities'] = {'skill_notes': on}
    return Workspace(tmp_path).prepare(dict(task_id=c['task_id'], task_prompt='Open it.'), c)


def test_delivery_follows_the_switch(tmp_path, monkeypatch, config):
    franka = dict(config, task_id='open_drawer')
    (tmp_path / 'notes').mkdir()
    reviewed(monkeypatch, tmp_path / 'notes')
    ws = prepare(tmp_path / 'on', franka, True)
    text = (ws.canonical / 'docs/skill_notes.md').read_text()
    assert text.startswith('# Skill notes: Open a drawer by its handle') and '## Pitfalls' in text
    assert 'docs/skill_notes.md' in (ws.canonical / 'docs/tools.md').read_text()
    ws = prepare(tmp_path / 'off', franka, False)
    assert not (ws.canonical / 'docs/skill_notes.md').exists()
    assert 'skill_notes.md' not in (ws.canonical / 'docs/tools.md').read_text()
    old = {k: v for k, v in franka.items() if k != 'dev_capabilities'}  # runs created before 11-25
    ws = Workspace(tmp_path / 'old').prepare(dict(task_id='open_drawer', task_prompt='Open it.'), old)
    assert not (ws.canonical / 'docs/skill_notes.md').exists()
