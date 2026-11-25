"""Single-arm native execution; no OSC, IK fallback, or direct qpos motion."""
import json
import math
from pathlib import Path
import time
import uuid
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation
from curobo_v2.command_curve import sample_for_original_drive
from curobo_v2.execution_settings import receipt_fields
from openarm365_dev.base_motion import (
    BasePathRejected, validate_delta, base_is_stationary, BASE_SETTLE_MAX_STEPS,
    BASE_SETTLE_CONSECUTIVE_STEPS)
from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
from . import names
from .base_motion import base_joint_delta, check_path
from .environment import tcp_pose


def vector(value, size):
    raw = np.asarray(value, dtype=object)
    if raw.shape != (size,) or any(isinstance(v, (bool, str)) for v in raw):
        raise ValueError(f'Expected {size} finite numbers')
    result = np.asarray(value, float)
    if not np.isfinite(result).all():
        raise ValueError(f'Expected {size} finite numbers')
    return result


class MeasuredVelocityExceeded(RuntimeError):
    """The measured arm velocity (not position) passed its URDF limit. Same message as before."""


class MotionAborted(RuntimeError):
    """This motion stopped on a measured check; the arm was brought to rest and verified safe, so later calls work."""


# A failed move is unlatched only after the arm is held still and every state check passes (see recover()).
RECOVERY_MAX_STEPS = 60
RECOVERY_STILL_RAD_S = .01


class FrankaExecutor:
    def __init__(self, env, planner, *, evidence, deadline, cancel_check, frame_callback=None, arm_motion='long'):
        from openarm365_dev.base_motion import base_limits
        if arm_motion not in ('short', 'long'):
            raise ValueError('arm_motion must be short or long')
        self.arm_motion = arm_motion
        self.arm_delta_limit = .30 if arm_motion == 'long' else .05
        self.base_limits = base_limits(arm_motion)
        self.held = self.held_transform = None
        self.env, self.planner = env, planner
        planner.attachment_provider = self.planner_attachment
        self.evidence = Path(evidence)
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.deadline, self.cancel_check = deadline, cancel_check
        self.frame_callback = frame_callback
        self.execution_settings = planner.execution_settings
        self.sequence = self.physics_steps = 0
        self.epoch = uuid.uuid4().hex
        self.failed = self.moving = self.base_moving = False
        if not env.lite_physics:
            raise ValueError('PandaOmron executor requires the native split-step physics loop')
        self.parts = env.robots[0].composite_controller._action_split_indexes
        controllers = env.robots[0].composite_controller.part_controllers
        if (self.parts['right'][1] - self.parts['right'][0] != 7
                or controllers['right'].input_type != 'absolute'
                or controllers['torso'].input_type != 'absolute'
                or type(controllers['base']).__name__ != 'LegacyMobileBaseJointVelocityController'):
            raise ValueError('PandaOmron controller layout mismatch')
        self.base_addresses = [env.sim.model.get_joint_qpos_addr(n) for n in names.BASE_JOINTS]
        self.torso_address = env.sim.model.get_joint_qpos_addr(names.TORSO_JOINT)
        self.finger_addresses = [env.sim.model.get_joint_qpos_addr(n) for n in
                                 ('gripper0_right_finger_joint1', 'gripper0_right_finger_joint2')]
        self.base_initial = self.base_state().copy()
        self.base_hold = self.base_initial.copy()
        # The Omron slides have substantial Coulomb friction. A requested
        # velocity below frictionloss/kv cannot move them at all. Compensate
        # that dead zone in the command, keeping the official actuators intact.
        model = env.sim.model
        actuator_ids, dof_ids = [], []
        for joint in names.BASE_JOINTS:
            jid = model.joint_name2id(joint)
            matches = np.flatnonzero(model.actuator_trnid[:, 0] == jid)
            if len(matches) != 1:
                raise ValueError('Ambiguous Omron velocity actuator')
            actuator_ids.append(int(matches[0]))
            dof_ids.append(int(model.jnt_dofadr[jid]))
        gain = np.asarray(model.actuator_gainprm[actuator_ids, 0], float)
        ranges = np.asarray(model.actuator_ctrlrange[actuator_ids], float)
        if np.any(gain <= 0) or not np.allclose(ranges[:, 0], -ranges[:, 1]):
            raise ValueError('Unsupported Omron velocity actuator mapping')
        self.base_velocity_scale = ranges[:, 1]
        self.base_friction_velocity = np.asarray(model.dof_frictionloss[dof_ids], float) / gain
        self.torso_hold = float(env.sim.data.qpos[self.torso_address])
        self.goals = planner.state().copy()
        self.base_command = np.zeros(3)
        self.grip = env.robots[0].gripper['right']
        self.set_gripper_target(self.gripper_width())
        joints = {j.get('name'): j for j in ET.parse(planner.spec['robot_cfg']['kinematics']['urdf_path']).getroot().findall('joint')}
        self.limits = np.array([[float(joints[n].find('limit').get(k)) for k in ('lower', 'upper')]
                                for n in planner.names])
        self.max_speed = {n: float(joints[n].find('limit').get('velocity')) for n in planner.names}
        self._step2 = env.sim.step2

        def step2():
            self._step2()
            self.physics_steps += 1
            if self.moving:
                self.monitor()
        env.sim.step2 = step2

    def log(self, name, value):
        with (self.evidence / name).open('a') as stream:
            stream.write(json.dumps(value, allow_nan=False) + '\n')

    recovering = False

    def check_live(self):
        if (self.failed and not self.recovering) or self.cancel_check() or time.monotonic() >= self.deadline:
            raise RuntimeError('Native executor stopped, cancelled, or deadline expired')

    def reject(self, reason, diagnostics=None):
        self.check_live()
        self.planner.client.attest()
        self.planner.ledger.invalidate('pre_dispatch_rejection')
        raise RecoverablePlanRejection(dict(reason=reason, validation=diagnostics or {}))

    def base_state(self):
        return np.array(self.env.sim.data.qpos[self.base_addresses], dtype=float)

    def gripper_width(self):
        q = self.env.sim.data.qpos[self.finger_addresses]
        return float(q[0] - q[1])

    def set_gripper_target(self, width):
        # Official Panda.format_action(0) preserves this normalized target;
        # SimpleGrip still drives the original position actuators and limits.
        opening = float(np.clip(width, 0., .08)) / .04
        self.grip.current_action = np.array([opening - 1., 1. - opening])

    def action(self):
        return self.env.robots[0].composite_controller.create_action_vector(dict(
            right=self.goals.copy(), right_gripper=[0.], torso=[self.torso_hold],
            base=self.base_command.copy(), base_mode=1 if self.base_moving else -1))

    def planner_attachment(self):
        """Same bilateral, force-bearing measured grasp signature as OpenArm."""
        if self.held is None:
            return None
        from openarm365_dev.attachment import bilateral_contacts, object_pose
        from curobo_v2.attachment import effective_held_envelope
        contacts = bilateral_contacts(self.env, finger_geoms={'right': names.FINGER_GEOMS})
        if self.held['target_id'] not in contacts['right']:
            raise RuntimeError('Measured bilateral grasp contact lost during transport')
        current = np.linalg.inv(tcp_pose(self.env)) @ object_pose(self.env, self.held['target_id'])
        translation, rotation = effective_held_envelope(self.execution_settings)
        if (np.linalg.norm(current[:3, 3] - self.held_transform[:3, 3]) > translation
                or Rotation.from_matrix(current[:3, :3] @ self.held_transform[:3, :3].T).magnitude() > rotation):
            raise RuntimeError('Held object exceeded the measured grasp envelope')
        return self.held.copy()

    def register_grasp(self):
        from openarm365_dev.attachment import bilateral_contacts, object_pose
        from .world import movable_object_roots
        contacts = bilateral_contacts(self.env, finger_geoms={'right': names.FINGER_GEOMS})['right']
        contacts &= set(movable_object_roots(self.env).values())
        if len(contacts) > 1:
            raise RuntimeError('Ambiguous Panda bilateral grasp')
        if contacts:
            target = next(iter(contacts))
            self.held = dict(holder='right', target_id=target)
            self.held_transform = np.linalg.inv(tcp_pose(self.env)) @ object_pose(self.env, target)

    def monitor(self):
        self.planner_attachment()
        sim = self.env.sim
        q = self.planner.state()
        velocity = np.array([sim.data.qvel[sim.model.get_joint_qvel_addr(n)] for n in names.ARM_JOINTS])
        if (not np.isfinite(q).all() or not np.isfinite(velocity).all()
                or np.any(q < self.limits[:, 0]) or np.any(q > self.limits[:, 1])):
            raise RuntimeError('Measured Panda joint limits or velocity exceeded')
        if np.any(abs(velocity) > np.array([self.max_speed[n] for n in self.planner.names])):
            if self.recovering:
                return  # braking to rest after an aborted move; recover() verifies the final state
            raise MeasuredVelocityExceeded('Measured Panda joint limits or velocity exceeded')
        if abs(float(sim.data.qpos[self.torso_address]) - self.torso_hold) > .001:
            raise RuntimeError('Uncommanded torso drift exceeded 1mm')
        if not self.base_moving and np.max(abs(self.base_state() - self.base_hold)) > .001:
            raise RuntimeError('Uncommanded base drift exceeded 1mm/1mrad')
        if self.base_moving and np.max(abs(q - self.goals)) > .004:
            raise RuntimeError('Arm drift during base motion exceeded 4mrad')

    def control_step(self):
        self.check_live()
        self.env.step(self.action())
        self.env.sim.forward()
        self.sequence += 1
        self.log('native-physics.jsonl', dict(sequence=self.sequence, physics_steps=self.physics_steps,
                 physics_step=self.physics_steps, request_id=getattr(self, 'active_request_id', None),
                 qpos=self.planner.state().tolist(), base_qpos=self.base_state().tolist(),
                 gripper_qpos=np.asarray(self.env.sim.data.qpos[self.finger_addresses]).tolist()))
        if self.frame_callback:
            self.frame_callback(self.sequence)

    def _motion(self, operation):
        self.check_live()
        self.moving = True
        try:
            return operation()
        except BaseException as exc:
            self.failed = True
            self.epoch = uuid.uuid4().hex
            self.planner.ledger.invalidate('native_failure')
            self.log('native-actions.jsonl', dict(event='native_failure', sequence=self.sequence,
                     error=f'{type(exc).__name__}: {exc}'))
            if isinstance(exc, MeasuredVelocityExceeded) and self.recover():
                raise MotionAborted(f'{exc}; this motion stopped, the arm is held at rest and verified within its '
                                    'joint limits, so later calls in this execution work') from exc
            raise
        finally:
            self.moving = False
            self.recovering = False
            self.base_command = np.zeros(3)

    def arm_velocity(self):
        sim = self.env.sim
        return np.array([sim.data.qvel[sim.model.get_joint_qvel_addr(n)] for n in names.ARM_JOINTS])

    def recover(self):
        """After a measured velocity overshoot: hold the arm where it is until it is still, then require every state
        check (joint limits, velocity within limits, torso/base drift, held-object envelope) to pass. Only then is the
        executor unlatched; any other failure, or a check failing while braking, keeps it failed."""
        vmax = np.array([self.max_speed[n] for n in self.planner.names])
        self.recovering = True
        try:
            self.base_command = np.zeros(3)
            self.goals = self.planner.state().copy()
            for _ in range(RECOVERY_MAX_STEPS):
                self.control_step()  # step2 monitor runs: limits, drift and held object stay enforced
                if np.max(abs(self.arm_velocity())) <= RECOVERY_STILL_RAD_S:
                    break
            else:
                return False
            self.recovering = False
            q, velocity = self.planner.state(), self.arm_velocity()
            if (np.any(q < self.limits[:, 0]) or np.any(q > self.limits[:, 1]) or np.any(abs(velocity) > vmax)
                    or abs(float(self.env.sim.data.qpos[self.torso_address]) - self.torso_hold) > .001
                    or np.max(abs(self.base_state() - self.base_hold)) > .001):
                return False
            self.planner_attachment()  # raises if a held object was lost
        except BaseException as exc:
            self.log('native-actions.jsonl', dict(event='native_recovery_failed', sequence=self.sequence,
                     error=f'{type(exc).__name__}: {exc}'))
            return False
        finally:
            self.recovering = False
        self.goals = self.planner.state().copy()
        self.failed = False
        self.planner.prepared.clear()
        self.planner.ledger.invalidate('native_recovered')
        self.log('native-actions.jsonl', dict(event='native_recovered', sequence=self.sequence,
                 qpos=self.planner.state().tolist()))
        return True

    def receipt(self, request_id, start, **fields):
        value = dict(status='completed', request_id=request_id, epoch=self.epoch,
                     start_sequence=start, sequence=self.sequence, physics_steps=self.physics_steps,
                     **fields, **receipt_fields(self.execution_settings))
        self.log('native-actions.jsonl', dict(event='receipt', **value))
        return value

    def apply(self, response, *, request_id):
        self.check_live()
        plan_id = response['plan_id']
        response = self.planner.claim(plan_id, self.epoch)
        dt = float(self.env.control_timestep)
        settle = 30
        count = math.ceil(response['time_from_start_seconds'][-1] / dt) + settle
        kin = self.planner.spec['robot_cfg']['kinematics']['cspace']
        samples, certificate = sample_for_original_drive(
            response, joint_names=self.planner.names, maximum_speed=self.max_speed,
            position_limits=self.limits, max_acceleration=kin['max_acceleration'],
            max_jerk=kin['max_jerk'], dt=dt, step_budget=count, settle_steps=settle)
        start, before = self.sequence, self.planner.state().copy()
        self.log('native-actions.jsonl', dict(event='intent', request_id=request_id,
                 plan_id=plan_id, command_curve=certificate))

        def execute():
            for target in samples[1:]:
                self.goals = target.copy()
                self.control_step()
            for _ in range(settle):
                self.control_step()
            error = float(np.max(abs(self.planner.state() - samples[-1])))
            if error > .004:
                raise RuntimeError(f'Native joint tracking exceeds 4mrad endpoint bound: {error}')
            return self.receipt(request_id, start, before_qpos=before.tolist(),
                                after_qpos=self.planner.state().tolist(), maximum_endpoint_joint_error_rad=error)
        return self._motion(execute)

    def move_joints(self, q7, *, request_id):
        try:
            target = vector(q7, 7)
        except (ValueError, TypeError):
            return self.reject('invalid_joint_target')
        self.check_live()
        return self.apply(self.planner.plan_joints(target, epoch=self.epoch), request_id=request_id)

    def move_to_pose(self, pos, quat, *, request_id):
        try:
            position, quaternion = vector(pos, 3), vector(quat, 4)
            if abs(np.linalg.norm(quaternion) - 1.) > 1e-5:
                raise ValueError('unit xyzw quaternion required')
        except (ValueError, TypeError):
            return self.reject('invalid_pose')
        self.check_live()
        response = self.planner.plan_pose(position, Rotation.from_quat(quaternion).as_matrix(), epoch=self.epoch)
        return self.apply(response, request_id=request_id)

    def move_delta(self, dx=0., dy=0., dz=0., rotation_delta=None, *, request_id):
        try:
            delta = vector([dx, dy, dz], 3)
            rotation = vector([0., 0., 0.] if rotation_delta is None else rotation_delta, 3)
        except (ValueError, TypeError):
            return self.reject('invalid_delta')
        if np.any(abs(delta) > self.arm_delta_limit) or np.any(abs(rotation) > .5):
            return self.reject('action_delta_limit')
        self.env.sim.forward()
        pose = tcp_pose(self.env)
        orientation = Rotation.from_rotvec(rotation) * Rotation.from_matrix(pose[:3, :3])
        return self.move_to_pose((pose[:3, 3] + delta).tolist(), orientation.as_quat().tolist(), request_id=request_id)

    def gripper_move_to(self, width, *, request_id):
        if type(width) not in (int, float) or not math.isfinite(width) or not 0. <= width <= .08:
            return self.reject('invalid_gripper_width')
        start = self.sequence
        self.goals = self.planner.state().copy()
        before = self.gripper_width()
        # Opening intentionally releases the grasp; closing refreshes it after settle.
        self.held = self.held_transform = None

        def execute():
            # Ramp through the same 0.2 normalized increments as the official
            # PandaGripper, then hold. A blocked close may stop on an object.
            initial = float((self.grip.current_action[0] + 1.) * .04)
            for value in np.linspace(initial, width, 11)[1:]:
                self.set_gripper_target(value)
                self.control_step()
            for _ in range(30):
                self.control_step()
            if width <= before:
                self.register_grasp()
            self.planner.prepared.clear()
            self.planner.ledger.invalidate('gripper_moved')
            return self.receipt(request_id, start, before_width_m=before,
                                target_width_m=width, after_width_m=self.gripper_width())
        return self._motion(execute)

    def base_move(self, dx, dy, dyaw, *, request_id):
        try:
            delta = validate_delta(*vector([dx, dy, dyaw], 3), limits=self.base_limits)
        except (ValueError, TypeError, RuntimeError):
            return self.reject('base_delta_limit')
        self.check_live()
        before, start = self.base_state(), self.sequence
        try:
            held = self.planner_attachment()
            # Base sweeps always retain the full world, including non-target objects.
            from .world import snapshot
            collision = check_path(self.env, snapshot(self.env), delta, self.base_initial,
                                   limits=self.base_limits, held_body_id=held['target_id'] if held else None)
        except BasePathRejected as exc:
            self.log('native-actions.jsonl', dict(event='base_collision_rejected', request_id=request_id,
                     reason=str(exc), collision_check=exc.collision_check))
            return self.reject('base_path_rejected', exc.collision_check)
        target = before + base_joint_delta(delta, before, self.base_initial)
        self.goals = self.planner.state().copy()
        self.log('native-actions.jsonl', dict(event='base_intent', request_id=request_id,
                 before_base_qpos=before.tolist(), target_base_qpos=target.tolist(),
                 collision_check=collision))

        def execute():
            self.base_moving = True
            try:
                for _ in range(max(100, math.ceil((np.linalg.norm(delta[:2]) / .12 + abs(delta[2]) / .24 + 3.) / self.env.control_timestep))):
                    error = target - self.base_state()
                    if np.linalg.norm(error[:2]) <= .002 and abs(error[2]) <= .002:
                        break
                    desired = np.clip(4. * error, [-.12, -.12, -.24], [.12, .12, .24])
                    # Legacy controller maps current-frame velocities to reset
                    # slides using +yaw, then scales by actuator ctrlrange.
                    command = (desired + self.base_friction_velocity * np.sign(error)) / self.base_velocity_scale
                    rotation = Rotation.from_euler('z', -(self.base_state()[2] - self.base_initial[2]))
                    self.base_command = rotation.apply(command * [1., 1., 0.])
                    self.base_command[2] = command[2]
                    if np.any(abs(self.base_command) > 1.):
                        raise RuntimeError('Omron command exceeds native action bounds')
                    self.control_step()
                self.base_command = np.zeros(3)
                previous = self.base_state()
                stationary = 0
                for settle_steps in range(1, BASE_SETTLE_MAX_STEPS + 1):
                    self.control_step()
                    current = self.base_state()
                    stationary = stationary + 1 if base_is_stationary(previous, current, self.env.control_timestep) else 0
                    previous = current
                    if stationary >= BASE_SETTLE_CONSECUTIVE_STEPS:
                        break
                else:
                    raise RuntimeError('Omron base failed to settle')
                after = self.base_state()
                error = target - after
                if np.linalg.norm(error[:2]) > .005 or abs(error[2]) > .005:
                    raise RuntimeError('Base tracking exceeds 5mm/5mrad endpoint bound')
                self.base_hold = after.copy()
                self.planner.prepared.clear()
                self.planner.ledger.invalidate('base_moved')
                return self.receipt(request_id, start, before_base_qpos=before.tolist(),
                                    target_base_qpos=target.tolist(), after_base_qpos=after.tolist(),
                                    base_error=error.tolist(), base_settle_steps=settle_steps,
                                    collision_check=collision)
            finally:
                self.base_moving = False
        return self._motion(execute)

    def close(self):
        self.env.sim.step2 = self._step2
        self.planner.ledger.invalidate('close')
