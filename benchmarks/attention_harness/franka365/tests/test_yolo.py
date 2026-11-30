"""Offline YOLO integration: fake MuJoCo/rendering only, no GPU or sockets."""
import copy
import hashlib
import json
import math
import sys
import subprocess
import time
import types
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from benchmarks.attention_harness.franka365.oracle_perception import FrankaPerception, CAMERAS
from benchmarks.attention_harness.franka365 import worker
from benchmarks.attention_harness.franka365.agent_sdk import build_sdk
from benchmarks.attention_harness.franka365.perception_boundary import vision_record
from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy
from openarm365_dev_v2.agent_probe import state_fingerprint
from openarm365_dev_v2.perception_boundary import public_observation, public_probe_reply, public_sdk_events
from tidybot_sdk.perception import ModeBoundPerceptionBackend
from tidybot_sdk.yolo import SegmentationResult, SegmentationResult3D


class Drawer:
    name = 'private_drawer'
    root_body = 'drawer_root'

    def get_door_state(self, *args):
        raise AssertionError('fixture state is private')


@pytest.fixture
def scene(tmp_path, monkeypatch):
    # robosuite segmentation is (objtype, objid), with bottom-up rows.
    monkeypatch.setitem(sys.modules, 'mujoco', NS(mjtObj=NS(mjOBJ_GEOM=5)))
    model = NS(ngeom=3, geom_bodyid=np.array([1, 2, 3]),
               body_parentid=np.array([0, 0, 0, 2]), geom_group=np.array([1, 1, 1]),
               cam_fovy=np.array([40., 50., 60., 70.]))
    model.body_name2id = {'apple_root': 1, 'drawer_root': 2}.__getitem__
    model.camera_name2id = list(CAMERAS.values())[2:].index  # four native cameras
    model.geom_id2name = lambda i: ['obj_visual', 'private_drawer_base', 'private_drawer_handle_visual'][i]
    model.body_id2name = lambda i: ['world', 'apple_root', 'drawer_root', 'private_drawer_handle'][i]
    data = NS(body_xpos=np.array([[0., 0., 0.], [.2, .1, .5], [0., .4, .5], [0., .4, .6]]),
              geom_xpos=np.array([[.2, .1, .5], [0., .4, .5], [0., .4, .6]]),
              cam_xpos=np.array([[.1, -.2, 3.]] * 4),
              cam_xmat=np.array([Rotation.from_euler('z', a).as_matrix().ravel()
                                 for a in (0., .2, -.3, .5)]),
              qpos=np.zeros(2), qvel=np.zeros(2), ctrl=np.zeros(2),
              qacc_warmstart=np.array([.12, .34]), time=0.)
    calls = []
    ids = np.full((480, 640), -1, dtype=int)
    ids[70:80, 110:120] = 0
    ids[180:190, 210:220] = 1
    ids[190:200, 210:220] = 2
    def render(width, height, *, camera_name, depth=False, segmentation=False):
        calls.append((width, height, camera_name, depth, segmentation))
        assert (width, height, depth) == (640, 480, False)
        if segmentation:
            return np.stack([np.full_like(ids, 5), ids], axis=-1)[::-1].copy()
        return np.zeros((height, width, 3), dtype=np.uint8)
    sim = NS(model=model, data=data, render=render,
             forward=lambda: pytest.fail('vision must not call forward'),
             _render_context_offscreen=NS(vopt=NS(geomgroup=np.array([0, 1, 0, 0, 0, 0]))))
    drawer = Drawer()
    env = NS(sim=sim, objects={'obj': NS(root_body='apple_root')},
             fixtures={'private': drawer}, fixture_refs={'task_target': (drawer, {})},
             get_obj_lang=lambda name: 'apple', franka_camera_size=(320, 240))
    executor = NS(sequence=0, physics_steps=0, held=None)
    provider = FrankaPerception(env, executor, tmp_path)
    executor.perception = ModeBoundPerceptionBackend(executor, mode='vision',
        target='robocasa_sim', provider=provider)
    return NS(env=env, executor=executor, provider=provider, calls=calls, ids=ids)


@pytest.mark.parametrize('camera', list(CAMERAS))
def test_named_cameras_masks_labels_projection_and_current_extrinsics(scene, camera):
    s = scene
    before = state_fingerprint(s.env, s.executor)
    result = s.executor.perception.segment_camera_3d('the apples, drawer handle', camera, mask_format='raw')
    assert isinstance(result, SegmentationResult3D)
    assert set(result.class_names) == {'apple', 'drawer handle'}
    det = result.get_closest('apple')
    assert det.bbox == [110, 70, 120, 80]  # renderer row flip
    assert det.mask.dtype == np.float32 and det.mask.shape == (480, 640)
    np.testing.assert_array_equal(det.mask, s.ids == 0)
    expected = s.env.sim.data.body_xpos[1]
    np.testing.assert_allclose(s.executor.perception.to_world(det, camera), expected, atol=1e-12)
    # Independently project in MuJoCo coordinates (-z forward, +y up), then
    # unproject in image/optical coordinates (+y down). No render needed.
    cid = s.env.sim.model.camera_name2id(CAMERAS[camera])
    d, m = s.env.sim.data, s.env.sim.model
    mj_point = d.cam_xmat[cid].reshape(3, 3).T @ (expected - d.cam_xpos[cid])
    focal = 480 / (2 * math.tan(math.radians(m.cam_fovy[cid]) / 2))
    depth = -mj_point[2]
    u, v = 320 + focal * mj_point[0] / depth, 240 - focal * mj_point[1] / depth
    optical = [float(x) for x in ((u - 320) * depth / focal, (v - 240) * depth / focal, depth)]
    np.testing.assert_allclose(det.position_3d, optical, atol=1e-12)
    np.testing.assert_allclose(s.provider.to_world({'position_3d': optical}, camera), expected, atol=1e-12)
    assert result.intrinsics == dict(fx=focal, fy=focal, ppx=320, ppy=240,
                                     width=640, height=480, depth_scale=1.)
    assert det.pixel_center == [int(u), int(v)]
    assert state_fingerprint(s.env, s.executor) == before
    # Base/camera moves between calls: both translation and rotation are live.
    d.cam_xpos[cid] += [.3, -.2, .1]
    d.cam_xmat[cid] = Rotation.from_euler('zy', [.4, .15]).as_matrix().ravel()
    second = s.executor.perception.segment_camera_3d('apple', camera).detections[0]
    assert second.position_3d != det.position_3d
    np.testing.assert_allclose(s.provider.to_world(second, camera), expected, atol=1e-12)
    assert all(row[:2] == (640, 480) and row[2] == CAMERAS[camera] for row in s.calls)


def test_visibility_threshold_role_filter_generic_fixtures_and_mask_formats(scene):
    s = scene
    assert {t.label for t in s.provider._targets()} == {'apple', 'drawer', 'drawer handle'}
    s.env.fixtures = {}  # task fixture_refs alone also works, with no task alias leakage
    assert {t.label for t in s.provider._targets(objects=False)} == {'drawer', 'drawer handle'}
    for fmt in ('none', 'npz', 'raw'):
        result = s.executor.perception.segment_camera('drawer handle', mask_format=fmt)
        assert isinstance(result, SegmentationResult)
        assert result.detections[0].has_mask == (fmt != 'none')
    s.ids[s.ids == 0] = -1
    s.ids[1:4, 1:14] = 0  # 39 pixels is below visibility threshold
    assert s.provider.segment_camera_3d('apple').detections == []
    s.ids[4, 1] = 0
    assert len(s.provider.segment_camera_3d('apple').detections) == 1
    s.env.get_obj_lang = lambda _: 'obj'
    assert not s.provider.segment_camera_3d('obj').detections


def test_collision_handle_pass_restores_options_and_fingerprint(scene):
    s = scene
    s.env.sim.model.geom_group[2] = 0
    saved = s.env.sim._render_context_offscreen.vopt.geomgroup.copy()
    before = state_fingerprint(s.env, s.executor)
    assert s.provider.segment_camera_3d('drawer handle').class_names == ['drawer handle']
    np.testing.assert_array_equal(s.env.sim._render_context_offscreen.vopt.geomgroup, saved)
    assert state_fingerprint(s.env, s.executor) == before


def test_provider_rejects_wrong_resolution_and_detects_render_mutation(scene, monkeypatch):
    s = scene
    monkeypatch.setattr(s.provider, '_render', lambda _: (np.zeros((240, 320, 3)), s.ids))
    with pytest.raises(ValueError, match='640x480'):
        s.provider.segment_camera_3d('apple')
    def mutate(_):
        s.env.sim.data.qacc_warmstart[0] += 1.
        raise ValueError('render failed')
    monkeypatch.setattr(s.provider, '_render', mutate)
    with pytest.raises(RuntimeError, match='perception_mutated_scene'):
        s.provider.segment_camera_3d('apple')


def test_public_boundary_wrong_resolution_leaks_and_nonfinite_rejected(scene):
    s = scene
    s.provider.segment_camera_3d('obj, apple, drawer handle', 'robot0_eye_in_hand')
    raw = s.provider.last_record
    public = vision_record(raw)
    assert 'text_prompt' not in public
    assert public['result']['total_masks'] == 0
    assert all(row['mask'] is None for row in public['result']['detections'])
    assert not any(word in json.dumps(public) for word in ('obj_visual', 'private_drawer', 'task_target'))
    for change in (
        lambda r: r['result'].update(image_shape=[240, 320, 3]),
        lambda r: r['result']['intrinsics'].update(width=320),
        lambda r: r['result']['detections'][0].update(object_pose=[99.] * 3),
        lambda r: r['result']['detections'][0].update(class_name='obj'),
        lambda r: r['result']['detections'][0].update(position_3d=[float('nan'), 0., 1.]),
        lambda r: r.update(camera_id='left_wrist'),
        lambda r: r['annotated_frame'].update(file='perception/000001-../../private.jpg'),
    ):
        bad = copy.deepcopy(raw); change(bad)
        with pytest.raises(ValueError):
            vision_record(bad)
    with pytest.raises(ValueError):
        s.provider.to_world({'position_3d': [0., float('inf'), 1.]}, 'overview')


def test_worker_agent_sdk_probe_and_public_event_end_to_end(scene, monkeypatch):
    s = scene
    monkeypatch.setattr('benchmarks.attention_harness.franka365.sensors.robot_observation', lambda *a: {})
    def request(group, op, args=(), kwargs=None):
        return worker.dispatch(s.env, s.executor, dict(request_id='read', group=group, operation=op,
            args=args, kwargs=kwargs or {}), 'episode', agent_mode=True, instruction='Open the drawer.')
    events = []
    sdk = build_sdk(NS(rpc=request), events.append)
    initial = request('owner', 'observe')
    assert public_observation(initial)['perception']['camera_id'] == 'overview'
    before = state_fingerprint(s.env, s.executor)
    record = sdk.yolo.segment_camera_3d('drawer handle', 'robot0_eye_in_hand')
    routed = request('owner', 'yolo_segment_camera_3d', ('drawer handle', 'robot0_eye_in_hand'))
    assert record['result']['detections'] == routed['result']['detections']
    point = sdk.yolo.to_world(record['result']['detections'][0], 'robot0_eye_in_hand')
    np.testing.assert_allclose(point, s.env.sim.data.geom_xpos[2], atol=1e-12)
    assert public_sdk_events(events)[0]['result']['camera_id'] == 'robot0_eye_in_hand'
    assert public_sdk_events(public_sdk_events(events)) == public_sdk_events(events)
    for op, payload in [('observe', {}), ('segment_camera_3d',
                        dict(text_prompt='drawer handle', camera_id='robot0_eye_in_hand'))]:
        reply = request('owner', 'agent_probe', kwargs=dict(op=op, payload=payload))
        assert public_probe_reply(op, reply)['perception']['result']['detections']
    final = request('owner', 'observe')
    assert public_observation(final)['perception']['result']['detections']
    assert state_fingerprint(s.env, s.executor) == before
    for group, op in [('yolo', 'get_masks'), ('owner', 'yolo_get_masks')]:
        with pytest.raises(ValueError):
            request(group, op)


def test_validator_allows_result_helpers_but_rejects_rpc_helpers():
    source = '''from robot_sdk import yolo
r = yolo.segment_camera_3d('drawer handle', 'overview')
r.get_by_class('drawer handle')
d = r.get_closest('drawer handle')
r.get_masks()
r.get_mask_for('drawer handle')
r.get_combined_mask(threshold=0.5)
yolo.to_world(d, 'overview')
'''
    validate_generated_policy(source)
    for method in ('get_by_class', 'get_closest', 'get_masks', 'get_mask_for',
                   'get_combined_mask', 'segment_image', 'health_check', '_camera'):
        with pytest.raises(Exception):
            validate_generated_policy('from robot_sdk import yolo\nyolo.' + method + '()')


def test_sdk_seals_follow_current_text_and_metadata():
    from benchmarks.attention_harness.dev_tasks import dev_sdk, dev_sdk_prompt, dev_sdk_seal, verify_dev_sdk_seal
    config = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920)
    seal = dev_sdk_seal(config)
    config.update(seal)
    verify_dev_sdk_seal(config)
    assert seal['dev_sdk_prompt_sha256'] == hashlib.sha256(dev_sdk_prompt(config).encode()).hexdigest()
    metadata = json.dumps(dev_sdk(config), ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    assert seal['dev_sdk_metadata_sha256'] == hashlib.sha256(metadata).hexdigest()
    assert 'yolo' in dev_sdk(config)['groups']
    assert dev_sdk(config)['yolo']['cameras'] == list(CAMERAS)
    interface = json.dumps(dict(contract=dev_sdk(config), prompt=dev_sdk_prompt(config)),
                           ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    assert seal['dev_sdk_sha256'] == hashlib.sha256(interface).hexdigest()


def test_raw_camera_default_matches_yolo_resolution(scene):
    import inspect
    from benchmarks.attention_harness.franka365.environment import create_env
    from benchmarks.attention_harness.franka365.sensors import camera_frame
    defaults = inspect.signature(create_env).parameters
    assert (defaults['camera_width'].default, defaults['camera_height'].default) == (640, 480)
    scene.env.franka_camera_size = (640, 480)
    frame = camera_frame(scene.env)
    assert (frame['width'], frame['height'], frame['encoding']) == (640, 480, 'png')


def test_probe_validation_uses_franka_camera_surface(scene):
    from benchmarks.attention_harness.franka365.agent_probe import validate
    from benchmarks.attention_harness.dev_agent_adapters import Prober
    prober = object.__new__(Prober)
    prober.config = dict(embodiment='franka')
    for camera in CAMERAS:
        prober.validate('segment_camera_3d', dict(text_prompt='drawer handle', camera_id=camera))
    for payload in ({}, [], dict(text_prompt=3), dict(text_prompt='a', camera_id='left_wrist'),
                    dict(text_prompt='a', hidden=True)):
        with pytest.raises(ValueError):
            validate('segment_camera_3d', payload)


def test_cli_native_camera_choices_are_franka_only(tmp_path, monkeypatch):
    from benchmarks.attention_harness import dev_agent_tools as cli
    root = tmp_path/'workspace'
    (root/'docs').mkdir(parents=True)
    monkeypatch.setattr(cli, '__file__', str(root/'docs/devtool.py'))
    (root/'rpc/requests').mkdir(parents=True)
    monkeypatch.setattr(cli, 'wait', lambda *a: dict(status='completed'))
    monkeypatch.setattr(sys, 'argv', ['devtool.py', 'segment_camera_3d', '--text-prompt',
                                    'drawer handle', '--camera-id', 'robot0_eye_in_hand'])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    (root/'task.json').write_text(json.dumps(dict(embodiment='franka')))
    assert cli.main() == 0
    request = json.loads(next((root/'rpc/requests').glob('*.json')).read_bytes())
    assert request['payload'] == dict(text_prompt='drawer handle', camera_id='robot0_eye_in_hand')


def test_actual_policy_values_and_pure_helpers_over_pipe(scene, tmp_path):
    from benchmarks.attention_harness.franka365.runtime import execute_policy
    from openarm365_dev_v2.worker import perception_call
    s = scene
    calls, events = [], []
    def rpc(group, op, args, kwargs):
        assert group == 'yolo'
        calls.append(op)
        return perception_call(s.executor.perception, op, args, kwargs)
    source = '''from robot_sdk import yolo
r = yolo.segment_camera_3d('drawer handle', 'robot0_eye_in_hand', mask_format='npz')
print(r.source, r.provider, r.camera_id, r.image_shape)
print(r.class_names, r.get_by_class('drawer handle')[0].class_name)
d = r.get_closest('drawer handle')
print(d.mask.dtype, d.mask.shape, r.get_masks()[0].shape)
print(r.get_mask_for('drawer handle').shape, r.get_combined_mask().dtype)
print(yolo.to_world(d, 'robot0_eye_in_hand'))
two = yolo.segment_camera('apple', 'overview', mask_format='raw')
print(two.get_by_class('apple')[0].mask.shape, two.get_combined_mask().dtype)
'''
    before = state_fingerprint(s.env, s.executor)
    outcome = execute_policy(code=source, sdk=build_sdk(NS(rpc=rpc), events.append), context={},
        deadline=time.monotonic() + 10, stderr_path=tmp_path/'stderr', unsafe_test_transport=True)
    assert (outcome.status, outcome.call_count) == ('completed', 3), (tmp_path/'stderr').read_text()
    assert calls == ['segment_camera_3d', 'to_world', 'segment_camera']
    output = (tmp_path/'policy-stdout.txt').read_text()
    assert 'vision oracle robot0_eye_in_hand (480, 640, 3)' in output
    assert 'float32 (480, 640)' in output and 'uint8' in output
    assert state_fingerprint(s.env, s.executor) == before


def test_shared_openarm_default_results_match_head_bytes(scene, tmp_path, monkeypatch):
    """Compare the shared default branch with starting source, using identical fakes."""
    import openarm365_dev_v2.oracle_perception as current_oracle
    import openarm365_dev_v2.perception_boundary as current_boundary
    def baseline(name):
        source = subprocess.check_output(['git', 'show', '2c07381:openarm365_dev_v2/' + name + '.py'], text=True)
        module = types.ModuleType('openarm365_dev_v2._baseline_' + name)
        module.__package__ = 'openarm365_dev_v2'
        module.__file__ = str(Path(current_oracle.__file__).with_name(name + '.py'))
        sys.modules[module.__name__] = module
        try:
            exec(compile(source, module.__file__, 'exec'), module.__dict__)
        finally:
            del sys.modules[module.__name__]
        return module
    old_oracle, old_boundary = baseline('oracle_perception'), baseline('perception_boundary')
    # Exclude elapsed time from byte comparison, keeping all schemas/masks/audit data.
    monkeypatch.setattr(current_oracle.time, 'perf_counter', lambda: 1.)
    s = scene
    s.env.obj_body_id = {'obj': 1}
    for op in ('segment_camera_3d', 'segment_camera'):
        records = []
        for module in (old_oracle, current_oracle):
            provider = module.OraclePerception(s.env, s.executor, tmp_path)
            getattr(provider, op)('apple, drawer handle', 'overview', mask_format='npz')
            records.append(provider.last_record)
        assert json.dumps(records[0], sort_keys=True) == json.dumps(records[1], sort_keys=True)
        assert json.dumps(old_boundary.vision_record(records[0]), sort_keys=True) == json.dumps(
            current_boundary.vision_record(records[1]), sort_keys=True)
    for camera in ('unknown', 'robot0_agentview_left'):
        errors = []
        for module in (old_oracle, current_oracle):
            with pytest.raises(ValueError) as exc:
                module.OraclePerception(s.env, s.executor, tmp_path)._camera(camera)
            errors.append(str(exc.value))
        assert errors[0] == errors[1]
