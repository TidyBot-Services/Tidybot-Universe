"""11-27 (owner in chat: "直接不管她"): Franka no longer stops on uncommanded base drift; the torso check stays.

The Omron base creeps under every arm move and touch (velocity-driven with friction, as in upstream robosuite/RoboCasa,
which have no drift check). On 11-26 the 1 mm/1 mrad rule killed 77 of 378 failed practices. No simulator."""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365.executor import FrankaExecutor


def executor(base=(0., 0., 0.), torso=0.):
    e = FrankaExecutor.__new__(FrankaExecutor)
    qpos = {0: torso}
    e.env = NS(sim=NS(data=NS(qvel=np.zeros(20), qpos=qpos), model=NS(get_joint_qvel_addr=lambda n: 0)))
    e.planner = NS(state=lambda: np.zeros(7), names=[f'j{i}' for i in range(7)])
    e.planner_attachment = lambda: None
    e.limits = np.array([[-3., 3.]] * 7);e.max_speed = {f'j{i}': 2. for i in range(7)}
    e.recovering = e.base_moving = False
    e.torso_address = 0;e.torso_hold = 0.
    e.base_state = lambda: np.array(base);e.base_hold = np.zeros(3);e.goals = np.zeros(7)
    return e


@pytest.mark.parametrize('base', [(.005, 0, 0), (0, -.003, 0), (0, 0, .002), (.05, .05, .05)])
def test_uncommanded_base_drift_no_longer_stops_a_motion(base):
    executor(base).monitor()  # 1 mm / 1 mrad used to raise here


@pytest.mark.parametrize('torso', [.002, -.005, .02])
def test_11_27_torso_drift_no_longer_stops_a_motion(torso):
    # 11-27 (owner): pressing down sinks the official soft torso; the check was removed like the base one.
    executor(torso=torso).monitor()


def test_the_rule_is_gone_from_the_code_not_hidden():
    import inspect
    src = inspect.getsource(FrankaExecutor)
    assert 'Uncommanded base drift' not in src and 'Uncommanded torso drift' not in src
    assert 'Arm drift during base motion' in src and 'Base tracking exceeds 5mm/5mrad endpoint bound' in src
