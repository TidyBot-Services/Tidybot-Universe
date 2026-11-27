"""11-25 (owner, franka-long-move-fix): a 15 cm Franka move_delta no longer trips the measured velocity check, and a
measured velocity overshoot no longer poisons the rest of the execution once the arm is verified at rest and safe.
The checks themselves are unchanged. Offline: no simulator or planner."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import executor as ex_module
from benchmarks.attention_harness.franka365.executor import FrankaExecutor, MeasuredVelocityExceeded
from curobo_v2.ik_path import quintic_path

PLANNER_CORE = Path(ex_module.__file__).resolve().parents[3] / 'curobo_v2/service/curobo_service/planner_core.py'
LIMITS = np.array([2.175] * 4 + [2.61] * 3)


def fraction():
    tree = ast.parse(PLANNER_CORE.read_text())
    return next(n.value.value for n in tree.body if isinstance(n, ast.Assign)
                and any(getattr(t, 'id', None) == 'PANDA_PLANNING_SPEED_FRACTION' for t in n.targets))


def test_panda_paths_are_timed_below_the_velocity_limit_and_checked_against_the_full_one():
    # quintic_path commands exactly the speed it is given: at the full limit nothing is left for tracking overshoot
    # (11-25 sim: commanded 98% -> measured 102% of joint 4's 2.175 rad/s).
    q0 = np.array([-.047, -1.017, -.021, -2.288, .080, 1.531, .673])
    q1 = q0 + np.array([.02, .33, .01, .7, .005, .3, .03])
    for scale in (1., fraction()):
        _, _, d = quintic_path(q0, q1, dt=.025, minimum_duration=.5, speed=LIMITS * scale, acceleration=15., jerk=500.)
        peak = np.max(np.abs(d['velocity']), axis=0) / LIMITS
        assert np.max(peak) <= scale + 1e-9
    assert .7 <= fraction() <= .9
    source = PLANNER_CORE.read_text()
    assert "speed=speed, acceleration=float(bounds['acceleration'][0])" in source
    assert "np.all(maximum <= bounds[name])" in source  # evidence still against the full URDF limits


class FakeSim:
    def __init__(self):
        self.q = np.zeros(7);self.v = np.zeros(7)


def executor(*, brake=.5, hold_limit_violation=False):
    """FrankaExecutor with its state checks intact and a scripted arm: velocity decays by `brake` each step."""
    e = FrankaExecutor.__new__(FrankaExecutor)
    sim = FakeSim()
    e.limits = np.array([[-3., 3.]] * 7);e.max_speed = {f'j{i}': float(LIMITS[i]) for i in range(7)}
    e.planner = NS(names=[f'j{i}' for i in range(7)], state=lambda: sim.q.copy(), prepared={1},
                   ledger=NS(invalidate=lambda reason: e.invalidated.append(reason)))
    e.invalidated, e.logged = [], []
    e.log = lambda name, value: e.logged.append(value['event'])
    e.failed = e.moving = e.base_moving = False
    e.cancel_check = lambda: False;e.deadline = float('inf');e.sequence = 0
    e.base_command = np.zeros(3);e.goals = np.zeros(7)
    e.env = NS(sim=NS(data=NS(qpos={0: 0.})));e.torso_address = 0;e.torso_hold = 0.
    e.base_state = lambda: np.zeros(3);e.base_hold = np.zeros(3)
    e.held = None;e.planner_attachment = lambda: None
    e.arm_velocity = lambda: sim.v.copy()

    def control_step():
        e.check_live()
        e.sequence += 1
        if e.moving:e.monitor_state()
        sim.v = sim.v * brake  # the hold target brakes the arm
        if hold_limit_violation and e.recovering:sim.q[3] = 3.5
    e.control_step = control_step

    def monitor_state():
        # The executor's own check on the scripted state (same rule as FrankaExecutor.monitor).
        if np.any(sim.q < e.limits[:, 0]) or np.any(sim.q > e.limits[:, 1]):
            raise RuntimeError('Measured Panda joint limits or velocity exceeded')
        if np.any(abs(sim.v) > LIMITS) and not e.recovering:
            raise MeasuredVelocityExceeded('Measured Panda joint limits or velocity exceeded')
    e.monitor_state = monitor_state
    return e, sim


def overshoot(e, sim):
    def operation():
        sim.v[3] = LIMITS[3] * 1.02
        e.control_step()
    return operation


def test_a_velocity_overshoot_stops_that_move_but_later_moves_work():
    # 11-27 (owner): a normal result, not MotionAborted; the transport made every SDK exception end the program.
    e, sim = executor()
    assert e._motion(overshoot(e, sim)) == dict(ok=False, rejected=False, status='stopped', reason='velocity_limit')
    assert 'velocity_overshoot_stopped' in e.logged
    assert e.failed is False and e.recovering is False and 'native_recovered' in e.logged
    assert e.planner.prepared == set() and 'native_recovered' in e.invalidated
    assert e._motion(lambda: 'next move ran') == 'next move ran'


def test_it_stays_latched_when_the_arm_does_not_come_to_rest_or_a_check_fails():
    e, sim = executor(brake=1.)  # never slows down
    with pytest.raises(MeasuredVelocityExceeded):e._motion(overshoot(e, sim))
    assert e.failed and 'native_recovered' not in e.logged
    with pytest.raises(RuntimeError, match='Native executor stopped'):e._motion(lambda: None)
    e, sim = executor(hold_limit_violation=True)  # a joint limit breaks while braking
    with pytest.raises(MeasuredVelocityExceeded):e._motion(overshoot(e, sim))
    assert e.failed and 'native_recovery_failed' in e.logged


def test_other_failures_keep_the_latch():
    e, sim = executor()
    def limit_breach():
        sim.q[0] = -3.5;e.control_step()
    with pytest.raises(RuntimeError, match='joint limits'):e._motion(limit_breach)
    assert e.failed
    e, sim = executor()
    def held_lost():raise RuntimeError('Measured bilateral grasp contact lost during transport')
    with pytest.raises(RuntimeError, match='grasp contact lost'):e._motion(held_lost)
    assert e.failed and 'native_recovered' not in e.logged


def test_the_real_monitor_raises_the_typed_velocity_error_only_for_velocity(monkeypatch):
    e = FrankaExecutor.__new__(FrankaExecutor)
    q, v = np.zeros(7), np.zeros(7)
    addresses = {n: i for i, n in enumerate(ex_module.names.ARM_JOINTS)}
    e.env = NS(sim=NS(model=NS(get_joint_qvel_addr=lambda n: addresses[n]), data=NS(qvel=v, qpos={0: 0.})))
    e.planner = NS(names=[f'j{i}' for i in range(7)], state=lambda: q)
    e.limits = np.array([[-3., 3.]] * 7);e.max_speed = {f'j{i}': float(LIMITS[i]) for i in range(7)}
    e.planner_attachment = lambda: None;e.torso_address = 0;e.torso_hold = 0.;e.base_moving = False
    e.base_state = lambda: np.zeros(3);e.base_hold = np.zeros(3);e.goals = np.zeros(7)
    e.monitor()
    v[3] = LIMITS[3] * 1.02
    with pytest.raises(MeasuredVelocityExceeded):e.monitor()
    e.recovering = True;e.monitor()  # braking: velocity is judged at rest by recover()
    q[0] = 3.5
    with pytest.raises(RuntimeError) as caught:e.monitor()
    assert type(caught.value) is RuntimeError  # position limits are never relaxed
