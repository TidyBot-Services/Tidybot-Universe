"""Unfiltered pretrain sampling and exact official-style episode replay."""

from contextlib import contextmanager
from copy import deepcopy
import json
import operator
import random
import xml.etree.ElementTree as ET

import numpy as np
from robocasa.utils.env_utils import create_env
from robocasa.scripts.dataset_scripts.playback_dataset_hdf5 import reset_to
from robocasa.scripts.dataset_scripts.playback_utils import resolve_instruction_from_ep_meta

from .tasks import TASKS_BY_ENV


def _json_default(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Episode metadata is not JSON serializable: {type(value).__name__}")


@contextmanager
def _legacy_rng(seed):
    # Some upstream collision/debug colors still use process-global RNGs.
    # Scope their seed to this synchronous sampling call and restore caller state.
    numpy_state, python_state = np.random.get_state(), random.getstate()
    try:
        np.random.seed(seed)
        random.seed(seed)
        yield
    finally:
        np.random.set_state(numpy_state)
        random.setstate(python_state)


def _create_env(task_env_name, seed):
    if task_env_name not in TASKS_BY_ENV:
        raise ValueError(f"Not an official target50 task: {task_env_name}")
    # Cameras are unnecessary for sampling and FK. Keep the official scene distribution.
    return create_env(
        env_name=task_env_name, robots="PandaOmron", split="pretrain", seed=seed,
        camera_names=[],
        horizon=TASKS_BY_ENV[task_env_name].horizon,
    )


def _model_xml(env):
    root = ET.fromstring(env.sim.model.get_xml())
    # MuJoCo's mesh cache sometimes omits the inferred OBJ content_type on
    # serialization. Make this redundant attribute explicit for stable records.
    for mesh in root.findall("asset/mesh"):
        if mesh.get("file", "").lower().endswith(".obj"):
            mesh.set("content_type", "model/obj")
    return ET.canonicalize(ET.tostring(root, encoding="unicode"))


def sample_scenes(task_env_name: str, n: int, base_seed: int = 7) -> list[dict]:
    """Create once, reset n times, keep every scene in reset order (zero-based).

    Metadata chooses fixtures/assets/task parameters. XML and flattened initial state
    additionally preserve placements, fixture joints, and robot state, as in upstream
    dataset playback. No seed search, screening, or feasibility filtering is performed.
    """
    n = operator.index(n)
    if n < 0:
        raise ValueError("n must be nonnegative")
    with _legacy_rng(base_seed):
        return _sample_scenes(task_env_name, n, base_seed)


def _sample_scenes(task_env_name, n, base_seed):
    env = _create_env(task_env_name, base_seed)
    try:
        records = []
        for index in range(n):
            env.reset()
            meta = env.get_ep_meta()
            instruction = resolve_instruction_from_ep_meta(meta)
            if not instruction:
                raise RuntimeError(f"Missing episode instruction for {task_env_name}")
            record = dict(
                index=index, task_env_name=task_env_name, robots="PandaOmron",
                split="pretrain", base_seed=base_seed,
                layout_id=env.layout_id, style_id=env.style_id,
                ep_meta=meta, instruction=instruction,
                model_xml=_model_xml(env),
                initial_state=env.sim.get_state().flatten(),
            )
            # Eval-only advice, bound to this actual pretrain draw. No verdict,
            # screening or additional reset; Dev never receives scene records.
            from .native_criteria import snapshot, extract
            record['criteria_scene'] = snapshot(env)
            record['native_criteria'] = extract(record)
            records.append(json.loads(json.dumps(record, default=_json_default, allow_nan=False)))
        return records
    finally:
        env.close()


def attempt_scenes(records: list[dict]) -> list[dict]:
    """Select the first three sampled indices, without quality/feasibility ranking."""
    ordered = sorted(records, key=lambda record: record["index"])
    if [record["index"] for record in ordered[:3]] != [0, 1, 2]:
        raise ValueError("An attempt requires sampled indices 0, 1, and 2")
    return deepcopy(ordered[:3])


def rebuild_scene(record: dict):
    """Return an open environment reset into the recorded scene; caller must close it."""
    if record["robots"] != "PandaOmron" or record["split"] != "pretrain":
        raise ValueError("Expected a PandaOmron pretrain scene record")
    env = _create_env(record["task_env_name"], record["base_seed"])
    try:
        # Upstream reset_to sets ep_meta, hard-resets, reloads XML, restores state,
        # and updates task state. Copy because upstream may mutate metadata.
        reset_to(env, dict(
            ep_meta=json.dumps(deepcopy(record["ep_meta"])),
            model=record["model_xml"], states=np.asarray(record["initial_state"]),
        ))
        return env
    except BaseException:
        env.close()
        raise
