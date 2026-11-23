"""Compare the configured Franka tool chain with PandaOmron MuJoCo poses.

Run as a module from the repository root. No server is started or contacted.
"""

import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
import yaml

from .names import (
    ARM_JOINTS, ARM_MOUNT_BODY, CUROBO_ARM_JOINTS, GRIP_SITE,
    LINK_NAMES, MODEL_ROOT_BODY, TOOL_FRAME, arm_mount_pose, body_pose,
)

ASSETS = Path(__file__).resolve().parents[3] / "curobo_v2/service/curobo_service/assets"
DEFAULT_CONFIG = ASSETS / "franka_omron.yml"


def load_config(path=DEFAULT_CONFIG):
    """Resolve assets exactly as the service does, without its runtime/server lock."""
    path = Path(path).resolve()
    kin = deepcopy(yaml.safe_load(path.read_text())["robot_cfg"]["kinematics"])
    for key in ("urdf_path", "asset_root_path"):
        kin[key] = str((path.parent / kin[key]).resolve())
    if isinstance(kin["collision_spheres"], str):
        kin["collision_spheres"] = yaml.safe_load(
            (path.parent / kin["collision_spheres"]).read_text()
        )["collision_spheres"]
    return kin


def rotation(axis, angle):
    axis = np.asarray(axis, dtype=float)
    axis /= np.linalg.norm(axis)
    x, y, z = axis
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * skew + (1 - np.cos(angle)) * (skew @ skew)


def urdf_fk(kin, positions):
    """Pure NumPy URDF FK, including configured locks, from configured base_link."""
    joints = ET.parse(kin["urdf_path"]).getroot().findall("joint")
    values = dict(kin.get("lock_joints", {}))
    values.update(zip(kin["cspace"]["joint_names"], positions))
    poses = {kin["base_link"]: np.eye(4)}
    pending = list(joints)
    while pending:
        progressed = False
        for joint in pending[:]:
            parent = joint.find("parent").get("link")
            if parent not in poses:
                continue
            origin = joint.find("origin")
            transform = np.eye(4)
            if origin is not None:
                transform[:3, 3] = np.fromstring(origin.get("xyz", "0 0 0"), sep=" ")
                roll, pitch, yaw = np.fromstring(origin.get("rpy", "0 0 0"), sep=" ")
                transform[:3, :3] = (
                    rotation([0, 0, 1], yaw) @ rotation([0, 1, 0], pitch) @ rotation([1, 0, 0], roll)
                )
            if joint.get("type") != "fixed":
                axis = np.fromstring(joint.find("axis").get("xyz"), sep=" ")
                value = values[joint.get("name")]
                motion = np.eye(4)
                if joint.get("type") == "prismatic":
                    motion[:3, 3] = axis * value
                elif joint.get("type") in ("revolute", "continuous"):
                    motion[:3, :3] = rotation(axis, value)
                else:
                    raise ValueError(f"Unsupported URDF joint: {joint.attrib}")
                transform = transform @ motion
            poses[joint.find("child").get("link")] = poses[parent] @ transform
            pending.remove(joint)
            progressed = True
        if not progressed:
            raise ValueError("URDF has joints disconnected from the configured base")
    return poses


def curobo_fk(kin, configs):
    """Use the installed cuRobo v2 public FK API; initialization errors stay visible."""
    import torch
    from curobo.kinematics import Kinematics, KinematicsCfg
    from curobo.types import JointState

    robot = Kinematics(KinematicsCfg.from_data_dict(deepcopy(kin)))
    if tuple(robot.joint_names) != CUROBO_ARM_JOINTS:
        raise AssertionError(f"cuRobo active joints differ: {robot.joint_names}")
    state = robot.compute_kinematics(JointState.from_position(
        torch.as_tensor(configs, device="cuda:0", dtype=torch.float32),
        joint_names=list(CUROBO_ARM_JOINTS),
    ))
    return state.tool_poses.get_link_pose(TOOL_FRAME).get_matrix().detach().cpu().numpy().reshape(-1, 4, 4)


def pose_error(expected, actual):
    position_mm = np.linalg.norm(expected[:3, 3] - actual[:3, 3]) * 1000
    relative = expected[:3, :3].T @ actual[:3, :3]
    # atan2 remains accurate close to identity, unlike float32 acos(trace).
    sine = np.linalg.norm([relative[2, 1] - relative[1, 2], relative[0, 2] - relative[2, 0],
                           relative[1, 0] - relative[0, 1]]) / 2
    cosine = (np.trace(relative) - 1) / 2
    return float(position_mm), float(np.degrees(np.arctan2(sine, cosine)))


def verify_kinematics(samples=20, seed=7, config=DEFAULT_CONFIG, curobo_python=None):
    from .scenes import _create_env

    if samples < 1:
        raise ValueError("samples must be positive")
    kin = load_config(config)
    xml = ET.parse(kin["urdf_path"]).getroot()
    limits = np.array([[float(xml.find(f"joint[@name='{name}']/limit").get(bound))
                        for bound in ("lower", "upper")] for name in CUROBO_ARM_JOINTS])
    if kin["base_link"] != LINK_NAMES[ARM_MOUNT_BODY] or kin["tool_frames"] != [TOOL_FRAME]:
        raise AssertionError("Unexpected configured base/tool frames")
    if tuple(kin["cspace"]["joint_names"]) != CUROBO_ARM_JOINTS:
        raise AssertionError("Only the seven Panda arm joints may be planned")
    configs = np.random.default_rng(seed).uniform(limits[:, 0], limits[:, 1], size=(samples, 7))
    pure_poses = [urdf_fk(kin, q)[TOOL_FRAME] for q in configs]
    backend = "numpy-urdf"
    planned_poses = pure_poses
    if curobo_python:
        with tempfile.TemporaryDirectory(prefix="franka365-fk-") as directory:
            source, output = Path(directory) / "input.json", Path(directory) / "output.json"
            source.write_text(json.dumps(dict(config=str(config), configs=configs.tolist())))
            subprocess.run([str(curobo_python), "-m", "benchmarks.attention_harness.franka365.verify_kinematics", "--curobo-worker", str(source), str(output)], check=True)
            planned_poses = np.asarray(json.loads(output.read_text()))
        backend = "curobo-v2"
    elif importlib.util.find_spec("curobo") is not None:
        planned_poses = curobo_fk(kin, configs)
        backend = "curobo-v2"

    env = _create_env("OpenCabinet", seed)
    errors, pure_errors = [], []
    try:
        env.reset()
        sim = env.sim
        sim_limits = np.array([sim.model.jnt_range[sim.model.joint_name2id(name)] for name in ARM_JOINTS])
        np.testing.assert_array_equal(limits, sim_limits)
        site_id = sim.model.site_name2id(GRIP_SITE)
        # Opening is +0.04 / -0.04 in sim, +0.04 / +0.04 in the URDF.
        sim.data.set_joint_qpos("gripper0_right_finger_joint1", 0.04)
        sim.data.set_joint_qpos("gripper0_right_finger_joint2", -0.04)
        base_ids = [i for i, name in enumerate(sim.model.joint_names) if name.startswith("mobilebase0_")]
        base_qpos = [sim.data.get_joint_qpos(sim.model.joint_id2name(i)) for i in base_ids]
        for q, predicted, pure in zip(configs, planned_poses, pure_poses):
            for name, value in zip(ARM_JOINTS, q):
                sim.data.set_joint_qpos(name, value)
            sim.forward()
            site = np.eye(4)
            site[:3, :3] = sim.data.site_xmat[site_id].reshape(3, 3)
            site[:3, 3] = sim.data.site_xpos[site_id]
            measured = np.linalg.inv(body_pose(sim, ARM_MOUNT_BODY)) @ site
            errors.append(pose_error(measured, predicted))
            pure_errors.append(pose_error(measured, pure))
        np.testing.assert_array_equal(base_qpos, [sim.data.get_joint_qpos(sim.model.joint_id2name(i)) for i in base_ids])
        mount = arm_mount_pose(sim)
        root_offset = np.linalg.inv(body_pose(sim, MODEL_ROOT_BODY)) @ body_pose(sim, ARM_MOUNT_BODY)
    finally:
        env.close()
    max_mm, max_deg = np.max(errors, axis=0)
    report = dict(samples=samples, seed=seed, backend=backend, arm_mount_body=ARM_MOUNT_BODY,
                  max_position_error_mm=float(max_mm), max_orientation_error_deg=float(max_deg),
                  numpy_urdf_max_error=np.max(pure_errors, axis=0).tolist(),
                  arm_mount_in_mobile_base=mount.tolist(), arm_mount_in_model_root=root_offset.tolist())
    print(json.dumps(report, indent=2), flush=True)
    if max_mm >= 1 or max_deg >= 0.1:
        raise AssertionError(f"FK mismatch: {max_mm:.6f} mm / {max_deg:.6f} deg")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--curobo-python", type=Path)
    parser.add_argument("--curobo-worker", nargs=2, metavar=("INPUT", "OUTPUT"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.curobo_worker:
        source, output = map(Path, args.curobo_worker)
        data = json.loads(source.read_text())
        poses = curobo_fk(load_config(data["config"]), np.asarray(data["configs"]))
        output.write_text(json.dumps(poses.tolist()))
    else:
        verify_kinematics(args.samples, args.seed, args.config, args.curobo_python)


if __name__ == "__main__":
    main()
