import importlib.util
import os

import pytest

# Avoid writes to upstream checkouts during Numba import/compilation.
os.environ.setdefault("NUMBA_CACHE_DIR", "/tmp/franka365-numba")
os.environ.setdefault("MUJOCO_GL", "egl")


def pytest_collection_modifyitems(items):
    missing = [name for name in ("robocasa", "robosuite", "mujoco") if importlib.util.find_spec(name) is None]
    if missing:
        skip = pytest.mark.skip(reason="Simulation dependencies missing: " + ", ".join(missing))
        for item in items:
            if item.get_closest_marker("sim"):
                item.add_marker(skip)
