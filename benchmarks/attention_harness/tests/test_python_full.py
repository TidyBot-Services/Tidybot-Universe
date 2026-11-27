"""11-27 (owner: "可以 按这个做"): python_full = ordinary Python in policies (as in Code as Policies) while the process
sandbox stays the boundary (as in HexaShell): common builtins, import math / numpy / json; still no eval/exec/getattr/
open/globals, no _names, no classes, no numpy file or C-library entry points. Runs created without the switch keep
the 25-builtin rules. The last tests run the program in the real bubblewrap sandbox (no simulator)."""
import time

import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
from openarm365_dev_v2.agent_policy import validate_source
from benchmarks.attention_harness.franka365.policy_validation import validate_generated_policy

FULL = dict(embodiment='franka', dev_mode='agent', budget_tier='dev', runner_boundary='dev_loop',
            dev_capabilities=caps.default('franka'))
OLD = dict(FULL, dev_capabilities={k: v for k, v in caps.default('franka').items() if k != 'python_full'})
HEAD = 'from robot_sdk import sensors, arm, gripper, base, yolo\n'
GOOD = HEAD + '''import math
import json
import numpy as np
from numpy import linalg
def main():
    pose = sensors.get_eef_pose()
    p = np.array(pose["position"]) if isinstance(pose, dict) else np.zeros(3)
    d = float(linalg.norm(p - np.array([1.0, 2.0, 3.0])))
    names = sorted(set(map(str, filter(lambda x: x > 0, [3, 1, 2]))))
    text = json.dumps({"d": round(d, 3), "names": names})
    try:
        int("x")
    except ValueError:
        pass
    print(text, math.hypot(3, 4), list(reversed([1, 2])), divmod(7, 2))
main()
'''


def check_both(code, config):
    validate_source(code, config=config)               # bundling (broker)
    validate_generated_policy(code, config=config)     # execution (Franka worker)


def test_ordinary_python_passes_with_the_switch():
    check_both(GOOD, FULL)


@pytest.mark.parametrize('bad', [
    'import os', 'import numpy.linalg', 'from numpy import load', 'from numpy import *', 'import numpy as _np',
    'x = __import__("os")', 'eval("1")', 'exec("1")', 'getattr(sensors, "x")', 'open("/etc/passwd")', 'globals()',
    'y = ().__class__', 'class A:\n    pass', 'import numpy as np\nnp.load("x")', 'import numpy as np\nnp.ctypeslib',
    'import numpy as np\nnp.lib.npyio', 'import json\njson.dump({}, 1)', 'arm.not_an_sdk_call()',
    'z = type(1)', 'o = object()'])
def test_escapes_stay_closed(bad):
    with pytest.raises((GeneratedPolicyError, ValueError)):
        check_both(HEAD + bad + '\n', FULL)


def test_runs_created_without_the_switch_keep_the_old_rules():
    with pytest.raises((GeneratedPolicyError, ValueError)):check_both(HEAD + 'import numpy as np\n', OLD)
    with pytest.raises((GeneratedPolicyError, ValueError)):check_both(HEAD + 'x = isinstance(1, int)\n', OLD)


def test_switch_is_franka_default_on_and_recorded():
    assert caps.default('franka')['python_full'] is True and 'python_full' not in caps.default('openarm')
    assert 'python_full' in caps.ADDED_LATER


def test_docs_list_exactly_what_runs():
    from benchmarks.attention_harness.dev_agent_source_rules import rules_text, runtime_builtins
    text = rules_text(dict(FULL, arm_motion='long'))
    assert 'import numpy as np' in text and 'isinstance' in text and 'ctypeslib' in text
    assert set(runtime_builtins(FULL)) - set(runtime_builtins()) >= {'isinstance', 'map', 'filter', 'set', 'ValueError'}
    assert 'import numpy as np' not in rules_text(dict(OLD, arm_motion='long'))


class Group:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, op):
        def call(*a, **k):
            return dict(position=[1.0, 2.0, 3.5], quaternion_xyzw=[0, 0, 0, 1]) if op == 'get_eef_pose' else None
        return call


class Sdk:
    def __init__(self):
        for n in ('sensors', 'arm', 'gripper', 'base', 'yolo'):setattr(self, n, Group(n))


def run(code, config, tmp_path, unsafe):
    from benchmarks.attention_harness.franka365.agent_sandbox import execute_agent_policy
    try:result = execute_agent_policy(code=code, sdk=Sdk(), context={}, deadline=time.monotonic() + 60,
                                  stderr_path=tmp_path / 'stderr.txt', source_config=config, unsafe_test_transport=unsafe)
    except RuntimeError as exc:
        if 'without NumPy' in str(exc):pytest.skip('this host cannot start the bubblewrap policy sandbox: ' + str(exc)[:90])
        raise
    return result, (tmp_path / 'stderr.txt').read_text(), (tmp_path / 'policy-stdout.txt').read_text() if (tmp_path / 'policy-stdout.txt').exists() else ''


@pytest.mark.parametrize('unsafe', [True, False], ids=['test-transport', 'bubblewrap'])
def test_the_program_really_runs_with_numpy_and_isinstance(tmp_path, unsafe):
    result, err, out = run(GOOD, FULL, tmp_path, unsafe)
    assert result.status == 'completed', err
    assert '"d": 0.5' in out and '5.0' in out
