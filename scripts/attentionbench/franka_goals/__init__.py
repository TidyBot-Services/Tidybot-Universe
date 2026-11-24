"""Goal-state teleports for the 50 official Franka tasks; see core.py.

Tasks without an honest goal state are listed with their reason in unavailable.py.
"""
from . import atomic, composite_a, composite_b, composite_c, unavailable  # noqa: F401  (register goals)
from .core import GOALS, UNAVAILABLE, run_goal  # noqa: F401
from .steps import STEPS  # noqa: F401
