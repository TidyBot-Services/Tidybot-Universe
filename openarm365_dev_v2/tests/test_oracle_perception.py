"""Only a tiny MJCF scene. Never imports or constructs a RoboCasa environment.

Run: MUJOCO_GL=egl /usr/bin/python3 -m unittest openarm365_dev_v2.tests.test_oracle_perception -v
"""
import dataclasses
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
    def __init__(self):
        self.model = mujoco.MjModel.from_xml_string(MJCF)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        self.renderer = mujoco.Renderer(self.model, height=480, width=640)

    def render(self, width, height, *, camera_name, depth=False, segmentation=False):
        assert (width, height, depth) == (640, 480, False)
        self.renderer.disable_segmentation_rendering()
        self.renderer.update_scene(self.data, camera=camera_name)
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
        labels = [label for label, _, _ in self.provider._targets(objects=False)]
        self.assertEqual(set(labels), {'sink', 'sink handle'})

    def test_pixel_threshold_and_mask_come_from_segmentation(self):
        gid = mujoco.mj_name2id(self.env.sim.model, mujoco.mjtObj.mjOBJ_GEOM, 'visible_g')
        rgb = np.zeros((480, 640, 3), dtype=np.uint8)
        ids = np.full((480, 640), -1)
        ids[20:24, 10:20] = gid
        with patch.object(self.provider, '_render', return_value=(rgb, ids)):
            result = self.backend.segment_camera_3d('apple', mask_format='rle')
            det = result.detections[0]
            self.assertEqual(det.bbox, [10, 20, 20, 24])
            counts = det.mask['counts']; reconstructed = np.repeat(np.arange(len(counts)) % 2, counts).reshape((480, 640), order='F')
            np.testing.assert_array_equal(reconstructed, ids == gid)
            ids[20, 10] = -1
            self.assertEqual(self.backend.segment_camera_3d('apple').detections, [])

    def test_2d_and_3d_field_contract_and_helpers(self):
        result = self.backend.segment_camera_3d('apple')
        det = result.detections[0]
        self.assertEqual([f.name for f in dataclasses.fields(Detection3D)],
                         ['class_name', 'confidence', 'bbox', 'mask', 'position_3d', 'depth_meters'])
        self.assertEqual([f.name for f in dataclasses.fields(Detection)], ['class_name', 'confidence', 'bbox', 'mask'])
        self.assertEqual(result.get_by_class('apple'), [det])
        self.assertIsNone(result.get_closest('mug'))
        self.assertIs(result.get_closest(), det)
        two = self.backend.segment_camera('apple')
        self.assertEqual(two.to_dict(), {'detections': [{k: v for k, v in dataclasses.asdict(det).items()
                                                       if k not in ('position_3d', 'depth_meters')}]})
        # The upstream file could not be fetched in this restricted session:
        # this is a test against the task's specified field contract, not upstream parity proof.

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


if __name__ == '__main__': unittest.main()
