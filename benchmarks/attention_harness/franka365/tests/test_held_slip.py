"""11-27 (owner: "我同意"): three practice killers found in EASY15b.

1 No limit on how far a held object shifts or turns in the hand (was 25 mm / 0.25 rad long, 10 mm / 0.1 rad short;
  97 stack_bowls practices, 13 of 21 measured with the bowl still in both fingers). Only a drop ends the carry.
2 A plain completed base.move_delta (and cuRobo-layer arm call) returns the documented {ok: true, ...}: dispatch passed
  the private receipt through ({"status": "completed"}, no "ok") and result["ok"] raised KeyError (26 practices).
3 Detection results can be read as detection["class_name"] too, as the 11-27 docs say for every return value
  (TypeError 'DetectionValue' object is not subscriptable, 4 practices)."""
import base64
import io
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import executor as ex_mod, worker
from benchmarks.attention_harness.franka365.executor import FrankaExecutor


def holding(monkeypatch, arm_motion, shift):
    import openarm365_dev.attachment as att
    monkeypatch.setattr(att, 'bilateral_contacts', lambda env, finger_geoms: dict(right={7}))  # still in both fingers
    monkeypatch.setattr(att, 'object_pose', lambda env, bid: shift)
    monkeypatch.setattr(ex_mod, 'tcp_pose', lambda env: np.eye(4))
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.arm_motion = arm_motion
    e.env = NS(sim=NS(data=NS(time=0.)), control_timestep=.05)
    e.held = dict(holder='right', target_id=7);e.held_transform = np.eye(4);e.held_missing_since = None
    e.execution_settings = None
    return e


@pytest.mark.parametrize('arm_motion', ['long', 'short'])
def test_1_a_large_shift_in_the_hand_does_not_end_the_carry(monkeypatch, arm_motion):
    from scipy.spatial.transform import Rotation
    shift = np.eye(4);shift[:3, :3] = Rotation.from_rotvec([0, 0, 1.0]).as_matrix();shift[0, 3] = .080
    e = holding(monkeypatch, arm_motion, shift)  # 80 mm and 1 rad: far past both old envelopes
    assert e.planner_attachment() == dict(holder='right', target_id=7)
    assert e.held_shift == pytest.approx([.080, 1.0])


def test_1_a_real_drop_still_returns_dropped(monkeypatch):
    import openarm365_dev.attachment as att
    e = holding(monkeypatch, 'long', np.eye(4))
    monkeypatch.setattr(att, 'bilateral_contacts', lambda env, finger_geoms: dict(right=set()))
    e.planner_attachment();e.env.sim.data.time = .05
    with pytest.raises(ex_mod.HeldObjectDropped):e.planner_attachment()


def receipt_executor():
    """The real FrankaExecutor.receipt: what a plain completed motion returns to dispatch."""
    e = FrankaExecutor.__new__(FrankaExecutor)
    e.epoch, e.sequence, e.physics_steps, e.execution_settings = 'x', 5, 9, None
    e.log = lambda name, value: None
    return e


@pytest.mark.parametrize('group, operation, method', [('arm', 'move_delta', 'move_delta'), ('base', 'move_delta', 'base_move')])
def test_2_a_plain_completion_is_ok_true_for_the_program(group, operation, method):
    from openarm365_dev_v2.perception_boundary import public_action_result
    real = receipt_executor()
    completed = real.receipt('r', 1, after_base_qpos=[0, 0, 0])
    assert completed['status'] == 'completed' and 'ok' not in completed  # the private receipt shape
    executor = NS(no_curobo=False, **{method: lambda *a, **k: completed})
    value = worker.dispatch(None, executor, dict(group=group, operation=operation, args=[.01, 0, 0], kwargs={}, request_id='r'), None)
    assert value is None and public_action_result(value) == dict(ok=True, rejected=False)  # what the program reads
    stopped = dict(ok=False, rejected=False, status='stopped', reason='endpoint_not_reached', receipt=completed)
    executor = NS(no_curobo=False, **{method: lambda *a, **k: stopped})
    value = worker.dispatch(None, executor, dict(group=group, operation=operation, args=[.01, 0, 0], kwargs={}, request_id='r'), None)
    assert public_action_result(value) == dict(ok=False, rejected=False, status='stopped', reason='endpoint_not_reached')


def test_3_detections_read_by_key_and_by_attribute():
    from openarm365_dev_v2 import agent_policy_worker as apw
    apw.np = np  # the worker imports numpy inside main(); masks need it
    buf = io.BytesIO();np.savez(buf, masks=np.ones((2, 2), np.uint8))
    row = dict(class_name='stove knob', confidence=1.0, bbox=[1, 2, 3, 4], pixel_center=[2, 3], has_mask=True,
               mask=dict(data=base64.b64encode(buf.getvalue()).decode()))
    envelope = dict(source='yolo', provider='oracle', camera_id='c', annotated_frame=None,
                    result=dict(detections=[row], image_shape=[2, 2]))
    result = apw.SegmentationValue3D(envelope) if hasattr(apw, 'SegmentationValue3D') else apw.SegmentationValue(envelope)
    d = result.detections[0]
    assert d['class_name'] == d.class_name == 'stove knob' and d.get('confidence') == 1.0 and d.get('nope', 7) == 7
    assert 'bbox' in d and 'nope' not in d and '__dict__' not in d and set(d.keys()) >= {'class_name', 'bbox', 'mask'}
    assert result['detections'][0] is d and result['camera_id'] == 'c'
    for bad in ('nope', '__dict__', '_x', 3):
        with pytest.raises(KeyError):d[bad]
    assert 'mask' not in d.to_dict() and d.to_dict()['class_name'] == 'stove knob'


def test_docs_27e_drop_the_envelope_sentence_and_27d_is_unchanged():
    from benchmarks.attention_harness.franka365 import sdk
    from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISIONS
    assert '2026-11-27e' in SDK_DOCS_REVISIONS  # 27f (test_motion_stops) builds on it
    base = dict(embodiment='franka', sdk_call_limit=80, horizon=2400, attempt_wall_seconds=480, arm_motion='long')
    e = sdk.prompt(dict(base, sdk_docs_revision='2026-11-27e'))
    d = sdk.prompt(dict(base, sdk_docs_revision='2026-11-27d'))
    assert sdk.HELD_SHIFT_TEXT_E in e and 'before the practice fails' not in e and '25 mm' not in e
    assert sdk.limits_text_20261127d(dict(base, sdk_docs_revision='2026-11-27d')) in d and '25 mm / 0.25 rad' in d
    assert d.replace(sdk.limits_text_20261127d(base), sdk.limits_text_20261127e(base)) == e


@pytest.mark.sim
def test_real_scene_a_carry_whose_grip_moved_80_mm_completes(tmp_path):
    """Real kitchen: hold the task object, pretend it was grasped 80 mm / 0.5 rad elsewhere in the hand, move the arm.
    On main the first control step raises 'Held object exceeded the measured grasp envelope'."""
    import math
    from scipy.spatial.transform import Rotation
    from benchmarks.attention_harness.franka365 import names
    from benchmarks.attention_harness.franka365.environment import tcp_pose
    from benchmarks.attention_harness.franka365.tests.test_franka_limits import sim_executor
    env, e = sim_executor(tmp_path)
    try:
        import openarm365_dev.attachment as att
        obj = env.obj_body_id['obj']
        e.held = dict(holder='right', target_id=obj)
        e.held_transform = np.linalg.inv(tcp_pose(env)) @ att.object_pose(env, obj)
        e.held_transform[:3, :3] = e.held_transform[:3, :3] @ Rotation.from_rotvec([0, 0, .5]).as_matrix()
        e.held_transform[0, 3] += .080
        contacts = att.bilateral_contacts
        att.bilateral_contacts = lambda env_, finger_geoms: dict(right={obj})  # the grip itself is not under test
        try:
            home = tcp_pose(env)[:3, 3].copy()
            r = e.move_to((home + [0, 0, .05]).tolist(), None, .5, request_id='up')
        finally:
            att.bilateral_contacts = contacts
        assert r['ok'] in (True, False) and e.failed is False and e.held is not None
    finally:
        e.close();env.close()
    import json
    rows = [json.loads(l) for l in (tmp_path / 'native-physics.jsonl').read_text().splitlines()]
    shifts = [r['held_shift'] for r in rows if r.get('held_shift')]
    assert shifts and max(s[0] for s in shifts) > .05
