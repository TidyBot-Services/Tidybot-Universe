"""Task-family-independent camera targets, using only fake scene references."""
from types import SimpleNamespace as NS
import numpy as np
import pytest

from benchmarks.attention_harness.franka365.extra_views import VIEWS, look_target
from benchmarks.attention_harness.franka365.names import MOBILE_BASE_BODY
from openarm365_dev_v2.extra_views import VIEWS as OPENARM_VIEWS


def env(**kwargs):
    ids = {MOBILE_BASE_BODY: 0, 'object_root': 1, 'fixture_root': 2}
    sim = NS(model=NS(body_name2id=lambda n: ids.get(n, -1)),
             data=NS(body_xpos=np.array([[4., 5., .2], [6., 7., .9], [8., 9., 1.1]]),
                     body_xmat=np.array([[[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]]]*3)))
    return NS(sim=sim, **kwargs)


def test_free_camera_definitions_reuse_openarm_and_only_one_wrist():
    assert list(VIEWS) == ['side', 'top', 'left_wrist']
    for key in ('side', 'top'):
        assert VIEWS[key] == OPENARM_VIEWS[key]
    assert VIEWS['left_wrist'] == dict(label='Wrist', camera='robot0_eye_in_hand')


@pytest.mark.parametrize('attribute', ['target_object', 'target_obj', 'target_fixture', 'target', 'target_ref'])
def test_explicit_task_target_precedes_robot_facing_fixture(attribute):
    fixture = NS(root_body='fixture_root')
    e = env(**{attribute: fixture}, init_robot_base_ref=NS(pos=[99., 99., 0.]))
    np.testing.assert_allclose(look_target(e), [8., 9., 1.1])


@pytest.mark.parametrize('metadata_only', [False, True])
def test_task_objects_from_cfgs_ignore_distractors_and_use_actual_world_pose(metadata_only):
    cfgs = [dict(name='distr_counter'), dict(name='clutter', type='distractor'), dict(name='food')]
    e = env(objects={'food': NS(root_body='object_root')}, init_robot_base_ref=NS(pos=[99, 99, 0]))
    if metadata_only: e.get_ep_meta = lambda: dict(object_cfgs=cfgs)
    else: e.object_cfgs = cfgs
    np.testing.assert_allclose(look_target(e), [6, 7, .9])


def test_serialized_fixture_refs_tuples_and_current_body_positions():
    fixture = NS(root_body='fixture_root', pos=[99, 99, 99])
    e = env(fixtures={'microwave': fixture},
            get_ep_meta=lambda: dict(fixture_refs={'target_fixture': 'microwave'}))
    np.testing.assert_allclose(look_target(e), [8, 9, 1.1])
    e = env(init_robot_base_ref=(fixture, 'reset_region'))
    np.testing.assert_allclose(look_target(e), [8, 9, 1.1])


def test_nearest_task_fixture_and_front_of_rotated_base_fallback():
    e = env(fixture_refs={'far': NS(pos=[99,99,1.]), 'near': NS(pos=[4,6,1.])})
    np.testing.assert_allclose(look_target(e), [4,6,1.])
    e.fixture_refs = {}
    np.testing.assert_allclose(look_target(e), [4,5.8,1.])
    np.testing.assert_allclose(e.sim.data.body_xpos[0], [4,5,.2])  # no scene mutation


def test_missing_broken_or_cyclic_metadata_has_a_finite_fallback():
    def broken(): raise RuntimeError('no metadata')
    np.testing.assert_allclose(look_target(NS(get_ep_meta=broken)), [.8,0,1.])
    np.testing.assert_allclose(look_target(NS(fixture_refs={'target': 'target'})), [.8,0,1.])
    np.testing.assert_allclose(look_target(NS(target=NS(pos=[np.nan,0,0]))), [.8,0,1.])
