"""Official target50 registry, validated against the installed RoboCasa classes."""

from dataclasses import dataclass
import inspect
import re

import robocasa  # registers all kitchen environments with robosuite
from robocasa.utils.dataset_registry import TARGET_TASKS
from robocasa.utils.dataset_registry_utils import get_task_horizon
from robosuite.environments.base import REGISTERED_ENVS, MujocoEnv

GROUP_COUNTS = {"atomic_seen": 18, "composite_seen": 16, "composite_unseen": 16}


@dataclass(frozen=True)
class Task:
    id: str
    env_name: str
    group: str
    horizon: int


def snake_case(name: str) -> str:
    name = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()


def load_tasks() -> tuple[Task, ...]:
    """Use upstream names and horizons; broken or changed registries fail loudly."""
    tasks = []
    for group, count in GROUP_COUNTS.items():
        names = TARGET_TASKS[group]
        if len(names) != count:
            raise RuntimeError(f"RoboCasa target50 {group}: expected {count}, got {len(names)}")
        for name in names:
            cls = getattr(robocasa, name, None)
            if not inspect.isclass(cls) or not issubclass(cls, MujocoEnv):
                raise RuntimeError(f"RoboCasa task is not an importable environment class: {name}")
            if REGISTERED_ENVS.get(name) is not cls:
                raise RuntimeError(f"RoboCasa task is not registered with robosuite: {name}")
            horizon = get_task_horizon(name)
            if not isinstance(horizon, int) or horizon <= 0:
                raise RuntimeError(f"Invalid RoboCasa horizon for {name}: {horizon!r}")
            tasks.append(Task(snake_case(name), name, group, horizon))
    if len({task.id for task in tasks}) != 50 or len({task.env_name for task in tasks}) != 50:
        raise RuntimeError("RoboCasa target50 contains duplicate tasks or snake_case ids")
    return tuple(tasks)


TASKS = load_tasks()
TASKS_BY_ID = {task.id: task for task in TASKS}
TASKS_BY_ENV = {task.env_name: task for task in TASKS}
TASKS_BY_GROUP = {group: tuple(task for task in TASKS if task.group == group) for group in GROUP_COUNTS}
