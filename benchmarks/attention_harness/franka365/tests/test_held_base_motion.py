"""11-25 (owner in person, item 11): base motion while grasping. Offline (a tiny MuJoCo model, no robot or planner).

The full-scene reproduction of staging devexp-181758ccc33de15e5cf2a239 e000005 (open_drawer, base pull rejected at
sample 0: gripper0_right_finger2_pad_collision vs stack_6_right_group_1_2_door_handle_g1, clearance -3.4e-5 m) is a
GPU replay, not a unit test; these tests pin the pieces it depends on."""
import inspect
from types import SimpleNamespace as NS

import mujoco
import numpy as np
import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, dev_sdk_prompt
from benchmarks.attention_harness.franka365 import base_motion
from benchmarks.attention_harness.franka365.executor import FrankaExecutor

XML = '''<mujoco><worldbody>
  <body name="cabinet" pos="0 0 0.5"><geom name="cabinet_g" type="box" size="0.3 0.3 0.02" pos="0.5 0 -0.2"/>
    <body name="stack_inner_box" pos="0.5 0 0"><joint name="slide" type="slide" axis="1 0 0" range="-0.4 0"/>
      <geom name="box_g" type="box" size="0.1 0.1 0.02" pos="0 0 -0.05" contype="0" conaffinity="0"/>
      <body name="handle"><geom name="handle_g" type="box" size="0.01 0.05 0.01"/></body></body></body>
  <body name="gripper0_right_leftfinger" pos="0.5 0.0105 0.5"><geom name="gripper0_right_finger1_collision" type="box" size="0.005 0.005 0.005"/>
    <geom name="gripper0_right_finger1_pad_collision" type="box" size="0.004 0.004 0.004"/></body>
  <body name="gripper0_right_rightfinger" pos="0.5 -0.0105 0.5"><geom name="gripper0_right_finger2_collision" type="box" size="0.005 0.005 0.005"/>
    <geom name="gripper0_right_finger2_pad_collision" type="box" size="0.004 0.004 0.004"/></body>
</worldbody></mujoco>'''


class Model:
    def __init__(self, m):self._model = m
    def __getattr__(self, name):return getattr(self._model, name)
    def geom_name2id(self, n):return mujoco.mj_name2id(self._model, mujoco.mjtObj.mjOBJ_GEOM, n)
    def body_id2name(self, i):return mujoco.mj_id2name(self._model, mujoco.mjtObj.mjOBJ_BODY, i)
    def geom_id2name(self, i):return mujoco.mj_id2name(self._model, mujoco.mjtObj.mjOBJ_GEOM, i)


def env(xml=XML, shift=0.):
    m = mujoco.MjModel.from_xml_string(xml.replace('pos="0.5 0.0105 0.5"', f'pos="0.5 0.0105 {0.5 + shift}"'))
    d = mujoco.MjData(m);mujoco.mj_forward(m, d)
    return NS(sim=NS(model=Model(m), data=NS(ncon=d.ncon, contact=d.contact, _data=d)))


def test_a_bilateral_grip_on_a_drawer_handle_attaches_the_drawer_to_the_gripper():
    e = env()
    found = base_motion.fixture_grasp(e)
    assert found is not None
    part, pairs = found
    model = e.sim.model
    assert model.body_id2name(part) == 'stack_inner_box'  # the slide-jointed part, not just the handle body
    robot = {model.geom_id2name(r) for r, _ in pairs};other = {model.geom_id2name(o) for _, o in pairs}
    assert 'gripper0_right_finger2_pad_collision' in robot and other == {'box_g', 'handle_g'}
    assert 'cabinet_g' not in other  # the cabinet carcass stays an obstacle


def test_one_finger_on_the_handle_or_a_free_object_is_not_a_fixture_grasp():
    assert base_motion.fixture_grasp(env(shift=.03)) is None  # left finger lifted off the handle
    e = env()
    assert base_motion.fixture_grasp(e, movable_bodies=frozenset({e.sim.model.body('stack_inner_box').id})) is None


def test_the_base_check_skips_only_the_attached_pairs():
    source = inspect.getsource(base_motion.check_exact_base_path)
    assert "if attached_pairs and (robot_gid, obstacle_gid) in attached_pairs:\n                    continue" in source
    assert 'movable_object_roots(env, robot_root_name=robot_root_name)' in source  # Franka carry no longer raises
    assert 'attached_pairs' in inspect.signature(base_motion.check_path).parameters


def test_executor_attaches_only_with_the_switch_and_a_live_grip(monkeypatch):
    ex = FrankaExecutor.__new__(FrankaExecutor)
    ex.held_base_motion, ex.grasped_part = False, 7
    assert ex.attached_pairs() is None
    ex.held_base_motion = True
    monkeypatch.setattr('benchmarks.attention_harness.franka365.motion_tools.movable_bodies', lambda e: frozenset())
    ex.env = None
    monkeypatch.setattr(base_motion, 'fixture_grasp', lambda e, m=frozenset(): (7, frozenset({(1, 2)})))
    assert ex.attached_pairs() == frozenset({(1, 2)})
    monkeypatch.setattr(base_motion, 'fixture_grasp', lambda e, m=frozenset(): None)  # grip released or slipped
    assert ex.attached_pairs() is None and ex.grasped_part is None


def test_switch_default_old_blocks_and_docs():
    assert caps.default('franka')['held_base_motion'] is True and 'held_base_motion' not in caps.default('openarm')
    old = {k: True for k in caps.default('franka') if k != 'held_base_motion'}  # a run created before item 11
    assert caps.validate(old, 'franka') == old and not caps.enabled(dict(dev_capabilities=old), 'held_base_motion')
    with pytest.raises(ValueError):caps.validate({k: v for k, v in old.items() if k != 'motion_probes'}, 'franka')
    base = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long',
                sdk_docs_revision=SDK_DOCS_REVISION)
    on = dev_sdk_prompt(dict(base, dev_capabilities=caps.default('franka')))
    off = dev_sdk_prompt(dict(base, dev_capabilities=old))
    assert 'Base motion while grasping' in on and 'Base motion while grasping' not in off


def test_an_unnamed_body_in_the_scene_does_not_crash_the_grip_check():
    # 11-27: RoboCasa kitchens carry unnamed bodies; fixture_grasp ran on every gripper call and crashed on
    # body_id2name(...) -> None (turn_off_stove, 17 practices on 11-26). Same grip, one anonymous body added.
    xml = XML.replace('<body name="cabinet"', '<body pos="2 2 0"><geom type="sphere" size="0.01"/></body>\n  <body name="cabinet"')
    e = env(xml)
    assert e.sim.model.body_id2name(1) is None  # the anonymous body really has no name
    part, pairs = base_motion.fixture_grasp(e)
    assert e.sim.model.body_id2name(part) == 'stack_inner_box' and pairs
