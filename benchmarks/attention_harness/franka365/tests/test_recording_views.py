"""Display recordings and state evidence with fake rendering; no GPU or physics."""
import json
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import extra_views, worker
from benchmarks.attention_harness.robocasa365.human_camera import SOURCE
from benchmarks.attention_harness.robocasa365.recording import finalize_recording


def fake_env():
    calls = []
    def render(width, height, camera_name=None, depth=False):
        calls.append((width, height, camera_name, depth))
        return np.full((height, width, 3), len(calls), dtype=np.uint8)
    return NS(sim=NS(render=render, data=NS(qpos=np.array([.123456789, -.123456789])),
                     _render_context_offscreen=NS(cam=NS())),
              model=NS(get_xml=lambda: '<mujoco/>'), franka_camera_size=(320, 240)), calls


def test_franka_wrist_render_live_folders_and_saved_manifest(tmp_path):
    env, calls = fake_env()
    views = extra_views.ExtraViews(env, tmp_path, {}, 'e'*32)
    for seq in (0, 4):
        views.capture(seq)
    assert calls == [(960, 540, 'robot0_eye_in_hand', False)]*2
    assert {p.name for p in (tmp_path/'recording_views').iterdir()} == {'left_wrist'}
    assert {p.name for p in (tmp_path/'live/views').iterdir()} == {'left_wrist'}
    assert json.loads((tmp_path/'live/views.json').read_text())['views'] == {
        'external': {'label': 'Overview'}, 'left_wrist': {'label': 'Wrist'}}
    frames = tmp_path/'recording_frames'
    frames.mkdir()
    (frames/'frames.jsonl').write_text(''.join(json.dumps(dict(physical_sequence=s, trace_seconds=s*.05))+'\n' for s in (0, 4)))
    (tmp_path/'advisor_replay.mp4').write_bytes(b'main')
    manifest = extra_views.finalize_extra_views(tmp_path)
    assert json.loads((tmp_path/'camera_views.json').read_text()) == manifest
    assert manifest['views'] == {
        'external': dict(extra_views.EXTERNAL, video='advisor_replay.mp4', status='saved'),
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
