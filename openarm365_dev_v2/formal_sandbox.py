"""Formal policies use the same YOLO transport and retain formal source bounds."""
from .policy_validation import validate_generated_policy
from .agent_sandbox import execute_agent_policy


def execute_formal_policy(*, source_config=None, **kwargs):
    validate_generated_policy(kwargs['code'], config=source_config)
    return execute_agent_policy(source_config=source_config, file_limit_bytes=1024*1024, **kwargs)
