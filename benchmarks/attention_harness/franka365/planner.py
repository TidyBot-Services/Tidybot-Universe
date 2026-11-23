"""Single-arm adapter over the same authenticated cuRobo v2 service as OpenArm."""
from pathlib import Path
import json

import numpy as np
import yaml
from scipy.spatial.transform import Rotation
from curobo_v2.identity import IdentityError, load_lock, verify_files, verify_client_imports
from curobo_v2.session import V2Service
from curobo_v2.trajectory import TrajectoryLedger
from curobo_v2.robot_assets import FRANKA_CONFIG
from openarm365_dev_v2.agent_planner import AgentPlanner
from . import names
from .environment import mount_pose, tcp_pose
from .world import snapshot


def deployment(source_root):
    """Freeze the current service and the full Franka asset closure, dev-only."""
    from curobo_v2.dev_local import materialize
    result = materialize(Path(source_root).resolve(), robot_config=FRANKA_CONFIG)
    lock, _ = load_lock(result['lock_path'], tier='dev', boundary='dev_loop')
    return dict(lock_path=result['lock_path'],
                robot_config=str(Path(lock['project_root']) / FRANKA_CONFIG))


class FrankaPlanner(AgentPlanner):
    def __init__(self, env, *, lock_path, robot_config, evidence, deadline, cancel_check):
        # Do not enter the OpenArm constructor: its deployment, names and chassis
        # binding belong to that embodiment. Planning/claim/upload remain shared.
        self.env = env
        self.evidence = Path(evidence)
        self.evidence.mkdir(parents=True, exist_ok=True)
        lock, self.planner_lock_sha256 = load_lock(lock_path, tier='dev', boundary='dev_loop')
        verify_files(lock)
        verify_client_imports(lock)
        config = Path(robot_config).resolve()
        if config != Path(lock['project_root']) / FRANKA_CONFIG:
            raise IdentityError('Expected the locked PandaOmron configuration')
        self.spec = yaml.safe_load(config.read_text())
        kin = self.spec['robot_cfg']['kinematics']
        kin['urdf_path'] = str(config.parent / kin['urdf_path'])
        if kin['base_link'] != 'panda_link0' or kin['tool_frames'] != [names.TOOL_FRAME]:
            raise IdentityError('Panda arm-mount/tool frame changed')
        self.names = list(names.CUROBO_ARM_JOINTS)
        if kin['cspace']['joint_names'] != self.names:
            raise IdentityError('Panda joint order changed')
        self.addresses = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
        self.locks = list(kin['lock_joints'])
        inverse = {v: k for k, v in names.JOINT_NAMES.items()}
        self.lock_addresses = {n: env.sim.model.get_joint_qpos_addr(inverse[n]) for n in self.locks}
        self.lock_signs = {n: names.JOINT_SIGNS[inverse[n]] for n in self.locks}
        self.tools = kin['tool_frames']
        self.contact_exemption_mode = self.contact_exemption_configured = 'none'
        self.planner_mode = 'plan'
        self.ik_candidates = self.ik_max_joint_jump = None
        self.ledger = TrajectoryLedger()
        self.sequence = 0
        self.failed = False
        self.prepared = set()
        self.attachment_provider = lambda: None
        self.owner = V2Service(lock_path=Path(lock_path).resolve(), robot_config=config,
                               evidence=self.evidence, deadline=deadline, cancel_check=cancel_check,
                               tier='dev', boundary='dev_loop')
        self.execution_settings = self.owner.execution_settings
        self.client = self.owner.__enter__()
        self.client.agent_mode = True

    @staticmethod
    def finger_lock(value, lower=0.0, upper=0.04, tolerance=1e-3):
        """A finger sits a few micrometres past its URDF stop when fully open or closed under
        contact; snap only that overshoot (< 1 mm) back, so the service's limit check stays strict."""
        if lower - tolerance <= value < lower or upper < value <= upper + tolerance:
            return min(max(value, lower), upper)
        return value

    def body(self, active):
        from curobo_v2.execution_settings import request_fields
        # Fingers are locked at their measured current widths for each plan.
        return dict(env_id='franka365', current_q=self.state().tolist(), joint_names=self.names,
                    locked_joints={n: self.finger_lock(float(self.env.sim.data.qpos[a]) * self.lock_signs[n])
                                   for n, a in self.lock_addresses.items()},
                    active_joints=list(active), **request_fields(self.execution_settings))

    def world_snapshot(self):
        return snapshot(self.env)

    def upload(self):
        world = self.world_snapshot()
        self.sequence += 1
        (self.evidence / f'world-{self.sequence:04d}.json').write_text(json.dumps(world, indent=2) + '\n')
        receipt = self.client.call('/world/cuboids', dict(env_id='franka365', cuboids=world['cuboids']))
        return world, receipt

    def prepare(self, active=None):
        def operation():
            self.upload()
            body = self.body(self.names)
            self.client.call('/warmup', body)
            fk = self.client.call('/fk', body)['poses'][names.TOOL_FRAME]
            self.env.sim.forward()
            actual = np.linalg.inv(mount_pose(self.env)) @ tcp_pose(self.env)
            rotation = Rotation.from_quat(np.asarray(fk['quaternion_wxyz'])[[1, 2, 3, 0]]).as_matrix()
            errors = dict(position_error_m=float(np.linalg.norm(actual[:3, 3] - fk['position'])),
                          rotation_error_rad=float(Rotation.from_matrix(rotation @ actual[:3, :3].T).magnitude()))
            (self.evidence / 'alignment.json').write_text(json.dumps(errors, indent=2) + '\n')
            if errors['position_error_m'] > 1e-5 or errors['rotation_error_rad'] > 1e-5:
                raise IdentityError('PandaOmron grip_site differs from cuRobo FK')
            self.prepared.add(tuple(self.names))
            return errors
        return self.guard(operation)

    def plan_joints(self, target, *, epoch):
        return self.plan('/plan/joint', dict(target_qpos=np.asarray(target, float).tolist()), self.names, epoch)

    def plan_pose(self, position, orientation, *, epoch):
        local = np.linalg.inv(mount_pose(self.env))
        pos = (local @ np.r_[position, 1])[:3]
        quat = Rotation.from_matrix(local[:3, :3] @ orientation).as_quat()[[3, 0, 1, 2]]
        return self.plan('/plan', dict(targets={names.TOOL_FRAME:
                         dict(position=pos.tolist(), quaternion_wxyz=quat.tolist())}), self.names, epoch)
