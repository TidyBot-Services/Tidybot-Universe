"""Reuse the Dev policy AST boundary with the single-arm capability table."""
import ast
from openarm365_dev.policy_validation import Validator as BaseValidator
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
from .sdk import operations as sdk_operations


def operations(config=None):
    # 11-25: switched-on motion tools (dev_capabilities) extend the frozen table.
    return {group: set(ops) for group, ops in sdk_operations(config).items()}


class Validator(BaseValidator):
    def __init__(self, config=None):
        self.operations = operations(config)

    def visit_Call(self, node):
        # Result helpers are pure local methods, never additional SDK RPCs.
        if (isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                and node.func.value.id in self.operations
                and node.func.attr not in self.operations[node.func.value.id]):
            raise GeneratedPolicyError('forbidden SDK method')
        super().visit_Call(node)


def validate_generated_policy(code, *, config=None, manifest=None):
    if len(code.encode()) > 20000:
        raise GeneratedPolicyError('policy exceeds source size limit')
    tree = ast.parse(code)
    Validator(config).visit(tree)
    if not any(isinstance(node, ast.ImportFrom) for node in tree.body):
        raise GeneratedPolicyError('SDK import required')
