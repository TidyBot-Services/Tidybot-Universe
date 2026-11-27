"""Agent single-file policy validation; frozen old validator is untouched."""
import ast
from .policy_validation import Validator
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError

# Names the policy process provides besides its builtins (agent_policy_worker.py `namespace`).
RUNTIME_GLOBALS = frozenset({'context', 'stderr'})


def bound_names(tree):
    """Every name the source itself binds anywhere (assignment, def, argument, import, loop, except, with, ...)."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):names.add(node.name)
        elif isinstance(node, ast.arg):names.add(node.arg)
        elif isinstance(node, ast.alias):names.add((node.asname or node.name).split('.')[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:names.add(node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:names.add(node.rest)
    return names


def unknown_names(tree, config=None):
    """Loaded names that neither the source binds nor the policy runtime provides, in source order.
    Scope-insensitive on purpose: it never rejects code that could run, it only catches names the runtime lacks."""
    from benchmarks.attention_harness.dev_agent_source_rules import runtime_builtins
    known = bound_names(tree) | set(runtime_builtins(config)) | RUNTIME_GLOBALS
    hits = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in known]
    return sorted(hits, key=lambda n: (n.lineno, n.col_offset))


def validate_source(code, *, config=None):
    if len(code.encode()) > 128 * 1024: raise ValueError('source_oversize')
    tree = ast.parse(code)
    Validator(config).visit(tree)
    if not any(isinstance(n, ast.ImportFrom) for n in tree.body):
        raise ValueError('SDK_import_required')
    # 11-25 (owner): a name the runtime lacks (isinstance, map, ValueError, ...) used to pass here and then
    # fail the execution with NameError; reject it before dispatch instead.
    if unknown_names(tree, config):raise GeneratedPolicyError('unknown name')
