"""11-24: a resumed Franka run keeps its Franka validator; identical rejections stop the run."""
from benchmarks.attention_harness.dev_agent_bundle import bundle
from benchmarks.attention_harness.dev_agent_loop import open_workspace
from benchmarks.attention_harness.dev_agent_workspace import Workspace, atomic_write
from benchmarks.attention_harness.dev_agent_broker import REPEATED_REJECTION_LIMIT
from benchmarks.attention_harness.tests.test_dev_agent_d1 import CONFIG, broker, request, settled

FRANKA_SOURCE = b'from robot_sdk import sensors, arm, gripper, base, yolo\nsensors.get_observation()\n'


def _manifest():
    return dict(selection=dict(help_budget=3), policies={'p': {}}, initial_sources={'t': dict(source=FRANKA_SOURCE.decode())})


def test_resumed_franka_cell_validates_franka_imports(tmp_path):
    config = dict(CONFIG, embodiment='franka', task_prompt='Move safely.')
    cell = dict(task_id='t', seed=1, policy_id='p')
    kw = dict(success_condition=None, run_budget=None, wall_unlimited=False, scenes=None)
    open_workspace(Workspace(tmp_path / 'agent'), _manifest(), cell, config, **kw)
    resumed = Workspace(tmp_path / 'agent')  # a fresh process after a pause: task.json already present
    assert (resumed.canonical / 'task.json').exists() and getattr(resumed, 'fixture_config', None) is None
    open_workspace(resumed, _manifest(), cell, config, **kw)
    assert resumed.fixture_config['embodiment'] == 'franka'
    atomic_write(resumed.ws, 'work/main.py', FRANKA_SOURCE)
    assert b'from robot_sdk import sensors, arm, gripper, base, yolo' in bundle(resumed.ws, 'work/main.py', config=resumed.fixture_config).script


def test_same_rejection_repeated_stops_run(tmp_path):
    ws = Workspace(tmp_path / 'agent').prepare(dict(task_id='fixture', task_prompt='Move safely.'), CONFIG)
    b = broker(ws)
    try:
        for i in range(REPEATED_REJECTION_LIMIT - 1):
            b.accept(request('bad%d' % i, 'run', dict(entry='bad')))
            b.accept(request('st%d' % i, 'status'))  # status reads between rejections do not reset the streak
        assert b.stop_reason is None
        b.accept(request('bad-last', 'run', dict(entry='bad')))
        assert b.stop_reason == 'repeated_rejection'
        assert b.repeated_rejection['error'] == 'invalid_entry' and b.repeated_rejection['count'] == REPEATED_REJECTION_LIMIT
    finally:
        b.close()


def test_franka_docs_list_only_supported_probes(tmp_path):
    import subprocess
    from benchmarks.attention_harness import dev_agent_tools
    from benchmarks.attention_harness.franka365.agent_probe import SUPPORTED_PROBES
    assert dev_agent_tools.FRANKA_PROBES == SUPPORTED_PROBES
    ws = Workspace(tmp_path / 'agent').prepare(dict(task_id='t', task_prompt='Move safely.'),
                                               dict(CONFIG, embodiment='franka', agent_policy_version='agent-policy-v2'))
    usage = subprocess.run(['/usr/bin/python3', 'docs/devtool.py', '--help'], cwd=ws.ws, capture_output=True, text=True).stdout
    for op in ('ik_check', 'plan_dry_run', 'find_fixtures'):
        assert op not in usage and op not in (ws.ws / 'docs/tools.md').read_text()
    assert 'segment_camera_3d' in usage and 'observe' in usage
    refused = subprocess.run(['/usr/bin/python3', 'docs/devtool.py', 'ik_check', '--target', '{}'], cwd=ws.ws, capture_output=True, text=True)
    assert refused.returncode == 2 and 'invalid choice' in refused.stderr  # caught locally, no broker request
