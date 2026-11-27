"""11-27 (owner: "修复"): pressing down no longer fails a practice through the soft official torso.

11-27 verify run: 5 of 6 failed practices were 'Uncommanded torso drift exceeded 1mm' while the arm pressed down on
the kettle (contact=True); the lift sank ~0.15 mm per control step. Real TurnOnElectricKettle scene: the hand
presses the kettle's top button. On main this raises the torso error; now every press returns and the torso is logged."""
import json

import numpy as np
import pytest

from benchmarks.attention_harness.franka365.tests.test_franka_limits import sim_executor


@pytest.mark.sim
def test_real_scene_pressing_the_kettle_sinks_the_torso_and_the_practice_goes_on(tmp_path):
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    env, e = sim_executor(tmp_path, task='TurnOnElectricKettle')
    try:
        button = np.array(env.sim.data.body_xpos[env.sim.model.body_name2id('electric_kettle_main_group_1_button_lid')])
        down = [1., 0., 0., 0.]  # top-down
        assert e.navigate_to((button + [0, 0, .05]).tolist(), down, request_id='nav')['ok']
        e.move_to((button + [0, 0, .06]).tolist(), down, .5, request_id='above')
        pressed = 0
        for i, z in enumerate((-.01, -.02, -.03)):
            try:r = e.move_to((button + [0, 0, z]).tolist(), down, .3, request_id=f'press{i}', contact=True)
            except RecoverablePlanRejection:continue
            assert r['status'] in ('reached', 'stopped');pressed += 1
        assert pressed
    finally:
        e.close();env.close()
    rows = [json.loads(l) for l in (tmp_path / 'native-physics.jsonl').read_text().splitlines()]
    sink = max(abs(r['torso_qpos'] - rows[0]['torso_qpos']) for r in rows)
    assert sink > .001, sink  # the case that used to end the practice really happened
