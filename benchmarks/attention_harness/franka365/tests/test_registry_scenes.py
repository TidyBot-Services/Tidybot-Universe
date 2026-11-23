from collections import Counter
from copy import deepcopy
import json

import numpy as np
import pytest


@pytest.mark.sim
def test_official_target50_importable():
    import robocasa
    from robocasa.utils.dataset_registry import TARGET_TASKS
    from robocasa.utils.dataset_registry_utils import get_task_horizon
    from robosuite.environments.base import REGISTERED_ENVS
    from benchmarks.attention_harness.franka365.tasks import TASKS, GROUP_COUNTS

    assert len(TASKS) == len({task.id for task in TASKS}) == len({task.env_name for task in TASKS}) == 50
    assert Counter(task.group for task in TASKS) == GROUP_COUNTS
    assert [task.env_name for task in TASKS] == [name for group in GROUP_COUNTS for name in TARGET_TASKS[group]]
    for task in TASKS:
        assert getattr(robocasa, task.env_name) is REGISTERED_ENVS[task.env_name]
        assert task.horizon == get_task_horizon(task.env_name)
    assert next(task.id for task in TASKS if task.env_name == "OpenCabinet") == "open_cabinet"


@pytest.mark.sim
def test_registry_rejects_missing_class(monkeypatch):
    import robocasa
    from benchmarks.attention_harness.franka365.tasks import load_tasks
    monkeypatch.delattr(robocasa, "OpenCabinet")
    with pytest.raises(RuntimeError, match="OpenCabinet"):
        load_tasks()


@pytest.mark.sim
@pytest.mark.parametrize("task", ["OpenCabinet", "TurnOnMicrowave"])
def test_deterministic_sampling_and_exact_replay(task):
    from benchmarks.attention_harness.franka365.scenes import sample_scenes, rebuild_scene, _json_default
    from benchmarks.attention_harness.franka365.names import arm_mount_pose, body_pose, ARM_MOUNT_BODY, MOBILE_BASE_BODY

    records = sample_scenes(task, 2, base_seed=7)
    assert records == sample_scenes(task, 2, base_seed=7)
    assert [record["index"] for record in records] == [0, 1]
    record = json.loads(json.dumps(records[1], allow_nan=False))
    original = deepcopy(record)
    env = rebuild_scene(record)
    try:
        assert env.layout_id == record["layout_id"]
        assert env.style_id == record["style_id"]
        replayed_meta = json.loads(json.dumps(env.get_ep_meta(), default=_json_default))
        expected_meta = deepcopy(record["ep_meta"])
        # Upstream replay changes info.groups from the requested category list to
        # the selected XML path and rebuilds a set-valued category annotation.
        # All asset choices, placements, task parameters and other metadata match.
        for meta in (expected_meta, replayed_meta):
            for cfg in meta["object_cfgs"]:
                cfg["info"].pop("groups", None)
                categories = cfg["info"].get("groups_containing_sampled_obj")
                if categories is not None:
                    cfg["info"]["groups_containing_sampled_obj"] = sorted(categories)
        assert replayed_meta == expected_meta
        np.testing.assert_array_equal(env.sim.get_state().flatten(), record["initial_state"])
        np.testing.assert_allclose(
            body_pose(env.sim, MOBILE_BASE_BODY) @ arm_mount_pose(env.sim),
            body_pose(env.sim, ARM_MOUNT_BODY), atol=1e-12,
        )
    finally:
        env.close()
    assert record == original


@pytest.mark.sim
def test_attempt_uses_first_three_indices():
    from benchmarks.attention_harness.franka365.scenes import attempt_scenes
    records = [{"index": index} for index in (3, 1, 0, 2)]
    assert attempt_scenes(records) == [{"index": index} for index in range(3)]
    with pytest.raises(ValueError, match="0, 1, and 2"):
        attempt_scenes(records[:2])
