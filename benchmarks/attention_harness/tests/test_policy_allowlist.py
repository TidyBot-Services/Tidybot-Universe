"""Item 8 (owner 11-25): python_extras loosens the policy allowlist (math, common list/str methods) when switched
on, and only then; the security bans (filesystem, network, _ names, classes, global) stay."""
import ast
import builtins
import json
import math
import types

import pytest

from benchmarks.attention_harness import dev_agent_source_rules as rules
from benchmarks.attention_harness.dev_agent_bundle import bundle
from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy as franka_runtime_check
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
from benchmarks.attention_harness.tests.test_source_rules_docs import workspace
from benchmarks.attention_harness.tests.test_dev_agent_d1 import CONFIG
from benchmarks.attention_harness import dev_tasks
from openarm365_dev_v2.agent_policy import validate_source

ON = dict(dev_capabilities=dict(python_extras=True))
FRANKA_ON = dict(embodiment='franka', **ON)
FRANKA_OFF = dict(embodiment='franka')
OPENARM_ON = dict(ON)
SDK = rules.sdk_import(FRANKA_ON)
L = SDK + '\n'

GOOD = f'''{SDK}
import math
from math import atan2, pi
def main():
    xs = []
    xs.append(1)
    xs.extend([2, 3])
    last = xs.pop()
    where = xs.index(2)
    name = ' Drawer Handle '.strip().lower()
    loud = name.upper().replace('HANDLE', 'KNOB')
    parts = 'a,b'.split(',')
    joined = '-'.join(parts)
    ok = name.startswith('drawer') and name.endswith('handle')
    text = '{{}} at {{:.3f}} ({{n}})'.format(name, math.sqrt(2.0), n=len(xs))
    yaw = atan2(1.0, 0.0) + math.cos(pi) + math.hypot(3, 4)
    print(xs, last, where, loud, joined, ok, text, round(yaw, 3), min(xs), max(xs), sorted(xs), any(xs), all(xs))
    return yaw
main()
'''


def accepted(code, config):
    try:validate_source(code, config=config)
    except (GeneratedPolicyError, ValueError):return False
    return True


@pytest.mark.parametrize('config', [FRANKA_ON, OPENARM_ON], ids=['franka', 'openarm'])
def test_extras_are_accepted_only_when_switched_on(config):
    code = GOOD.replace(SDK, rules.sdk_import(config))
    assert accepted(code, config)
    off = {k: v for k, v in config.items() if k != 'dev_capabilities'}
    assert not accepted(code, off)
    assert not accepted(code, dict(config, dev_capabilities=dict(python_extras=False)))


def test_franka_execution_validator_agrees():
    franka_runtime_check(GOOD, config=FRANKA_ON)
    with pytest.raises(GeneratedPolicyError):franka_runtime_check(GOOD, config=FRANKA_OFF)


@pytest.mark.parametrize('bad', [
    'import os', 'import math as m', 'from math import sqrt as s', 'from math import *', 'import math, os',
    'from os import path', 'import numpy', 'x = math._fake(1)', 'import math\nx = math.nope(1)',
    "x = '{0.__class__}'.format(1)", "x = '{0[0]}'.format([1])", "x = '{:{0.real}}'.format(1)",
    'y = "a"\nx = y.format(1)', "x = open('f')", "x = getattr(1, 'real')", 'class A:\n    pass',
'x = (1).__class__', 'x = [].sort()', 'x = {}.update(a=1)', "x = 'a'.count('a')",
])
def test_security_bans_and_unlisted_methods_stay(bad):
    assert not accepted(f'{SDK}\n{bad}\n', FRANKA_ON)


def test_rejections_name_the_extras_rule(tmp_path):
    cfg = dict(CONFIG, embodiment='franka', **ON)

    def said(files):
        ws = workspace(tmp_path / str(len(list(tmp_path.iterdir()))), files)
        with pytest.raises(ValueError) as caught:bundle(ws.ws, 'work/main.py', config=cfg)
        return str(caught.value)
    assert 'only `' + SDK + '` and `import math` are allowed' in said({'main.py': L + 'import numpy\n'})
    assert '.format() works only on a string literal' in said({'main.py': L + "x = '{0.__class__}'.format(1)\n"})
    assert 'import public math names only' in said({'main.py': L + 'from math import sqrt as s\n'})
    assert said({'main.py': L + 'def f():\n    global g\n    g = 1\n'}).startswith('shared_namespace_mutation')
    text = said({'main.py': L + 'xs = []\nxs.sort()\n'})
    assert 'forbidden method .sort()' in text and 'list/str methods and math functions' in text


def run_bundled(script):
    """Execute validated policy source the way agent_policy_worker does: its builtins, its import hook."""
    from openarm365_dev_v2 import agent_policy_worker
    worker = ast.parse(open(agent_policy_worker.__file__).read())
    hook = next(n for n in ast.walk(worker) if isinstance(n, ast.FunctionDef) and n.name == 'safe_import')
    assert any(isinstance(c, ast.Constant) and c.value == 'math' for c in ast.walk(hook))  # the worker serves math
    fake_sdk = types.SimpleNamespace(**{g: types.SimpleNamespace() for g in ('sensors', 'arm', 'gripper', 'base', 'yolo')})
    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'robot_sdk' and level == 0:return fake_sdk
        if name == 'math' and level == 0:return math
        raise ImportError(name)
    names = {k: getattr(builtins, k) for k in rules.runtime_builtins()}
    namespace = {'__builtins__': {**names, '__import__': safe_import}, 'context': None, 'stderr': None}
    exec(compile(script, 'work/main.py', 'exec'), namespace, namespace)
    return namespace


def test_bundle_keeps_math_imports_and_the_policy_runs(tmp_path):
    cfg = dict(CONFIG, embodiment='franka', **ON)
    files = {'main.py': L + 'import math\nfrom helpers import angle\nfrom math import pi\ndef main():\n    return angle(pi)\nresult = main()\n',
             'helpers.py': 'import math\nfrom math import cos\ndef angle(x):\n    return round(cos(x) + math.sqrt(4.0), 6)\n',
             'submission.json': json.dumps(dict(entry='main.py', modules=['helpers.py']))}
    frozen = bundle(workspace(tmp_path / 'a', files).ws, 'work/main.py', config=cfg)
    assert 'import math' in frozen.script.decode() and 'from math import cos' in frozen.script.decode()
    assert run_bundled(frozen.script.decode())['result'] == 1.0
    assert run_bundled(GOOD) is not None
    with pytest.raises(ValueError):bundle(workspace(tmp_path / 'b', files).ws, 'work/main.py', config=dict(CONFIG, embodiment='franka'))


def test_sealed_sdk_text_and_tools_md_follow_the_switch():
    base = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long',
                sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION)
    on = dev_tasks.dev_sdk_prompt(dict(base, **ON))
    assert 'Also allowed: `import math`' in on and 'Also allowed' not in dev_tasks.dev_sdk_prompt(base)
    openarm = dict(sdk_call_limit=80, horizon=2400, attempt_wall_seconds=480, sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION)
    assert dev_tasks.OPENARM_METHODS_TEXT in dev_tasks.dev_sdk_prompt(openarm)
    assert dev_tasks.OPENARM_METHODS_TEXT_EXTRAS in dev_tasks.dev_sdk_prompt(dict(openarm, **ON))
    assert 'list methods - append, extend, index, pop.' in rules.rules_text(FRANKA_ON)
    assert 'list methods' not in rules.rules_text(FRANKA_OFF)
