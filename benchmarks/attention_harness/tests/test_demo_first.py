"""Franka demo_first: the task's RoboCasa human demo reaches Dev before it starts, and is never help or a reason to end a run."""
import json

import pytest

from benchmarks.attention_harness import demo_first
from benchmarks.attention_harness.dev_help import DemoProvider, public_screen, withhold_words
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import Rig

CAPTIONS = ['Start: base parked at the counter, arm raised; the bowls sit on the counter, the open wall cabinet is above.',
            'Lowering the small bowl into the large bowl, which stays on the counter.',
            'End: both bowls stacked in the cabinet (small inside/on top of large). Task done.',
            'Pulling back: the drawer front is sliding out, dark opening appears at the right of the wrist view.']


def make_demo(root, task='stack_bowls_cabinet', captions=CAPTIONS):
    base = root / task
    (base / 'keyframes').mkdir(parents=True)
    (base / 'demo.mp4').write_bytes(b'\x00\x00\x00 ftypisom' + b'x' * 64)
    frames = []
    for i, text in enumerate(captions):
        name = f'keyframes/kf_{i * 20:04d}.jpg'
        (base / name).write_bytes(b'\xff\xd8\xff' + bytes([i]) * 32)
        frames.append(dict(frame=i * 20, t_sec=float(i), file=name, caption=text))
    meta = dict(task_id=task, robocasa_task='StackBowlsCabinet', task_kind='composite', robot='PandaOmron', fps=20,
                n_frames=80, duration_sec=4.0, instruction='Pick up the bowls on the counter and stack them.',
                video='demo.mp4', video_layout='3 views side by side: agentview_left | agentview_right | eye_in_hand',
                keyframes_fps=1, episode_index=242, source='RoboCasa365 human teleop demo, target/human', frames=frames)
    (base / 'demo.json').write_text(json.dumps(meta))
    return root


def test_freeze_records_source_and_passes_the_manifest_screen(tmp_path):
    frozen = demo_first.freeze('stack_bowls_cabinet', make_demo(tmp_path / 'data'))
    assert frozen['kind'] == demo_first.KIND and frozen['episode_index'] == 242
    assert frozen['source_dir'].endswith('stack_bowls_cabinet') and len(frozen['files']) == 5
    assert 'episode_index' not in frozen['public'] and 'source' not in frozen['public']
    public_screen(frozen)  # what dev_experiment does to manifest['demos']
    assert DemoProvider().result(frozen) == frozen


def test_provider_only_uses_robocasa_demo_for_franka_demo_first(tmp_path, monkeypatch):
    monkeypatch.setenv(demo_first.ENV_ROOT, str(make_demo(tmp_path / 'data')))
    franka = dict(embodiment='franka')
    assert DemoProvider().freeze('stack_bowls_cabinet', task_record=None, config=franka, robocasa=True)['kind'] == demo_first.KIND
    # no robocasa flag (another policy) or no demo for the task: the generic demo from before
    got = DemoProvider().freeze('stack_bowls_cabinet', config=franka)
    assert got.get('kind') != demo_first.KIND and got['provider'] == 'demo' and 'source' in got
    missing = DemoProvider().freeze('open_drawer', config=franka, robocasa=True)  # no demo files for this task
    assert missing.get('kind') != demo_first.KIND and 'robocasa_demo_unavailable: demo_missing' in missing['note']
    public_screen(missing)
    assert 'note' not in got  # without the flag the generic demo is byte-for-byte what it was


def test_changed_demo_file_is_a_drift_error(tmp_path):
    root = make_demo(tmp_path / 'data')
    frozen = demo_first.freeze('stack_bowls_cabinet', root)
    (root / 'stack_bowls_cabinet/keyframes/kf_0020.jpg').write_bytes(b'changed')
    with pytest.raises(ValueError, match='demo drift'):
        DemoProvider().result(frozen)


@pytest.mark.parametrize('word', ['evaluator', 'reward', 'native_success', 'private data', 'hidden state', 'token',
                                  'see /home/qifei/x', 'https://example.com', '_check_success'])
def test_reserved_text_makes_the_demo_unavailable_not_an_error(tmp_path, word):
    root = make_demo(tmp_path / 'data', captions=CAPTIONS[:3] + [f'Gripper near the handle {word}.'])
    with pytest.raises(demo_first.DemoUnavailable, match='reserved_text'):
        demo_first.freeze('stack_bowls_cabinet', root)


def test_missing_demo_is_unavailable(tmp_path):
    with pytest.raises(demo_first.DemoUnavailable, match='demo_missing'):
        demo_first.freeze('open_drawer', tmp_path / 'nothing')


def test_our_fixed_text_never_trips_the_reserved_words():
    for text in (demo_first.BRIEF, demo_first.README):
        assert withhold_words(text) == text
        demo_first.screen(text, paths=False)
    for text in CAPTIONS:
        assert withhold_words(text) == text
        demo_first.screen(text)


def test_default_data_root_is_outside_the_release_tree():
    import benchmarks.attention_harness as pkg
    from pathlib import Path
    assert not demo_first.default_root().is_relative_to(Path(pkg.__file__).resolve().parents[2])


def test_demo_first_run_gets_the_demo_without_taking_help(tmp_path):
    frozen = demo_first.freeze('stack_bowls_cabinet', make_demo(tmp_path / 'data'))
    r = Rig(tmp_path, 'demo_first', demo=frozen)
    try:
        first = r.helper.initial()
        assert first['delivered'] and first['help_count'] == 0 and 'docs/demo/' in first['content']
        assert r.helper.initial() is None  # once only
        snapshot = r.ledger.snapshot()
        assert snapshot['used']['help'] == 0 and snapshot['remaining']['help'] == 10
        assert not [j for j in r.ledger.jobs() if j['kind'] == 'help']
        assert r.helper.state['demo_dispatched'] is True
        for name in ('docs/demo/demo.mp4', 'docs/demo/keyframes/kf_0000.jpg', 'docs/demo/demo.json', 'docs/demo/README.md'):
            assert (r.ws.ws / name).is_file()
        assert 'docs/demo/' in (r.ws.ws / 'docs/guide.md').read_text()
        saved = json.loads((r.ws.private / demo_first.RECORD).read_text())
        assert saved['episode_index'] == 242 and saved['counts_as_help'] is False and saved['counts_as_attention'] is False
        assert not (r.ws.ws / demo_first.RECORD).exists() and not (r.ws.ws / 'events/demo.json').exists()
        r.reopen()
        assert r.helper.initial() is None  # a resume does not deliver it again
    finally:
        r.close()


def test_demo_first_without_robocasa_demo_still_costs_one_help(tmp_path):
    r = Rig(tmp_path, 'demo_first', demo=dict(content='Bounded demo.'))
    try:
        assert r.helper.initial()['help_count'] == 1 and r.ledger.snapshot()['used']['help'] == 1
    finally:
        r.close()


@pytest.mark.parametrize('policy', ['autonomous', 'reactive_help'])
def test_other_policies_never_get_the_demo(tmp_path, policy):
    frozen = demo_first.freeze('stack_bowls_cabinet', make_demo(tmp_path / 'data'))
    r = Rig(tmp_path, policy, demo=frozen)
    try:
        assert r.helper.initial() is None and not (r.ws.ws / 'docs/demo').exists()
    finally:
        r.close()
