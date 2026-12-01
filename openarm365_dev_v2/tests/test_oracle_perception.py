"""Only a tiny MJCF scene. Never imports or constructs a RoboCasa environment.

Run: MUJOCO_GL=egl /usr/bin/python3 -m unittest openarm365_dev_v2.tests.test_oracle_perception -v
"""
import ast
import dataclasses
import inspect
import json
import os
os.environ.setdefault('MUJOCO_GL', 'egl')
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import mujoco
import numpy as np

from openarm365_dev_v2.agent_probe import state_fingerprint
from openarm365_dev_v2.oracle_perception import OraclePerception, CAMERAS, matches, normalize
from tidybot_sdk.perception import ModeBoundPerceptionBackend
from tidybot_sdk.yolo import Detection, Detection3D, SegmentationResult, SegmentationResult3D, CalibratedRobotExtrinsics

MJCF = '''<mujoco><visual><global offwidth="640" offheight="480"/></visual><worldbody>
<light pos="0 0 4"/>
<camera name="robot0_agentview_left" pos="0.1 -0.2 3" euler="0 0 0.3" fovy="50"/>
<body name="visible" pos="0.5 0.1 0.4"><freejoint/><geom name="visible_g" type="box" size=".15 .15 .15" rgba="1 0 0 1"/></body>
<body name="hidden" pos="-.5 0 .3"><geom type="box" size=".10 .10 .10"/></body>
<geom name="occluder" type="box" pos="-.5 0 1.2" size=".35 .35 .10" rgba="0 0 1 1"/>
<body name="outside" pos="5 0 .3"><geom type="box" size=".1 .1 .1"/></body>
<body name="fixture" pos="0 .7 .4"><geom name="fixture_base" type="box" size=".2 .15 .05"/>
<body name="part" pos="0 0 .15"><geom name="fixture_handle_main" type="box" size=".15 .03 .03"/></body></body>
</worldbody></mujoco>'''


class TinySim:
    """Adapter with robosuite's bottom-up RGB and (objtype,objid) segmentation."""
    def __init__(self, xml=MJCF):
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        self.renderer = mujoco.Renderer(self.model, height=480, width=640)
        self._render_context_offscreen = NS(vopt=mujoco.MjvOption())

    def render(self, width, height, *, camera_name, depth=False, segmentation=False):
        assert (width, height, depth) == (640, 480, False)
        self.renderer.disable_segmentation_rendering()
        self.renderer.update_scene(self.data, camera=camera_name,
                                   scene_option=self._render_context_offscreen.vopt)
        if segmentation: self.renderer.enable_segmentation_rendering()
        out = self.renderer.render().copy()
        if segmentation: out = out[..., ::-1]
        return out[::-1].copy()

    def close(self): self.renderer.close()


class Sink:
    name = 'fixture'
    root_body = 'fixture'

    def get_door_state(self, *_): raise AssertionError('fixture state must never be read')


def tiny_env():
    sim = TinySim()
    ids = {role: mujoco.mj_name2id(sim.model, mujoco.mjtObj.mjOBJ_BODY, body)
           for role, body in [('obj', 'visible'), ('distr_counter', 'hidden'), ('container', 'outside')]}
    labels = {'obj': 'apple', 'distr_counter': 'mug', 'container': 'bin'}
    return NS(sim=sim, obj_body_id=ids, get_obj_lang=labels.__getitem__, fixtures={'sink': Sink()})


class OracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.env = tiny_env()
    @classmethod
    def tearDownClass(cls): cls.env.sim.close()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='oracle-unit-')
        self.root = Path(self.temporary.name)
        self.executor = NS(sequence=0, physics_steps=0, held=None)
        self.provider = OraclePerception(self.env, self.executor, self.root)
        self.backend = ModeBoundPerceptionBackend(self.executor, mode='vision', target='robocasa_sim', provider=self.provider)
    def tearDown(self): self.temporary.cleanup()

    def test_visibility_occlusion_frustum_and_no_role_names(self):
        before = state_fingerprint(self.env, self.executor)
        result = self.backend.segment_camera_3d('apple, mug, bin')
        self.assertEqual(result.class_names, ['apple'])
        self.assertEqual(state_fingerprint(self.env, self.executor), before)
        self.assertEqual(result.detections[0].confidence, 1.0)
        self.assertTrue(all(role not in json.dumps(result.to_dict()) for role in ('obj', 'distr_counter', 'container')))
        self.assertEqual(self.backend.segment_camera_3d('obj').detections, [])

    def test_camera_optical_to_world_within_one_mm(self):
        det = self.backend.segment_camera_3d('apple').get_closest('apple')
        expected = self.env.sim.data.xpos[self.env.obj_body_id['obj']]
        np.testing.assert_allclose(self.backend.to_world(det, 'overview'), expected, atol=.001)
        self.assertEqual(det.depth_meters, det.position_3d[2])
        self.assertGreater(det.position_3d[2], 0)
        self.assertEqual(self.backend.to_world(dataclasses.asdict(det), 'overview'), self.backend.to_world(det, 'overview'))

    def test_prompt_exact_synonym_article_plural_unknown(self):
        for prompt in ('APPLE', 'the apples', 'an apple', 'a apple, unknown'):
            self.assertEqual(self.backend.segment_camera_3d(prompt).class_names, ['apple'])
        for prompt in ('appl', 'fruit', '', 'obj', 'distr_counter'):
            self.assertEqual(self.backend.segment_camera_3d(prompt).detections, [])
        for a, b in [('a cup', 'mug'), ('the cups', 'mug'), ('the taps', 'faucet'), ('trash cans', 'bin')]:
            self.assertTrue(matches(a, b)); self.assertTrue(matches(b, normalize(a)))
        self.assertFalse(matches('fruit', 'apple'))

    def test_synthetic_synonym_returns_matching_detection(self):
        with patch.object(self.env, 'get_obj_lang', lambda _: 'mug'):
            self.assertEqual(self.backend.segment_camera_3d('the cups').class_names, ['mug'])

    def test_fixture_and_handle_visible_without_state(self):
        result = self.backend.segment_camera_3d('sink, sink handle')
        self.assertEqual(set(result.class_names), {'sink', 'sink handle'})
        self.assertFalse(any(k in json.dumps(result.to_dict()) for k in ('joint', 'state', 'fixture_base')))
        labels = [target.label for target in self.provider._targets(objects=False)]
        self.assertEqual(set(labels), {'sink', 'sink handle'})

    def test_pixel_threshold_and_mask_come_from_segmentation(self):
        gid = mujoco.mj_name2id(self.env.sim.model, mujoco.mjtObj.mjOBJ_GEOM, 'visible_g')
        rgb = np.zeros((480, 640, 3), dtype=np.uint8)
        ids = np.full((480, 640), -1)
        ids[20:24, 10:20] = gid
        with patch.object(self.provider, '_render', return_value=(rgb, ids)):
            result = self.backend.segment_camera_3d('apple', mask_format='raw')
            det = result.detections[0]
            self.assertEqual(det.bbox, [10, 20, 20, 24])
            self.assertEqual(det.mask.dtype, np.float32)
            np.testing.assert_array_equal(det.mask, ids == gid)
            self.assertEqual(det.area, 40.)
            self.assertTrue(det.has_mask)
            ids[20, 10] = -1
            self.assertEqual(self.backend.segment_camera_3d('apple').detections, [])

    def test_2d_and_3d_field_contract_and_helpers(self):
        result = self.backend.segment_camera_3d('apple')
        det = result.detections[0]
        self.assertEqual(result.get_by_class('apple'), [det])
        self.assertIsNone(result.get_closest('mug'))
        self.assertIs(result.get_closest(), det)
        two = self.backend.segment_camera('apple')
        self.assertEqual(two.image_shape, (480, 640, 3))
        self.assertEqual(two.classes, ['apple'])
        self.assertEqual(two.total_masks, 0)
        self.assertEqual(two.detections[0].bbox, det.bbox)
        self.assertEqual(two.detections[0].area, det.area)
        self.assertIsNone(two.detections[0].mask)
        self.assertTrue(det.has_mask)
        self.assertEqual(result.total_masks, 1)

    def test_reference_sdk_parity_by_ast_without_importing_network_code(self):
        # Execute only the four dataclass definitions, never YoloAPI initialization
        # or any top-level reference code (which includes networking and os).
        from dataclasses import dataclass, field
        from typing import Dict, List, Optional
        from tidybot_sdk import yolo as sdk
        reference_path = Path(__file__).resolve().parents[2] / '.codex-ref/agent_server_robot_sdk_yolo.py'
        tree = ast.parse(reference_path.read_text())
        names = ('Detection', 'Detection3D', 'SegmentationResult', 'SegmentationResult3D')
        definitions = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name in names]
        namespace = dict(dataclass=dataclass, field=field, np=np, Dict=Dict, List=List, Optional=Optional)
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(reference_path), 'exec'), namespace)
        def signature(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        def defaults(cls):
            return [(f.name, f.default, f.default_factory) for f in dataclasses.fields(cls)]
        for name in names:
            actual, expected = getattr(sdk, name), namespace[name]
            self.assertEqual(defaults(actual), defaults(expected), name)
            self.assertEqual(signature(actual), signature(expected), name)
            expected_methods = {k for k, v in vars(expected).items() if callable(v) or isinstance(v, property)}
            actual_methods = {k for k, v in vars(actual).items() if callable(v) or isinstance(v, property)}
            self.assertEqual(actual_methods - {'to_dict'}, expected_methods, name)
            for method in expected_methods - {'__init__', '__repr__', '__eq__'}:
                a, e = getattr(actual, method), getattr(expected, method)
                if isinstance(a, property): a, e = a.fget, e.fget
                self.assertEqual(signature(a), signature(e), (name, method))
        api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'YoloAPI')
        for name in ('segment_camera', 'segment_camera_3d'):
            method = next(n for n in api.body if isinstance(n, ast.FunctionDef) and n.name == name)
            # Signatures/defaults only; discard the remote implementation entirely.
            method.body = [ast.Pass()]
            ast.fix_missing_locations(method)
            exec(compile(ast.Module(body=[method], type_ignores=[]), str(reference_path), 'exec'), namespace)
            for cls in (sdk.Yolo, OraclePerception):
                self.assertEqual(signature(getattr(cls, name)), signature(namespace[name]), (cls, name))

    def test_intrinsics_projection_mask_formats_and_helpers(self):
        focal = 480 / (2 * np.tan(np.deg2rad(50) / 2))
        result = self.backend.segment_camera_3d('apple')
        self.assertEqual(result.intrinsics, dict(fx=focal, fy=focal, ppx=320., ppy=240., width=640, height=480, depth_scale=1.0))
        det = result.get_closest()
        x, y, z = det.position_3d
        self.assertEqual(det.pixel_center, [int(focal*x/z+320), int(focal*y/z+240)])
        np.testing.assert_array_equal(result.get_mask_for('apple'), det.mask)
        self.assertIsNone(result.get_mask_for('mug'))
        self.assertEqual(len(result.get_masks()), 1)
        np.testing.assert_array_equal(result.get_combined_mask(), det.mask.astype(np.uint8))
        self.assertEqual(det.area, float(det.mask.sum()))
        for three_d in (False, True):
            segment = self.backend.segment_camera_3d if three_d else self.backend.segment_camera
            for mask_format in ('npz', 'raw', 'none'):
                r = segment('apple', mask_format=mask_format, save_visualization=False)
                d = r.detections[0]
                self.assertEqual(d.has_mask, mask_format != 'none')
                self.assertEqual(r.total_masks, int(d.has_mask))
                if d.has_mask:
                    self.assertEqual((d.mask.shape, d.mask.dtype), ((480, 640), np.dtype('float32')))
                    if not three_d: self.assertEqual(d.mask_shape, [480, 640])
                else:
                    self.assertEqual(r.get_masks(), [])
                    self.assertIsNone(r.get_combined_mask())
            for removed in ('polygon', 'rle'):
                with self.assertRaises(ValueError): segment('apple', mask_format=removed)
        # Reference helper skips invalid depth rather than selecting NaN.
        invalid = dataclasses.replace(det, depth_meters=float('nan'))
        r = dataclasses.replace(result, detections=[invalid, det])
        self.assertIs(r.get_closest(), det)
        self.assertIsNone(dataclasses.replace(result, detections=[invalid]).get_closest())

    def test_annotation_and_per_call_provenance(self):
        self.backend.segment_camera_3d('apple')
        self.backend.segment_camera('unmatched')
        calls = [json.loads(line) for line in (self.root / 'perception/calls.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual((call['source'], call['provider'], call['frame']), ('vision', 'oracle', 'camera_optical'))
            image = self.root / call['annotated_frame']['file']
            self.assertTrue(image.read_bytes().startswith(b'\xff\xd8'))
            self.assertLess(image.stat().st_size, 200_000)
        self.assertNotEqual(calls[0]['annotated_frame']['file'], calls[1]['annotated_frame']['file'])

    def test_state_mutation_raises_even_on_provider_error(self):
        def mutate(_):
            self.env.sim.data.ctrl[:] = 0  # no actuators in this tiny scene
            self.executor.sequence += 1
            raise ValueError('render failed')
        with patch.object(self.provider, '_render', side_effect=mutate):
            with self.assertRaisesRegex(RuntimeError, 'perception_mutated_scene'):
                self.backend.segment_camera_3d('apple')

    def test_physics_array_mutation_is_detected(self):
        data=self.env.sim.data; saved=data.qpos.copy()
        def mutate(_):
            data.qpos[0] += .1
            return np.zeros((480,640,3),dtype=np.uint8),np.full((480,640),-1)
        try:
            with patch.object(self.provider,'_render',side_effect=mutate):
                with self.assertRaisesRegex(RuntimeError,'perception_mutated_scene'):
                    self.backend.segment_camera_3d('apple')
        finally: data.qpos[:]=saved

    def test_bound_sdk_facade_uses_mode_checks_and_result_provenance(self):
        from tidybot_sdk import Yolo
        result=Yolo(self.backend).segment_camera_3d('apple')
        self.assertEqual((result.source,result.provider),('vision','oracle'))
        self.assertEqual(Yolo(self.backend).to_world(result.get_closest(),'overview'),
                         self.backend.to_world(result.get_closest(),'overview'))
        real=ModeBoundPerceptionBackend(self.executor,mode='vision',target='real_robot',provider=self.provider)
        with self.assertRaisesRegex(ValueError,'simulator-only'):real.segment_camera_3d('apple')

    def test_invalid_cameras_parameters_and_hardware_contract(self):
        for camera in ('side', 'top', 'robot0_agentview_left', '../overview'):
            with self.assertRaises(ValueError): self.backend.segment_camera_3d('apple', camera)
            with self.assertRaises(ValueError): self.backend.to_world({'position_3d': [0, 0, 1]}, camera)
        for confidence in (float('nan'), True, -.1, 1.1):
            with self.assertRaises(ValueError): self.backend.segment_camera_3d('apple', confidence=confidence)
        self.assertEqual(CAMERAS['left_wrist'], 'gripper0_right_eye_in_hand')
        self.assertEqual(CAMERAS['right_wrist'], 'gripper0_left_eye_in_hand')
        with self.assertRaises(NotImplementedError): CalibratedRobotExtrinsics().to_world({}, 'overview')
        with self.assertRaises(ValueError):
            ModeBoundPerceptionBackend(self.executor, mode='sim_gt', target='real_robot', provider=self.provider)
        bad = ModeBoundPerceptionBackend(self.executor, mode='sim_gt', target='robocasa_sim', provider=self.provider)
        with self.assertRaisesRegex(ValueError, 'source'): bad.segment_camera_3d('apple')


COLLISION_PARTS_MJCF = '''<mujoco>
<visual><global offwidth="640" offheight="480"/></visual>
<asset><mesh name="shell" vertex="-.4 -.25 -.08  .4 -.25 -.08  .4 .25 -.08  -.4 .25 -.08
                                    -.4 -.25 .08  .4 -.25 .08  .4 .25 .08  -.4 .25 .08"/></asset>
<worldbody><light pos="0 0 3"/>
<camera name="robot0_agentview_left" pos="0 0 2.5" fovy="50"/>
<body name="microwave">
  <geom name="microwave_group_g10" type="mesh" mesh="shell" group="1" contype="0" conaffinity="0"/>
  <geom name="microwave_group_g20" type="box" pos="-.6 .3 0" size=".1 .1 .08" group="0"/>
  <geom name="microwave_group_start_button" type="box" pos="-.2 0 .14" size=".06 .06 .03" group="0"/>
  <geom name="microwave_group_stop_button" type="box" pos=".2 0 .14" size=".06 .06 .03" group="0"/>
  <geom name="microwave_group_door_visual" type="box" pos="0 -.18 .14" size=".12 .02 .02" group="1"/>
  <geom name="microwave_group_door_collision" type="box" pos="0 -.18 .14" size=".15 .03 .03" group="0"/>
</body>
<body name="collision_object" pos=".7 0 .2"><geom type="box" size=".1 .1 .1" group="0"/></body>
<geom name="occluder" type="box" pos=".2 0 .4" size=".09 .09 .04" group="0"/>
</worldbody></mujoco>'''


class Microwave:
    name = 'microwave'
    root_body = 'microwave'


class CollisionPartTests(unittest.TestCase):
    def setUp(self):
        self.sim = TinySim(COLLISION_PARTS_MJCF)
        self.addCleanup(self.sim.close)
        self.groups = self.sim._render_context_offscreen.vopt.geomgroup
        self.groups[:] = [0, 1, 0, 1, 0, 1]
        self.saved_groups = self.groups.copy()
        self.executor = NS(sequence=0, physics_steps=0, held=None)
        self.env = NS(sim=self.sim, fixtures={'microwave': Microwave()},
                      obj_body_id={'obj': mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_BODY,
                                                          'collision_object')},
                      get_obj_lang=lambda _: 'apple')
        self.tmp = tempfile.TemporaryDirectory(prefix='oracle-collision-parts-')
        self.addCleanup(self.tmp.cleanup)
        self.provider = OraclePerception(self.env, self.executor, self.tmp.name)

    def gid(self, name):
        return mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, name)

    def test_collision_button_uses_second_pass_and_keeps_visual_targets_and_rgb(self):
        before = state_fingerprint(self.env, self.executor)
        rgb, visual_ids = self.provider._render(CAMERAS['overview'])
        part_ids = self.provider._render_part_ids(CAMERAS['overview'])
        start = self.gid('microwave_group_start_button')
        self.assertFalse(np.any(visual_ids == start))
        expected = part_ids == start
        self.assertGreaterEqual(int(expected.sum()), 40)
        with patch.object(self.provider, '_record', wraps=self.provider._record) as record:
            result = self.provider.segment_camera_3d('microwave, microwave button, microwave door, apple')
        self.assertEqual(set(result.class_names), {'microwave', 'microwave start button', 'microwave door'})
        np.testing.assert_array_equal(record.call_args.args[0], rgb)
        button = result.get_by_class('microwave start button')[0]
        np.testing.assert_array_equal(button.mask, expected.astype(np.float32))
        self.assertEqual(button.area, float(expected.sum()))
        y, x = np.where(expected)
        self.assertEqual(button.bbox, [int(x.min()), int(y.min()), int(x.max())+1, int(y.max())+1])
        targets = {target.label: target for target in self.provider._targets()}
        # Objects and whole-fixture geom inventories stay unchanged; their masks
        # use only the visual pass even when the collision pass sees more geoms.
        fixture = targets['microwave']
        self.assertIn(self.gid('microwave_group_g20'), fixture.geoms)
        expected_fixture = np.isin(visual_ids, fixture.geoms)
        np.testing.assert_array_equal(result.get_mask_for('microwave'), expected_fixture)
        self.assertTrue(np.any(part_ids == self.gid('microwave_group_g20')))
        self.assertFalse(np.array_equal(np.isin(part_ids, fixture.geoms), expected_fixture))
        door = targets['microwave door']
        self.assertEqual(door.geoms, [self.gid('microwave_group_door_visual')])
        self.assertFalse(door.collision_only)
        np.testing.assert_array_equal(result.get_mask_for('microwave door'), np.isin(visual_ids, door.geoms))
        self.assertTrue(np.any(np.isin(part_ids, targets['apple'].geoms)))
        np.testing.assert_array_equal(self.groups, self.saved_groups)
        self.assertEqual(state_fingerprint(self.env, self.executor), before)

    def test_collision_button_occluded_by_either_group_is_hidden(self):
        for group in (0, 1):
            with self.subTest(occluder_group=group):
                # A separate tiny scene for each occluder group; never edit a
                # live model or advance physics to test visibility.
                xml = COLLISION_PARTS_MJCF.replace('size=".09 .09 .04" group="0"',
                                                   f'size=".09 .09 .04" group="{group}"')
                sim = TinySim(xml)
                try:
                    sim._render_context_offscreen.vopt.geomgroup[:] = self.saved_groups
                    env = NS(sim=sim, fixtures={'microwave': Microwave()})
                    provider = OraclePerception(env, self.executor, self.tmp.name)
                    result = provider.segment_camera_3d('microwave button')
                    self.assertEqual(result.class_names, ['microwave start button'])
                finally:
                    sim.close()

    def test_button_qualifiers_and_generic_frozen_matching(self):
        for prompt in ('microwave button', 'the microwave buttons', 'unknown, microwave button',
                       'microwave start button'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, ['microwave start button'])
        for prompt in ('microwave stop button', 'button', 'microwave start', 'oven button', 'micro button'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, [])
        self.assertTrue(matches('microwave button', 'microwave stop button'))
        self.assertFalse(matches('microwave start button', 'microwave stop button'))
        self.assertFalse(matches('microwave stop button', 'microwave start button'))

    def test_second_pass_threshold_is_still_40_pixels(self):
        ids = np.full((480, 640), -1)
        ids[20:24, 10:20] = self.gid('microwave_group_start_button')
        with patch.object(self.provider, '_render_part_ids', return_value=ids):
            result = self.provider.segment_camera_3d('microwave button')
            self.assertEqual(result.detections[0].area, 40.)
            np.testing.assert_array_equal(result.detections[0].mask, ids >= 0)
            ids[20, 10] = -1
            self.assertEqual(self.provider.segment_camera_3d('microwave button').detections, [])

    def test_render_options_restored_on_second_pass_error(self):
        render = self.sim.render
        before = state_fingerprint(self.env, self.executor)
        def fail_collision_pass(*args, **kwargs):
            if self.groups[0]:
                raise ValueError('collision render failed')
            return render(*args, **kwargs)
        with patch.object(self.sim, 'render', side_effect=fail_collision_pass):
            with self.assertRaisesRegex(ValueError, 'collision render failed'):
                self.provider.segment_camera_3d('microwave button')
        np.testing.assert_array_equal(self.groups, self.saved_groups)
        self.assertEqual(state_fingerprint(self.env, self.executor), before)

    def test_second_pass_state_mutation_is_detected(self):
        render = self.sim.render
        def mutate_collision_pass(*args, **kwargs):
            if self.groups[0]: self.executor.sequence += 1
            return render(*args, **kwargs)
        with patch.object(self.sim, 'render', side_effect=mutate_collision_pass):
            with self.assertRaisesRegex(RuntimeError, 'perception_mutated_scene'):
                self.provider.segment_camera_3d('microwave button')
        np.testing.assert_array_equal(self.groups, self.saved_groups)


DISHWASHER_MJCF = """<mujoco>
<visual><global offwidth="640" offheight="480"/></visual>
<worldbody><light pos="0 0 3"/>
<camera name="robot0_agentview_left" pos="0 -.3 2.5" fovy="60"/>
<body name="dishwasher_main">
  <geom name="dishwasher_g0" type="box" pos="0 .45 0" size=".3 .05 .3" group="1"/>
  <geom name="dishwasher_reg_main" type="box" size=".3 .3 .3" group="1" rgba="0 1 0 0" contype="0" conaffinity="0"/>
  <body name="dishwasher_door" pos="0 -.5 0">
    <geom name="dishwasher_door_handle_main" type="box" pos="0 -.05 .1" size=".1 .02 .02" group="0"/>
  </body>
  <body name="dishwasher_rack0" pos="0 .1 -.1">
    <geom name="dishwasher_reg_rack0" type="box" size=".2 .2 .1" group="1" rgba="0 1 0 0" contype="0" conaffinity="0"/>
    <geom name="dishwasher_g10" type="box" size=".2 .15 .03" group="1"/>
    <geom name="dishwasher_g11" type="box" pos="0 -.15 0" size=".2 .005 .03" group="0"/>
  </body>
  <body name="dishwasher_rack1" pos="0 -.3 .1">
    <geom name="dishwasher_reg_rack1" type="box" size=".2 .2 .1" group="1" rgba="0 1 0 0" contype="0" conaffinity="0"/>
    <geom name="dishwasher_g20" type="box" size=".2 .15 .03" group="1"/>
    <geom name="dishwasher_g21" type="box" pos="0 -.15 0" size=".2 .005 .03" group="0"/>
  </body>
</body>
</worldbody></mujoco>"""


class Dishwasher:
    name = 'dishwasher'
    root_body = 'dishwasher_main'


class DishwasherRackTests(unittest.TestCase):
    """RoboCasa racks are named bodies with unnamed wire geoms."""
    def setUp(self):
        self.sim = TinySim(DISHWASHER_MJCF)
        self.addCleanup(self.sim.close)
        self.executor = NS(sequence=0, physics_steps=0, held=None)
        self.env = NS(sim=self.sim, fixtures={'dishwasher': Dishwasher()})
        self.tmp = tempfile.TemporaryDirectory(prefix='oracle-rack-')
        self.addCleanup(self.tmp.cleanup)
        self.provider = OraclePerception(self.env, self.executor, self.tmp.name)

    def gid(self, name):
        return mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, name)

    def test_racks_are_parts_named_by_height(self):
        targets = {t.label: t for t in self.provider._targets()}
        self.assertEqual(set(targets), {'dishwasher', 'dishwasher handle', 'dishwasher top rack',
                                        'dishwasher bottom rack'})
        top, bottom = targets['dishwasher top rack'], targets['dishwasher bottom rack']
        # Visual geoms form the mask; collision wires and region volumes do not.
        self.assertEqual(top.geoms, [self.gid('dishwasher_g20')])
        self.assertEqual(bottom.geoms, [self.gid('dishwasher_g10')])
        self.assertFalse(top.collision_only)
        np.testing.assert_allclose(top.centre, self.sim.data.geom_xpos[self.gid('dishwasher_g20')])
        fixture = targets['dishwasher'].geoms
        self.assertIn(self.gid('dishwasher_reg_rack1'), fixture)
        self.assertNotIn(self.gid('dishwasher_g21'), fixture)

    def test_rack_queries_and_generic_matching(self):
        before = state_fingerprint(self.env, self.executor)
        top = self.provider.segment_camera_3d('dishwasher top rack')
        self.assertEqual(top.class_names, ['dishwasher top rack'])
        np.testing.assert_allclose(self.provider.to_world(top.detections[0], 'overview'),
                                   self.sim.data.geom_xpos[self.gid('dishwasher_g20')], atol=.001)
        for prompt in ('dishwasher rack', 'the dishwasher racks', 'unknown, dishwasher rack'):
            self.assertEqual(set(self.provider.segment_camera(prompt).class_names),
                             {'dishwasher top rack', 'dishwasher bottom rack'})
        self.assertEqual(self.provider.segment_camera('dishwasher bottom rack').class_names,
                         ['dishwasher bottom rack'])
        for prompt in ('rack', 'top rack', 'oven rack', 'dishwasher handle rack', 'dishwasher crossbar'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, [], prompt)
        self.assertFalse(matches('dishwasher top rack', 'dishwasher bottom rack'))
        self.assertFalse(matches('dishwasher rack', 'dishwasher door'))
        self.assertEqual(state_fingerprint(self.env, self.executor), before)

    def test_single_rack_is_plain_rack(self):
        xml = DISHWASHER_MJCF.replace('dishwasher_rack0', 'dishwasher_basket0')
        sim = TinySim(xml)
        try:
            env = NS(sim=sim, fixtures={'dishwasher': Dishwasher()})
            labels = {t.label for t in OraclePerception(env, self.executor, self.tmp.name)._targets()}
            self.assertEqual(labels, {'dishwasher', 'dishwasher handle', 'dishwasher rack'})
        finally:
            sim.close()


# 12-01 (owner, EASY15-luna kettle): every task-relevant actuator is perceivable by name. Names follow RoboCasa's
# fixture models: ElectricKettle* bodies switch/button_lid with geoms switch_main/button_lid_main, Stove* knob_<burner>,
# StandMixer* body head with unnamed geoms and button_head_lock_main.
ACTUATORS_MJCF = """<mujoco>
<visual><global offwidth="640" offheight="480"/></visual>
<worldbody><light pos="0 0 3"/>
<camera name="robot0_agentview_left" pos="0 -.3 2.5" fovy="70"/>
<body name="kettle_main" pos="-.4 .2 0">
  <geom type="box" size=".08 .08 .1" group="1"/>
  <geom name="kettle_handle_main" type="box" pos=".1 0 .05" size=".02 .03 .05" group="0"/>
  <body name="kettle_button_lid" pos="0 0 .12"><geom type="box" size=".02 .02 .01" group="1"/>
    <geom name="kettle_button_lid_main" type="box" size=".03 .03 .015" group="0"/></body>
  <body name="kettle_switch" pos=".1 -.06 -.06"><geom type="box" size=".02 .02 .01" group="1"/>
    <geom name="kettle_switch_main" type="box" size=".03 .03 .015" group="0"/></body>
</body>
<body name="stove_main" pos=".3 .2 0">
  <geom type="box" size=".2 .2 .02" group="1"/>
  <body name="stove_knob_front_left" pos="-.1 -.25 .03"><geom name="stove_knob_front_left_main" type="box" size=".03 .03 .02" group="1"/></body>
  <body name="stove_knob_rear_right" pos=".1 -.25 .03"><geom name="stove_knob_rear_right_main" type="box" size=".03 .03 .02" group="1"/></body>
  <body name="stove_knob_temp" pos="0 -.25 .03"><geom name="stove_knob_temp_main" type="box" size=".03 .03 .02" group="1"/></body>
</body>
<body name="mixer_main" pos="0 -.4 0">
  <geom type="box" size=".1 .08 .05" group="1"/>
  <body name="mixer_head" pos="0 0 .12"><geom type="box" size=".1 .06 .05" group="1"/>
    <geom type="box" size=".1 .06 .05" group="0"/></body>
  <body name="mixer_button_head_lock" pos=".15 0 .05"><geom name="mixer_button_head_lock_main" type="box" size=".03 .03 .02" group="1"/></body>
</body>
</worldbody></mujoco>"""


class ActuatorPartTests(unittest.TestCase):
    def setUp(self):
        self.sim = TinySim(ACTUATORS_MJCF)
        self.addCleanup(self.sim.close)
        self.sim._render_context_offscreen.vopt.geomgroup[:] = [0, 1, 0, 1, 0, 1]  # RoboCasa hides collision
        fixtures = {'kettle': type('ElectricKettle', (), dict(name='kettle', root_body='kettle_main'))(),
                    'stove': type('Stove', (), dict(name='stove', root_body='stove_main'))(),
                    'mixer': type('StandMixer', (), dict(name='mixer', root_body='mixer_main'))()}
        self.executor = NS(sequence=0, physics_steps=0, held=None)
        self.env = NS(sim=self.sim, fixtures=fixtures)
        self.tmp = tempfile.TemporaryDirectory(prefix='oracle-actuators-')
        self.addCleanup(self.tmp.cleanup)
        self.provider = OraclePerception(self.env, self.executor, self.tmp.name)

    def gid(self, name):
        return mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, name)

    def test_actuator_parts_are_named_targets(self):
        targets = {t.label: t for t in self.provider._targets()}
        self.assertEqual(set(targets), {
            'kettle', 'kettle handle', 'kettle lid button', 'kettle switch',
            'stove', 'stove front left knob', 'stove rear right knob', 'stove temperature knob',
            'stand mixer', 'stand mixer head', 'stand mixer head lock button'})
        switch = targets['kettle switch']
        self.assertEqual(switch.geoms, [self.gid('kettle_switch_main')])
        self.assertTrue(switch.collision_only)
        self.assertEqual(targets['kettle lid button'].geoms, [self.gid('kettle_button_lid_main')])
        self.assertNotIn(self.gid('kettle_switch_main'), targets['kettle'].geoms)
        head = targets['stand mixer head']  # unnamed geoms of the head body; visual ones form the mask
        self.assertFalse(head.collision_only)
        self.assertEqual(len(head.geoms), 1)
        self.assertEqual(self.sim.model.geom_group[head.geoms[0]], 1)

    def test_kettle_switch_and_lid_button_queries(self):
        before = state_fingerprint(self.env, self.executor)
        for prompt in ('kettle switch', 'kettle lever', 'kettle power switch', 'electric kettle switch',
                       'the electric kettle power switch', 'kettle levers'):
            result = self.provider.segment_camera_3d(prompt)
            self.assertEqual(result.class_names, ['kettle switch'], prompt)
            np.testing.assert_allclose(self.provider.to_world(result.detections[0], 'overview'),
                                       self.sim.data.geom_xpos[self.gid('kettle_switch_main')], atol=.001)
        for prompt in ('kettle button', 'kettle lid button', 'electric kettle button', 'electric kettle lid button'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, ['kettle lid button'], prompt)
        for prompt in ('kettle power button', 'kettle start button', 'switch', 'lever', 'lid button', 'button'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, [], prompt)
        self.assertEqual(self.provider.segment_camera('electric kettle').class_names, ['kettle'])
        self.assertFalse(matches('kettle switch', 'kettle lid button'))
        self.assertFalse(matches('kettle button', 'kettle switch'))
        self.assertEqual(state_fingerprint(self.env, self.executor), before)

    def test_per_burner_knob_queries(self):
        self.assertEqual(set(self.provider.segment_camera('stove knob').class_names),
                         {'stove front left knob', 'stove rear right knob', 'stove temperature knob'})
        for prompt in ('stove front left knob', 'stove front left burner knob', 'cooktop front left knob'):
            self.assertEqual(self.provider.segment_camera(prompt).class_names, ['stove front left knob'], prompt)
        for prompt in ('stove rear knob', 'stove front right knob', 'front left knob', 'stove left',
                       'stove front left burner'):
            self.assertNotIn('stove front left knob', self.provider.segment_camera(prompt).class_names, prompt)
        self.assertFalse(matches('toaster knob', 'toaster oven time knob'))
        self.assertTrue(matches('toaster knob', 'toaster doneness knob'))

    def test_stand_mixer_head_and_lock_button(self):
        self.assertEqual(self.provider.segment_camera('stand mixer head').class_names, ['stand mixer head'])
        self.assertEqual(self.provider.segment_camera('stand mixer button').class_names,
                         ['stand mixer head lock button'])


if __name__ == '__main__': unittest.main()
