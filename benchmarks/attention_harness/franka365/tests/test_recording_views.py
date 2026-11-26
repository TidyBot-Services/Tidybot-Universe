"""Display recordings and state evidence with fake rendering; no GPU or physics."""
import json
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import extra_views, worker
from benchmarks.attention_harness.robocasa365.human_camera import SOURCE
from benchmarks.attention_harness.robocasa365.recording import finalize_recording
from openarm365_dev_v2 import extra_views as shared


@pytest.fixture(autouse=True)
def finish_live_publications(monkeypatch):
    yield
    assert shared.flush(5)


def fake_env():
    calls = []
    def render(width, height, camera_name=None, depth=False):
        calls.append((width, height, camera_name, depth))
        return np.full((height, width, 3), len(calls), dtype=np.uint8)
    return NS(sim=NS(render=render, data=NS(qpos=np.array([.123456789, -.123456789])),
                     _render_context_offscreen=NS(cam=NS(lookat=np.zeros(3)))),
              model=NS(get_xml=lambda: '<mujoco/>'), franka_camera_size=(320, 240)), calls


def test_franka_wrist_render_live_folders_and_saved_manifest(tmp_path):
    env, calls = fake_env()
    views = extra_views.ExtraViews(env, tmp_path, {}, 'e'*32)
    for seq in (0, 4):
        views.capture(seq)
    assert calls == [(960, 540, None, False), (960, 540, None, False),
                     (960, 540, 'robot0_eye_in_hand', False)]*2
    assert {p.name for p in (tmp_path/'recording_views').iterdir()} == {'side', 'top', 'left_wrist'}
    assert {p.name for p in (tmp_path/'live/views').iterdir()} == {'side', 'top', 'left_wrist'}
    assert json.loads((tmp_path/'live/views.json').read_text())['views'] == {
        'external': {'label': 'Overview'}, 'side': {'label': 'Side'},
        'top': {'label': 'Top-down'}, 'left_wrist': {'label': 'Wrist'}}
    frames = tmp_path/'recording_frames'
    frames.mkdir()
    (frames/'frames.jsonl').write_text(''.join(json.dumps(dict(physical_sequence=s, trace_seconds=s*.05))+'\n' for s in (0, 4)))
    (tmp_path/'advisor_replay.mp4').write_bytes(b'main')
    manifest = extra_views.finalize_extra_views(tmp_path)
    assert json.loads((tmp_path/'camera_views.json').read_text()) == manifest
    assert manifest['views'] == {
        'external': dict(extra_views.EXTERNAL, video='advisor_replay.mp4', status='saved'),
        **{key: dict(label=label, name='free', width=960, height=540,
                     video=f'advisor_replay_{key}.mp4', status='saved', frame_count=2,
                     error=None, physical_sequences=[0, 4]) for key,label in [('side','Side'),('top','Top-down')]},
        'left_wrist': dict(label='Wrist', name='robot0_eye_in_hand', width=960, height=540,
                           video='advisor_replay_left_wrist.mp4', status='saved', frame_count=2,
                           error=None, physical_sequences=[0, 4])}


def test_worker_native_recording_and_full_scene_evidence(tmp_path):
    env, calls = fake_env()
    context = worker.recording_context(tmp_path, {})
    capture = worker.recording_capture(env, tmp_path, context, 'e'*32)
    assert (tmp_path/'scene.xml').read_text() == '<mujoco/>'
    capture(0)
    capture(1)  # Policy/control stepping stays independent of the display stride.
    env.sim.data.qpos[:] = [.6, -.6]
    capture(4)
    capture(6, boundary=True)
    capture(6, boundary=True)  # The recording helpers deduplicate repeated boundaries.
    assert calls == [(1920, 1080, 'robot0_agentview_center', False),
                     (960, 540, None, False), (960, 540, None, False),
                     (960, 540, 'robot0_eye_in_hand', False)]*3
    assert env.franka_camera_size == (320, 240)
    scene = [json.loads(line) for line in (tmp_path/'scene-qpos.jsonl').read_text().splitlines()]
    assert [r['sequence'] for r in scene] == [0, 4, 6, 6]
    assert scene[0]['qpos'] == [.123457, -.123457]
    assert scene[-1]['qpos'] == [.6, -.6]
    rows = [json.loads(line) for line in (tmp_path/'recording_frames/frames.jsonl').read_text().splitlines()]
    assert [r['physical_sequence'] for r in rows] == [0, 4, 6]
    assert all((r['source'], r['width'], r['height']) == (SOURCE, 1920, 1080) for r in rows)
    receipt = finalize_recording(tmp_path, context, 'completed')
    assert receipt['video_saved'], receipt
    assert (receipt['source'], receipt['source_width'], receipt['source_height']) == (SOURCE, 1920, 1080)


@pytest.mark.parametrize('fault', ['constructor', 'capture', 'scene_state'])
def test_display_and_scene_state_failures_do_not_fail_run(tmp_path, monkeypatch, fault):
    env, calls = fake_env()
    def fail(*args, **kwargs):
        raise RuntimeError('display fault')
    if fault == 'constructor':
        monkeypatch.setattr(extra_views, 'ExtraViews', fail)
    elif fault == 'capture':
        monkeypatch.setattr(extra_views.ExtraViews, 'capture', fail)
    else:
        (tmp_path/'scene-qpos.jsonl').mkdir()  # Writing a state row fails independently of RGB.
    capture = worker.recording_capture(env, tmp_path, worker.recording_context(tmp_path, {}), 'e'*32)
    capture(0)
    assert calls[0] == (1920, 1080, 'robot0_agentview_center', False)
    assert (tmp_path/'recording_frames/000000.jpg').is_file()


def test_worker_publishes_live_jpeg_on_capture_cadence_and_monitor_serves_it(tmp_path):
    import hashlib
    from benchmarks.attention_harness.dev_live_monitor import live, agent_response
    env, calls = fake_env()
    root = tmp_path/'cell'
    evidence = root/'agent/private/executions/e000001/franka365-dev-live'
    evidence.mkdir(parents=True)
    context = dict(worker.recording_context(evidence, {}), dev_version='2')
    episode = 'e'*32
    capture = worker.recording_capture(env, evidence, context, episode)
    capture(0)
    assert shared.flush(5)
    initial = (evidence/'live/latest.json').read_bytes()
    capture(1)
    assert (evidence/'live/latest.json').read_bytes() == initial
    for seq in (4, 8, 12):
        capture(seq)
        assert shared.flush(5)  # Ensure three completed publications when checking keep=LIVE_KEEP.
    capture(13, boundary=True)
    assert shared.flush(5)
    meta = json.loads((evidence/'live/latest.json').read_text())
    assert (meta['sequence'], meta['control_step'], meta['version'], meta['episode_id']) == (13, 13, 2, episode)
    image = evidence/'live'/meta['file']
    from PIL import Image
    assert Image.open(image).size == (1280, 720)
    assert Image.open(evidence/'recording_frames/000004.jpg').size == (1920, 1080)
    assert image.read_bytes() != (evidence/'recording_frames/000004.jpg').read_bytes()
    assert meta['sha256'] == hashlib.sha256(image.read_bytes()).hexdigest()
    assert len(list((evidence/'live').glob('frame-*.jpg'))) == 3
    assert len([c for c in calls if c[0] == 1920]) == 5  # no extra live render
    cell = dict(experiment_id='exp', key='key', state='running', artifact_dir=str(root),
                active_episode=str(evidence), active_version=2)
    store = NS(cell=lambda key: cell)
    assert live(store, 'exp', 'key')[1]['state'] == 'live'
    assert live(store, 'exp', 'key')[2] == image
    # The Agent route discovers a Franka episode through the same active-try contract.
    from unittest.mock import patch
    with patch('benchmarks.attention_harness.dev_agent_try_story.active_execution', return_value='e000001'):
        assert agent_response(cell, image=True)[0] == image.read_bytes()
        assert agent_response(cell, image=True, query={'view':['left_wrist']})[2] == 200
    cell['state'] = 'completed'
    assert live(store, 'exp', 'key')[1]['state'] == 'terminal_saved'
    assert agent_response(cell)[0]['state'] == 'terminal_saved'


def test_live_publication_fault_does_not_disable_recording_or_wrist(tmp_path):
    env, calls = fake_env()
    # The extra-view directories still work, but publication of Overview fails.
    (tmp_path/'live').mkdir()
    (tmp_path/'live/latest.tmp').mkdir()
    capture = worker.recording_capture(env, tmp_path, worker.recording_context(tmp_path, {}), 'e'*32)
    capture(0)
    assert shared.flush(5)
    assert (tmp_path/'recording_frames/000000.jpg').is_file()
    assert (tmp_path/'live/views/left_wrist/latest.json').is_file()
    assert 'IsADirectoryError' in shared.last_live_error
    assert not (tmp_path/'live/error.json').exists()


def test_overview_publisher_fallback_keeps_identity_and_adds_source_size(tmp_path, monkeypatch):
    from openarm365_dev_v2 import extra_views as shared
    import hashlib
    directory = tmp_path/'recording_frames'; directory.mkdir()
    (directory/'000000.jpg').write_bytes(b'already encoded JPEG')
    recorder = NS(directory=directory, count=1, last_sequence=4)
    monkeypatch.setattr(shared.time, 'monotonic', lambda: 12.)
    monkeypatch.setattr(shared.time, 'time', lambda: 34.)
    assert shared.publish_recorded_frame(recorder, tmp_path, {'dev_version':'2'}, 'e'*32, 4)
    assert shared.flush(5)
    expected = {'episode_id':'e'*32, 'version':2, 'sequence':4, 'control_step':4,
                'monotonic':12., 'wall_time':34., 'file':'frame-000004.jpg',
                'sha256':hashlib.sha256(b'already encoded JPEG').hexdigest(),
                'source_width':1920, 'source_height':1080}
    assert (tmp_path/'live/latest.json').read_text() == json.dumps(expected)
    assert not shared.publish_recorded_frame(recorder, tmp_path, {}, 'e'*32, 5)


def test_scene_xml_is_the_model_the_sim_runs(tmp_path):
    """11-26 (user: the 3D kettle was 1.5 m from the overview): create_env replays the scene record's own model into
    env.sim; env.model is the kitchen robosuite.make sampled before that, with other appliance placements."""
    env, _ = fake_env()
    env.scene_xml = '<mujoco model="replayed"/>'
    worker.recording_capture(env, tmp_path, worker.recording_context(tmp_path, {}), 'e'*32)
    assert (tmp_path/'scene.xml').read_text() == '<mujoco model="replayed"/>'
