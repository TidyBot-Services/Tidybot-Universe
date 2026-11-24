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
