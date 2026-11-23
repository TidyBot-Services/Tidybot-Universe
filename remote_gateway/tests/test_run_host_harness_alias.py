"""11-23: the host launcher declares a renamed data root to the harness (old absolute paths in runs keep working)."""
import os
from pathlib import Path

from remote_gateway.deploy import run_host_harness as host


def launch(tmp_path, monkeypatch, data):
    ws = tmp_path/'ws'; (ws/'envs/ui/bin').mkdir(parents=True); (ws/'repos/attentionbench').mkdir(parents=True)
    seen = {}
    monkeypatch.setattr(host, 'build_env', lambda *a, **kw:{})
    monkeypatch.setattr(host.os, 'execve', lambda python, argv, env:seen.update(argv=argv, env=env))
    monkeypatch.setattr(host.os, 'chdir', lambda path:None)
    host.main(str(ws), str(data))
    return seen


def secret_in(directory):
    directory.mkdir(parents=True, exist_ok=True); secret = directory/'gateway.secret'
    secret.write_bytes(b's'*64); secret.chmod(0o600)


def test_launcher_declares_the_old_name_of_a_renamed_data_dir(tmp_path, monkeypatch):
    real = tmp_path/'ab-live-data'; secret_in(real/'harness')
    (tmp_path/'ab-campus-data').symlink_to(real.name)
    seen = launch(tmp_path, monkeypatch, tmp_path/'ab-campus-data/harness')
    assert seen['env']['ATTENTIONBENCH_DATA_ROOT_ALIAS'] == f'{tmp_path}/ab-campus-data/harness={real}/harness'
    assert str(real/'harness/attention.sqlite3') in seen['argv'], 'the harness still runs on the real path'


def test_no_alias_when_the_data_dir_is_real(tmp_path, monkeypatch):
    real = tmp_path/'data'; secret_in(real)
    assert 'ATTENTIONBENCH_DATA_ROOT_ALIAS' not in launch(tmp_path, monkeypatch, real)['env']


def test_read_only_reads_the_data_and_keeps_its_own_store_and_cache(tmp_path, monkeypatch):
    # 11-23 (yishao): staging over the live data. Nothing it writes goes into DATA.
    data = tmp_path/'live/harness'; secret_in(data)
    ws = tmp_path/'ws'; (ws/'envs/ui/bin').mkdir(parents=True); (ws/'repos/attentionbench').mkdir(parents=True)
    seen = {}
    monkeypatch.setattr(host, 'build_env', lambda *a, **kw:{})
    monkeypatch.setattr(host.os, 'execve', lambda python, argv, env:seen.update(argv=argv, env=env))
    monkeypatch.setattr(host.os, 'chdir', lambda path:None)
    with __import__('pytest').raises(SystemExit, match='--scratch'):host.main(str(ws), str(data), read_only=True)
    host.main(str(ws), str(data), read_only=True, scratch=str(tmp_path/'stage/live-view'))
    argv = seen['argv']
    assert '--read-only' in argv and argv[argv.index('--dev-v2-root') + 1] == str(data/'runs'), 'the runs are the live ones'
    assert argv[argv.index('--store') + 1] == str(tmp_path/'stage/live-view/attention.sqlite3') and (tmp_path/'stage/live-view/attention.sqlite3').is_file()
    assert seen['env']['ATTENTIONBENCH_VIEW_CACHE'] == str(tmp_path/'stage/live-view/view-cache')
    assert sorted(p.name for p in data.iterdir()) == ['gateway.secret'], 'nothing written into the data'
    host.main(str(ws), str(data))
    assert (data/'attention.sqlite3').is_file(), 'its own data: a missing (empty) store is made again'
