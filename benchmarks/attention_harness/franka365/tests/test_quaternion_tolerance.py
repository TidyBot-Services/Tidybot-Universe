"""11-27: a rounded unit quaternion is accepted and normalised; a wrong one is refused with its norm.

11-26 EASY15: 21 base_placement targets like [0.9888, 0, 0.1494, 0] (norm 1.00002, a unit quaternion written with
4 decimals) were refused by a 1e-5 check, and five identical refusals in a row stop a run."""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from benchmarks.attention_harness.franka365 import agent_probe, motion_tools


@pytest.mark.parametrize('q', [[0.9888, 0, 0.1494, 0], [0.7071, 0.7071, 0, 0], [0, 0, 0, 1.0009]])
def test_rounded_unit_quaternions_are_the_same_rotation(q):
    unit = motion_tools.unit_quaternion(q)
    assert abs(np.linalg.norm(unit) - 1) < 1e-12
    assert np.allclose(motion_tools.rotation_of(q), Rotation.from_quat(np.array(q) / np.linalg.norm(q)).as_matrix())


@pytest.mark.parametrize('q', [[1, 0, 0, 0.1], [0.5, 0.5, 0.5, 0.4], [0, 0, 0, 0]])
def test_a_wrong_quaternion_is_refused_with_its_norm(q):
    with pytest.raises(ValueError, match=r'unit_quaternion_required: norm \d\.\d{5}, allowed 0\.999\.\.1\.001'):
        motion_tools.unit_quaternion(q)


def test_the_probe_target_is_normalised_before_use():
    target = dict(position=[1, 2, 0.9], quaternion_xyzw=[0.9888, 0, 0.1494, 0])
    agent_probe._target(target, quaternion_required=False)
    assert abs(np.linalg.norm(target['quaternion_xyzw']) - 1) < 1e-12
    with pytest.raises(ValueError, match='unit_quaternion_required'):
        agent_probe._target(dict(position=[1, 2, 0.9], quaternion_xyzw=[1, 0, 0, 0.1]), quaternion_required=False)
