"""No-cuRobo motion layer stand-in (11-25 owner A/B, dev_capabilities.no_curobo). Imported only by such runs."""
from pathlib import Path

import numpy as np

from . import names


class _NoCuroboClient:
    """Stands in for the cuRobo client when the run's dev_capabilities.no_curobo is on: nothing to attest, and any
    planning call is a bug (the executor routes every arm motion through move_to's kinematic IK)."""
    agent_mode = True

    def attest(self):
        return None

    def call(self, path, body=None):
        raise RuntimeError(f'cuRobo is not started in a no_curobo run (call to {path})')


class NoCuroboPlanner:
    """No cuRobo service: the same robot bindings FrankaExecutor reads (joint names/addresses, URDF limits, locks,
    ledger, execution settings, held attachment), without starting or warming up a planner (11-25 owner A/B)."""
    contact_exemption_mode = 'movable_objects'
    agent_probe_only = False

    def __init__(self, env, *, lock_path, robot_config, evidence, deadline, cancel_check):
        from dataclasses import replace
        import yaml
        from curobo_v2.execution_settings import R3_20261025
        from curobo_v2.identity import IdentityError, load_lock, verify_files
        from curobo_v2.robot_assets import FRANKA_CONFIG
        from curobo_v2.trajectory import TrajectoryLedger
        self.env = env
        self.evidence = Path(evidence)
        self.evidence.mkdir(parents=True, exist_ok=True)
        lock, self.planner_lock_sha256 = load_lock(lock_path, tier='dev', boundary='dev_loop')
        verify_files(lock)  # the same asset identity as a cuRobo run; only the service is not started
        config = Path(robot_config).resolve()
        if config != Path(lock['project_root']) / FRANKA_CONFIG:
            raise IdentityError('Expected the locked PandaOmron configuration')
        self.spec = yaml.safe_load(config.read_text())
        kin = self.spec['robot_cfg']['kinematics']
        kin['urdf_path'] = str(config.parent / kin['urdf_path'])
        self.names = list(names.CUROBO_ARM_JOINTS)
        if kin['cspace']['joint_names'] != self.names:
            raise IdentityError('Panda joint order changed')
        self.addresses = [env.sim.model.get_joint_qpos_addr(n) for n in names.ARM_JOINTS]
        self.ledger = TrajectoryLedger()
        self.sequence = 0
        self.failed = False
        self.prepared = set()
        self.attachment_provider = lambda: None
        self.execution_settings = replace(R3_20261025, planner_deployment=dict(
            lock_path=str(Path(lock_path).resolve()), sha256=self.planner_lock_sha256))
        self.client = _NoCuroboClient()
        self.owner = None

    def state(self):
        return np.asarray(self.env.sim.data.qpos[self.addresses], float)

    def prepare(self, active=None):
        return None

    def _refuse(self, *args, **kwargs):
        raise RuntimeError('cuRobo is not started in a no_curobo run')

    plan = plan_pose = plan_joints = claim = upload = _refuse

    def select_contact_target(self, position):
        return None

    def close(self):
        self.ledger.invalidate('close')
        return dict(no_curobo=True)
