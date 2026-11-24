"""11-23 (user): the 3D view opens where the Overview camera stands (tiny MJCF, no renderer)."""
import json

import numpy as np
import pytest

mujoco = pytest.importorskip('mujoco')
from scripts.attentionbench import free_view_export as exporter


def model(cam='<camera name="robot0_agentview_left" pos="3 0 1.5" xyaxes="0 1 0 -0.3 0 1"/>'):
    return mujoco.MjModel.from_xml_string(f'<mujoco><worldbody>{cam}<body name="robot0_base" pos="0 0 0"><geom size=".1"/></body></worldbody></mujoco>')


def xpos_quat(m):
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    return d.xpos.copy(), d.xquat.copy()


def test_a_saved_pose_is_used_as_is_and_looks_at_the_robot(tmp_path):
    """OpenArm shape: the model has no usable Overview camera (it is aimed at the fixture when the episode is set up)."""
    m = model('')
    xpos, xquat = xpos_quat(m)
    (tmp_path / 'overview_camera.json').write_text(json.dumps(dict(eye=[3.0, 0.0, 1.5], forward=[-0.9, 0.0, -0.2], fovy=45)))
    pose = exporter.overview_pose(m, tmp_path, xpos, xquat, [0.0, 0.0, 0.9], 'OpenArm365')
    assert pose['eye'] == [3.0, 0.0, 1.5]
    eye, target = np.array(pose['eye']), np.array(pose['target'])
    forward = (target - eye) / np.linalg.norm(target - eye)
    assert forward[0] < -0.9 and abs(forward[1]) < 1e-6
    assert np.linalg.norm(target - np.array([0, 0, 0.9])) < 1.0, 'the robot stays in view'


def test_openarm_never_takes_the_models_own_camera_without_a_saved_pose(tmp_path):
    m = model()   # the MJCF has robot0_agentview_left, but OpenArm re-aims it at run time: its model pose is not the Overview
    xpos, xquat = xpos_quat(m)
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'OpenArm365') is None
    (tmp_path / 'overview_camera.json').write_text('not json')
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'OpenArm365') is None
    (tmp_path / 'overview_camera.json').write_text(json.dumps(dict(eye=[1, 2], forward=[0, 0, 0])))
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'OpenArm365') is None


def test_a_franka_scene_without_the_camera_still_yields_the_overview_pose_from_its_mount(tmp_path):
    """Franka's saved scene.xml has no robot0_agentview_center (robocasa adds it to the base support afterwards)."""
    xml = '''<mujoco><worldbody><body name="mobilebase0_base" pos="1 2 0.1"><joint name="yaw" axis="0 0 1"/>
      <body name="mobilebase0_support"><geom size=".1"/></body></body>
      <camera name="robot0_robotview" pos="0 0 3"/></worldbody></mujoco>'''
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    d.qpos[0] = 0.5
    mujoco.mj_forward(m, d)
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, 'robot0_agentview_center') < 0
    support = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, 'mobilebase0_support')
    mount = exporter.FRANKA_CAMERA_MOUNTS['robot0_agentview_center']
    offset = np.zeros(3)
    mujoco.mju_rotVecQuat(offset, np.array(mount[1]), d.xquat[support])
    expected_eye = d.xpos[support] + offset
    pose = exporter.overview_pose(m, tmp_path, d.xpos.copy(), d.xquat.copy(), expected_eye + np.array([3.0, 0.0, 0.0]), 'PandaOmron')
    assert pose is not None and np.allclose(pose['eye'], expected_eye, atol=1e-3)
    # The saved pose, when there is one, wins over the mount.
    (tmp_path / 'overview_camera.json').write_text(json.dumps(dict(eye=[9.0, 9.0, 1.0], forward=[0.0, -1.0, 0.0])))
    assert exporter.overview_pose(m, tmp_path, d.xpos.copy(), d.xquat.copy(), [9.0, 4.0, 1.0], 'PandaOmron')['eye'] == [9.0, 9.0, 1.0]
    # No parent body in the model: nothing to derive, the viewer frames the robot instead.
    bare = mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="b"><geom size=".1"/></body></worldbody></mujoco>')
    bd = mujoco.MjData(bare); mujoco.mj_forward(bare, bd)
    assert exporter.overview_pose(bare, tmp_path / 'none', bd.xpos.copy(), bd.xquat.copy(), [0, 0, 1], 'PandaOmron') is None


def test_the_recording_saves_the_overview_pose_from_the_running_simulator(tmp_path):
    from types import SimpleNamespace
    from openarm365_dev_v2.extra_views import save_overview_pose
    m = model('<camera name="robot0_agentview_left" pos="3 0 1.5" xyaxes="0 1 0 -0.3 0 1" fovy="60"/>')
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    env = SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(camera_name2id=lambda n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, n), cam_fovy=m.cam_fovy), data=d))
    save_overview_pose(env, tmp_path, 'robot0_agentview_left')
    saved = json.loads((tmp_path / 'overview_camera.json').read_text())
    assert saved['eye'] == [3.0, 0.0, 1.5] and saved['fovy'] == 60.0 and saved['camera'] == 'robot0_agentview_left'
    assert np.allclose(saved['forward'], -d.cam_xmat[0].reshape(3, 3)[:, 2], atol=1e-3)
    save_overview_pose(env, tmp_path / 'missing' / 'dir', 'robot0_agentview_left')   # a fault is contained, never raised
    save_overview_pose(env, tmp_path, 'no_such_camera')


def test_a_camera_on_a_moving_base_matches_mujocos_own_camera_pose_when_the_base_has_moved(tmp_path):
    """The Franka Overview camera rides on the mobile base: its pose from the body's pose must equal MuJoCo's, including base yaw."""
    xml = '''<mujoco><worldbody><body name="mobilebase0_base" pos="0 0 0.1">
      <joint name="x" type="slide" axis="1 0 0"/><joint name="y" type="slide" axis="0 1 0"/><joint name="yaw" axis="0 0 1"/>
      <geom size=".1"/><camera name="robot0_agentview_center" pos="-0.4 0.2 1.1" xyaxes="0 -1 0 0.3 0 1"/></body></worldbody></mujoco>'''
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    d.qpos[:] = [2.0, -1.5, 1.1]   # the base is 2 m / -1.5 m from the origin and turned by 63 degrees
    mujoco.mj_forward(m, d)
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, 'robot0_agentview_center')
    forward = -d.cam_xmat[cid].reshape(3, 3)[:, 2]
    centre = d.cam_xpos[cid] + 2.5 * forward + np.array([0.0, 0.0, 0.0])   # the robot stands 2.5 m in front of the camera
    pose = exporter.overview_pose(m, tmp_path, d.xpos.copy(), d.xquat.copy(), centre, 'PandaOmron')
    assert np.allclose(pose['eye'], d.cam_xpos[cid], atol=1e-3)
    toward = np.array(pose['target']) - np.array(pose['eye'])
    assert np.allclose(toward / np.linalg.norm(toward), forward, atol=1e-2), 'the target lies on the camera\'s own optical axis'


def test_bundles_built_before_the_overview_pose_are_rebuilt_not_reused():
    from benchmarks.attention_harness import free_view
    from pathlib import Path
    assert free_view.FOLDER == 'free_view_v3'
    cleanup = (Path(free_view.__file__).with_name('frame_cleanup.py')).read_text()
    assert "'free_view_v3'" in cleanup, 'frame cleanup must not delete the rebuilt bundles'
