"""Local launcher contracts: no service, socket, key file or simulator operations."""
import os
from pathlib import Path
import signal
import sys

import pytest

from remote_gateway.deploy import run_local_harness as launcher


def arguments(code):
    values = dict(store='/data/store', artifact_root='/data/artifacts', run_catalog='/data/catalog',
                  host='127.0.0.1', port='8780', robosuite_url='http://127.0.0.1:8082',
                  camera_name='agentview', dev_v2_root='/data/runs',
                  memory_service_url='http://127.0.0.1:8878', dev_v2_memory_store_id='store-id',
                  dev_v2_memory_namespace='namespace')
    return ['--code', str(code), '--dev-v2-per-run-budget',
            *(part for key, value in values.items() for part in ('--' + key.replace('_', '-'), value))]


def test_launcher_preserves_live_link_flags_environment_and_sigusr1(tmp_path, monkeypatch):
    real = tmp_path/'release'; real.mkdir()
    live = tmp_path/'live'; live.symlink_to(real)
    seen = {}
    monkeypatch.setattr(launcher.os, 'chdir', lambda path: seen.update(cwd=path))
    monkeypatch.setattr(launcher.faulthandler, 'enable', lambda: seen.update(enabled=True))
    monkeypatch.setattr(launcher.faulthandler, 'register', lambda sig, **kw: seen.update(signal=sig, **kw))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(sys, 'argv', list(sys.argv))
    monkeypatch.setattr(os, 'environ', dict(os.environ))
    def run(module, **kw):
        seen.update(module=module, argv=list(sys.argv), env=dict(os.environ), **kw)
    monkeypatch.setattr(launcher.runpy, 'run_module', run)
    launcher.main(arguments(live))
    assert seen['cwd'] == live and sys.path[0] == str(live)
    assert seen['env']['PYTHONPATH'] == str(live)
    assert seen['env']['PYTHONDONTWRITEBYTECODE'] == '1'
    assert seen['enabled'] and seen['signal'] == signal.SIGUSR1 and seen['all_threads']
    assert seen['module'] == 'benchmarks.attention_harness.ui_server'
    assert seen['run_name'] == '__main__' and seen['alter_sys']
    argv = seen['argv'][1:]
    expected = arguments(live)[2:]
    assert set(argv) == set(expected)
    assert '--code' not in argv and '--sim-lock' not in argv and '--run-slots' not in argv


def test_launcher_has_no_hidden_required_defaults(tmp_path):
    with pytest.raises(SystemExit): launcher.parser().parse_args(['--code', str(tmp_path)])


def test_launcher_refuses_partial_memory_configuration(tmp_path):
    argv = arguments(tmp_path)
    i = argv.index('--dev-v2-memory-namespace'); del argv[i:i+2]
    with pytest.raises(SystemExit, match='all three Memory'): launcher.main(argv)


def test_launcher_never_opens_environment_or_key_files(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTION_MEMORY_AUTO_IMPORT_KEYS', '/must/not/read/keys.env')
    monkeypatch.setattr(Path, 'open', lambda *a, **kw: pytest.fail('launcher must not open files'))
    monkeypatch.setattr(launcher.os, 'chdir', lambda *a: None)
    monkeypatch.setattr(launcher.faulthandler, 'enable', lambda: None)
    monkeypatch.setattr(launcher.faulthandler, 'register', lambda *a, **kw: None)
    monkeypatch.setattr(launcher.runpy, 'run_module', lambda *a, **kw: None)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(sys, 'argv', list(sys.argv))
    monkeypatch.setattr(os, 'environ', dict(os.environ))
    launcher.main(arguments(tmp_path))
