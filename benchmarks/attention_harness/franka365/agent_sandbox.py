"""Single-arm capabilities over the shared isolated policy transport."""
from openarm365_dev_v2.agent_sandbox import execute_agent_policy as _execute
from .policy_validation import operations, validate_generated_policy


def execute_agent_policy(**kwargs):
    return _execute(**kwargs, groups=operations(kwargs.get('source_config')),
                    validator=validate_generated_policy)
