"""Local release control: offline tests only; systemctl and health requests are stubbed."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess

import pytest

from remote_gateway.deploy import abctl, localctl as ctl

ROOT = Path(__file__).resolve().parents[2]


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name):
    (repo/'f.txt').write_text(name)
    git(repo, 'add', 'f.txt')
    git(repo, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', name)
    return git(repo, 'rev-parse', 'HEAD')


def opts(**kw):
    return argparse.Namespace(**dict(dict(ref='main', release=None, allow_drop=False, now=False, wait_hours=0), **kw))


@pytest.fixture
def host(tmp_path, monkeypatch):
    repo = tmp_path/'repo'; repo.mkdir()
    git(repo, 'init', '-q', '-b', 'main')
    commit(repo, 'first'); commit(repo, 'second')
    path = tmp_path/'config.json'
    path.write_text(json.dumps(dict(repo=str(repo), ws=str(tmp_path), environment_root=str(tmp_path/'发布环境'),
                                    unit_dir=str(tmp_path/'units'), dev_v2_root=str(tmp_path/'runs'))))
    cfg = ctl.config(path)
    cfg['dev_v2_root'].mkdir()
    cfg['proc_root'] = tmp_path/'proc'; cfg['proc_root'].mkdir()
    # Any accidental non-stubbed service/HTTP call must fail the test.
    monkeypatch.setattr(ctl, 'systemctl', lambda *a, **kw: pytest.fail('real systemctl prohibited'))
    monkeypatch.setattr(ctl, 'http_ok', lambda *a, **kw: pytest.fail('real HTTP prohibited'))
    return cfg, repo


def ledger(cfg, name, state, **kw):
    folder = cfg['dev_v2_root']/name; folder.mkdir(exist_ok=True)
    with sqlite3.connect(folder/'ledger.sqlite3') as db:
        db.execute('CREATE TABLE IF NOT EXISTS v2_experiments (payload TEXT)')
        db.execute('DELETE FROM v2_experiments')
        db.execute('INSERT INTO v2_experiments VALUES (?)', (json.dumps(dict(state=state, **kw)),))
    return folder


def process(cfg, pid, *argv):
    directory = cfg['proc_root']/str(pid); directory.mkdir()
    (directory/'cmdline').write_bytes(('\0'.join(argv) + '\0').encode())


def test_default_unit_keeps_every_flag_and_environment(host):
    cfg, _ = host
    text = ctl.render_unit(cfg)
    for key in ('store', 'artifact_root', 'run_catalog', 'host', 'port', 'robosuite_url', 'camera_name',
                'dev_v2_root', 'memory_service_url', 'dev_v2_memory_store_id', 'dev_v2_memory_namespace'):
        assert '--' + key.replace('_', '-') in text
        assert str(cfg[key]) in text
    for key, value in cfg['environment'].items(): assert f'{key}={value}' in text
    assert 'EnvironmentFile="%h/.config/attentionbench-8769/memory-online.env"' in text
    assert f'WorkingDirectory={cfg["live"]}' in text
    assert f'--code "{cfg["live"]}"' in text and '--dev-v2-per-run-budget' in text
    assert 'Restart=on-failure' in text and 'WantedBy=default.target' in text
    assert '--sim-lock' not in text and '--run-slots' not in text and '--sim-slots' not in text
    assert '@' not in text
    assert all(date in text for date in ('2026-10-23', '2026-11-14', '2026-11-21', '2026-10-25'))


def test_second_instance_requires_isolated_data_and_disabled_jobs(tmp_path):
    with pytest.raises(ValueError, match='own store'): ctl.config(tmp_path/'absent', port=8780)
    path = tmp_path/'cfg.json'
    path.write_text(json.dumps(dict(store='/tmp/local-test/store', artifact_root='/tmp/local-test/artifacts',
                                    dev_v2_root='/tmp/local-test/runs', environment_file=None,
                                    environment=dict(ATTENTION_MEMORY_AUTO_IMPORT_KEYS=None, ATTENTIONBENCH_RUN_COMPACT='0'))))
    cfg = ctl.config(path, port=8780, unit='attentionbench-8780')
    text = ctl.render_unit(cfg)
    assert '--port 8780' in text and cfg['unit'] == 'attentionbench-8780'
    assert cfg['environment_root'].name == '8780'
    assert 'EnvironmentFile=' not in text and 'ATTENTION_MEMORY_AUTO_IMPORT_KEYS=' not in text
    assert 'ATTENTIONBENCH_RUN_COMPACT=0' in text


def test_release_copies_and_verifies_local_inputs_without_root_agents(host):
    cfg, repo = host
    (repo/'f.txt').write_text('local modification')
    (repo/'openarm_phase0/model').mkdir(parents=True)
    (repo/'openarm_phase0/model/mesh.obj').write_bytes(b'machine model')
    (repo/'AGENTS.md').write_text('not a runtime file')
    (repo/'outputs').mkdir(); (repo/'outputs/evidence.txt').write_text('excluded')
    sha, tree = ctl.release_for(cfg, 'main')
    assert tree.name == sha[:12] and git(tree, 'rev-parse', 'HEAD') == sha
    assert (tree/'f.txt').read_text() == 'local modification'
    assert (tree/'openarm_phase0/model/mesh.obj').read_bytes() == b'machine model'
    assert not (tree/'AGENTS.md').exists() and not (tree/'outputs').exists()
    assert ctl.release_for(cfg, 'main') == (sha, tree)
    (repo/'f.txt').write_text('changed again')
    with pytest.raises(ValueError, match='refusing to overwrite'): ctl.release_for(cfg, 'main')


def test_copy_mismatch_refuses_release(host, monkeypatch):
    cfg, repo = host
    (repo/'f.txt').write_text('local modification')
    monkeypatch.setattr(ctl.shutil, 'copy2', lambda source, target: Path(target).write_text('corrupt'))
    with pytest.raises(ValueError, match='COPY MISMATCH'): ctl.release_for(cfg, 'main')
    with pytest.raises(ValueError, match='refusing to overwrite'): ctl.release_for(cfg, 'main')


def test_modified_overlay_cannot_escape_through_release_parent_symlink(host):
    cfg, repo = host
    (repo/'model').symlink_to('/tmp')
    git(repo, 'add', 'model'); git(repo, '-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', 'link')
    (repo/'model').unlink(); (repo/'model').mkdir(); (repo/'model/a').write_text('input')
    # The helper's tracked type-change is not a supported copy status, so it cannot write through the link.
    assert Path('model/a') not in ctl.copy_plan(cfg)


def test_idle_covers_agent_between_executions_and_excludes_paused(host):
    cfg, _ = host
    ledger(cfg, 'devexp-paused', 'paused', owner=dict(pid=123))
    ledger(cfg, 'devexp-ended', 'running', cancelled=True)
    assert ctl.busy(cfg)[0] == 0
    ledger(cfg, 'devexp-agent', 'running', owner=dict(pid=999))
    count, detail = ctl.busy(cfg)
    assert count == 1 and 'ledger running: devexp-agent' in detail


@pytest.mark.parametrize('kind', ['worker', 'import', 'cleanup', 'receipt', 'compact', 'bad-ledger', 'bad-receipt'])
def test_idle_fails_closed_for_each_activity(host, kind):
    cfg, _ = host
    if kind == 'worker': process(cfg, 101, 'python', '-B', '-m', 'benchmarks.attention_harness.daily_dev_v2', '--worker', 'devexp-test')
    if kind == 'import': process(cfg, 102, 'python', '-B', '-m', 'benchmarks.attention_harness.memory_auto_import', '--ledger', '/data/ledger.sqlite3')
    if kind == 'cleanup': process(cfg, 103, 'python', '-m', 'benchmarks.attention_harness.run_storage', '--run', 'devexp-test')
    if kind in {'receipt', 'compact', 'bad-receipt'}:
        folder = ledger(cfg, 'devexp-test', 'completed')
        name = 'run-compact-pending.json' if kind == 'compact' else 'frame-cleanup.json'
        (folder/name).write_text('bad JSON' if kind == 'bad-receipt' else json.dumps(dict(status='in_progress')))
    if kind == 'bad-ledger':
        (cfg['dev_v2_root']/'devexp-broken').mkdir()
        (cfg['dev_v2_root']/'devexp-broken/ledger.sqlite3').write_bytes(b'invalid')
    assert ctl.busy(cfg)[0] > 0


def test_now_requires_a_person_and_literal_yes(host, monkeypatch):
    cfg, _ = host
    monkeypatch.setattr(ctl, 'busy', lambda cfg: (1, 'busy'))
    monkeypatch.setattr(ctl.sys.stdin, 'isatty', lambda: False)
    with pytest.raises(SystemExit, match='person'): ctl.wait_idle(cfg, opts(now=True))
    monkeypatch.setattr(ctl.sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda prompt: 'no')
    with pytest.raises(SystemExit, match='person'): ctl.wait_idle(cfg, opts(now=True))
    monkeypatch.setattr('builtins.input', lambda prompt: 'yes')
    ctl.wait_idle(cfg, opts(now=True))


def test_wait_rechecks_every_two_minutes_and_times_out(host, monkeypatch):
    cfg, _ = host
    monkeypatch.setattr(ctl, 'busy', lambda cfg: (1, 'ledger running'))
    ticks = iter([0, 0, 120, 240])
    monkeypatch.setattr(ctl.time, 'monotonic', lambda: next(ticks))
    sleeps = []; monkeypatch.setattr(ctl.time, 'sleep', sleeps.append)
    with pytest.raises(SystemExit, match='not switched'): ctl.wait_idle(cfg, opts(wait_hours=240/3600))
    assert sleeps == [120, 120]


def test_update_refuses_non_descendant_before_release_checks(host, monkeypatch, capsys):
    cfg, repo = host
    _, live = ctl.release_for(cfg, 'main'); ctl.point_live(cfg, live)
    original = ctl.git
    calls = []
    def invoke(cfg, *args):
        calls.append(args)
        return '' if args[0] == 'fetch' else original(cfg, *args)
    monkeypatch.setattr(ctl, 'git', invoke)
    monkeypatch.setattr(ctl, 'release_checks', lambda *a: pytest.fail('must refuse before checks'))
    assert ctl.cmd_update(cfg, opts(ref='main~1')) == 1
    assert cfg['live'].resolve() == live and calls[0] == ('fetch', 'hail')
    assert 'drops changes' in capsys.readouterr().out


def test_update_checks_waits_switches_and_skips_already_live(host, monkeypatch):
    cfg, repo = host
    _, old = ctl.release_for(cfg, 'main~1'); ctl.point_live(cfg, old)
    original = ctl.git
    monkeypatch.setattr(ctl, 'git', lambda cfg, *a: '' if a[0] == 'fetch' else original(cfg, *a))
    seen = []
    monkeypatch.setattr(ctl, 'release_checks', lambda cfg, tree: seen.append('checks'))
    monkeypatch.setattr(ctl, 'wait_idle', lambda *a: seen.append('idle'))
    monkeypatch.setattr(ctl, 'restart_and_check', lambda cfg: seen.append('health'))
    assert ctl.cmd_update(cfg, opts()) == 0 and seen == ['checks', 'idle', 'health']
    assert ctl.history(cfg)[-1]['previous'] == str(old)
    assert ctl.cmd_update(cfg, opts()) == 0 and seen == ['checks', 'idle', 'health']


def test_failed_checks_do_not_switch(host, monkeypatch):
    cfg, _ = host
    original = ctl.git
    monkeypatch.setattr(ctl, 'git', lambda cfg, *a: '' if a[0] == 'fetch' else original(cfg, *a))
    monkeypatch.setattr(ctl, 'release_checks', lambda *a: 'gate failed')
    monkeypatch.setattr(ctl, 'switch', lambda *a: pytest.fail('must not switch'))
    assert ctl.cmd_update(cfg, opts()) == 1


@pytest.mark.parametrize('failure', ['health', 'systemctl'])
def test_failed_switch_restores_previous_release_and_restarts(host, monkeypatch, failure):
    cfg, _ = host
    _, old = ctl.release_for(cfg, 'main~1'); ctl.point_live(cfg, old)
    sha, new = ctl.release_for(cfg, 'main')
    calls = []
    def restart(cfg):
        calls.append(cfg['live'].resolve())
        if len(calls) == 1:
            if failure == 'systemctl': raise RuntimeError('systemctl restart failed')
            return 'unhealthy'
        return None
    monkeypatch.setattr(ctl, 'restart_and_check', restart)
    with pytest.raises(SystemExit, match='rolled back'): ctl.switch(cfg, opts(), sha, new, 'update')
    assert calls == [new, old] and cfg['live'].resolve() == old and not ctl.history(cfg)
    assert json.loads((cfg['state']/'localctl.jsonl').read_text().splitlines()[-1])['result'] == 'rolled back'


def test_install_moves_dropins_without_restart_and_dry_run_redacts(host, monkeypatch, capsys):
    cfg, _ = host
    target = cfg['unit_dir']/'attentionbench-8769.service'
    target.parent.mkdir(); target.write_text('[Service]\nExecStart=old\n')
    dropins = target.with_name(target.name+'.d'); dropins.mkdir()
    (dropins/'override.conf').write_text('[Service]\nExecStart=override\n')
    calls = []
    monkeypatch.setattr(ctl, 'systemctl', lambda *a, **kw: calls.append(a) or 'Environment=API_KEY=private-value OTHER_TOKEN=also-private')
    assert ctl.cmd_install(cfg, opts(dry_run=True)) == 0
    output = capsys.readouterr().out
    assert 'private-value' not in output and 'also-private' not in output and '<redacted>' in output
    assert dropins.exists() and 'ExecStart=old' in target.read_text()
    assert calls == [('show', 'attentionbench-8769', '-p', 'ExecStart', '-p', 'Environment')]
    calls.clear()
    assert ctl.cmd_install(cfg, opts(dry_run=False)) == 0
    backups = list(cfg['state'].glob('dropins-backup-*'))
    assert len(backups) == 1 and (backups[0]/'override.conf').read_text().endswith('ExecStart=override\n')
    assert not dropins.exists() and target.read_text() == ctl.render_unit(cfg)
    assert [p.read_text() for p in cfg['state'].glob('unit-backup-*.service')] == ['[Service]\nExecStart=old\n']
    assert calls == [('daemon-reload',)]


def test_install_failure_restores_old_unit_and_dropins(host, monkeypatch):
    cfg, _ = host
    target = cfg['unit_dir']/'attentionbench-8769.service'; target.parent.mkdir(); target.write_text('old unit')
    dropins = target.with_name(target.name+'.d'); dropins.mkdir(); (dropins/'override.conf').write_text('old override')
    def fail(*a, **kw): raise RuntimeError('reload failed')
    monkeypatch.setattr(ctl, 'systemctl', fail)
    with pytest.raises(RuntimeError, match='reload failed'): ctl.cmd_install(cfg, opts(dry_run=False))
    assert target.read_text() == 'old unit' and (dropins/'override.conf').read_text() == 'old override'


def test_prune_keeps_live_previous_frozen_and_newest_three(host):
    cfg, repo = host
    trees = []
    for i in range(7):
        sha = commit(repo, f'commit-{i}')
        _, tree = ctl.release_for(cfg, sha); trees.append(tree)
        os.utime(tree, (100+i, 100+i))
    ctl.point_live(cfg, trees[0])
    ctl.atomic_json(cfg['state']/'history.json', [dict(previous=str(trees[1]))])
    folder = ledger(cfg, 'devexp-paused', 'paused')
    lock = folder/'artifacts/devexp-paused/identity-lock.json'; lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps(dict(source_root=str(trees[2]))))
    external = cfg['releases']/'external'; external.symlink_to(repo, target_is_directory=True)
    assert ctl.prune(cfg) == [trees[3].name]
    assert all(p.exists() for p in [trees[0], trees[1], trees[2], *trees[4:]])
    assert external.is_symlink() and repo.exists() and git(repo, 'rev-parse', 'HEAD')


def test_finished_run_no_longer_pins_release_and_bad_identity_stops_prune(host):
    cfg, _ = host
    folder = ledger(cfg, 'devexp-done', 'completed')
    lock = folder/'artifacts/devexp-done/identity-lock.json'; lock.parent.mkdir(parents=True)
    lock.write_text('invalid')
    assert not ctl.releases_in_use(cfg)
    ledger(cfg, 'devexp-done', 'paused')
    with pytest.raises(ValueError, match='identity lock'): ctl.releases_in_use(cfg)


def test_two_operations_never_overlap(host):
    cfg, _ = host
    with ctl.locked(cfg):
        with pytest.raises(SystemExit, match='another localctl'): 
            with ctl.locked(cfg): pass


def test_release_checks_use_local_paths_and_worker_inputs(host, monkeypatch):
    cfg, repo = host
    calls = []
    for name in ('test_tree', 'perf_tree', 'old_run_tree'):
        monkeypatch.setattr(ctl, name, lambda cfg, tree, name=name: calls.append(name))
    def run(command, **kw):
        calls.append(command)
        assert kw['cwd'] == repo and kw['env']['PYTHONDONTWRITEBYTECODE'] == '1'
        return subprocess.CompletedProcess(command, 0, '19 passed', '')
    monkeypatch.setattr(ctl, 'run', run)
    original = abctl.test_tree
    assert ctl.release_checks(cfg, repo) is None
    assert calls[:3] == ['test_tree', 'perf_tree', 'old_run_tree']
    assert calls[-1][0] == str(cfg['python']) and calls[-1][-1] == 'openarm365_dev_v2/tests/test_worker_inputs.py'
    assert abctl.test_tree is original


@pytest.mark.parametrize('gate', ['perf', 'old_run'])
def test_path_bound_gates_use_local_runs_store_and_python(host, monkeypatch, gate):
    cfg, repo = host
    script = repo/f'scripts/attentionbench/{"perf_check" if gate == "perf" else "old_run_check"}.py'
    script.parent.mkdir(parents=True); script.write_text('')
    seen = []
    def run(command, **kw):
        seen.append(command)
        report = dict(rows=[{}], totals=[{}], violations=[]) if gate == 'perf' else dict(regressions=[], opened=1, checked=1, picked=['run'])
        return subprocess.CompletedProcess(command, 0, json.dumps(report), '')
    monkeypatch.setattr(ctl, 'run', run)
    assert getattr(ctl, gate+'_tree')(cfg, repo) is None
    command = seen[0]
    assert command[0] == str(cfg['python'])
    assert command[command.index('--runs-root')+1] == str(cfg['dev_v2_root'])
    assert command[command.index('--store')+1] == str(cfg['store'])


def test_health_checks_port_ui_runs_and_memory_with_bounded_timeout(host, monkeypatch):
    cfg, _ = host
    calls = []
    monkeypatch.setattr(ctl, 'systemctl', lambda *a, **kw: calls.append(a))
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *exc): pass
    import socket
    monkeypatch.setattr(socket, 'create_connection', lambda address, timeout: Connection())
    monkeypatch.setattr(ctl, 'http_ok', lambda url, timeout: calls.append((url, timeout)) or True)
    assert ctl.restart_and_check(cfg) is None
    assert calls[0] == ('restart', 'attentionbench-8769')
    assert [c[0].split(':8769')[-1] for c in calls[1:]] == ['/ui/', '/api/runs', '/api/dev-memories']
    assert all(0 < c[1] <= 5 for c in calls[1:])


def test_systemctl_sets_user_bus_without_invoking_it(host, monkeypatch):
    seen = {}
    def run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, 0, 'ok', '')
    monkeypatch.setattr(ctl, 'run', run)
    assert ctl.systemctl is not None
    # The fixture stubs systemctl; call the function from its original module code via a saved alias below.
    assert REAL_SYSTEMCTL('show', 'attentionbench-8780') == 'ok'
    assert seen['cmd'] == ['systemctl', '--user', 'show', 'attentionbench-8780']
    env = seen['env']
    assert env['XDG_RUNTIME_DIR'] == f'/run/user/{os.getuid()}'
    assert env['DBUS_SESSION_BUS_ADDRESS'] == f'unix:path=/run/user/{os.getuid()}/bus'


REAL_SYSTEMCTL = ctl.systemctl


# Remote host templates as of hail/main b239d9216da2 (names only are checked; contents may change).
REMOTE_SHA256 = {'remote_gateway/deploy/abctl.py': 'b72b66e4605587963066141115fd3bbaa6b869162ef3f07afaf571a063343b69', 'remote_gateway/deploy/run_host_harness.py': '9095a4ff47f938cb0a5b945973cdf48101ee82a92b375c724a7cf684b124db7d', 'remote_gateway/deploy/host/ab-autodeploy.service.in': '95a8d8c417c9354337cfe4be207a6fe9853ebbee514310323c713a9a0165bf41', 'remote_gateway/deploy/host/ab-autodeploy.timer.in': '42cfc6698b1168eceededd0baf3a35024ecc30b5f8b6b70f55fd9d25675f5b0d', 'remote_gateway/deploy/host/ab-gateway-live.service.in': '7ff81c99a37e1f0f40e0f55cc595f09124de0bf111b0dd45d152350ca3de2d96', 'remote_gateway/deploy/host/ab-gateway-stage.service.in': 'b76128eb376f3c7045272e65ed30936c2f20817932173d834e6643db1b76e9ac', 'remote_gateway/deploy/host/ab-harness-live.service.in': 'cef391c1f6758f4fd4781534e224c64b67e38c9e67e55de5173d756036bfdb1b', 'remote_gateway/deploy/host/ab-harness-stage.service.in': '322aec7c230a010a0715de120615553b2c0904020ca2726055c20c62d3d63408', 'remote_gateway/deploy/host/ab-tunnel-live.service.in': '3514b0c64a995f2669fb6e4771a73492c68715e6f59e8b5c1d73b9b8327be2ce', 'remote_gateway/deploy/host/abctl.in': '005d81d77bf72f35789a5a90a7c20c0d03a40efb0ed31b3c2486f517c21758b8', 'remote_gateway/deploy/host/gateway.json.in': 'ccfbfbec59ab9071d3fb69824fa9b339e84a8e3786d165b53a24d4d6252faf2b', 'remote_gateway/deploy/host/tunnel-run.sh.in': '249800c8d291259eaf5dd0e53ea9e6aa3f24084737da08daf881179433941eed', 'remote_gateway/deploy/host/ab-gateway-stage2.service.in': 'bc1a0ad16ea67953f324076b29fb69775feab971a8889f6f4914a3a0100c7078', 'remote_gateway/deploy/host/ab-harness-stage2.service.in': '96da36b43a6bc989a65f7755232e01db25214176c1a54c9cbea5c6776052142c', 'remote_gateway/deploy/host/ab-harness-stage2-live.service.in': 'f42b49f7bdd1c96dec0819caae068ee0ca34eabef0b1adb3348cea6659b2b3e1', 'remote_gateway/deploy/host/ab-janitor.service.in': '34375ab73c6c11ec0301d2b711782dc764fb8c520998e67c4901310f78e44460', 'remote_gateway/deploy/host/ab-janitor.timer.in': 'fb310759893037a642256677e4feffbe6b5f5b459f0f73753a40dabc2909c11e'}


def test_remote_host_templates_still_render_without_local_parts():
    # 11-22: the byte pin of Remote files is gone. It was the merge-time proof that local-release left Remote
    # untouched, but kept as a test it refused every later Remote change in Remote's own deploy gate.
    assert {str(p.relative_to(ROOT)) for p in (ROOT/'remote_gateway/deploy/host').glob('*.in')} == {
        name for name in REMOTE_SHA256 if '/host/' in name}
    cfg = dict(ws=Path('/remote/ws'), data=Path('/remote/data'), old_data=Path('/remote/old'),
               stage_data=Path('/remote/stage'), ports=abctl.DEFAULTS['ports'])
    units = abctl.render_units(cfg, ROOT)
    assert set(units) == {Path(name).name[:-3] for name in REMOTE_SHA256 if name.endswith('.in')}
    assert all(not re.search(r'@[A-Z_]+@', value) for value in units.values())
    assert not any('localctl' in value or 'run_local_harness' in value for value in units.values())


def test_initial_adopt_uses_main_commit_and_the_existing_main_baseline(host, monkeypatch):
    cfg, repo = host
    expected = git(repo, 'rev-parse', 'HEAD')
    monkeypatch.setattr(ctl, 'release_checks', lambda cfg, tree: None)
    monkeypatch.setattr(ctl, 'restart_and_check', lambda cfg: None)
    assert ctl.baseline_tree(cfg) == repo
    assert ctl.cmd_adopt(cfg, opts()) == 0
    assert ctl.live_commit(cfg) == expected
    assert ctl.history(cfg)[-1]['action'] == 'adopt'
    assert git(repo, 'rev-parse', 'HEAD') == expected
    with pytest.raises(SystemExit, match='already exists'): ctl.cmd_adopt(cfg, opts())


def test_first_test_uses_main_ui_failures_as_baseline(host, monkeypatch):
    cfg, repo = host
    _, tree = ctl.release_for(cfg, 'main')
    seen = []
    monkeypatch.setattr(ctl, 'run', lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, 'passed', ''))
    monkeypatch.setattr(ctl, 'baseline', lambda cfg, sha, base: seen.append(base) or ['existing failure'])
    monkeypatch.setattr(ctl, 'ui_failures', lambda tree: ['existing failure'])
    assert ctl.test_tree(cfg, tree) is None and seen == [repo]
    monkeypatch.setattr(ctl, 'ui_failures', lambda tree: ['existing failure', 'new failure'])
    assert 'new failure' in ctl.test_tree(cfg, tree)


def test_named_and_default_rollback_share_idle_and_switch_path(host, monkeypatch):
    cfg, _ = host
    _, old = ctl.release_for(cfg, 'main~1')
    _, live = ctl.release_for(cfg, 'main'); ctl.point_live(cfg, live)
    ctl.atomic_json(cfg['state']/'history.json', [dict(previous=str(old))])
    calls = []
    monkeypatch.setattr(ctl, 'wait_idle', lambda cfg, args: calls.append('idle'))
    monkeypatch.setattr(ctl, 'restart_and_check', lambda cfg: calls.append(cfg['live'].resolve()))
    assert ctl.cmd_rollback(cfg, opts()) == 0 and calls == ['idle', old]
    assert ctl.cmd_rollback(cfg, opts(release=live.name)) == 0 and calls[-2:] == ['idle', live]
    with pytest.raises(ValueError, match='release directory'): ctl.cmd_rollback(cfg, opts(release=str(cfg['repo'])))


def test_switch_health_timeout_rolls_back_using_stubbed_systemctl_socket_and_http(host, monkeypatch):
    cfg, _ = host
    _, old = ctl.release_for(cfg, 'main~1'); ctl.point_live(cfg, old)
    sha, new = ctl.release_for(cfg, 'main')
    elapsed, restarts, requests = [0.0], [], []
    monkeypatch.setattr(ctl.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(ctl.time, 'sleep', lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
    monkeypatch.setattr(ctl, 'systemctl', lambda *a, **kw: restarts.append((a, cfg['live'].resolve())))
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *exc): pass
    monkeypatch.setattr(ctl.socket, 'create_connection', lambda address, timeout: Connection())
    def http(url, timeout):
        requests.append((url, timeout, elapsed[0]))
        return cfg['live'].resolve() == old
    monkeypatch.setattr(ctl, 'http_ok', http)
    with pytest.raises(SystemExit, match='120 s.*rolled back'): ctl.switch(cfg, opts(), sha, new, 'update')
    assert elapsed[0] == 120 and cfg['live'].resolve() == old
    assert restarts == [(('restart', 'attentionbench-8769'), new), (('restart', 'attentionbench-8769'), old)]
    assert all(0 < timeout <= 5 for url, timeout, at in requests)
    assert requests[-1][0].endswith('/api/dev-memories')


def test_missing_runs_root_blocks_switch_instead_of_declaring_idle(host):
    cfg, _ = host
    cfg['dev_v2_root'].rmdir()
    count, detail = ctl.busy(cfg)
    assert count and 'daily experiments root is missing' in detail


def test_local_release_checks_never_remember_a_pass(host, monkeypatch):
    """11-24: abctl remembers passes by tree + live commit; localctl's copy of release_checks turns that off."""
    import types
    checks = types.FunctionType(abctl.release_checks.__code__, dict(vars(abctl), passed_key=lambda cfg, tree: None))
    ran = []
    g = checks.__globals__
    g.update(test_tree=lambda *a: ran.append(1), perf_tree=lambda *a: None, old_run_tree=lambda *a: None)
    cfg = {}   # no 'state': nothing may be read or written
    assert checks(cfg, '.') is None and checks(cfg, '.') is None and len(ran) == 2
