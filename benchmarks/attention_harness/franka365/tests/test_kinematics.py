from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest
import yaml

from benchmarks.attention_harness.franka365.names import CUROBO_ARM_JOINTS, JOINT_NAMES, JOINT_SIGNS, LINK_NAMES, SITE_NAMES
from benchmarks.attention_harness.franka365.verify_kinematics import DEFAULT_CONFIG, load_config, urdf_fk, pose_error


def test_portable_fixed_arm_assets():
    kin = load_config()
    assert kin["base_link"] == "panda_link0"
    assert kin["cspace"]["joint_names"] == list(CUROBO_ARM_JOINTS)
    assert kin["lock_joints"] == {"panda_finger_joint1": 0.04, "panda_finger_joint2": 0.04}
    assert set(yaml.safe_load(DEFAULT_CONFIG.read_text()).get("service", {})) <= {"exact_geometry"}  # only the exact-geometry URDF binding (held-object attachment)
    root = ET.parse(kin["urdf_path"]).getroot()
    assert float(root.find("joint[@name='panda_joint6']/limit").get("lower")) == -0.0175
    assert [joint.get("name") for joint in root.findall("joint") if joint.get("type") == "revolute"] == list(CUROBO_ARM_JOINTS)
    for mesh in root.iter("mesh"):
        assert (Path(kin["asset_root_path"]) / mesh.get("filename")).is_file()
    for key in ("urdf_path", "asset_root_path", "collision_spheres"):
        value = yaml.safe_load(DEFAULT_CONFIG.read_text())["robot_cfg"]["kinematics"][key]
        assert not Path(value).is_absolute()
    # Every public body binding is a link in the URDF, including the grip site.
    links = {link.get("name") for link in root.findall("link")}
    assert set(LINK_NAMES.values()) | set(SITE_NAMES.values()) <= links
    poses = urdf_fk(kin, kin["cspace"]["default_joint_position"])
    np.testing.assert_allclose(np.linalg.inv(poses["panda_hand"]) @ poses["panda_grip_site"],
                               [[0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 1, .097], [0, 0, 0, 1]], atol=1e-12)
    assert JOINT_SIGNS["gripper0_right_finger_joint2"] == -1
    assert set(JOINT_NAMES.values()) <= {joint.get("name") for joint in root.findall("joint")}


def test_pose_error_detects_translation_and_rotation():
    actual = np.eye(4)
    actual[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
    actual[0, 3] = .002
    assert pose_error(np.eye(4), actual) == pytest.approx((2, 90))


@pytest.mark.sim
def test_twenty_random_configs_match_sim():
    from benchmarks.attention_harness.franka365.verify_kinematics import verify_kinematics
    report = verify_kinematics(samples=20)
    assert report["max_position_error_mm"] < 1
    assert report["max_orientation_error_deg"] < .1
