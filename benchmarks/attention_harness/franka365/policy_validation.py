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
        from openarm365_dev_v2.python_extras import enabled
        self.operations = operations(config)
        self.extras = enabled(config)  # item 8: math and common list/str methods, only when switched on
        from openarm365_dev_v2.python_extras import full_enabled
        self.full = full_enabled(config)  # 11-27: ordinary Python (python_full)

    def visit_Import(self, node):
        from openarm365_dev_v2.python_extras import import_ok, full_import_ok
        if self.full and full_import_ok(node):return
        if not import_ok(node, self.extras):super().visit_Import(node)

    def visit_ImportFrom(self, node):
        from openarm365_dev_v2.python_extras import importfrom_ok, full_importfrom_ok
        if self.full and full_importfrom_ok(node):return
        if not importfrom_ok(node, self.extras):super().visit_ImportFrom(node)

    def visit_Attribute(self, node):
        if self.full:
            from openarm365_dev_v2.python_extras import full_attribute_ok
            full_attribute_ok(node)
        super().visit_Attribute(node)

    def visit_Call(self, node):
        from openarm365_dev_v2.python_extras import call_ok
        from openarm365_dev_v2.policy_validation import full_call_ok
        if self.full and full_call_ok(node, self.operations):
            self.generic_visit(node)
            return
        if call_ok(node, self.extras):
            self.generic_visit(node)
            return
        # Result helpers are pure local methods, never additional SDK RPCs.
        if (isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                and node.func.value.id in self.operations
                and node.func.attr not in self.operations[node.func.value.id]):
            raise GeneratedPolicyError('forbidden SDK method')
        super().visit_Call(node)


def validate_generated_policy(code, *, config=None, manifest=None):
    # 11-27 (owner, item 1): the limit Dev is told (docs: 131072 bytes for agent runs) and OpenArm uses. Franka had
    # 20000 written in, so 20-27 KB programs passed submission and were refused at execution (58 practices, 11-26).
    from openarm365_dev_v2.source_policy import source_limit
    limit = 20000 if config is None else source_limit(config, manifest)
    if len(code.encode()) > limit:
        raise GeneratedPolicyError('policy exceeds source size limit')
    tree = ast.parse(code)
    Validator(config).visit(tree)
    if not any(isinstance(node, ast.ImportFrom) for node in tree.body):
        raise GeneratedPolicyError('SDK import required')
