"""What a Dev policy source may use, written from the validator's own tables (11-25, owner).

Two jobs, one source of truth:
- `rules_text(config)`: the "Policy source rules" section appended to docs/tools.md (Franka and OpenArm, agent-policy-v2);
- `explain(message, state, config)`: names the offending line and the allowed alternative when a run/submit is rejected.
Nothing here changes what is accepted: the validators (openarm365_dev_v2.policy_validation, dev_agent_bundle) decide.
tests/test_source_rules_docs.py pins this text to the validator's behaviour, so the two cannot drift.
"""
import ast
from functools import lru_cache
from pathlib import Path

DICT_METHODS = ('get', 'keys', 'items', 'values')  # openarm365_dev.policy_validation.Validator.visit_Call
WORKER = Path(__file__).resolve().parents[2] / 'openarm365_dev_v2' / 'agent_policy_worker.py'
# Common calls Dev reached for in live runs (11-10..11-24); all are rejected by name.
BLOCKED_EXAMPLES = ('list.append', 'list.extend', 'list.pop', 'list.sort', 'str.join', 'str.format', 'str.split',
                    'str.lower', 'copy.copy', 'math.sqrt', 'numpy array .sum/.tolist')
ALTERNATIVES = {
    'append': 'xs = xs + [v]', 'extend': 'xs = xs + more', 'insert': 'xs = xs[:i] + [v] + xs[i:]',
    'pop': 'v = xs[-1]; xs = xs[:-1]', 'sort': 'xs = sorted(xs)', 'reverse': 'xs = xs[::-1]', 'copy': 'list(xs) or dict(d)',
    'update': 'd = dict(d, key=value) or d[key] = value', 'setdefault': 'd.get(key, default)',
    'join': 'a + ", " + b or an f-string', 'format': 'an f-string', 'split': 'keep values as lists, not strings',
    'sqrt': 'x ** 0.5', 'sum': 'sum(...) (builtin)', 'tolist': 'list(...)', 'lower': 'compare exact strings',
}


UNKNOWN_ALTERNATIVES = {
    'isinstance': 'a direct test of the value (x is None, len(xs) > 0); there are no type checks',
    'map': 'a list comprehension [f(x) for x in xs]', 'filter': '[x for x in xs if cond]',
    'reversed': 'xs[::-1]', 'ValueError': 'Exception or RuntimeError', 'KeyError': 'Exception or d.get(key)',
    'IndexError': 'Exception', 'TypeError': 'Exception', 'math': 'arithmetic and x ** 0.5',
}


def _unknown(tree, cache={}):
    from openarm365_dev_v2.agent_policy import unknown_names
    key = id(tree)
    if key not in cache:cache.clear();cache[key] = (tree, set(unknown_names(tree)))
    return cache[key][1]


def operations(config):
    from openarm365_dev_v2.policy_validation import operations as table
    return table(config)


def result_helpers(config):
    from openarm365_dev_v2.policy_validation import RESULT_HELPERS
    return sorted(RESULT_HELPERS) if 'yolo' in operations(config) else []


def extras(config):
    from openarm365_dev_v2.python_extras import enabled
    return enabled(config)


# With python_extras ON (item 8) the same examples would be allowed, so other rejected calls are named.
BLOCKED_EXAMPLES_EXTRAS = ('list.sort', 'list.insert', 'list.remove', 'dict.update', 'str.count', 'str.title',
                           'copy.copy', 'numpy array .sum/.tolist')


def allowed_methods(config):
    """Every name accepted after a dot in obj.name(...): the validator checks the method name only.
    With python_extras, '...'.format(...) on a plain string literal and math.<name>(...) are also accepted."""
    from openarm365_dev_v2.python_extras import EXTRA_METHODS
    return set().union(*operations(config).values(), DICT_METHODS, result_helpers(config),
                       EXTRA_METHODS if extras(config) else ())


@lru_cache(maxsize=2)
def _runtime_builtins(variable='builtins'):
    """Builtins the agent policy process provides (agent_policy_worker.py `builtins = {...}`; with python_full also
    `full_builtins = {...}`), without __import__."""
    tree = ast.parse(WORKER.read_text())
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == variable for t in node.targets)
                and isinstance(node.value, ast.Dict)):
            return tuple(sorted(k.value for k in node.value.keys if isinstance(k, ast.Constant) and not k.value.startswith('__')))
    raise ValueError('agent policy builtins not found')


def runtime_builtins(config=None):
    from openarm365_dev_v2.python_extras import full_enabled
    names = set(_runtime_builtins())
    if config is not None and full_enabled(config):names |= set(_runtime_builtins('full_builtins'))
    return sorted(names)


def forbidden_calls():
    from benchmarks.attention_harness.robocasa_native.policy_sandbox import FORBIDDEN_NAMES
    return sorted(n for n in FORBIDDEN_NAMES if not n.startswith('__'))


def sdk_import(config):
    return 'from robot_sdk import ' + ', '.join(operations(config))


def full(config):
    from openarm365_dev_v2.python_extras import full_enabled
    return full_enabled(config)


def _imports_text(config):
    if full(config):
        return f"""Imports: `{sdk_import(config)}` (any subset, at the top level, without `as`); also `import math`,
  `import numpy as np`, `import json` and `from math|numpy|json import name` (aliases allowed). No other module exists.
  The entry file needs a top-level `from robot_sdk import` line (SDK_import_required)."""
    if extras(config):
        return f"""Imports: `{sdk_import(config)}` (any subset), at the top level, without `as`; also `import math` and
  `from math import sqrt, atan2, pi` (public math names, no `as`). No other module exists: `import numpy` is
  rejected (plain imports forbidden) and `from json import loads` is rejected (unsupported_local_import).
  The entry file needs a top-level `from robot_sdk import` line (SDK_import_required).
  From your own helper modules see "Several files" below."""
    return f"""Imports: only `{sdk_import(config)}` (any subset), at the top level, without `as`.
  No other module exists: `import math` is rejected (plain imports forbidden) and `from math import sqrt`
  is rejected (unsupported_local_import). The entry file needs a top-level `from robot_sdk import` line
  (SDK_import_required). From your own helper modules see "Several files" below."""


def _methods_text(config):
    from openarm365_dev_v2.python_extras import EXTRA_METHODS, DENIED_ATTRS
    if full(config):
        return (f"""  Everything else: ordinary Python method calls on your own values and on math / numpy / json (list.append, str.split,
  np.array(...).tolist(), np.linalg.norm, json.dumps, ...). SDK groups still take only the calls listed above.
  Rejected: attributes or names starting with _, and these file / C-library names: {', '.join(sorted(DENIED_ATTRS))}.""")
    if extras(config):
        lists = ', '.join(m for m in sorted(EXTRA_METHODS) if m in ('append', 'extend', 'pop', 'index'))
        strs = ', '.join(m for m in sorted(EXTRA_METHODS) if m not in ('append', 'extend', 'pop', 'index'))
        return (f"""  list methods - {lists}.
  str methods - {strs}; and '...'.format(...) on a string literal with plain fields ({{}}, {{0}}, {{name}}, {{:.3f}}).
  math functions - math.<name>(...) for any public math name (sqrt, atan2, cos, sin, hypot, radians, ...).
  Every other method call is rejected (forbidden method), e.g. {', '.join(BLOCKED_EXAMPLES_EXTRAS)}.
  Instead: xs = sorted(xs) (sort); xs = xs[:i] + [v] + xs[i:] (insert); d[key] = value (update).""")
    return (f"""  Every other method call is rejected (forbidden method), e.g. {', '.join(BLOCKED_EXAMPLES)}.
  Instead: xs = xs + [v] (append); sorted(xs); f-strings or + for text; x ** 0.5 (square root).""")


def rules_text(config):
    ops = operations(config)
    sdk = '; '.join(f"{group}: " + ', '.join(sorted(names)) for group, names in ops.items())
    helpers = result_helpers(config)
    return f"""
## Policy source rules (checked before dispatch: a rejected practice run costs nothing, an invalid submit uses a version)
{_imports_text(config)}
Method calls `obj.name(...)` {'on SDK groups take only these names' if full(config) else 'are allowed only for these names (checked by name, not by object type)'}:
  SDK calls - {sdk}.
  dict methods - {', '.join(DICT_METHODS)}.{chr(10) + '  yolo result helpers - ' + ', '.join(helpers) + '.' if helpers else ''}
{_methods_text(config)}
Builtins available at run time: {', '.join(runtime_builtins(config))}; also `context` and `stderr`.
  Any other name that your code does not define itself ({'eval, getattr, type, object, ...' if full(config) else 'isinstance, map, reversed, ValueError, ...'}) is rejected
  before dispatch (unknown name); the policy process has no other builtins.
  Rejected before dispatch: bare calls to {', '.join(forbidden_calls())} (gripper.open() is an SDK call and fine);
  class definitions; names starting with __;
  attributes starting with _; global and nonlocal statements.
Top-level assignments (every file, even a single main.py) bind plain names only: `x = ...` (simple_globals_required).
  Not at top level: `a, b = ...`, `q[0] = ...`, `obj.attr = ...`. Inside a function they are fine:
  put the script body in `def main():` and call `main()` on the last line.
Several files: work/submission.json {{"entry":"main.py","modules":["helpers.py"]}}. A helper module holds only def,
  literal constants and `from robot_sdk import`{' (and math / numpy / json imports)' if full(config) else ' (and math imports)' if extras(config) else ''}; import from it with a top-level `from helpers import name`
  (no alias, no relative import). With more than one file, top-level for/while/if/try/with/+=/del are rejected
  (top_level_control_flow_unsupported_in_bundle): move that code into a function.
Size: each source and the flattened bundle at most 131072 bytes.
"""


# ---- rejection messages ----

def _where(line, state):
    """file:line for a line of the flattened script (state['mapping']) or of one file (state['file'])."""
    mapping = state.get('mapping')
    if mapping is not None:
        row = mapping[line - 1] if 0 < line <= len(mapping) else {}
        return f"{row.get('file')}:{row.get('line')}" if row.get('line') else f'line {line}'
    return f"{state.get('file', 'main.py')}:{line}"


def _snippet(node, source=None):
    """The Dev's own text for the node (first line), else its unparsed form."""
    try:text = (source and ast.get_source_segment(source, node)) or ast.unparse(node)
    except Exception:return ''
    text = text.splitlines()[0] if text else ''
    text = ' '.join(text.split())
    return text if len(text) <= 60 else text[:57] + '...'


def _first(trees, test):
    """The earliest matching node (the validator walks the file in source order)."""
    hits = [(name, node) for name, tree in trees for node in ast.walk(tree) if hasattr(node, 'lineno') and test(node, tree)]
    return min(hits, key=lambda h: (h[1].lineno, h[1].col_offset)) if hits else (None, None)


def explain(message, state, config):
    """One sentence naming what was rejected, where, and what is allowed instead. '' when nothing is found."""
    code = message.removeprefix('invalid_policy:')
    if 'script' in state:
        try:trees = [(None, ast.parse(state['script']))]
        except SyntaxError:return ''
        texts = {None: state['script']}
        where = lambda node, name: _where(node.lineno, state)
    else:
        trees = list(state.get('trees', {}).items())
        texts = state.get('texts', {})
        where = lambda node, name: _where(node.lineno, dict(file=name))
    allowed = allowed_methods(config)
    found = {
        'forbidden method': lambda n, t: isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr not in allowed,
        'plain imports forbidden': lambda n, t: isinstance(n, ast.Import) and not (extras(config) and all(
            a.name == 'math' and a.asname is None for a in n.names)),
        'only RoboCasa365 SDK imports allowed': lambda n, t: isinstance(n, ast.ImportFrom) and n.module != 'math' and (n.module != 'robot_sdk' or n.level or any(
            a.name not in operations(config) or a.asname for a in n.names)),
        'only public math names may be imported, without as': lambda n, t: isinstance(n, ast.ImportFrom) and n.module == 'math',
        'forbidden math function': lambda n, t: isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(
            n.func.value, ast.Name) and n.func.value.id == 'math',
        'format needs a plain string literal': lambda n, t: isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'format',
        'forbidden call': lambda n, t: isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in forbidden_calls() + ['__import__'],
        'class definitions forbidden': lambda n, t: isinstance(n, ast.ClassDef),
        'private attributes forbidden': lambda n, t: isinstance(n, ast.Attribute) and n.attr.startswith('_'),
        'dunder names forbidden': lambda n, t: isinstance(n, ast.Name) and n.id.startswith('__'),
        'simple_globals_required': lambda n, t: n in t.body and isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
            not isinstance(x, ast.Name) for x in (n.targets if isinstance(n, ast.Assign) else [n.target])),
        'unsupported_local_import': lambda n, t: isinstance(n, ast.ImportFrom) and n.module != 'robot_sdk' and (
            n not in t.body or n.level or (n.module or '') + '.py' not in state.get('trees', {})),
        'top_level_control_flow_unsupported_in_bundle': lambda n, t: n in t.body and isinstance(
            n, (ast.For, ast.While, ast.If, ast.Try, ast.With, ast.AugAssign, ast.Delete)),
        'shared_namespace_mutation': lambda n, t: isinstance(n, (ast.Global, ast.Nonlocal)),
        'unknown name': lambda n, t: n in _unknown(t),
    }
    if code == 'SDK_import_required':
        return f'the entry file has no top-level robot_sdk import; add `{sdk_import(config)}` (or a subset) at the top'
    test = found.get(code)
    if test is None:return ''
    name, node = _first(trees, test)
    if node is None:return ''
    at = where(node, name)
    snip = lambda n: _snippet(n, texts.get(name))
    if code == 'forbidden method':
        method = node.func.attr
        hint = f'; instead use {ALTERNATIVES[method]}' if method in ALTERNATIVES else ''
        return (f'forbidden method .{method}() in `{snip(node.func)}(...)` at {at}{hint}; allowed method calls: '
                f'the SDK calls listed under "Policy source rules" in tools.md, dict.{", dict.".join(DICT_METHODS)}'
                + (', and yolo result helpers' if result_helpers(config) else '')
                + ('; also the list/str methods and math functions listed there' if extras(config) else ''))
    if code == 'plain imports forbidden':
        if extras(config):
            return (f'`{snip(node)}` at {at}: only `{sdk_import(config)}` and `import math` are allowed; there is no '
                    'numpy or other module')
        return (f'`{snip(node)}` at {at}: only `{sdk_import(config)}` is allowed; there is no math, numpy or other '
                'module (use arithmetic, ** 0.5 and the builtins listed in tools.md)')
    if code == 'only RoboCasa365 SDK imports allowed':
        return f'`{snip(node)}` at {at}: import only these names, without `as`: {sdk_import(config)}'
    if code == 'forbidden call':
        return f'`{snip(node)}` at {at}: {node.func.id}() is not allowed in a policy'
    if code == 'unsupported_local_import':
        return (f'`{snip(node)}` at {at}: `from X import` works only for robot_sdk'
                + (', math' if extras(config) else '') + ' and for your own modules listed in '
                'submission.json, at the top level of a file; no other module ('
                + ('numpy, json' if extras(config) else 'math, numpy, json') + ', ...) exists')
    if code == 'simple_globals_required':
        return (f'`{snip(node)}` at {at}: a top-level assignment must bind plain names (x = ...); '
                'unpack, index or set attributes inside a function, e.g. def main(): ... then main()')
    if code == 'top_level_control_flow_unsupported_in_bundle':
        return (f'`{snip(node).split(":")[0]}` at {at}: with several files, top-level for, while, if, try, with, += and del are '
                'not allowed; move this code into a function and call it')
    if code == 'unknown name':
        return (f'`{node.id}` at {at} is not defined: the policy process has no builtin `{node.id}` and your code does not '
                f'define it; builtins available: {", ".join(runtime_builtins())}'
                + (f'; instead use {UNKNOWN_ALTERNATIVES[node.id]}' if node.id in UNKNOWN_ALTERNATIVES else ''))
    if code == 'only public math names may be imported, without as':
        return f'`{snip(node)}` at {at}: import public math names only (sqrt, atan2, pi, ...), without `as`'
    if code == 'forbidden math function':
        return f'`{snip(node)}` at {at}: math.{node.func.attr} is not a public math function'
    if code == 'format needs a plain string literal':
        return (f'`{snip(node)}` at {at}: .format() works only on a string literal with plain fields '
                "('{} at {:.2f}'.format(a, b)); no {0.attr} or {0[i]} lookups; or use an f-string")
    if code == 'shared_namespace_mutation':
        return f'`{snip(node)}` at {at}: global and nonlocal are not allowed; return values from functions instead'
    return f'`{snip(node)}` at {at}'
