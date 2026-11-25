"""11-25 (owner): the Dev's "Policy source rules" in docs/tools.md say exactly what the validator accepts, and a
rejection names the offending line and the allowed alternative. No rule changes: these tests pin docs == validator."""
import json

import pytest

from benchmarks.attention_harness import dev_agent_source_rules as rules
from benchmarks.attention_harness.dev_agent_bundle import bundle
from benchmarks.attention_harness.dev_agent_workspace import Workspace, atomic_write
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
from benchmarks.attention_harness.tests.test_dev_agent_d1 import CONFIG, broker, request
from openarm365_dev_v2.agent_policy import validate_source
from openarm365_dev_v2.policy_validation import RESULT_HELPERS

FRANKA = dict(embodiment='franka')
OPENARM = {}
FIXTURE = dict(execution_settings=dict(profile=__import__('curobo_v2.fixture_interaction', fromlist=['PROFILE']).PROFILE))
CONFIGS = [FRANKA, OPENARM, FIXTURE]
# item 8 (11-25): the same pins with the python_extras capability switched on.
EXTRAS = dict(dev_capabilities=dict(python_extras=True))
CONFIGS_ALL = CONFIGS + [dict(FRANKA, **EXTRAS), dict(OPENARM, **EXTRAS)]
IDS_ALL = ['franka', 'openarm', 'openarm-fixtures', 'franka-extras', 'openarm-extras']


def accepted(code, config):
    try:validate_source(code, config=config)
    except (GeneratedPolicyError, ValueError):return False
    return True


def pool(config):
    names = set().union(*(dir(t) for t in (list, str, dict, set, float, tuple)))
    names |= {'sqrt', 'copy', 'deepcopy', 'tolist', 'sum', 'mean', 'reshape', 'astype', 'item', 'argmax', 'format', 'join'}
    names |= set().union(*rules.operations(config).values()) | set(rules.DICT_METHODS) | set(RESULT_HELPERS)
    return {n for n in names if n.isidentifier() and not n.startswith('_')}


@pytest.mark.parametrize('config', CONFIGS_ALL, ids=IDS_ALL)
def test_documented_method_names_are_exactly_what_the_validator_accepts(config):
    sdk = rules.sdk_import(config)
    ok = {n for n in pool(config) if accepted(f'{sdk}\nx = sensors\nx.{n}()\n', config)}
    assert ok == rules.allowed_methods(config)
    text = rules.rules_text(config)
    for name in rules.allowed_methods(config):assert name in text
    examples = (('sort', 'insert', 'remove', 'update', 'count', 'title', 'tolist') if rules.extras(config) else
                ('append', 'extend', 'join', 'format', 'split', 'sqrt', 'tolist'))
    for example in examples:
        assert example in text and example not in ok


@pytest.mark.parametrize('config', CONFIGS_ALL, ids=IDS_ALL)
def test_documented_import_form_is_the_only_one_accepted(config):
    sdk = rules.sdk_import(config)
    assert sdk in rules.rules_text(config) and accepted(sdk + '\n', config)
    groups = list(rules.operations(config))
    assert accepted(f'from robot_sdk import {groups[0]}\n', config)  # any subset
    for bad in ('import numpy\n', 'import math as m\n', 'from json import loads\n', 'from math import sqrt as s\n',
                f'from robot_sdk import {groups[0]} as g\n', 'from robot_sdk import nothing_here\n'):
        assert not accepted(sdk + '\n' + bad, config)
    assert accepted(sdk + '\nimport math\nfrom math import sqrt, pi\n', config) == rules.extras(config)
    assert not accepted('x = 1\n', config)  # SDK_import_required


def test_documented_builtins_are_the_worker_builtins_and_forbidden_calls_are_rejected():
    names = rules.runtime_builtins()
    assert {'abs', 'len', 'range', 'print', 'sorted', 'hasattr'} <= set(names) and 'isinstance' not in names and '__import__' not in names
    text = rules.rules_text(FRANKA)
    assert 'Builtins available at run time: ' + ', '.join(names) + ';' in text
    for name in rules.forbidden_calls():
        assert name in text and not accepted(rules.sdk_import(FRANKA) + f'\n{name}(1)\n', FRANKA)
    assert accepted(rules.sdk_import(FRANKA) + '\ngripper.open()\n', FRANKA)  # the SDK method, not the builtin


def workspace(tmp_path, files, config=CONFIG):
    ws = Workspace(tmp_path / 'agent').prepare(dict(task_id='t', task_prompt='Move safely.'), config)
    for name, text in files.items():atomic_write(ws.ws, 'work/' + name, text.encode())
    return ws


def reject(tmp_path, files, config=None):
    ws = workspace(tmp_path, files)
    with pytest.raises(ValueError) as caught:bundle(ws.ws, 'work/main.py', **({'config': config} if config else {}))
    return str(caught.value)


SDK = 'from robot_sdk import sensors, base\n'


def test_documented_bundle_rules_hold(tmp_path):
    # Top-level assignments bind plain names, in a single file too; inside a function anything goes.
    assert reject(tmp_path / 'a', {'main.py': SDK + 'a, b = 1, 2\n'}).startswith('simple_globals_required; ')
    assert reject(tmp_path / 'b', {'main.py': SDK + 'q = [0]\nq[0] = 1\n'}).startswith('simple_globals_required; ')
    ws = workspace(tmp_path / 'c', {'main.py': SDK + 'def main():\n    a, b = 1, 2\n    q = [0]\n    q[0] = a\nmain()\nfor i in range(2):\n    pass\n'})
    assert bundle(ws.ws, 'work/main.py').script  # one file: top-level for is fine
    two = {'main.py': SDK + 'from helpers import f\nfor i in range(2):\n    f()\n', 'helpers.py': 'def f():\n    return 1\n',
           'submission.json': json.dumps(dict(entry='main.py', modules=['helpers.py']))}
    assert reject(tmp_path / 'd', two).startswith('top_level_control_flow_unsupported_in_bundle; ')
    assert reject(tmp_path / 'e', {'main.py': SDK + 'from math import sqrt\n'}).startswith('unsupported_local_import; ')
    text = rules.rules_text(OPENARM)
    for code in ('simple_globals_required', 'top_level_control_flow_unsupported_in_bundle', 'unsupported_local_import',
                 'SDK_import_required', 'plain imports forbidden', 'forbidden method'):
        assert code in text


def test_rejections_name_the_line_and_the_allowed_alternative(tmp_path):
    said = reject(tmp_path / 'a', {'main.py': SDK + 'xs = []\nxs.append(1)\n'})
    assert said.startswith('invalid_policy:forbidden method; forbidden method .append() in `xs.append(...)` at main.py:3')
    assert 'xs = xs + [v]' in said and 'dict.get, dict.keys, dict.items, dict.values' in said
    said = reject(tmp_path / 'b', {'main.py': SDK + 'import math\n'})
    assert said.startswith('invalid_policy:plain imports forbidden; `import math` at main.py:2') and 'no math' in said
    said = reject(tmp_path / 'c', {'main.py': SDK + 'yaw_z, yaw_w = 0, 1\n'})
    assert '`yaw_z, yaw_w = 0, 1` at main.py:2' in said and 'def main()' in said
    said = reject(tmp_path / 'd', {'main.py': SDK + 'from math import atan2\n'})
    assert '`from math import atan2` at main.py:2' in said and 'no other module' in said
    said = reject(tmp_path / 'e', {'main.py': "print('entry reached')\n"})
    assert said.startswith('SDK_import_required; the entry file has no top-level robot_sdk import')
    # A helper module's line is reported in that file, not in the flattened bundle.
    said = reject(tmp_path / 'f', {'main.py': SDK + 'from helpers import f\nf()\n', 'helpers.py': 'def f():\n    ys = []\n    ys.sort()\n',
                                   'submission.json': json.dumps(dict(entry='main.py', modules=['helpers.py']))})
    assert 'at helpers.py:3' in said and 'xs = sorted(xs)' in said
    said = reject(tmp_path / 'g', {'main.py': 'from robot_sdk import sensors, arm, gripper, base, yolo\nimport math\n'}, FRANKA)
    assert 'only `from robot_sdk import sensors, arm, gripper, base, yolo`' in said


def test_the_broker_returns_the_named_line_after_redaction(tmp_path):
    ws = workspace(tmp_path, {'main.py': SDK + 'reward_points = []\nreward_points.append(1)\n'})
    b = broker(ws)
    try:
        response = b.accept(request('bad', 'run', dict(entry='work/main.py')))
    finally:
        b.close()
    assert response['status'] == 'rejected' and response['error'] == 'invalid_source'
    said = response['validation_error']
    assert said.startswith('invalid_policy:forbidden method; forbidden method .append() in ') and 'at main.py:3' in said
    assert 'reward' not in said and '[reserved word]' in said  # replaced, not the whole message withheld


@pytest.mark.parametrize('config', [dict(CONFIG, embodiment='franka', agent_policy_version='agent-policy-v2'),
                                    dict(CONFIG, agent_policy_version='agent-policy-v2')], ids=['franka', 'openarm'])
def test_tools_md_carries_the_rules_for_its_embodiment(tmp_path, config):
    ws = Workspace(tmp_path / 'agent').prepare(dict(task_id='t', task_prompt='Move safely.'), config)
    tools = (ws.canonical / 'docs/tools.md').read_text()
    assert rules.rules_text(config) in tools
