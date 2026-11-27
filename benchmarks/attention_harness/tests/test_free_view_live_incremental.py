"""11-26 (owner: live 3D by default): the live follower recomputes only the new frames of a running Franka try.

Before, every tick (0.5 s) reran forward kinematics over the whole try, so the live 3D fell further behind the
camera the longer a try ran. Now each tick copies the frames no new log row can change from the previous tick.
This checks, tick by tick on a small stand-in model, that the reused result equals a full recompute, including a
scene row that arrives after the native rows it covers. No simulator, network or run files beyond tmp_path.
"""
import json

import mujoco
import numpy as np

from benchmarks.attention_harness.franka365.names import ARM_JOINTS, BASE_JOINTS
from scripts.attentionbench import free_view_export as exporter

FINGERS = ('gripper0_right_finger_joint1', 'gripper0_right_finger_joint2')


def model():
    arm = ''.join(f'<body name="l{i}" pos="0 0 0.1"><joint name="{n}" type="hinge" axis="0 0 1"/><geom size="0.02"/>'
                  for i, n in enumerate(ARM_JOINTS))
    fingers = ''.join(f'<body name="f{i}"><joint name="{n}" type="slide" axis="0 1 0"/><geom size="0.01"/></body>'
                      for i, n in enumerate(FINGERS))
    xml = f'''<mujoco><worldbody>
      <body name="base"><joint name="{BASE_JOINTS[0]}" type="slide" axis="1 0 0"/><geom size="0.1"/>
        <body name="side"><joint name="{BASE_JOINTS[1]}" type="slide" axis="0 1 0"/><geom size="0.1"/>
          <body name="yaw"><joint name="{BASE_JOINTS[2]}" type="hinge" axis="0 0 1"/><geom size="0.1"/>
            {arm}{fingers}{'</body>' * len(ARM_JOINTS)}
          </body></body></body>
      <body name="mug" pos="1 0 0"><freejoint/><geom size="0.03"/></body>
    </worldbody></mujoco>'''
    return mujoco.MjModel.from_xml_string(xml)


def rows(m, steps, rng):
    native, scene = [], []
    for seq in range(steps):
        native.append(dict(sequence=seq, physics_steps=25 * seq, qpos=rng.normal(size=7).tolist(),
                           base_qpos=rng.normal(size=3).tolist(), gripper_qpos=rng.uniform(0, .04, 2).tolist()))
        if seq % 4 == 0:
            q = m.qpos0.copy(); q[-7:-4] = rng.normal(size=3)
            scene.append(dict(sequence=seq, qpos=q.tolist()))
    return native, scene


def test_each_live_tick_equals_a_full_recompute(tmp_path):
    m, rng = model(), np.random.default_rng(0)
    native, scene = rows(m, 60, rng)
    reset = dict(task_id='t', seed=0)
    prev = None
    # Ticks see the logs grow unevenly; the scene row of a step may land a tick after its native row.
    for native_upto, scene_upto in [(1, 0), (3, 1), (9, 2), (10, 3), (23, 5), (24, 6), (41, 9), (60, 15)]:
        (tmp_path / 'scene-qpos.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in scene[:scene_upto]))
        lines = [json.dumps(r) for r in native[:native_upto]]
        full = exporter.load_franka_motion(m, tmp_path, reset, live=True, physics=lines)
        prev = exporter.load_franka_motion(m, tmp_path, reset, live=True, physics=lines, prev=prev)
        assert prev[2]['frames'] == full[2]['frames'] == native_upto
        np.testing.assert_array_equal(prev[0], full[0])
        np.testing.assert_array_equal(prev[1], full[1])


def test_reused_frames_are_not_recomputed(tmp_path, monkeypatch):
    m, rng = model(), np.random.default_rng(1)
    native, scene = rows(m, 40, rng)
    (tmp_path / 'scene-qpos.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in scene[:8]))  # rows up to step 28
    reset = dict(task_id='t', seed=0)
    first = exporter.load_franka_motion(m, tmp_path, reset, live=True, physics=[json.dumps(r) for r in native[:30]])
    calls = []
    real = mujoco.mj_kinematics
    monkeypatch.setattr(exporter.mujoco, 'mj_kinematics', lambda *a: (calls.append(1), real(*a))[1])
    exporter.load_franka_motion(m, tmp_path, reset, live=True, physics=[json.dumps(r) for r in native[:40]], prev=first)
    assert len(calls) == 10  # only steps 30-39; no new scene row, so nothing before 30 changes


def test_follower_passes_the_previous_tick_and_ticks_four_times_a_second():
    import inspect
    src = inspect.getsource(exporter.follow)
    assert 'prev=last' in src and inspect.signature(exporter.follow).parameters['tick'].default == 0.25
