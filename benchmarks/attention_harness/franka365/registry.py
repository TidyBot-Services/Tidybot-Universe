"""Static official target50 catalog. Importing this module never loads the simulator."""
from dataclasses import dataclass
import json
from pathlib import Path

GROUP_COUNTS = {"atomic_seen": 18, "composite_seen": 16, "composite_unseen": 16}

@dataclass(frozen=True)
class Task:
    id: str
    env_name: str
    group: str
    horizon: int

TASKS = tuple(Task(**row) for row in json.loads(Path(__file__).with_name('tasks.json').read_text()))
if (len(TASKS) != 50 or len({t.id for t in TASKS}) != 50
        or len({t.env_name for t in TASKS}) != 50
        or any(sum(t.group == g for t in TASKS) != n for g, n in GROUP_COUNTS.items())
        or any(type(t.horizon) is not int or t.horizon <= 0 for t in TASKS)):
    raise ValueError('Invalid official Franka target50 snapshot')
TASKS_BY_ID = {t.id: t for t in TASKS}
TASKS_BY_ENV = {t.env_name: t for t in TASKS}
TASKS_BY_GROUP = {g: tuple(t for t in TASKS if t.group == g) for g in GROUP_COUNTS}

def get_task(task_id):
    try:
        return TASKS_BY_ID[task_id]
    except (KeyError, TypeError):
        raise ValueError('unregistered official Franka task') from None

def options():
    from dataclasses import asdict
    return dict(tasks=[asdict(t) for t in TASKS], scene_count=3, seed=7,
                robot='PandaOmron', execution_arm='single')
