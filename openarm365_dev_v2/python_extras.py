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


# ---- 11-27 (owner: "可以 按这个做"): python_full, ordinary Python as in Code as Policies, isolation as in HexaShell ----
# The process sandbox (bubblewrap, rlimits, the simulator in another process) is the boundary; these source rules
# only keep the obvious escapes out: no other modules, no files or C libraries through numpy, no eval/exec/getattr/
# open/globals (FORBIDDEN_NAMES), no names or attributes starting with _, no classes.
FULL_MODULES = ('math', 'numpy', 'json')
DENIED_ATTRS = frozenset({
    'ctypeslib', 'lib', 'core', 'compat', 'testing', 'f2py', 'distutils', 'DataSource', 'memmap',
    'load', 'save', 'savez', 'savez_compressed', 'savetxt', 'loadtxt', 'genfromtxt', 'fromfile',
    'tofile', 'fromregex', 'dump', 'show_config', 'get_include'})


def full_enabled(config):
    from benchmarks.attention_harness.dev_capability_switches import enabled as on
    return on(config, 'python_full')


def full_import_ok(node):
    """`import math`, `import numpy as np`, `import json` (an alias may not start with _)."""
    return all(a.name in FULL_MODULES and not (a.asname or '').startswith('_') for a in node.names)


def full_importfrom_ok(node):
    if node.module not in FULL_MODULES or node.level:return False
    if any(a.name == '*' or a.name.startswith('_') or (a.asname or '').startswith('_') or a.name in DENIED_ATTRS
           for a in node.names):
        raise _error('import public names only, no *, and not ' + ', '.join(sorted(DENIED_ATTRS & {a.name for a in node.names})))
    return True


def full_attribute_ok(node):
    if node.attr in DENIED_ATTRS:raise _error('forbidden attribute ' + node.attr + ' (files and C libraries stay closed)')
