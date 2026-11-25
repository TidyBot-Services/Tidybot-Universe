"""11-25 (owner, item 2): what the validator accepts, the policy runtime can run.

- A name the runtime lacks (isinstance, map, ValueError, ...) is rejected before dispatch with a named message,
  instead of passing validation and failing the execution with NameError.
- sdk.md (hash-sealed per run) says what the runtime has: OpenArm's builtins list, Franka's masks. Only new
  configs (sdk_docs_revision) get the new text; older configs keep their sealed bytes.
"""
import json

import pytest

from benchmarks.attention_harness import dev_agent_source_rules as rules
from benchmarks.attention_harness import dev_tasks
from benchmarks.attention_harness.dev_agent_bundle import bundle
from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
from benchmarks.attention_harness.tests.test_source_rules_docs import FRANKA, OPENARM, SDK, reject, workspace
from benchmarks.attention_harness.franka365.tests.test_dev_integration import (  # noqa: F401 (fixtures)
    SELECTION, config, identity, scenes)
from openarm365_dev_v2 import dev_config as dc
from openarm365_dev_v2.agent_policy import validate_source

FRANKA_SDK = rules.sdk_import(FRANKA)


def accepted(code, config=FRANKA):
    try:validate_source(code, config=config)
    except (GeneratedPolicyError, ValueError):return False
    return True


@pytest.mark.parametrize('name', ['isinstance', 'map', 'reversed', 'ValueError', 'KeyError', 'filter', 'type', 'math', 'np'])
def test_names_the_runtime_lacks_are_rejected_at_submit_time(name):
    assert name not in rules.runtime_builtins()
    assert not accepted(f'{FRANKA_SDK}\ndef main():\n    return {name}\nmain()\n')
    with pytest.raises(GeneratedPolicyError, match='unknown name'):
        validate_source(f'{FRANKA_SDK}\nx = {name}(1)\n', config=FRANKA)


def test_every_runtime_builtin_and_every_name_the_code_defines_is_accepted():
    uses = '\n'.join(f'v{i} = {name}' for i, name in enumerate(rules.runtime_builtins()))
    assert accepted(f'{FRANKA_SDK}\n{uses}\nprint(context, stderr)\n')
    code = f'''{FRANKA_SDK}
LIMIT = 3
def helper(a, b=1, *rest, key=None, **more):
    total = 0
    for i, (p, q) in enumerate(zip(rest, rest)):
        total = total + p + q
    squares = [k * k for k in range(LIMIT) if k]
    pairs = {{k: v for k, v in more.items()}}
    pick = lambda z: z + a
    try:
        total = total + pick(b)
    except Exception as err:
        print(err)
    while total > 100:
        total = total - 1
    return helper if key else (squares, pairs, total)
def main():
    obs = sensors.get_observation()
    out = helper(1, 2, 3, key=None, extra=4)
    print(obs, out, abs(-1), round(1.5), sorted([2, 1]), any([1]), all([1]), hasattr(obs, 'get'))
main()
'''
    assert accepted(code)
    assert accepted(code.replace(FRANKA_SDK, rules.sdk_import(OPENARM)), OPENARM)


def test_the_rejection_names_the_name_the_line_and_the_alternative(tmp_path):
    said = reject(tmp_path / 'a', {'main.py': SDK + 'def main():\n    d = {}\n    if isinstance(d, dict):\n        print(d)\nmain()\n'})
    assert said.startswith('invalid_policy:unknown name; `isinstance` at main.py:4 is not defined')
    assert 'builtins available: ' + ', '.join(rules.runtime_builtins()) in said and 'no type checks' in said
    said = reject(tmp_path / 'b', {'main.py': SDK + 'xs = list(map(abs, [1]))\n'})
    assert '`map` at main.py:2' in said and 'list comprehension' in said
    # A helper module's line is reported in that file.
    said = reject(tmp_path / 'c', {'main.py': SDK + 'from helpers import f\nf()\n', 'helpers.py': 'def f():\n    raise ValueError("x")\n',
                                   'submission.json': json.dumps(dict(entry='main.py', modules=['helpers.py']))})
    assert '`ValueError` at helpers.py:2' in said and 'Exception or RuntimeError' in said
    # Other rejections keep their order: the import is named before the unknown name it would bind.
    assert reject(tmp_path / 'd', {'main.py': SDK + 'import math\nx = math.pi\n'}).startswith('invalid_policy:plain imports forbidden')


def test_tools_md_rules_say_unknown_names_are_rejected():
    text = rules.rules_text(FRANKA)
    assert 'rejected\n  before dispatch (unknown name)' in text and 'raises NameError' not in text


def test_old_configs_keep_their_sealed_sdk_text_and_new_ones_get_the_fix():
    franka = dict(embodiment='franka', sdk_call_limit=320, horizon=1000, attempt_wall_seconds=1920, arm_motion='long')
    old = dev_tasks.dev_sdk_prompt(franka)
    new = dev_tasks.dev_sdk_prompt(dict(franka, sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION))
    assert 'float32 arrays' in old and 'float32 arrays' not in new
    assert 'sum(sum(m > 0.5))' in new and 'Array methods (.sum(), .nonzero(), .tolist(), ...)' in new
    assert dev_tasks.dev_sdk_seal(franka) != dev_tasks.dev_sdk_seal(dict(franka, sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION))
    openarm = dict(sdk_call_limit=80, horizon=2400, attempt_wall_seconds=480)
    old = dev_tasks.dev_sdk_prompt(openarm)
    new = dev_tasks.dev_sdk_prompt(dict(openarm, sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION))
    assert dev_tasks.OPENARM_BUILTINS_TEXT in old and dev_tasks.OPENARM_BUILTINS_TEXT not in new
    assert ','.join(rules.runtime_builtins()) in new and 'isinstance or map, is rejected before dispatch' in new
    with pytest.raises(ValueError, match='unknown sdk_docs_revision'):
        dev_tasks.dev_sdk_prompt(dict(openarm, sdk_docs_revision='2099-01-01'))


def test_masks_described_in_sdk_md_work_as_described():
    """Every mask operation the new Franka sdk.md names passes the validator and runs on a real mask array."""
    import numpy as np
    m = np.zeros((480, 640), np.float32); m[100:120, 200:240] = 1
    assert m.shape == (480, 640) and m[110][210] > 0.5 and m[110, 210] > 0.5 and max(m[110]) > 0.5
    assert sum(sum(m > 0.5)) == 800
    code = f'''{FRANKA_SDK}
def main():
    r = yolo.segment_camera_3d('apple')
    m = r.get_mask_for('apple')
    if m is not None:
        h, w = m.shape
        print(m[0][0] > 0.5, m[0, 0], max(m[0]), sum(sum(m > 0.5)), [y for y in range(0, h, 8) if max(m[y]) > 0.5], w)
main()
'''
    assert accepted(code)
    for method in ('sum', 'nonzero', 'tolist'):assert not accepted(f'{FRANKA_SDK}\nm = None\nm.{method}()\n')


def test_franka_config_with_the_revision_validates_and_needs_its_seal(config):
    revised = dict(config, sdk_docs_revision=dev_tasks.SDK_DOCS_REVISION)
    with pytest.raises(ValueError, match='mismatch'):
        dc.validate_franka_config(revised)  # stale seal
    revised.update(dev_tasks.dev_sdk_seal(revised))
    assert dc.validate_franka_config(revised) == revised
    assert dc.validate_franka_config(config) == config  # old configs unchanged
    with pytest.raises(ValueError):
        dc.validate_franka_config(dict(revised, sdk_docs_revision='x'))


def test_new_franka_runs_get_the_revision_and_publish_the_new_sdk_md(tmp_path, identity, monkeypatch):
    from pathlib import Path
    from benchmarks.attention_harness import dev_experiment as exp
    from benchmarks.attention_harness.dev_ledger import DevV2Store
    from benchmarks.attention_harness.franka365 import scene_files
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    pin, planner = identity
    monkeypatch.setattr(scene_files, 'generate', lambda directory, task, seed, root: dict(
        scenes=scenes(Path(directory) / 'scenes', task, seed), planner=planner))
    result = exp.create(DevV2Store(tmp_path / 'ledger.db'), tmp_path / 'runs', dict(SELECTION, seeds=[7]))
    m = exp.verify_manifest(result)
    configs = [m['configs']['open_cabinet:7'], *m['cross_seed']['configs'].values()]
    assert all(c['sdk_docs_revision'] == dev_tasks.SDK_DOCS_REVISION for c in configs)
    ws = Workspace(tmp_path / 'agent').prepare(dict(task_id='open_cabinet', task_prompt='Open it.'), configs[0])
    sdk = (ws.canonical / 'docs/sdk.md').read_text()
    assert 'sum(sum(m > 0.5))' in sdk and 'float32 arrays' not in sdk and '[withheld' not in sdk
