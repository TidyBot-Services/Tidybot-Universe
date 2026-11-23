"""Real MuJoCo camera kinematics in a synthetic model; no renderer or GPU."""
import math
from types import SimpleNamespace as NS

import numpy as np
import pytest

mujoco = pytest.importorskip('mujoco')

from benchmarks.attention_harness.franka365.environment import CAMERAS
from benchmarks.attention_harness.franka365.oracle_perception import FrankaPerception
from openarm365_dev_v2.agent_probe import state_fingerprint


def test_synthetic_mjcf_projection_unprojection_and_moving_base(tmp_path):
    cameras = ''.join(f'<camera name="{name}" pos=".1 -.2 3" euler=".05 -.1 {i * .15}" fovy="{40 + i * 10}"/>'
                      for i, name in enumerate(CAMERAS))
    model = mujoco.MjModel.from_xml_string(f'''<mujoco><compiler angle="radian"/>
      <worldbody><body name="mobile"><freejoint/>
      <geom type="sphere" size=".1" mass="1"/>{cameras}</body></worldbody></mujoco>''')
    data = mujoco.MjData(model)
    env, executor = NS(sim=NS(model=model, data=data)), NS(sequence=0, physics_steps=0)
    provider = FrankaPerception(env, executor, tmp_path)
    for translation, angle in [([0., 0., 0.], 0.), ([.4, -.2, .1], .3)]:
        data.qpos[:3] = translation
        data.qpos[3:7] = [math.cos(angle / 2), 0., 0., math.sin(angle / 2)]
        mujoco.mj_forward(model, data)  # test setup only, provider never forwards
        before = state_fingerprint(env, executor)
        for camera in CAMERAS:
            cid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, camera)
            world = np.array([.25, .1, .6])
            mj = data.cam_xmat[cid].reshape(3, 3).T @ (world - data.cam_xpos[cid])
            focal = 480 / (2 * math.tan(math.radians(model.cam_fovy[cid]) / 2))
            z = -mj[2]
            u, v = 320 + focal * mj[0] / z, 240 - focal * mj[1] / z
            optical = [float((u - 320) * z / focal), float((v - 240) * z / focal), float(z)]
            np.testing.assert_allclose(provider.to_world({'position_3d': optical}, camera), world, atol=1e-12)
            assert provider._intrinsics(camera)['fx'] == focal
        assert state_fingerprint(env, executor) == before
