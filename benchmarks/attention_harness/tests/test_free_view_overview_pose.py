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


def test_overview_pose_is_the_cameras_eye_looking_at_the_robot(tmp_path):
    m = model()
    xpos, xquat = xpos_quat(m)
    pose = exporter.overview_pose(m, tmp_path, xpos, xquat, [0.0, 0.0, 0.9], 'OpenArm365')
    assert pose['eye'] == [3.0, 0.0, 1.5]
    # The camera looks along -Z of its frame: from (3, 0, 1.5) back toward the origin; the target lies on that axis.
    eye, target = np.array(pose['eye']), np.array(pose['target'])
    forward = (target - eye) / np.linalg.norm(target - eye)
    assert forward[0] < -0.9 and abs(forward[1]) < 1e-6
    assert np.linalg.norm(target - np.array([0, 0, 0.9])) < 1.0, 'the robot stays in view'


def test_the_recording_context_names_the_franka_camera(tmp_path):
    m = model('<camera name="robot0_agentview_center" pos="0 -3 1.5" xyaxes="1 0 0 0 .3 1"/>')
    xpos, xquat = xpos_quat(m)
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'PandaOmron')['eye'] == [0.0, -3.0, 1.5]
    # A model without that camera, or an episode that names another one, gives no pose (the viewer frames the robot instead).
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'OpenArm365') is None
    (tmp_path / 'recording_context.json').write_text(json.dumps({'camera_name': 'missing'}))
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [0, 0, 1], 'PandaOmron') is None


def test_a_camera_mounted_on_a_moving_body_uses_that_bodys_first_frame_pose(tmp_path):
    m = mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="base" pos="1 2 0"><camera name="robot0_agentview_left" pos="0 0 1" xyaxes="1 0 0 0 1 0"/><geom size=".1"/></body></worldbody></mujoco>')
    xpos, xquat = xpos_quat(m)
    assert exporter.overview_pose(m, tmp_path, xpos, xquat, [1, 2, 0.5], 'OpenArm365')['eye'] == [1.0, 2.0, 1.0]


def test_scene_json_carries_the_overview_pose_only_when_there_is_one():
    from pathlib import Path
    source = (Path(exporter.__file__)).read_text()
    assert '**({"overview": overview} if overview else {})' in source
    assert 'xquat0=xquat[0]' in source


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
