"""Item 8 (owner 11-25): the `python_extras` Dev capability loosens the policy method allowlist.

When a run's config has dev_capabilities.python_extras ON, a policy may also use:
- `import math` and `from math import name, ...` (no alias), and math.<public name>(...);
- list methods append, extend, pop, index; str methods lower, upper, strip, split, startswith, endswith,
  replace, join; and '...'.format(...) on a string literal whose fields are plain ({}, {0}, {name}, with specs).
The security bans stay: no other module, filesystem, network, names or attributes starting with _, classes,
global/nonlocal, eval/exec/open/getattr/... . The validator checks method names, not object types, so these
names are allowed on any object, exactly like the existing dict.get/keys/items/values.
"""
import ast
import math
import string

EXTRA_METHODS = frozenset({'append', 'extend', 'pop', 'index',
                           'lower', 'upper', 'strip', 'split', 'startswith', 'endswith', 'replace', 'join'})
MATH_NAMES = frozenset(n for n in dir(math) if not n.startswith('_'))
MODULES = ('math',)


def enabled(config):
    from benchmarks.attention_harness.dev_capability_switches import enabled as on
    return on(config, 'python_extras')


def _error(text):
    from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
    return GeneratedPolicyError(text)


def import_ok(node, extras):
    """`import math` (no alias)."""
    return bool(extras) and all(a.name == 'math' and a.asname is None for a in node.names)


def importfrom_ok(node, extras):
    """`from math import sqrt, pi` (no alias, public names only)."""
    if not extras or node.module != 'math' or node.level:return False
    if any(a.asname or a.name == '*' or a.name not in MATH_NAMES for a in node.names):
        raise _error('only public math names may be imported, without as')
    return True


def _safe_format(text):
    """Fields may be empty, a position or a plain name; no attribute or index lookups, also in nested specs."""
    try:parts = list(string.Formatter().parse(text))
    except ValueError:return False
    for _, field, spec, _ in parts:
        if field is None:continue
        if field and not (field.isdigit() or field.isidentifier()):return False
        if field.startswith('_') or (spec and not _safe_format(spec)):return False
    return True


def call_ok(node, extras):
    """True when obj.name(...) is allowed only because of python_extras; raises on a forbidden math/format use."""
    if not extras or not isinstance(node.func, ast.Attribute):return False
    func = node.func
    if isinstance(func.value, ast.Name) and func.value.id == 'math':
        if func.attr not in MATH_NAMES:raise _error('forbidden math function')
        return True
    if func.attr == 'format':
        if not (isinstance(func.value, ast.Constant) and isinstance(func.value.value, str) and _safe_format(func.value.value)):
            raise _error('format needs a plain string literal')
        return True
    return func.attr in EXTRA_METHODS
