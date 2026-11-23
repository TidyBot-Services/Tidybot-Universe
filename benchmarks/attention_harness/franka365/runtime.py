"""Small runtime entry points for embodiment-aware Dev adapters."""
from .agent_sandbox import execute_agent_policy as execute_policy


def runner_class():
    from .runner import FrankaRunnerV2
    return FrankaRunnerV2


def owner_class():
    from .owner import FrankaOwner
    return FrankaOwner
