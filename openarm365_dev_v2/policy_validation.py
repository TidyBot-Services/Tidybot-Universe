"""V2-only YOLO capability surface; v1 validator remains frozen."""
import ast
from openarm365_dev.policy_validation import Validator as LegacyValidator, OPERATIONS as LEGACY
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError

OPERATIONS = {**LEGACY, 'sensors': {'get_observation'},
              'yolo': {'segment_camera_3d', 'segment_camera', 'to_world'}}
# Pure local helpers on yolo results; callable whenever yolo is importable (docs read this table).
RESULT_HELPERS = frozenset({'get_by_class', 'get_closest', 'get_masks', 'get_mask_for', 'get_combined_mask'})


def operations(config=None):
    if (config or {}).get('embodiment')=='franka':
        # 11-25: the run's switched-on motion tools extend the frozen table (franka365.sdk.operations).
        from benchmarks.attention_harness.franka365.sdk import operations as franka_operations
        return franka_operations(config)
    from curobo_v2.fixture_interaction import config_enabled
    if not config_enabled(config): return OPERATIONS
    return {**OPERATIONS, 'sensors': OPERATIONS['sensors'] | {'find_fixtures'},
            **{g: OPERATIONS[g] | {'move_to'} for g in ('left_gripper', 'right_gripper')}}


def full_call_ok(node, operations):
    """python_full: any call except the forbidden names and SDK methods the run does not declare."""
    from benchmarks.attention_harness.robocasa_native.policy_sandbox import FORBIDDEN_NAMES
    func = node.func
    if isinstance(func, ast.Name) and func.id in FORBIDDEN_NAMES:raise GeneratedPolicyError('forbidden call')
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in operations:
        return func.attr in operations[func.value.id]  # an undeclared SDK method falls through to "forbidden method"
    return True


class Validator(LegacyValidator):
    def __init__(self, config=None):
        from .python_extras import enabled
        self.operations = operations(config)
        self.extras = enabled(config)  # item 8: math and common list/str methods, only when switched on
        from .python_extras import full_enabled
        self.full = full_enabled(config)  # 11-27: ordinary Python (python_full)

    def visit_Import(self, node):
        from .python_extras import import_ok, full_import_ok
        if self.full and full_import_ok(node):return
        if not import_ok(node, self.extras):super().visit_Import(node)

    def visit_Attribute(self, node):
        if self.full:
            from .python_extras import full_attribute_ok
            full_attribute_ok(node)
        super().visit_Attribute(node)

    def visit_ImportFrom(self, node):
        from .python_extras import importfrom_ok, full_importfrom_ok
        if self.full and full_importfrom_ok(node):return
        if importfrom_ok(node, self.extras):return
        if node.module != 'robot_sdk' or node.level != 0 or any(
                a.name not in self.operations or a.asname for a in node.names):
            raise GeneratedPolicyError('only RoboCasa365 SDK imports allowed')

    def visit_Call(self, node):
        from .python_extras import call_ok
        if self.full and full_call_ok(node, self.operations):
            self.generic_visit(node)
        elif call_ok(node, self.extras):
            self.generic_visit(node)
        elif 'yolo' in self.operations and isinstance(node.func, ast.Attribute) and node.func.attr in RESULT_HELPERS:
            # These pure result helpers do not grant additional RPC operations.
            self.generic_visit(node)
        else:
            super().visit_Call(node)


def validate_generated_policy(code, *, config=None, manifest=None):
    if (config or {}).get('embodiment')=='franka':
        from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy as validate_franka_policy
        return validate_franka_policy(code,config=config,manifest=manifest)
    from .source_policy import source_limit
    limit = 20000 if config is None else source_limit(config, manifest)
    if len(code.encode()) > limit: raise GeneratedPolicyError('policy exceeds source size limit')
    tree = ast.parse(code); Validator(config).visit(tree)
    if not any(isinstance(n, ast.ImportFrom) for n in tree.body): raise GeneratedPolicyError('SDK import required')
