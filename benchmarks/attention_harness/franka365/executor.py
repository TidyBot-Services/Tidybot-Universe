"""Single-arm native execution; no OSC or direct qpos motion. The 11-25 light primitives (move_to: kinematic IK +
the same joint-position controller) run only when the run's dev_capabilities switch them on."""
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

# 11-25 motion speed (owner). The arm pause after a planned motion was a fixed 30 control steps (1.5 s) on Franka;
# with arm_motion long it now ends like OpenArm's: every arm joint slower than 0.01 rad/s for 3 steps and within
# the unchanged 4 mrad endpoint bound, never before 4 steps, never longer than 30. The gripper hold (also 30)
# ends once both fingers are still, never before 10 steps. Bounds, contact and grasp checks are unchanged.
ADAPTIVE_STILL_SPEED = .01      # rad/s
ADAPTIVE_STILL_STEPS = 3
ADAPTIVE_MIN_STEPS = 4
ADAPTIVE_SETTLED_ERROR = .004   # rad
# 11-27 (owner, item 2): arm_motion long takes the long-move endpoint bound the owner set for OpenArm on 11-12
# (openarm365_dev.executor, 12 mrad); short runs keep 4 mrad. A missed endpoint returns status "stopped" (HexaShell's
# Blocked) instead of failing. The held-object envelope (item 3) is gone: see planner_attachment.
from openarm365_dev.executor import ADAPTIVE_TRACKING_BOUND as LONG_ENDPOINT_BOUND_RAD
SHORT_ENDPOINT_BOUND_RAD = .004
GRIPPER_STILL_SPEED = .002      # m/s per finger
GRIPPER_MIN_HOLD_STEPS = 10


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


class MeasuredJointLimitExceeded(RuntimeError):
    """11-27 (owner): a measured joint position passed its URDF range. Same message as before."""


class HeldObjectDropped(RuntimeError):
    """11-27 (owner): bilateral contact with the held object was absent for a whole control step (50 ms)."""


class MotionAborted(RuntimeError):
    """This motion stopped on a measured check; the arm was brought to rest and verified safe, so later calls work."""


# A failed move is unlatched only after the arm is held still and every state check passes (see recover()).
RECOVERY_MAX_STEPS = 60
RECOVERY_STILL_RAD_S = .01
RECOVERY_LIMIT_MARGIN_RAD = .01  # 11-27: a joint past its range is driven this far back inside it


# 11-30: an arm_contact stop whose contact point is at the move's own target (the program meant to touch it).
TARGET_TOUCH_HINT = 'this contact is at the move target; to touch a target, use contact=True'


class FrankaExecutor:
    contact_details = False  # 11-28 switches (set in __init__); class defaults for executors built without it
    contact_stop_force_n = None

    def __init__(self, env, planner, *, evidence, deadline, cancel_check, frame_callback=None, arm_motion='long',
                 held_base_motion=False, no_curobo=False, contact_details=False, contact_stop_force_n=None):
        from openarm365_dev.base_motion import base_limits
        if arm_motion not in ('short', 'long'):
            raise ValueError('arm_motion must be short or long')
        self.arm_motion = arm_motion
        # 11-25 (owner, item 11, dev_capabilities.held_base_motion): a confirmed grasp of an articulated fixture part
        # (drawer/door handle) is attached to the gripper for base motion; free objects already move with the robot.
        self.held_base_motion = held_base_motion
        # 11-25 owner A/B (dev_capabilities.no_curobo, default OFF): every arm motion goes through move_to's kinematic
        # IK and the robosuite joint-position controller; the planner is NoCuroboPlanner (no service started).
        self.no_curobo = no_curobo
        # 11-28 (dev_capabilities.contact_details): an arm_contact stop says which part touched what, how hard and
        # where the hand stopped. contact_force_stop (default OFF): only a new contact above this force stops a move.
        self.contact_details = contact_details
        self.contact_stop_force_n = contact_stop_force_n
        self.grasped_part = None
        self.arm_delta_limit = .30 if arm_motion == 'long' else .05
        self.arm_rotation_limit = .5  # 11-25 uncapped_moves: base_motion.uncap() lifts both
        self.base_limits = base_limits(arm_motion)
        self.held = self.held_transform = None
        self.held_missing_since = None  # sim time at which bilateral contact with the held object went missing
        self.held_shift = None  # [m, rad] the held object has moved in the hand since the grasp (logged only)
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
    arm_motion = 'short'  # __init__ always sets it (default 'long'); this only covers bare instances in tests
    held_shift = None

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

    def arm_speed(self):
        sim = self.env.sim
        velocity = np.array([sim.data.qvel[sim.model.get_joint_qvel_addr(n)] for n in names.ARM_JOINTS])
        return float(np.max(abs(velocity))) if np.isfinite(velocity).all() else math.inf

    def finger_speed(self):
        sim = self.env.sim
        velocity = np.array([sim.data.qvel[sim.model.get_joint_qvel_addr(n)] for n in
                             ('gripper0_right_finger_joint1', 'gripper0_right_finger_joint2')])
        return float(np.max(abs(velocity))) if np.isfinite(velocity).all() else math.inf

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
        contacts = bilateral_contacts(self.env, finger_geoms={'right': names.FINGER_GEOMS})
        # 11-27 (owner: "可以 按照这个方式帮我来"): lost only when bilateral contact stays absent for a whole control step
        # (50 ms of sim time). It used to fire on one 2 ms substep: on 11-26 ~103 of 129 such kills had the object still
        # held, a grazing finger reading zero force for an instant. The envelope check below still runs every substep.
        if self.held['target_id'] not in contacts['right']:
            now = float(self.env.sim.data.time)
            if self.held_missing_since is None:
                self.held_missing_since = now
            elif now - self.held_missing_since >= float(self.env.control_timestep) - 1e-9:
                raise HeldObjectDropped('Measured bilateral grasp contact lost during transport for one control step (50 ms)')
        else:
            self.held_missing_since = None
        # 11-27 (owner: "我同意", after "是不是都不应该设置上限？"): no limit on how far the held object shifts or turns in
        # the hand. An object held at its rim (a bowl) slides and pivots in a real two-finger grip; on 11-27 EASY15b the
        # 25 mm / 0.25 rad envelope killed 97 stack_bowls practices, 13 of 21 measured with the bowl still in both
        # fingers. RoboCasa, robosuite and ManiSkill have no such check (success is judged at the end); cuRobo re-measures
        # the TCP-object transform at every plan (attachment.planner_context), so nothing relies on the grasp-time pose.
        # Only a real drop (above) ends the carry. The shift is still measured and logged in native-physics.jsonl.
        current = np.linalg.inv(tcp_pose(self.env)) @ object_pose(self.env, self.held['target_id'])
        self.held_shift = [float(np.linalg.norm(current[:3, 3] - self.held_transform[:3, 3])),
                           float(Rotation.from_matrix(current[:3, :3] @ self.held_transform[:3, :3].T).magnitude())]
        return self.held.copy()

    def register_grasp(self):
        from openarm365_dev.attachment import bilateral_contacts, object_pose
        from .world import movable_object_roots
        contacts = bilateral_contacts(self.env, finger_geoms={'right': names.FINGER_GEOMS})['right']
        contacts &= set(movable_object_roots(self.env).values())
        if len(contacts) > 1:
            # 11-27 (owner: "按照你的推荐来"): two objects both between the pads (a bowl in a bowl) no longer end the
            # practice. The hand holds the one whose centre is nearest the grip point between the pads; the other is
            # just touched. (BEHAVIOR/CaP-X report a wrong object to the program; none of the works ends the episode.)
            grip = tcp_pose(self.env)[:3, 3]
            ranked = sorted(contacts, key=lambda bid: (float(np.linalg.norm(object_pose(self.env, bid)[:3, 3] - grip)), bid))
            self.log('native-actions.jsonl', dict(event='ambiguous_grasp_resolved', sequence=self.sequence,
                     held=self.env.sim.model.body_id2name(ranked[0]),
                     touched=[self.env.sim.model.body_id2name(b) for b in ranked[1:]]))
            contacts = {ranked[0]}
        self.held_missing_since = None
        if contacts:
            target = next(iter(contacts))
            self.held = dict(holder='right', target_id=target)
            self.held_transform = np.linalg.inv(tcp_pose(self.env)) @ object_pose(self.env, target)
            self.held_shift = [0., 0.]

    def register_fixture_grasp(self):
        from .base_motion import fixture_grasp
        from .motion_tools import movable_bodies
        found = fixture_grasp(self.env, movable_bodies(self.env))
        self.grasped_part = None if found is None else found[0]
        if found is not None:
            self.log('native-actions.jsonl', dict(event='fixture_grasp', sequence=self.sequence,
                     part=self.env.sim.model.body_id2name(found[0])))

    def attached_pairs(self):
        """Gripper-vs-part pairs to leave out of the base check, only while BOTH fingers still press on that part."""
        if not self.held_base_motion or self.grasped_part is None:
            return None
        from .base_motion import fixture_grasp
        from .motion_tools import movable_bodies
        found = fixture_grasp(self.env, movable_bodies(self.env))
        if found is None or found[0] != self.grasped_part:
            self.grasped_part = None
            return None
        return found[1]

    def monitor(self):
        self.planner_attachment()
        sim = self.env.sim
        q = self.planner.state()
        velocity = np.array([sim.data.qvel[sim.model.get_joint_qvel_addr(n)] for n in names.ARM_JOINTS])
        if not np.isfinite(q).all() or not np.isfinite(velocity).all():
            raise RuntimeError('Measured Panda joint limits or velocity exceeded')
        if np.any(q < self.limits[:, 0]) or np.any(q > self.limits[:, 1]):
            if self.recovering:
                return  # being driven back inside its range; recover() verifies the final state
            # 11-27 (owner: "按照你的推荐来"): like a real Franka's joint-limit reflex followed by error recovery, the
            # motion stops, the arm is driven back just inside its range and re-checked, and the program gets
            # {"status": "stopped", "reason": "joint_limit"}; only a failed recovery ends the practice.
            raise MeasuredJointLimitExceeded('Measured Panda joint limits or velocity exceeded')
        if np.any(abs(velocity) > np.array([self.max_speed[n] for n in self.planner.names])):
            if self.recovering:
                return  # braking to rest after an aborted move; recover() verifies the final state
            raise MeasuredVelocityExceeded('Measured Panda joint limits or velocity exceeded')
        # 11-27 (owner: "修复"): no torso drift check. The official torso is held by a soft position controller (kp 2000
        # N/m) and joint friction, which MuJoCo makes soft: pressing down with the arm sinks the lift ~0.15 mm per
        # control step (a real lead-screw lift does not back-drive). It killed 5 of 6 failed practices in the 11-27
        # verify run. Upstream robosuite/RoboCasa have no such check; torso_qpos stays in native-physics.jsonl.
        # 11-27 (owner in chat: "直接不管她"): no uncommanded base drift check. The Omron base is velocity-driven with
        # friction and creeps under every arm move and touch, as in upstream robosuite/RoboCasa (which have no such
        # check); the 1 mm/1 mrad rule killed 77 of 378 failed practices on 11-26.
        # 11-27 (owner: "按照你的推荐来", after comparing RoboCasa/robosuite/ManiSkill/BEHAVIOR/Isaac Lab/ASPIRE/CaP-X/
        # ENPIRE, none of which has it): no arm drift check during base motion either. The arm is held by its joint
        # servos and sways when the base accelerates or brakes (2 practices killed on 11-26 at 4 mrad).

    def control_step(self):
        self.check_live()
        self.env.step(self.action())
        self.env.sim.forward()
        self.sequence += 1
        self.log('native-physics.jsonl', dict(sequence=self.sequence, physics_steps=self.physics_steps,
                 physics_step=self.physics_steps, request_id=getattr(self, 'active_request_id', None),
                 qpos=self.planner.state().tolist(), base_qpos=self.base_state().tolist(),
                 gripper_qpos=np.asarray(self.env.sim.data.qpos[self.finger_addresses]).tolist(),
                 # 11-27 (owner, item 5): the torso height, so a torso-drift stop can be explained (10 on 11-26, unlogged)
                 torso_qpos=float(self.env.sim.data.qpos[self.torso_address]),
                 # 11-27 (owner): the held object's shift in the hand [m, rad] (no limit; logged so it can be explained)
                 held_shift=self.held_shift if self.held is not None else None))
        if self.frame_callback:
            self.frame_callback(self.sequence)

    def endpoint_bound(self):
        return LONG_ENDPOINT_BOUND_RAD if self.arm_motion == 'long' else SHORT_ENDPOINT_BOUND_RAD

    def endpoint_missed(self, error, receipt):
        """A planned motion that stopped short (something held the arm): hold it where it is and say so."""
        self.goals = self.planner.state().copy()
        self.planner.prepared.clear()
        self.planner.ledger.invalidate('endpoint_not_reached')
        self.log('native-actions.jsonl', dict(event='endpoint_not_reached', sequence=self.sequence,
                 maximum_endpoint_joint_error_rad=error, bound_rad=self.endpoint_bound()))
        return dict(ok=False, rejected=False, status='stopped', reason='endpoint_not_reached', receipt=receipt)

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
                # 11-27 (owner: "修这个"): this used to raise MotionAborted ("later calls in this execution work"), but
                # the policy transport turns any SDK exception into fatal_sdk_error and ends the program, so no later
                # call ever ran. After a verified recovery the program now gets a normal result and continues.
                self.log('native-actions.jsonl', dict(event='velocity_overshoot_stopped', sequence=self.sequence))
                return dict(ok=False, rejected=False, status='stopped', reason='velocity_limit')
            if isinstance(exc, MeasuredJointLimitExceeded) and self.recover():
                self.log('native-actions.jsonl', dict(event='joint_limit_stopped', sequence=self.sequence))
                return dict(ok=False, rejected=False, status='stopped', reason='joint_limit')
            if isinstance(exc, HeldObjectDropped):
                # 11-27 (owner, as HexaShell's Dropped): the motion stops and the program gets a normal result to act
                # on; the practice goes on. The hand no longer counts as holding anything; recover() then holds the arm
                # at rest and re-checks joint limits, velocity and torso. Only if that fails does the practice fail.
                self.held = self.held_transform = None
                self.held_missing_since = None
                if self.recover():
                    self.log('native-actions.jsonl', dict(event='held_object_dropped', sequence=self.sequence))
                    return dict(ok=False, rejected=False, status='dropped', reason='held_object_lost')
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
        check (joint limits, velocity within limits, held object still gripped) to pass. Only then is the
        executor unlatched; any other failure, or a check failing while braking, keeps it failed."""
        vmax = np.array([self.max_speed[n] for n in self.planner.names])
        self.recovering = True
        try:
            self.base_command = np.zeros(3)
            # 11-27: hold where the arm is, but a joint past its range is driven back just inside it (a no-op otherwise)
            self.goals = np.clip(self.planner.state(), self.limits[:, 0] + RECOVERY_LIMIT_MARGIN_RAD,
                                 self.limits[:, 1] - RECOVERY_LIMIT_MARGIN_RAD)
            for _ in range(RECOVERY_MAX_STEPS):
                self.control_step()  # step2 monitor runs: limits, drift and held object stay enforced
                q = self.planner.state()
                if (np.max(abs(self.arm_velocity())) <= RECOVERY_STILL_RAD_S
                        and np.all(q >= self.limits[:, 0]) and np.all(q <= self.limits[:, 1])):
                    break
            else:
                return False
            self.recovering = False
            q, velocity = self.planner.state(), self.arm_velocity()
            if np.any(q < self.limits[:, 0]) or np.any(q > self.limits[:, 1]) or np.any(abs(velocity) > vmax):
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
            still = steps = 0
            for steps in range(1, settle + 1):
                self.control_step()
                if self.arm_motion != 'long':
                    continue
                # 11-25 motion speed: arm_motion long ends the pause once the arm is still and has arrived
                # (the OpenArm rule, openarm365_dev.executor); otherwise the whole 30-step pause runs as before.
                still = still + 1 if self.arm_speed() < ADAPTIVE_STILL_SPEED else 0
                if (steps >= ADAPTIVE_MIN_STEPS and still >= ADAPTIVE_STILL_STEPS
                        and float(np.max(abs(self.planner.state() - samples[-1]))) <= ADAPTIVE_SETTLED_ERROR):
                    break
            error = float(np.max(abs(self.planner.state() - samples[-1])))
            receipt = self.receipt(request_id, start, before_qpos=before.tolist(),
                                   after_qpos=self.planner.state().tolist(), maximum_endpoint_joint_error_rad=error,
                                   settle_steps=steps)
            if error > self.endpoint_bound():
                return self.endpoint_missed(error, receipt)
            return receipt
        return self._motion(execute)

    def move_joints(self, q7, *, request_id):
        try:
            target = vector(q7, 7)
        except (ValueError, TypeError):
            return self.reject('invalid_joint_target')
        self.check_live()
        if self.no_curobo:
            if np.any(target < self.limits[:, 0]) or np.any(target > self.limits[:, 1]):
                return self.reject('joint_target_outside_limits')
            return self.joint_move(target, .5, request_id=request_id, primitive='move_joints')
        return self.apply(self.planner.plan_joints(target, epoch=self.epoch), request_id=request_id)

    def move_to_pose(self, pos, quat, *, request_id):
        try:
            from .motion_tools import unit_quaternion
            position, quaternion = vector(pos, 3), unit_quaternion(vector(quat, 4))  # 11-27: same tolerance as probes
        except (ValueError, TypeError):
            return self.reject('invalid_pose')
        self.check_live()
        if self.no_curobo:
            return self.move_to(position.tolist(), quaternion.tolist(), .5, request_id=request_id)
        response = self.planner.plan_pose(position, Rotation.from_quat(quaternion).as_matrix(), epoch=self.epoch)
        return self.apply(response, request_id=request_id)

    def move_delta(self, dx=0., dy=0., dz=0., rotation_delta=None, *, request_id):
        try:
            delta = vector([dx, dy, dz], 3)
            rotation = vector([0., 0., 0.] if rotation_delta is None else rotation_delta, 3)
        except (ValueError, TypeError):
            return self.reject('invalid_delta')
        if np.any(abs(delta) > self.arm_delta_limit) or np.any(abs(rotation) > self.arm_rotation_limit):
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
        self.held_missing_since = None
        self.grasped_part = None

        def execute():
            # Ramp through the same 0.2 normalized increments as the official
            # PandaGripper, then hold. A blocked close may stop on an object.
            initial = float((self.grip.current_action[0] + 1.) * .04)
            for value in np.linspace(initial, width, 11)[1:]:
                self.set_gripper_target(value)
                self.control_step()
            still = 0
            for steps in range(1, 31):
                self.control_step()
                if self.arm_motion != 'long':
                    continue
                # 11-25 motion speed: the hold ends once both fingers have stopped (open, closed or on an object).
                still = still + 1 if self.finger_speed() < GRIPPER_STILL_SPEED else 0
                if steps >= GRIPPER_MIN_HOLD_STEPS and still >= ADAPTIVE_STILL_STEPS:
                    break
            if width <= before:
                self.register_grasp()
                if self.held_base_motion and self.held is None:
                    self.register_fixture_grasp()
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
                                   limits=self.base_limits, held_body_id=held['target_id'] if held else None,
                                   attached_pairs=None if held else self.attached_pairs())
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
                    settle_steps = None
                after = self.base_state()
                error = target - after
                self.base_hold = after.copy()
                self.planner.prepared.clear()
                self.planner.ledger.invalidate('base_moved')
                # 11-27 (owner: "按照你的推荐来"; ASPIRE/CaP-X return a status here, none ends the episode): a base that
                # does not settle in time, or ends more than 5 mm / 5 mrad from its target, stops (zero command) and
                # returns {"status": "stopped"}; the program continues from wherever the base is.
                missed = np.linalg.norm(error[:2]) > .005 or abs(error[2]) > .005
                if settle_steps is None or missed:
                    reason = 'base_not_settled' if settle_steps is None else 'endpoint_not_reached'
                    self.log('native-actions.jsonl', dict(event='base_' + reason, request_id=request_id,
                             sequence=self.sequence, target_base_qpos=target.tolist(), after_base_qpos=after.tolist(),
                             base_error=error.tolist()))
                    return dict(ok=False, rejected=False, status='stopped', reason=reason,
                                receipt=self.receipt(request_id, start, before_base_qpos=before.tolist(),
                                                     target_base_qpos=target.tolist(), after_base_qpos=after.tolist(),
                                                     base_error=error.tolist(), collision_check=collision))
                return self.receipt(request_id, start, before_base_qpos=before.tolist(),
                                    target_base_qpos=target.tolist(), after_base_qpos=after.tolist(),
                                    base_error=error.tolist(), base_settle_steps=settle_steps,
                                    collision_check=collision)
            finally:
                self.base_moving = False
        return self._motion(execute)

    # ---- 11-25 (owner, items 6-7): light primitives; served only when dev_capabilities switches them on ----

    def move_to(self, position, quaternion_xyzw=None, speed=.5, *, request_id, allowed_bodies=None, contact=False):
        """One kinematic IK solve, then the robosuite joint-position controller straight to it in joint space.
        Stops at the first NEW arm/hand contact with the scene; fingers on movable objects never stop it."""
        from . import motion_tools as tools
        try:
            target = tools.finite(position, 3, 'position')
            self.env.sim.forward()
            rotation = tools.rotation_of(quaternion_xyzw)
            if rotation is None:
                rotation = tcp_pose(self.env)[:3, :3]
            if type(speed) not in (int, float) or not math.isfinite(speed) or not .1 <= speed <= 1.:
                raise ValueError('invalid_speed')
            if type(contact) is not bool:
                raise ValueError('invalid_contact')
        except (ValueError, TypeError):
            return self.reject('invalid_move_to')
        self.check_live()
        solved = tools.simple_ik(self.env, self, target, rotation)
        if not solved['reachable']:
            return self.reject(solved['reason'] or 'ik_unreachable', dict(goal_margin=dict(
                minimum_joint_margin_rad=solved['minimum_joint_margin_rad'],
                joint_margin_limit_rad=solved['joint_margin_limit_rad'])))
        return self.joint_move(np.asarray(solved['qpos'], float), speed, request_id=request_id, primitive='move_to',
                               allowed_bodies=allowed_bodies, ik_margin=solved['minimum_joint_margin_rad'],
                               contact=contact, target_position=target)

    def joint_move(self, goal, speed, *, request_id, primitive, allowed_bodies=None, ik_margin=None, contact=False,
                   target_position=None):
        """Straight joint-space drive to `goal` with the robosuite joint-position controller (move_to's motion)."""
        from . import motion_tools as tools
        start, before = self.sequence, self.planner.state().copy()
        allowed = tools.movable_bodies(self.env) if allowed_bodies is None else allowed_bodies
        dt = float(self.env.control_timestep)
        vmax = np.array([self.max_speed[n] for n in self.planner.names])
        # Cosine profile: peak commanded joint speed = pi/2 * mean speed; keep it at speed x HALF the URDF limit,
        # so the measured velocity (tracking overshoot included) stays inside the step2 monitor's bound.
        duration = max(.3, float(np.max(abs(goal - before) / (.5 * speed * vmax))) * math.pi / 2)
        count = max(3, math.ceil(duration / dt))
        self.log('native-actions.jsonl', dict(event='primitive_intent', request_id=request_id, primitive=primitive,
                 before_qpos=before.tolist(), goal_qpos=goal.tolist(), steps=count, ik_minimum_joint_margin_rad=ik_margin,
                 contact=contact))

        def execute():
            existing = tools.robot_scene_contacts(self.env, allowed)
            status, reason, touched, light = 'reached', None, None, {}
            for i in range(1, count + 1):
                s = .5 - .5 * math.cos(math.pi * i / count)
                self.goals = before + s * (goal - before)
                self.control_step()
                # 11-27 (owner, item 6, as HexaShell's contact=True): a contact motion (press, push, insert) is not
                # stopped by new contact; joint limits, velocity, torso, held-object and endpoint checks still apply.
                if contact:continue
                pairs = tools.robot_scene_contacts(self.env, allowed) - existing
                if not pairs:continue
                new = tools.contact_forces(self.env, pairs)
                pair = max(new, key=new.get)
                limit = self.contact_stop_force_n
                if limit is not None and new[pair] <= limit:
                    for p, f in new.items():light[p] = max(light.get(p, 0.), f)
                    continue
                status, reason = 'stopped', 'arm_contact'
                touched = tools.describe_contact(self.env, pair, new[pair])
                self.goals = self.planner.state().copy()
                break
            sim = self.env.sim
            velocity_addresses = [sim.model.get_joint_qvel_addr(n) for n in names.ARM_JOINTS]
            for _ in range(40):
                self.control_step()
                # Still = on target and not moving, so a following planned trajectory starts from rest.
                if (np.max(abs(self.planner.state() - self.goals)) <= .002
                        and np.max(abs(sim.data.qvel[velocity_addresses])) <= .02):
                    break
            error = float(np.max(abs(self.planner.state() - self.goals)))
            if status == 'reached' and error > self.endpoint_bound():
                status, reason = 'stopped', 'endpoint_not_reached'
                self.goals = self.planner.state().copy()
                self.log('native-actions.jsonl', dict(event='endpoint_not_reached', sequence=self.sequence,
                         maximum_endpoint_joint_error_rad=error, bound_rad=self.endpoint_bound()))
            self.planner.ledger.invalidate('primitive_moved')
            receipt = self.receipt(request_id, start, before_qpos=before.tolist(), after_qpos=self.planner.state().tolist(),
                                   primitive=primitive, primitive_status=status, primitive_reason=reason,
                                   maximum_endpoint_joint_error_rad=error)
            value = dict(ok=status == 'reached', rejected=False, status=status, reason=reason, receipt=receipt)
            if touched is not None:
                site = sim.model.site_name2id(names.GRIP_SITE)
                touched['hand_stopped_at'] = [round(float(v), 4) for v in sim.data.site_xpos[site]]
                # 11-30: only with contact_details (no run created before 11-30 has it on), so paused runs are unchanged.
                if (self.contact_details and target_position is not None
                        and tools.contact_near(self.env, pair, target_position, tools.TARGET_TOUCH_RADIUS_M)):
                    touched['hint'] = TARGET_TOUCH_HINT
            if touched is not None or light:
                # Logged in every run (the measurement for choosing a force threshold); returned only when switched on.
                self.log('native-actions.jsonl', dict(event='arm_contact', sequence=self.sequence, request_id=request_id,
                         stopped=touched, stop_force_n=self.contact_stop_force_n,
                         passed_light=[tools.describe_contact(self.env, p, f) for p, f in light.items()]))
            if touched is not None and self.contact_details:
                value['contact'] = touched
            return value
        return self._motion(execute)

    def placements(self, position, quaternion_xyzw=None, top=5):
        from . import motion_tools as tools
        try:
            return tools.placements(self.env, self, position, quaternion_xyzw, top=top,
                                    goal_check=not self.no_curobo)['placements']
        except (ValueError, TypeError) as exc:
            raise ValueError(str(exc)) from None

    def navigate_to(self, position, quaternion_xyzw=None, *, request_id):
        from . import motion_tools as tools
        from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
        try:
            found = tools.placements(self.env, self, position, quaternion_xyzw, top=1)['placements']
        except (ValueError, TypeError):
            return self.reject('invalid_navigate_target')
        if not found:
            return self.reject('no_feasible_base_placement')
        pose = found[0]['base_pose']
        goal = np.array([pose['x'], pose['y'], pose['yaw']])
        moves = 0
        while not tools.reached(tools.base_world(self.env), goal):
            if moves >= tools.MAX_BASE_STEPS:
                return dict(ok=False, rejected=False, status='stopped', reason='base_path_too_long')
            delta = tools.step_toward(tools.base_world(self.env), goal, self.base_limits)
            try:
                moved = self.base_move(*map(float, delta), request_id=request_id)
                if isinstance(moved, dict) and moved.get('ok') is False:  # 11-27: stopped / dropped ends the walk
                    return {k: moved[k] for k in ('ok', 'rejected', 'status', 'reason')}
            except RecoverablePlanRejection as exc:
                if moves == 0:
                    raise
                return dict(ok=False, rejected=False, status='stopped', reason=exc.public().get('reason'))
            moves += 1
        return dict(ok=True, rejected=False, status='reached', reason=None)

    def measure(self, text_prompt, camera_id=None, near=None):
        from . import motion_tools as tools
        return tools.measure(self.env, self, text_prompt, camera_id, near)

    def grasp(self, position, yaw=None, side=False, text_prompt=None, *, request_id):
        """Perception-derived grasp: top-down (default) or side (handles/knobs)."""
        from . import motion_tools as tools
        from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
        try:
            target = tools.finite(position, 3, 'position')
            if yaw is not None and (type(yaw) not in (int, float) or not math.isfinite(yaw)):
                raise ValueError('invalid_yaw')
            if type(side) is not bool or (text_prompt is not None and not isinstance(text_prompt, str)):
                raise ValueError('invalid_grasp')
        except (ValueError, TypeError):
            return self.reject('invalid_grasp')
        measured = None
        if yaw is None or side:
            prompt = text_prompt or ', '.join(sorted({t.label for t in self.perception._provider._targets()}))
            for camera in ('right_wrist', 'overview'):
                measured = tools.measure(self.env, self, prompt, camera, target)
                if measured is not None and np.linalg.norm(np.asarray(measured['position']) - target) < .15:
                    break
                measured = None
            if measured is None:
                return self.reject('object_not_visible')
        if side:
            base = tools.base_world(self.env)
            approach = np.r_[target[:2] - base[:2], 0.]
            approach /= max(np.linalg.norm(approach), 1e-9)
            closing = np.cross(np.asarray(measured['axis']), approach)
            if np.linalg.norm(closing) < .3:
                closing = np.array([0., 0., 1.])
            closing /= np.linalg.norm(closing)
            rotation = np.stack([closing, np.cross(approach, closing), approach], axis=1)
            point = np.asarray(measured['position'])
            pre, contact, lift = point - tools.GRASP_APPROACH_M * approach, point, None
            heading = math.atan2(approach[1], approach[0])
        else:
            heading = float(measured['grasp_yaw_rad'] if yaw is None else yaw)
            # A parallel gripper grasps the same at yaw and yaw + pi: take the one nearer the current
            # fingers' closing direction, so the wrist turns least.
            self.env.sim.forward()
            closing = tcp_pose(self.env)[:3, 0]
            now = math.atan2(closing[1], closing[0])
            heading = min((tools.wrap(heading), tools.wrap(heading + math.pi)), key=lambda h: abs(tools.wrap(h - now)))
            rotation = tools.top_down_rotation(heading)
            if measured is not None:
                x, y = measured['position'][:2]
                # TCP at the visible centre height (at most 4 cm below the top), and the finger pads (which reach
                # ~0.5 cm past the TCP; the finger tips ~1.3 cm) clear of the support. 11-25 sim: bottom + 2 cm put the
                # TCP 4 mm under a drumstick's top, pads mostly above it, and the object slipped on lift.
                z = max(min(measured['position'][2], measured['top_z'] - .04), measured['bottom_z'] + .008)
            else:
                x, y, z = target
            contact = np.array([x, y, z])
            pre = contact + [0., 0., tools.GRASP_APPROACH_M]
            lift = contact + [0., 0., tools.GRASP_LIFT_M]
        quaternion = tools.quaternion_xyzw(rotation)
        self.log('native-actions.jsonl', dict(event='primitive_intent', request_id=request_id, primitive='grasp',
                 side=side, heading_rad=heading, contact=contact.tolist(), measured=measured))
        moved = False

        def stopped(reason):
            return dict(ok=False, rejected=False, status='stopped', reason=reason, heading_used_rad=heading)
        if self.gripper_width() < .075:
            self.gripper_move_to(.08, request_id=request_id);moved = True
        try:
            # The approach is cuRobo-planned (collision-avoiding); if cuRobo refuses it (e.g. ik_path_joint_jump
            # on a large wrist turn), fall back to the straight IK move, which stops at the first new contact.
            try:
                if self.no_curobo:  # no planned approach to try first
                    raise RecoverablePlanRejection(dict(reason='no_curobo', validation={}))
                self.move_to_pose(pre.tolist(), quaternion, request_id=request_id);moved = True
            except RecoverablePlanRejection as exc:
                self.log('native-actions.jsonl', dict(event='primitive_fallback', request_id=request_id,
                         primitive='grasp', planned_rejection=exc.public().get('reason')))
                approach = self.move_to(pre.tolist(), quaternion, .5, request_id=request_id);moved = True
                if approach.get('status') != 'reached':
                    return stopped(approach.get('reason'))
        except RecoverablePlanRejection as exc:
            if not moved:
                raise
            return stopped(exc.public().get('reason'))
        try:
            descent = self.move_to(contact.tolist(), quaternion, .3, request_id=request_id)
        except RecoverablePlanRejection as exc:
            return stopped(exc.public().get('reason'))
        self.gripper_move_to(0., request_id=request_id)
        if side:
            model = self.env.sim.model
            fingers = {model.geom_name2id(g) for pair in names.FINGER_GEOMS.values() for g in pair}
            touching = any(robot in fingers for robot, _ in tools.robot_scene_contacts(self.env)) or self.held is not None
            return dict(ok=touching, rejected=False, status='contact' if touching else 'missed',
                        reason=None if touching else descent.get('reason'), heading_used_rad=heading)
        if self.held is None:
            return dict(ok=False, rejected=False, status='missed', reason=descent.get('reason'), heading_used_rad=heading)
        try:
            # Lift gently first (2 cm at low speed) so the grasp settles under load, then the rest.
            self.move_to((contact + [0., 0., .02]).tolist(), quaternion, .1, request_id=request_id)
            self.move_to(lift.tolist(), quaternion, .3, request_id=request_id)
        except RecoverablePlanRejection as exc:
            return dict(ok=True, rejected=False, status='grasped', reason='lift_' + str(exc.public().get('reason')),
                        heading_used_rad=heading)
        return dict(ok=self.held is not None, rejected=False, status='grasped' if self.held is not None else 'missed',
                    reason=None, heading_used_rad=heading)

    def close(self):
        self.env.sim.step2 = self._step2
        self.planner.ledger.invalidate('close')
