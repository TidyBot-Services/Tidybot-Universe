"""abctl offline checks: templates, release worktrees, the live symlink, the deploy lock and the drop guard."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import os
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('abctl', ROOT/'remote_gateway/deploy/abctl.py')
abctl = importlib.util.module_from_spec(spec);spec.loader.exec_module(abctl)


def git(*args, cwd):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def host(tmp_path, monkeypatch):
    """A fake host: a central bare repo with two commits on main, a workspace and data folders."""
    ws, data = tmp_path/'ws', tmp_path/'data'
    (ws/'repos').mkdir(parents=True);data.mkdir()
    src = tmp_path/'src';src.mkdir()
    git('init', '-q', '-b', 'main', cwd=src)
    for n in (1, 2):
        (src/'f.txt').write_text(str(n))
        git('add', '-A', cwd=src);git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', f'c{n}', cwd=src)
    (ws/'git').mkdir()
    git('clone', '-q', '--bare', str(src), str(ws/'git/attentionbench.git'), cwd=tmp_path)
    git('--git-dir', str(ws/'git/attentionbench.git'), 'remote', 'remove', 'origin', cwd=tmp_path)  # tests that want one add it
    monkeypatch.setattr(abctl, 'HOME', tmp_path)
    monkeypatch.setattr(abctl, 'DEFAULTS', dict(abctl.DEFAULTS, ws=str(ws), data=str(data), stage_data=str(tmp_path/'test'), stage2_data=str(tmp_path/'stage2')))
    monkeypatch.setattr(abctl, '_processes', lambda: iter(()))
    return abctl.config(), src


def test_templates_render_every_placeholder(host):
    cfg, _ = host
    units = abctl.render_units(cfg, ROOT)
    assert set(units) == {'ab-gateway-live.service', 'ab-harness-live.service', 'ab-harness-stage.service', 'ab-tunnel-live.service', 'tunnel-run.sh', 'abctl',
                          'ab-autodeploy.service', 'ab-autodeploy.timer', 'ab-janitor.service', 'ab-janitor.timer', 'ab-gateway-stage.service', 'gateway.json',
                          'ab-harness-stage2.service', 'ab-harness-stage2-live.service', 'ab-gateway-stage2.service'}
    assert f'{cfg["ws"]}/repos/attentionbench-stage/remote_gateway/deploy/run_host_harness.py' in units['ab-harness-stage.service'], 'staging runs its own link'
    assert f'--code {cfg["ws"]}/repos/attentionbench-stage' in units['ab-harness-stage.service']
    assert 'secrets/parcc.key' in units['ab-harness-stage.service'] and '--run-slots 20' in units['ab-harness-stage.service'], 'same key and slots ceiling as the public harness (the gateway decides how many run)'
    assert all('--sim-slots 7' in units[name] for name in ('ab-harness-stage.service', 'ab-harness-live.service'))
    assert f'{cfg["stage_data"]}/gateway.json serve' in units['ab-gateway-stage.service'] and '8862' in units['ab-gateway-stage.service']
    for name in ('ab-harness-stage.service', 'ab-gateway-stage.service'):  # 11-23: abctl stage writes stage.env
        assert f'EnvironmentFile=-{cfg["stage_data"]}/stage.env' in units[name] and 'Environment=STAGE_WRAP=\n' in units[name], name
    assert f'Environment=STAGE_SOURCE={cfg["stage_data"]}\n' in units['ab-harness-stage.service'], 'without stage.env: its own data, as before'
    assert f'{cfg["ws"]}/repos/attentionbench/remote_gateway/deploy/abctl.py autodeploy run' in units['ab-autodeploy.service']
    for name, text in units.items():
        assert not re.search(r'@[A-Z_]+@', text), name
    assert '--key-source stdin' in units['ab-harness-live.service'] and 'secrets/parcc.key' in units['ab-harness-live.service']
    assert 'secrets' in units['ab-harness-live.service'].split('ATTENTION_PREFLIGHT_HIDDEN_PATHS=')[1].splitlines()[0], 'agents never see the key folder'
    assert f'{cfg["ws"]}/repos/attentionbench/remote_gateway/deploy/abctl.py' in units['abctl'], 'abctl runs from the live release'


def test_release_is_a_worktree_and_live_switch_is_atomic(host):
    cfg, src = host
    commit, tree = abctl.release_for(cfg, 'main')
    assert (tree/'.git').is_file() and (tree/'f.txt').read_text() == '2'
    assert abctl.release_for(cfg, 'main') == (commit, tree), 'the same commit reuses its release'
    first, old = abctl.release_for(cfg, 'main~1')
    abctl.point_live(cfg, old);assert cfg['live'].resolve() == old
    abctl.point_live(cfg, tree);assert cfg['live'].resolve() == tree and abctl.live_commit(cfg) == commit
    assert not cfg['live'].with_name('.attentionbench.next').exists()


def test_deploy_refuses_a_ref_that_drops_live_changes(host, monkeypatch, capsys):
    cfg, src = host
    _, tree = abctl.release_for(cfg, 'main');abctl.point_live(cfg, tree)
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:pytest.fail('must stop before testing'))
    args = abctl.argparse.Namespace(ref='main~1', allow_drop=False, now=False, wait_hours=None, by='t')
    assert abctl.cmd_deploy(cfg, args) == 1
    assert 'drops changes that are live now' in capsys.readouterr().out


def test_failed_tests_never_switch(host, monkeypatch):
    cfg, src = host
    _, live = abctl.release_for(cfg, 'main~1');abctl.point_live(cfg, live)
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:'UI tests that pass on the live release fail here:\n  x')
    monkeypatch.setattr(abctl, 'switch', lambda *a:pytest.fail('must not switch'))
    assert abctl.cmd_deploy(cfg, abctl.argparse.Namespace(ref='main', allow_drop=False, now=False, wait_hours=None, by='t')) == 1
    assert cfg['live'].resolve() == live
    row = json.loads((cfg['state']/'deploy.log').read_text().splitlines()[-1])
    assert row['result'] == 'tests failed' and row['by'] == 't'


def test_one_deploy_at_a_time(host):
    cfg, _ = host
    args = abctl.argparse.Namespace(by='a')
    with abctl.Lock(cfg, args, 'deploy'):
        with pytest.raises(SystemExit, match='another deploy is running'):
            with abctl.Lock(cfg, abctl.argparse.Namespace(by='b'), 'deploy'):pass
    with abctl.Lock(cfg, args, 'deploy'):pass  # released


def test_prune_keeps_live_and_original(host):
    cfg, src = host
    cfg['keep_releases'] = 2
    original = cfg['releases']/'original-20261109';original.mkdir(parents=True)
    trees = [abctl.release_for(cfg, ref)[1] for ref in ('main~1', 'main')]
    abctl.point_live(cfg, trees[1]);abctl.prune(cfg)
    assert original.exists() and trees[1].exists()


def test_ui_failure_names_are_parsed(monkeypatch, tmp_path):
    (tmp_path/'benchmarks/attention_harness/tests').mkdir(parents=True)
    fake = subprocess.CompletedProcess([], 1, stdout=f'ok 1 - a\nnot ok 2 - b thing\n  not ok 3 - c\nnot ok 4 - {tmp_path.resolve()}/t/x.cjs\n', stderr='')
    monkeypatch.setattr(abctl, 'run', lambda *a, **k:fake)
    assert abctl.ui_failures(tmp_path) == ['b thing', 'c', 't/x.cjs'], 'absolute file names lose the release folder'


def test_ui_tests_run_with_paths_relative_to_the_release(monkeypatch, tmp_path):
    (tmp_path/'benchmarks/attention_harness/tests').mkdir(parents=True);(tmp_path/'benchmarks/attention_harness/tests/a.cjs').write_text('')
    seen = []
    monkeypatch.setattr(abctl, 'run', lambda cmd, **k:seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, stdout='', stderr=''))
    abctl.ui_failures(tmp_path)
    assert seen[0][2:] == ['benchmarks/attention_harness/tests/a.cjs'], 'names must not depend on the release folder'


def test_prune_never_removes_the_rollback_target(host):
    cfg, src = host
    cfg['keep_releases'] = 2
    prev = abctl.release_for(cfg, 'main~1')[1]
    git('-C', str(src), 'commit', '--allow-empty', '-qm', 'c3', '-c', cwd=src) if False else None
    live = abctl.release_for(cfg, 'main')[1]
    abctl.point_live(cfg, live)
    (cfg['state']).mkdir(parents=True, exist_ok=True)
    (cfg['state']/'history.json').write_text(json.dumps([dict(release=str(live), previous=str(prev), commit='x', at='t')]))
    extra = cfg['releases']/'zz-test';git('--git-dir', str(cfg['bare']), 'worktree', 'add', '--detach', str(extra), 'main', cwd=cfg['ws'])
    abctl.prune(cfg)
    assert prev.exists() and live.exists() and not extra.exists(), 'a newer test-only release goes first'


@pytest.mark.parametrize('store', ['live', 'stage', 'daily-experiments'])
@pytest.mark.parametrize('layout', [
    'frame-cleanup.json',
    'cells/'+'b'*64+'/frame-cleanup.json',
    'artifacts/devexp-one/frame-cleanup.json',
    'artifacts/devexp-one/cells/'+'b'*64+'/frame-cleanup.json',
])
def test_cleanup_receipts_and_processes_count_as_busy(host, monkeypatch, store, layout):
    cfg, _ = host
    if store == 'daily-experiments':
        runs_root = cfg['ws']/'daily-experiments'
        cfg['runs_roots'] = [runs_root]
    else:
        runs_root = cfg['data']/'harness/runs' if store == 'live' else cfg['stage_data']/'runs'
    receipt = runs_root/'devexp-one'/layout;receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps(dict(status='in_progress')))
    assert abctl.cleanup_workers(cfg) == (1,['devexp-one'])
    monkeypatch.setattr(abctl, '_processes', lambda: iter([(Path('/proc/123'),
        ['python', '-m', 'benchmarks.attention_harness.frame_cleanup', str(receipt.parent), '0'])]))
    assert abctl.cleanup_workers(cfg) == (1,['devexp-one'])
    receipt.write_text(json.dumps(dict(status='completed')))
    assert abctl.cleanup_workers(cfg) == (1,['devexp-one'])
    monkeypatch.setattr(abctl, '_processes', lambda: iter(()))
    assert abctl.cleanup_workers(cfg) == (0,[])


def test_wait_idle_waits_for_receipt_without_process(host, monkeypatch, capsys):
    cfg, _ = host
    receipt=cfg['stage_data']/('runs/devexp-interrupted/artifacts/devexp-interrupted/cells/'+'b'*64+'/frame-cleanup.json');receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps(dict(status='in_progress')))
    monkeypatch.setattr(abctl, 'workers', lambda:(0,[]))
    monkeypatch.setattr(abctl, 'run', lambda *a,**kw:subprocess.CompletedProcess([],1,stdout='',stderr=''))
    sleeps=[]
    def tick(seconds):
        sleeps.append(seconds);receipt.write_text(json.dumps(dict(status='completed')))
    monkeypatch.setattr(abctl.time,'sleep',tick)
    abctl.wait_idle(cfg,abctl.argparse.Namespace(now=False,wait_hours=1))
    assert sleeps==[120] and 'cleaning frames 1 (devexp-interrupted)' in capsys.readouterr().out


def test_now_mentions_cleanup_and_requires_confirmation(host, monkeypatch):
    cfg, _ = host
    monkeypatch.setattr(abctl, 'workers', lambda:(0,[]))
    monkeypatch.setattr(abctl, 'cleanup_workers', lambda cfg:(1,['devexp-cleaning']))
    prompts=[];monkeypatch.setattr(abctl,'confirm',lambda question:prompts.append(question) or False)
    with pytest.raises(SystemExit,match='not deployed'):
        abctl.wait_idle(cfg,abctl.argparse.Namespace(now=True,wait_hours=None))
    assert 'cleaning frames 1 (devexp-cleaning)' in prompts[0] and 'interrupts frame cleanup' in prompts[0]


@pytest.mark.parametrize('contents', ['{', '[]'])
def test_cleanup_scan_does_not_ignore_bad_receipt(host,monkeypatch,contents):
    cfg,_=host
    receipt=cfg['stage_data']/('runs/devexp-bad/artifacts/devexp-bad/cells/'+'b'*64+'/frame-cleanup.json')
    receipt.parent.mkdir(parents=True);receipt.write_text(contents)
    monkeypatch.setattr(abctl,'run',lambda *a,**kw:subprocess.CompletedProcess([],1,stdout='',stderr=''))
    assert abctl.cleanup_workers(cfg)==(1,['devexp-bad:unreadable-cleanup'])


def test_cleanup_scan_stays_out_of_cell_contents(host,monkeypatch):
    cfg,_=host
    cell=cfg['data']/('harness/runs/devexp-one/artifacts/devexp-one/cells/'+'b'*64)
    receipt=cell/'v0001/frame-cleanup.json';receipt.parent.mkdir(parents=True);receipt.write_text('{')
    monkeypatch.setattr(abctl,'run',lambda *a,**kw:subprocess.CompletedProcess([],1,stdout='',stderr=''))
    assert abctl.cleanup_workers(cfg)==(0,[])



def _run_tunnel_script(cfg):
    """Render tunnel-run.sh for this fake host and run it with a fake cloudflared that records its arguments."""
    script = cfg['data']/'tunnel-run.sh'
    script.write_text(abctl.render_units(cfg, ROOT)['tunnel-run.sh'])
    fake = cfg['ws']/'tools/bin/cloudflared';fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text('#!/bin/sh\necho "$@" > "$(dirname "$0")/args"\necho "INF |  https://brave-test-words.trycloudflare.com  |"\n')
    fake.chmod(0o755)
    subprocess.run(['bash', str(script)], check=True, capture_output=True, timeout=20)
    return (cfg['ws']/'tools/bin/args').read_text().split(), (cfg['data']/'public-url.txt').read_text().split()[0]


def test_tunnel_runs_the_named_tunnel_at_the_fixed_domain_when_its_credentials_exist(host):
    cfg,_=host
    cred=cfg['data']/'secrets/cloudflare-tunnel.json';cred.parent.mkdir(parents=True);cred.write_text('{}')
    args,url=_run_tunnel_script(cfg)
    assert url=='https://hail-bench.com'
    assert args[:2]==['tunnel','--no-autoupdate'] and 'run' in args and args[-1]=='hail-live'
    assert args[args.index('--credentials-file')+1]==str(cred) and args[args.index('--url')+1]=='http://127.0.0.1:8871'


def test_tunnel_falls_back_to_a_quick_tunnel_without_credentials(host):
    cfg,_=host
    args,url=_run_tunnel_script(cfg)
    assert url=='https://brave-test-words.trycloudflare.com'
    assert 'run' not in args and args[args.index('--url')+1]=='http://127.0.0.1:8871'

def test_status_prints_cleanup_run_ids(host,monkeypatch,capsys):
    cfg,_=host
    cfg['gateway_json'].write_text(json.dumps(dict(min_free_gb=10)))
    monkeypatch.setattr(abctl,'live_commit',lambda cfg:None)
    monkeypatch.setattr(abctl,'systemctl',lambda *a,**kw:'active')
    monkeypatch.setattr(abctl,'listening',lambda port:True)
    monkeypatch.setattr(abctl,'key_loaded',lambda cfg:False)
    monkeypatch.setattr(abctl,'workers',lambda:(0,[]))
    monkeypatch.setattr(abctl,'run',lambda *a,**kw:subprocess.CompletedProcess([],1,stdout='',stderr=''))
    for run_id in ('devexp-a','devexp-b'):
        receipt=cfg['data']/'harness/runs'/run_id/'artifacts'/run_id/'cells'/('b'*64)/'frame-cleanup.json'
        receipt.parent.mkdir(parents=True);receipt.write_text(json.dumps(dict(status='in_progress')))
    abctl.cmd_status(cfg,abctl.argparse.Namespace())
    assert 'cleaning frames 2 (devexp-a devexp-b)' in capsys.readouterr().out


@pytest.mark.parametrize('argv,busy', [
    (['bash', '-c', 'pytest benchmarks/attention_harness/tests/test_frame_cleanup.py'], False),
    (['bash', '-c', 'grep benchmarks.attention_harness.frame_cleanup devexp-false'], False),
    (['pytest', 'benchmarks/attention_harness/tests/test_frame_cleanup.py'], False),
    (['python', '-m', 'pytest', 'benchmarks/attention_harness/tests/test_frame_cleanup.py'], False),
    (['python', '-c', 'pass', 'benchmarks.attention_harness.frame_cleanup'], False),
    (['python', '-m', 'benchmarks.attention_harness.frame_cleanup_extra'], False),
    (['python', 'frame_cleanup.py'], False),
    (['bash', 'frame_cleanup_backfill.py'], False),
    (['python', '-m', 'benchmarks.attention_harness.frame_cleanup', '/runs/devexp-one', '123'], True),
    (['/venv/bin/python3.11', '/tools/frame_cleanup_backfill.py', '--runs-root', '/runs/devexp-one'], True),
    (['python', 'state_log_dedupe.py', '--runs-root=/runs/devexp-one'], True),
])
def test_cleanup_process_argv(tmp_path, monkeypatch, argv, busy):
    proc = tmp_path/'proc'
    (proc/'123').mkdir(parents=True)
    (proc/'123/cmdline').write_bytes(b'\0'.join(os_arg.encode() for os_arg in argv)+b'\0')
    # A live cleanup command belonging to this very process must be ignored.
    own = proc/str(abctl.os.getpid());own.mkdir()
    (own/'cmdline').write_bytes(b'python\0-m\0benchmarks.attention_harness.frame_cleanup\0/runs/devexp-self\0')
    (proc/'456').mkdir()  # A process that exited before cmdline could be read.
    (proc/'789').mkdir();(proc/'789/cmdline').write_bytes(b'')
    processes = abctl._processes
    monkeypatch.setattr(abctl, '_processes', lambda: processes(proc))
    cfg = dict(data=tmp_path/'data', stage_data=tmp_path/'test')
    expected = ['devexp-one' if any('devexp-one' in arg for arg in argv) else 'pid:123'] if busy else []
    assert abctl.cleanup_workers(cfg) == (len(expected), expected)


def test_cleanup_process_without_run_id_reports_pid(tmp_path, monkeypatch):
    monkeypatch.setattr(abctl, '_processes', lambda: iter([(Path('/proc/123'), ['python', 'frame_cleanup_backfill.py'])]))
    assert abctl.cleanup_workers(dict(data=tmp_path, stage_data=tmp_path)) == (1, ['pid:123'])


def _run(cfg, name, release, state, *, test=False):
    import sqlite3
    run = (cfg['stage_data'] if test else cfg['data'])/'harness/runs'/name
    (run/'artifacts'/name).mkdir(parents=True)
    (run/'artifacts'/name/'identity-lock.json').write_text(json.dumps(dict(source_root=str(release))))
    db = sqlite3.connect(run/'ledger.sqlite3');db.execute('CREATE TABLE v2_experiments (id TEXT, payload TEXT)')
    db.execute('INSERT INTO v2_experiments VALUES (?, ?)', (name, json.dumps(dict(state=state))));db.commit();db.close()


def test_prune_keeps_the_release_a_paused_run_needs(host):
    """11-18: three deploys pruned the release a paused run was frozen on, and Resume failed."""
    cfg, src = host
    cfg['keep_releases'] = 1
    paused = abctl.release_for(cfg, 'main~1')[1]
    git('--git-dir', str(cfg['bare']), 'worktree', 'add', '--detach', str(cfg['releases']/'done-run'), 'main~1', cwd=cfg['ws'])
    finished = cfg['releases']/'done-run'
    live = abctl.release_for(cfg, 'main')[1];abctl.point_live(cfg, live)
    _run(cfg, 'devexp-' + 'a' * 24, paused, 'paused')
    _run(cfg, 'devexp-' + 'b' * 24, finished, 'completed', test=True)
    abctl.prune(cfg)
    assert live.exists() and paused.exists(), 'the paused run can still resume'
    assert not finished.exists(), 'a finished run does not hold its release'


def test_an_unreadable_run_keeps_its_release(host):
    cfg, src = host
    cfg['keep_releases'] = 1
    old = abctl.release_for(cfg, 'main~1')[1]
    live = abctl.release_for(cfg, 'main')[1];abctl.point_live(cfg, live)
    run = cfg['data']/'harness/runs'/('devexp-' + 'c' * 24)
    (run/'artifacts'/('devexp-' + 'c' * 24)).mkdir(parents=True)
    (run/'artifacts'/('devexp-' + 'c' * 24)/'identity-lock.json').write_text(json.dumps(dict(source_root=str(old))))
    abctl.prune(cfg)
    assert old.exists()


# 11-22 (user): manager commands run in the live release and must surface gateway CLI failures.
@pytest.mark.parametrize('tail', [['add', 'shared@example.com'], ['add', '--name', 'HAIL admin'], ['code', 'shared@example.com'], ['remove', 'u-one'], ['list'], ['log', '--run', 'devexp-one', '-n', '7'], ['log']])
def test_manager_subcommand_wiring(host, monkeypatch, capsys, tail):
    cfg, _ = host
    seen = []
    monkeypatch.setattr(abctl, 'run', lambda command, **kw:seen.append((command, kw)) or subprocess.CompletedProcess(command, 0, stdout='manager result\n', stderr=''))
    assert abctl.main(['manager', *tail]) == 0
    expected = tail if tail != ['log'] else ['log', '-n', '100']
    assert seen == [([abctl.sys.executable, '-B', '-m', 'remote_gateway', '--config', str(cfg['gateway_json']), 'manager', *expected], dict(cwd=cfg['live'].resolve(), capture_output=True))]
    assert 'manager result' in capsys.readouterr().out


def test_manager_cli_errors_are_not_swallowed(host, monkeypatch):
    monkeypatch.setattr(abctl, 'run', lambda command, **kw:subprocess.CompletedProcess(command, 2, stdout='', stderr='Ambiguous email; use a user id: u-a, u-b'))
    with pytest.raises(SystemExit, match='Ambiguous email; use a user id: u-a, u-b'):
        abctl.main(['manager', 'add', 'shared@example.com'])


def test_manager_add_needs_exactly_one_of_user_or_name(host, monkeypatch):
    monkeypatch.setattr(abctl, 'run', lambda command, **kw:pytest.fail('must not run'))
    for tail in (['add'], ['add', 'x@example.com', '--name', 'HAIL admin']):
        with pytest.raises(SystemExit, match='either EMAIL/ID or --name'):abctl.main(['manager', *tail])


@pytest.mark.parametrize('result', ['pass', 'over-budget', 'crash', 'bad-json', 'empty', 'wrong-shape', 'missing-violations'])
def test_candidate_performance_gate_before_switch(host, monkeypatch, result):
    cfg,_=host
    _,old=abctl.release_for(cfg,'main~1');abctl.point_live(cfg,old)
    _,candidate=abctl.release_for(cfg,'main')
    script=candidate/'scripts/attentionbench/perf_check.py';script.parent.mkdir(parents=True);script.write_text('')
    monkeypatch.setattr(abctl,'test_tree',lambda *a:None)
    monkeypatch.setattr(abctl,'old_run_tree',lambda *a:None)  # the old-run gate has its own tests
    monkeypatch.setattr(abctl,'wait_idle',lambda *a:None)
    original=abctl.run;seen=[];switched=[]
    def run(command,**kw):
        if str(script) not in command:return original(command,**kw)
        seen.append((command,kw))
        assert cfg['live'].resolve()==old
        if result=='crash':raise OSError('check crashed')
        report=[] if result=='wrong-shape' else {} if result=='empty' else dict(rows=[{}],totals=[{}],violations=[])
        if result=='missing-violations':report.pop('violations')
        body='invalid' if result=='bad-json' else json.dumps(report)
        return subprocess.CompletedProcess(command,1 if result=='over-budget' else 0,stdout=body,stderr='')
    monkeypatch.setattr(abctl,'run',run)
    monkeypatch.setattr(abctl,'switch',lambda *a:switched.append(a))
    status=abctl.cmd_deploy(cfg,abctl.argparse.Namespace(ref='main',allow_drop=False,now=False,wait_hours=None,by='t'))
    assert status==(0 if result=='pass' else 1)
    assert bool(switched)==(result=='pass')
    assert '--finished-only' in seen[0][0] and str(candidate) in seen[0][0]
    # Runs the live release cannot render either are skipped, so the live release is the baseline.
    command=seen[0][0];assert command[command.index('--baseline-code-root')+1]==str(old)
    assert seen[0][1]['env']['ATTENTIONBENCH_WORKSPACE']==str(cfg['ws'])


def test_missing_candidate_performance_script_refuses(host):
    cfg,_=host
    _,tree=abctl.release_for(cfg,'main')
    assert 'refused deploy' in abctl.perf_tree(cfg,tree)


# ---------- 11-22: only main goes live; tag, live branch, GitHub backup; autodeploy ----------
def add_commit(src, message):
    (src/'f.txt').write_text(message)
    git('add', '-A', cwd=src);git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', message, cwd=src)


def publish(src, target, branch='main'):
    git('push', '-q', str(target), f'HEAD:refs/heads/{branch}', cwd=src)


def rev(repo, ref):
    return git('--git-dir', str(repo), 'rev-parse', ref, cwd=repo)


def options(**kw):
    return abctl.argparse.Namespace(**dict(dict(ref='main', release=None, allow_drop=False, allow_branch=False, now=False, wait_hours=None, by='t'), **kw))


@pytest.fixture
def github(host, tmp_path):
    """A stand-in for GitHub: a bare copy of the central repo, added to it as origin."""
    cfg, _ = host
    gh = tmp_path/'gh.git'
    git('clone', '-q', '--bare', str(cfg['bare']), str(gh), cwd=tmp_path)
    git('--git-dir', str(cfg['bare']), 'remote', 'add', 'origin', str(gh), cwd=tmp_path)
    return gh


@pytest.fixture
def quiet_switch(monkeypatch):
    """switch() for real, minus the database backup, the service restarts and the host's own run workers."""
    monkeypatch.setattr(abctl, 'backup_db', lambda cfg:'backup')
    monkeypatch.setattr(abctl, 'restart_and_check', lambda cfg:None)
    monkeypatch.setattr(abctl, 'workers', lambda:(0, []))


def test_deploy_refuses_a_branch_that_is_not_on_main(host, monkeypatch, capsys):
    cfg, src = host
    git('checkout', '-qb', 'side', cwd=src);add_commit(src, 'side');publish(src, cfg['bare'], 'side')
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:pytest.fail('must stop before testing'))
    assert abctl.cmd_deploy(cfg, options(ref='side')) == 1
    assert 'is not on main' in capsys.readouterr().out


def test_a_deploy_is_tagged_marked_live_and_pushed(host, github, quiet_switch, monkeypatch):
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main~1')[1])
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.cmd_deploy(cfg, options()) == 0
    main = rev(cfg['bare'], 'main')
    assert rev(cfg['bare'], 'live') == main == rev(github, 'live') == rev(github, 'main')
    tags = git('--git-dir', str(github), 'tag', cwd=src).split()
    assert len(tags) == 1 and tags[0].startswith('deploy/') and rev(github, tags[0]) == main


def test_rollback_moves_live_back_and_turns_autodeploy_off(host, github, quiet_switch, monkeypatch):
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main~1')[1])
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.cmd_deploy(cfg, options()) == 0
    assert abctl.cmd_rollback(cfg, options()) == 0
    assert rev(github, 'live') == rev(cfg['bare'], 'main~1'), 'live may move back on the remote'
    assert any(t.startswith('rollback/') for t in git('--git-dir', str(github), 'tag', cwd=src).split())
    assert cfg['autodeploy_off'].exists(), 'otherwise the next tick deploys the version just rolled back from'


def test_autodeploy_takes_a_merge_from_github_and_deploys_it(host, github, quiet_switch, monkeypatch):
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    add_commit(src, 'merged on github');publish(src, github)
    tested = []
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) and None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    new = rev(github, 'main')
    assert rev(cfg['bare'], 'main') == new and abctl.live_commit(cfg) == new and len(tested) == 1
    assert abctl.autodeploy_state(cfg)['status'] == 'live'
    row = json.loads((cfg['state']/'deploy.log').read_text().splitlines()[-1])
    assert row['action'] == 'autodeploy' and row['by'] == 'autodeploy'
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0 and len(tested) == 1, 'nothing new: no second test run'


def test_autodeploy_skips_docs_only_and_does_not_repeat_it(host, github, quiet_switch, monkeypatch, capsys):
    cfg, src = host
    live, old = abctl.release_for(cfg, 'main');abctl.point_live(cfg, old)
    (src/'notes').mkdir();(src/'notes/x.md').write_text('notes')
    (src/'CLAUDE.md').write_text('instructions')
    git('add', '-A', cwd=src);git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', 'docs only', cwd=src)
    publish(src, github)
    monkeypatch.setattr(abctl, 'release_for', lambda *a:pytest.fail('must not prepare a docs-only release'))
    monkeypatch.setattr(abctl, 'release_checks', lambda *a:pytest.fail('must not test docs-only changes'))
    monkeypatch.setattr(abctl, 'switch', lambda *a:pytest.fail('must not switch docs-only changes'))
    monkeypatch.setattr(abctl, 'restart_and_check', lambda *a:pytest.fail('must not restart for docs-only changes'))
    capsys.readouterr()
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    new = rev(github, 'main')
    state = abctl.autodeploy_state(cfg)
    detail = f'2 doc files changed since live {live[:12]}; live stays on the previous code release'
    assert state['commit'] == new and state['status'] == 'docs-only' and state['detail'] == detail
    assert abctl.live_commit(cfg) == live and cfg['live'].resolve() == old
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith('autodeploy:')] == [f'autodeploy: {new[:12]} docs-only: {detail}']
    saved = cfg['autodeploy_state'].read_text()
    original_git = abctl.git
    def no_diff(cfg, *args, **kw):
        assert args[0] != 'diff', 'a docs-only commit is not checked again'
        return original_git(cfg, *args, **kw)
    monkeypatch.setattr(abctl, 'git', no_diff)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert capsys.readouterr().out == '' and cfg['autodeploy_state'].read_text() == saved
    assert abctl.live_commit(cfg) == live and cfg['live'].resolve() == old


@pytest.mark.parametrize('path', ['docs/something.md', 'remote_gateway/foo.md'])
def test_autodeploy_deploys_subdirectory_markdown(host, github, quiet_switch, monkeypatch, path):
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    target = src/path;target.parent.mkdir(parents=True);target.write_text('runtime document')
    git('add', '-A', cwd=src);git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', 'runtime markdown', cwd=src)
    publish(src, github)
    tested = []
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) and None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert abctl.live_commit(cfg) == rev(github, 'main') and len(tested) == 1
    assert abctl.autodeploy_state(cfg)['status'] == 'live'
    assert (cfg['live']/path).read_text() == 'runtime document'


def test_autodeploy_deploys_code_after_docs_only(host, github, quiet_switch, monkeypatch):
    cfg, src = host
    live, old = abctl.release_for(cfg, 'main');abctl.point_live(cfg, old)
    (src/'notes').mkdir();(src/'notes/x.md').write_text('notes')
    git('add', '-A', cwd=src);git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '-qm', 'docs only', cwd=src)
    publish(src, github)
    tested = []
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) and None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert abctl.live_commit(cfg) == live and not tested
    assert abctl.autodeploy_state(cfg)['status'] == 'docs-only'
    add_commit(src, 'code after docs');publish(src, github)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    new = rev(github, 'main')
    assert abctl.live_commit(cfg) == new and len(tested) == 1
    assert abctl.autodeploy_state(cfg)['status'] == 'live'
    assert (cfg['live']/'notes/x.md').read_text() == 'notes'
    assert (cfg['live']/'f.txt').read_text() == 'code after docs'


@pytest.mark.parametrize('listing', ['empty', 'failed', 'os-error', 'no-live'])
def test_autodeploy_falls_through_when_doc_diff_is_unavailable(host, github, quiet_switch, monkeypatch, listing):
    cfg, src = host
    if listing != 'no-live':abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    else:
        original_live_commit = abctl.live_commit
        monkeypatch.setattr(abctl, 'live_commit', lambda cfg:original_live_commit(cfg) if cfg['live'].exists() else None)
    git('-c', 'user.name=t', '-c', 'user.email=t@x', 'commit', '--allow-empty', '-qm', 'empty commit', cwd=src)
    publish(src, github)
    original_git = abctl.git
    def diff_listing(cfg, *args, **kw):
        if args[0] == 'diff':
            assert listing != 'no-live', 'no diff without a live commit'
            if listing == 'failed':raise SystemExit('diff failed')
            if listing == 'os-error':raise OSError('cannot run git diff')
        return original_git(cfg, *args, **kw)
    monkeypatch.setattr(abctl, 'git', diff_listing)
    tested = []
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) and None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert abctl.live_commit(cfg) == rev(github, 'main') and len(tested) == 1
    assert abctl.autodeploy_state(cfg)['status'] == 'live'


def test_autodeploy_waits_for_runs_and_never_retries_a_failed_commit(host, quiet_switch, monkeypatch):
    cfg, src = host
    old = abctl.release_for(cfg, 'main~1')[1];abctl.point_live(cfg, old)
    tested = []
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) and None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'busy', lambda cfg:(1, '1 run worker(s) executing (devexp-a)'))
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert cfg['live'].resolve() == old and abctl.autodeploy_state(cfg)['status'] == 'waiting'
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0 and len(tested) == 1, 'a tested commit is not tested again while waiting'
    monkeypatch.setattr(abctl, 'busy', lambda cfg:(0, ''))
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0 and abctl.live_commit(cfg) == rev(cfg['bare'], 'main')
    add_commit(src, 'broken');publish(src, cfg['bare'])
    monkeypatch.setattr(abctl, 'test_tree', lambda cfg, tree:tested.append(tree) or 'gateway tests failed')
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 1 and abctl.autodeploy_state(cfg)['status'] == 'failed'
    count = len(tested)
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0 and len(tested) == count, 'a failed commit is not tried again'


def test_autodeploy_stops_when_off_or_when_main_diverged(host, github, monkeypatch):
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:pytest.fail('must not test'))
    assert abctl.cmd_autodeploy(cfg, options(action='off', reason='maintenance')) == 0
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 0
    assert abctl.cmd_autodeploy(cfg, options(action='on', reason=None)) == 0 and not cfg['autodeploy_off'].exists()
    add_commit(src, 'on github');publish(src, github)
    git('reset', '-q', '--hard', 'HEAD~1', cwd=src);add_commit(src, 'here');publish(src, cfg['bare'])
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 1
    state = abctl.autodeploy_state(cfg)
    assert state['status'] == 'blocked' and 'diverged' in state['detail']


def test_sync_leaves_main_alone_while_a_worktree_has_it_checked_out(host, github, tmp_path):
    cfg, src = host
    add_commit(src, 'on github');publish(src, github)
    before = rev(cfg['bare'], 'main')
    git('--git-dir', str(cfg['bare']), 'worktree', 'add', '-q', str(tmp_path/'wt'), 'main', cwd=tmp_path)
    assert 'checked out' in abctl.sync_main(cfg) and rev(cfg['bare'], 'main') == before


# ---------- 11-22: the page performance gate also guards abctl test and autodeploy ----------
def over_budget_run(monkeypatch, cfg, tree, seen):
    script = tree/'scripts/attentionbench/perf_check.py';script.parent.mkdir(parents=True, exist_ok=True);script.write_text('')
    original = abctl.run
    def run(command, **kw):
        if str(script) not in command:return original(command, **kw)
        seen.append(command)
        report = dict(rows=[{}], totals=[{}], violations=['devexp-a first screen cold 3.5s / warm 1.2s exceeds 3s / 1s'])
        return subprocess.CompletedProcess(command, 1, stdout=json.dumps(report), stderr='')
    monkeypatch.setattr(abctl, 'run', run)


def test_autodeploy_refuses_a_release_over_the_performance_budget(host, quiet_switch, monkeypatch):
    cfg, src = host
    old = abctl.release_for(cfg, 'main~1')[1];abctl.point_live(cfg, old)
    commit, tree = abctl.release_for(cfg, 'main')
    seen = []
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    over_budget_run(monkeypatch, cfg, tree, seen)
    monkeypatch.setattr(abctl, 'busy', lambda cfg:(0, ''))
    assert abctl.autodeploy_tick(cfg, options(by=None)) == 1
    assert seen and str(tree) in seen[0], 'the perf gate ran on the candidate release'
    assert cfg['live'].resolve() == old, 'live stays on the old release'
    state = abctl.autodeploy_state(cfg)
    assert state['status'] == 'failed' and 'Performance gate refused' in state['detail']
    row = json.loads((cfg['state']/'deploy.log').read_text().splitlines()[-1])
    assert row['action'] == 'autodeploy' and row['result'] == 'tests failed'


def test_abctl_test_runs_the_performance_gate(host, monkeypatch):
    cfg, _ = host
    commit, tree = abctl.release_for(cfg, 'main')
    seen = []
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    over_budget_run(monkeypatch, cfg, tree, seen)
    assert abctl.cmd_test(cfg, abctl.argparse.Namespace(ref='main')) == 1 and seen


# ---------- 11-22: staging (test harness 8860 + its gateway 8862), up only while someone tests ----------
PUBLIC_GATEWAY = dict(state_dir='/data/gateway-state', upstream='http://127.0.0.1:8870', ui_dir='/ws/repos/attentionbench/ui', host_id='campus-qifei',
                      listen_host='127.0.0.1', listen_port=8871, cookie_secure=True, trusted_proxy=False, disk_path='/data/harness', min_free_gb=20,
                      retention_days=7, stop_files=['/data/stop-new-runs'],
                      lab_codex=dict(model='gpt-6.1-sol', effort='high', runs_per_day=10, stop_percent=77), limits=dict(runs_per_day=10, active_runs=2))


@pytest.fixture
def staging(host, monkeypatch):
    """The public gateway's config in place; staging's units recorded instead of run."""
    cfg, src = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main~1')[1])
    cfg['gateway_json'].write_text(json.dumps(PUBLIC_GATEWAY))
    calls = []
    monkeypatch.setattr(abctl, 'systemctl', lambda *a, check=True:calls.append(a) or '')
    monkeypatch.setattr(abctl, 'listening', lambda port:True)
    monkeypatch.setattr(abctl, 'http_ok', lambda url:True)
    monkeypatch.setattr(abctl.time, 'sleep', lambda s:None)
    monkeypatch.setattr(abctl, 'workers', lambda:(0, []))
    units = abctl.render_units(cfg, ROOT);(abctl.HOME/'.config/systemd/user').mkdir(parents=True)
    for unit in cfg['stage_units']:(abctl.HOME/'.config/systemd/user'/f'{unit}.service').write_text(units[f'{unit}.service'])
    return cfg, src, calls


def started(calls):
    return [a[1] for a in calls if a[0] == 'restart']


def test_staging_uses_the_public_settings_with_its_own_port_and_data(staging):
    cfg, src, _ = staging
    (cfg['stage_data']).mkdir();(cfg['stage_data']/'gateway.secret').write_bytes(b's'*64)
    abctl.write_stage_config(cfg)
    conf = json.loads(cfg['stage_gateway_json'].read_text())
    for key in ('lab_codex', 'limits', 'min_free_gb', 'disk_path', 'retention_days'):assert conf[key] == PUBLIC_GATEWAY[key], key
    assert conf['listen_port'] == 8862 and conf['upstream'] == 'http://127.0.0.1:8860' and conf['host_id'] == 'stage' and conf['cookie_secure'] is False
    assert conf['state_dir'] == str(cfg['stage_data']/'gateway-state') and conf['stop_files'] == [str(cfg['stage_data']/'stop-new-runs')]
    assert conf['ui_dir'].startswith(str(cfg['stage'])), 'the staging UI comes from the staged code'
    secret = cfg['stage_data']/'gateway-state/gateway.secret'
    assert secret.read_bytes() == b's'*64 and (secret.stat().st_mode & 0o077) == 0
    from remote_gateway import config as gateway_config
    gateway_config.load(cfg['stage_gateway_json'])  # a valid gateway configuration
    public = json.loads(cfg['gateway_json'].read_text());public['limits']['runs_per_day'] = 3;cfg['gateway_json'].write_text(json.dumps(public))
    abctl.write_stage_config(cfg)
    assert json.loads(cfg['stage_gateway_json'].read_text())['limits']['runs_per_day'] == 3, 'a change on the public site reaches staging'


def test_staging_starts_on_a_branch_and_goes_down(staging):
    cfg, src, calls = staging
    assert abctl.stage_line(cfg).startswith('down')
    git('checkout', '-qb', 'feature', cwd=src);add_commit(src, 'feature');publish(src, cfg['bare'], 'feature')
    assert abctl.cmd_stage(cfg, options(target='feature', now=False)) == 0
    assert cfg['stage'].resolve().name == rev(cfg['bare'], 'feature')[:12] and started(calls) == ['ab-harness-stage', 'ab-gateway-stage']
    assert abctl.stage_up(cfg) and 'feature' in abctl.stage_line(cfg) and cfg['stage_gateway_json'].exists()
    assert cfg['live'].resolve().name != rev(cfg['bare'], 'feature')[:12], 'the public site is untouched'
    assert abctl.cmd_stage(cfg, options(target='down', now=False)) == 0
    assert not abctl.stage_up(cfg) and [a[1] for a in calls if a[0] == 'stop'] == ['ab-gateway-stage', 'ab-harness-stage']
    with pytest.raises(SystemExit, match='stage down'):abctl.cmd_stage(cfg, options(target='live', now=False))


def test_a_staging_start_that_fails_goes_back(staging, monkeypatch):
    cfg, src, calls = staging
    monkeypatch.setattr(abctl, 'http_ok', lambda url:False)
    monkeypatch.setattr(abctl.time, 'time', iter(range(0, 10**6, 100)).__next__)  # each health check is past the deadline
    assert abctl.cmd_stage(cfg, options(target='main', now=False)) == 1
    assert not abctl.stage_up(cfg) and ('stop', 'ab-harness-stage') in calls, 'it was down, so it stays down'
    monkeypatch.setattr(abctl, 'http_ok', lambda url:True);monkeypatch.setattr(abctl.time, 'time', lambda:0.0)
    assert abctl.cmd_stage(cfg, options(target='main~1', now=False)) == 0
    up_on = cfg['stage'].resolve()
    monkeypatch.setattr(abctl, 'start_stage', lambda cfg, live_data=False:None if cfg['stage'].resolve() == up_on else 'not healthy after 90 s: port 8862')
    assert abctl.cmd_stage(cfg, options(target='main', now=False)) == 1
    assert cfg['stage'].resolve() == up_on and abctl.stage_state(cfg)['ref'] == 'main~1', 'it was up, so it goes back'


def test_staging_will_not_stop_its_own_runs(staging, monkeypatch, capsys):
    cfg, src, calls = staging
    (cfg['stage_data']/'runs/devexp-stage').mkdir(parents=True)
    monkeypatch.setattr(abctl, 'workers', lambda:(1, ['devexp-stage']))
    assert abctl.cmd_stage(cfg, options(target='down', now=False)) == 1 and not calls
    assert 'staging runs executing' in capsys.readouterr().out


def test_deploys_never_touch_staging_and_its_runs_never_hold_them_up(staging, quiet_switch, monkeypatch):
    cfg, src, calls = staging
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)  # the page performance gate has its own tests
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.cmd_stage(cfg, options(target='main~1', now=False)) == 0
    staged = cfg['stage'].resolve()
    (cfg['stage_data']/'runs/devexp-stage').mkdir(parents=True)
    monkeypatch.setattr(abctl, 'workers', lambda:(1, ['devexp-stage']))
    assert abctl.busy(cfg)[0] == 0, 'a staging run does not count'
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    count = len(calls)
    assert abctl.cmd_deploy(cfg, options()) == 0
    assert cfg['stage'].resolve() == staged and not [a for a in calls[count:] if 'ab-harness-stage' in a or 'ab-gateway-stage' in a]
    abctl.prune(cfg);assert staged.exists(), 'the release staging runs is never pruned'


def test_install_leaves_staging_off_at_boot(host, monkeypatch):
    cfg, _ = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    calls = []
    monkeypatch.setattr(abctl, 'systemctl', lambda *a, check=True:calls.append(a) or 'enabled')
    monkeypatch.setattr(abctl, 'cmd_doctor', lambda cfg, args:0)
    cfg['key_file'].parent.mkdir(parents=True);cfg['key_file'].write_text('k\n')  # install would ask for it
    assert abctl.cmd_install(cfg, abctl.argparse.Namespace(dry_run=False)) == 0
    assert ('disable', 'ab-harness-stage') in calls and ('disable', 'ab-gateway-stage') in calls
    assert not any(a[0] == 'enable' and a[1] in cfg['stage_units'] for a in calls)


# ---------- 11-23: the PARCC key check follows a symlinked data dir ----------
@pytest.mark.parametrize('store_via', ['real path', 'symlink'])
def test_key_check_finds_the_harness_when_the_data_dir_is_a_symlink(tmp_path, store_via):
    # 11-22: ab-campus-data became a symlink to ab-live-data; the harness runs with the real path, the check
    # looked for the link's spelling, so every deploy failed "PARCC key in campus harness" and rolled back.
    real = tmp_path/'ab-live-data';(real/'harness').mkdir(parents=True)
    link = tmp_path/'ab-campus-data';link.symlink_to(real.name)
    store = (real if store_via == 'real path' else link)/'harness/attention.sqlite3'
    env = dict(os.environ, PARCC_API_KEY='k'*20)
    fake = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)', 'ui_server', '--store', str(store)], env=env)
    try:
        deadline = time.time() + 10
        while time.time() < deadline and not abctl.key_loaded(dict(data=link)):time.sleep(0.2)
        assert abctl.key_loaded(dict(data=link))
        if store_via == 'real path':assert abctl.key_loaded(dict(data=real))
    finally:
        fake.kill();fake.wait()
    assert not abctl.key_loaded(dict(data=link)), 'no harness, no key'


# ---------- 11-23: the perf gate declares a renamed data dir to its fresh harness processes ----------
@pytest.mark.parametrize('renamed', [True, False])
def test_perf_gate_declares_a_renamed_data_dir(tmp_path, monkeypatch, renamed):
    real = tmp_path/'ab-live-data'; (real/'harness').mkdir(parents=True)
    data = tmp_path/'ab-campus-data'
    if renamed:data.symlink_to(real.name)
    else:data = real
    tree = tmp_path/'release'; script = tree/'scripts/attentionbench/perf_check.py'
    script.parent.mkdir(parents=True); script.write_text('')
    cfg = dict(ws=tmp_path/'ws', data=data, live=tmp_path/'no-live', state=tmp_path/'state')
    seen = {}
    def run(command, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(dict(rows=[{}], totals=[{}], violations=[])), stderr='')
    monkeypatch.setattr(abctl, 'run', run)
    assert abctl.perf_tree(cfg, tree) is None
    alias = seen['env'].get('ATTENTIONBENCH_DATA_ROOT_ALIAS')
    assert alias == (f'{data}/harness={real}/harness' if renamed else None)


# ---------- 11-22: hand-made settings and the public gateway config live in git ----------
def test_harness_settings_that_were_drop_ins_are_in_the_templates(host):
    cfg, _ = host
    units = abctl.render_units(cfg, ROOT)
    for name in ('ab-harness-live.service', 'ab-harness-stage.service'):
        assert 'Environment=ATTENTIONBENCH_RUN_COMPACT=1' in units[name] and 'Environment=ATTENTIONBENCH_FREE_VIEW_MIN_FREE_GB=20' in units[name], name


def test_the_gateway_config_template_is_a_valid_public_config(host):
    cfg, _ = host
    from remote_gateway import config as gateway_config
    path = cfg['data']/'rendered.json';path.write_text(abctl.render_units(cfg, ROOT)['gateway.json'])
    conf = gateway_config.load(path)
    assert conf.listen_port == 8871 and conf.upstream == 'http://127.0.0.1:8870' and conf.cookie_secure is True
    assert conf.state_dir == cfg['data']/'gateway-state' and conf.ui_dir == cfg['ws']/'repos/attentionbench/benchmarks/attention_harness/ui'


def test_a_deploy_writes_the_gateway_config_only_when_its_content_changes(host):
    cfg, _ = host
    text = abctl.render_units(cfg, ROOT)['gateway.json']
    cfg['gateway_json'].write_text(json.dumps(json.loads(text)))  # same content, other formatting
    assert abctl.apply_gateway_config(cfg, ROOT) is None and not (cfg['data']/'gateway-backups').exists()
    old = json.loads(text);old['limits']['runs_per_day'] = 99;cfg['gateway_json'].write_text(json.dumps(old))
    assert json.loads(abctl.apply_gateway_config(cfg, ROOT))['limits']['runs_per_day'] == 99
    assert cfg['gateway_json'].read_text() == text, 'the template wins'
    backups = list((cfg['data']/'gateway-backups/config').iterdir())
    assert len(backups) == 1 and json.loads(backups[0].read_text())['limits']['runs_per_day'] == 99


def test_a_rolled_back_deploy_puts_the_old_gateway_config_back(host, quiet_switch, monkeypatch):
    cfg, _ = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main~1')[1])
    old = json.loads(abctl.render_units(cfg, ROOT)['gateway.json']);old['limits']['runs_per_day'] = 99
    cfg['gateway_json'].write_text(json.dumps(old))
    monkeypatch.setattr(abctl, 'render_units', lambda cfg, tree:{'gateway.json': json.dumps(dict(old, min_free_gb=1))})
    health = iter(['not healthy after 120 s: port 8871', None])
    monkeypatch.setattr(abctl, 'restart_and_check', lambda cfg:next(health))
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    with pytest.raises(SystemExit, match='rolled back'):abctl.cmd_deploy(cfg, options())
    assert json.loads(cfg['gateway_json'].read_text()) == old


def test_install_leaves_an_existing_gateway_config_to_deploys(host, monkeypatch):
    cfg, _ = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    cfg['gateway_json'].write_text('{"hand": "edited"}')
    monkeypatch.setattr(abctl, 'systemctl', lambda *a, check=True:'enabled')
    monkeypatch.setattr(abctl, 'cmd_doctor', lambda cfg, args:0)
    cfg['key_file'].parent.mkdir(parents=True);cfg['key_file'].write_text('k\n')
    assert abctl.cmd_install(cfg, abctl.argparse.Namespace(dry_run=False)) == 0
    assert cfg['gateway_json'].read_text() == '{"hand": "edited"}'


# ---------- 11-23 data-paths.md: the old-run gate (candidate must open what the live release opens) ----------
@pytest.mark.parametrize('result', ['pass', 'regression', 'broken-on-both', 'crash', 'bad-json', 'nonzero-no-report'])
def test_old_run_gate(tmp_path, monkeypatch, result):
    live = tmp_path/'rel-live'; live.mkdir(); link = tmp_path/'live'; link.symlink_to(live)
    tree = tmp_path/'release'; script = tree/'scripts/attentionbench/old_run_check.py'
    script.parent.mkdir(parents=True); script.write_text('')
    cfg = dict(ws=tmp_path/'ws', data=tmp_path/'data', live=link, state=tmp_path/'state')
    monkeypatch.setenv('ATTENTIONBENCH_DATA_ROOT_ALIAS', 'a=b')   # the gate must not inherit a lenient alias
    seen = {}
    def run(command, **kw):
        seen.update(command=command, kw=kw)
        if result == 'crash':raise OSError('boom')
        report = dict(picked=['r1'], checked=4, opened=4, regressions=[], broken_on_both=[])
        if result == 'regression':report.update(opened=3, regressions=[dict(run='r1', kind='video', status=404, url='/x', error='')])
        if result == 'broken-on-both':report.update(opened=3, broken_on_both=[dict(run='r1', kind='video', status=404)])
        body = 'invalid' if result == 'bad-json' else '' if result == 'nonzero-no-report' else json.dumps(report)
        return subprocess.CompletedProcess(command, 1 if result in ('regression', 'nonzero-no-report') else 0, stdout=body, stderr='')
    monkeypatch.setattr(abctl, 'run', run)
    problem = abctl.old_run_tree(cfg, tree)
    assert (problem is None) == (result in ('pass', 'broken-on-both'))   # broken on both is reported, not a regression
    if result == 'regression':assert 'do not open on the candidate' in problem and 'HTTP 404' in problem
    command = seen['command']
    assert command[command.index('--baseline-code-root')+1] == str(live)   # the live release is the baseline
    assert 'ATTENTIONBENCH_DATA_ROOT_ALIAS' not in seen['kw']['env']   # the candidate gets no alias
    assert '--baseline-alias' in command   # the live baseline gets the one the live unit declares


def test_old_run_gate_is_part_of_every_release_check_and_a_missing_script_refuses(host, monkeypatch):
    cfg, _ = host
    _, tree = abctl.release_for(cfg, 'main')
    assert 'no old_run_check.py' in abctl.old_run_tree(cfg, tree)
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:None); monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    assert 'Old-run gate refused' in abctl.release_checks(cfg, tree)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:'Old-run gate refused deploy: x')
    assert abctl.release_checks(cfg, tree) == 'Old-run gate refused deploy: x'

# ---------- 11-22: old runs keep the old data path; the live harness declares it ----------
def test_the_live_harness_declares_the_old_data_name_for_old_runs(host):
    cfg, _ = host
    unit = abctl.render_units(cfg, ROOT)['ab-harness-live.service']
    # the launcher only derived it when started through the old name; the unit now starts through the new one
    assert f'Environment=ATTENTIONBENCH_DATA_ROOT_ALIAS={cfg["old_data"]}/harness={cfg["data"]}/harness' in unit


def test_perf_gate_declares_the_old_data_name_when_data_is_the_real_dir(tmp_path, monkeypatch):
    real = tmp_path/'ab-live-data'; (real/'harness').mkdir(parents=True)
    old = tmp_path/'ab-campus-data'; old.symlink_to(real.name)
    tree = tmp_path/'release'; script = tree/'scripts/attentionbench/perf_check.py'
    script.parent.mkdir(parents=True); script.write_text('')
    seen = {}
    def run(command, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(dict(rows=[{}], totals=[{}], violations=[])), stderr='')
    monkeypatch.setattr(abctl, 'run', run)
    cfg = dict(ws=tmp_path/'ws', data=real, old_data=old, live=tmp_path/'no-live', state=tmp_path/'state')
    assert abctl.perf_tree(cfg, tree) is None
    assert seen['env']['ATTENTIONBENCH_DATA_ROOT_ALIAS'] == f'{old}/harness={real}/harness'
    seen.clear(); cfg['old_data'] = tmp_path/'gone'
    assert abctl.perf_tree(cfg, tree) is None and 'ATTENTIONBENCH_DATA_ROOT_ALIAS' not in seen['env'], 'no link, no alias'


def test_staging_shows_live_data_read_only_by_default_and_keeps_the_mode(staging):
    # 11-23 (yishao): abctl stage <branch> shows the live runs and nothing on staging can change them; --own-data opts out.
    cfg, src, calls = staging
    assert abctl.cmd_stage(cfg, options(target='main', now=False)) == 0
    data = cfg['data'].resolve()
    env = dict(line.split('=', 1) for line in (cfg['stage_data']/'stage.env').read_text().splitlines())
    assert env['STAGE_WRAP'] == f'/usr/bin/bwrap --dev-bind / / --ro-bind {data} {data} --proc /proc --unshare-pid --die-with-parent'
    assert env['STAGE_SOURCE'] == f'{data}/harness' and env['STAGE_HARNESS_ARGS'] == f'--read-only --scratch {cfg["stage_data"]}/live-view'
    assert json.loads(cfg['stage_gateway_json'].read_text())['live_view'] == PUBLIC_GATEWAY['state_dir'] + '/gateway.sqlite3'
    assert 'live data, read-only' in abctl.stage_line(cfg) and started(calls) == ['ab-harness-stage', 'ab-gateway-stage']
    abctl.write_stage_config(cfg)  # what abctl stage invite does
    assert 'live_view' in json.loads(cfg['stage_gateway_json'].read_text()), 'an invite keeps the mode'
    assert abctl.cmd_stage(cfg, options(target='main', now=False, own_data=True)) == 0
    assert (cfg['stage_data']/'stage.env').read_text() == '' and 'live_view' not in json.loads(cfg['stage_gateway_json'].read_text())
    assert abctl.stage_line(cfg).endswith('own data'), '--own-data: staging runs on its own data, as before 11-23'
    assert (cfg['stage_data']/'attention.sqlite3').is_file(), 'a missing (empty) store is made again'
    for target in ('down', 'invite', None):
        with pytest.raises(SystemExit, match='--own-data goes with a branch'):abctl.cmd_stage(cfg, options(target=target, now=False, own_data=True))


def test_staging_on_old_units_refuses_live_data(staging):
    cfg, src, calls = staging
    for unit in cfg['stage_units']:(abctl.HOME/'.config/systemd/user'/f'{unit}.service').unlink()
    with pytest.raises(SystemExit, match='abctl install'):abctl.cmd_stage(cfg, options(target='main', now=False))
    assert not abctl.stage_up(cfg), 'units from before 11-23 would show staging data as if it were live: nothing starts'
    assert abctl.cmd_stage(cfg, options(target='main', now=False, own_data=True)) == 0, 'its own data still works on old units'


# ---------- 11-24 (yishao): stage 2, the live runs read-only next to its own ----------
def test_stage2_units_mount_live_read_only_and_keep_their_own_data(host):
    cfg, _ = host
    units = abctl.render_units(cfg, ROOT)
    data, mine = str(cfg['data']), str(cfg['stage2_data'])
    for name in ('ab-harness-stage2.service', 'ab-harness-stage2-live.service', 'ab-gateway-stage2.service'):
        assert f'--ro-bind {data} {data}' in units[name], name
        assert 'attentionbench-stage2' in units[name] and 'attentionbench-stage/' not in units[name], 'stage 2 runs its own link, not staging'
    own, live = units['ab-harness-stage2.service'], units['ab-harness-stage2-live.service']
    assert f' {mine} 8866 ' in own and '--read-only' not in own and 'parcc.key' in own
    assert f' {data}/harness 8868 --read-only --scratch {mine}/live-view' in live and '--key-source none' in live and 'parcc.key' not in live.split('ExecStart')[1]
    assert f'ATTENTIONBENCH_DATA_ROOT_ALIAS={cfg["old_data"]}/harness={data}/harness' in live
    assert f'--config {mine}/gateway.json serve' in units['ab-gateway-stage2.service']


def test_stage2_config_is_the_public_one_with_two_harnesses(staging):
    cfg, _, _ = staging
    abctl.point_stage2(cfg, abctl.release_for(cfg, 'main')[1])
    abctl.write_stage2_config(cfg)
    conf = json.loads(cfg['stage2_gateway_json'].read_text())
    assert conf['listen_port'] == 8863 and conf['upstream'] == 'http://127.0.0.1:8866' and conf['live_upstream'] == 'http://127.0.0.1:8868'
    assert conf['live_view'] == PUBLIC_GATEWAY['state_dir'] + '/gateway.sqlite3' and conf['host_id'] == 'stage2' and conf['cookie_secure'] is False
    assert conf['limits'] == PUBLIC_GATEWAY['limits'] and conf['lab_codex'] == PUBLIC_GATEWAY['lab_codex']
    assert conf['state_dir'] == str(cfg['stage2_data']/'gateway-state') and conf['ui_dir'].startswith(str(cfg['stage2']))
    assert (cfg['stage2_data']/'attention.sqlite3').exists() and (cfg['stage2_data']/'runs').is_dir() and (cfg['stage2_data']/'artifacts').is_dir()
    secret = cfg['stage2_data']/'gateway-state/gateway.secret'
    assert len(secret.read_bytes()) >= 32 and (secret.stat().st_mode & 0o077) == 0
    from remote_gateway import config as gateway_config
    assert gateway_config.load(cfg['stage2_gateway_json']).live_upstream == 'http://127.0.0.1:8868'


def test_stage2_starts_on_a_branch_and_goes_down_without_touching_staging(staging):
    cfg, src, calls = staging
    assert abctl.stage2_line(cfg).startswith('down')
    git('checkout', '-qb', 'feature', cwd=src);add_commit(src, 'feature');publish(src, cfg['bare'], 'feature')
    assert abctl.cmd_stage2(cfg, options(target='feature', now=False)) == 0
    assert cfg['stage2'].resolve().name == rev(cfg['bare'], 'feature')[:12]
    assert started(calls) == ['ab-harness-stage2-live', 'ab-harness-stage2', 'ab-gateway-stage2'], 'only stage 2 units'
    assert 'feature' in abctl.stage2_line(cfg) and not abctl.stage_up(cfg)
    assert abctl.cmd_stage2(cfg, options(target='down', now=False)) == 0
    assert not abctl.stage2_state(cfg) and [a[1] for a in calls if a[0] == 'stop'] == ['ab-gateway-stage2', 'ab-harness-stage2', 'ab-harness-stage2-live']


def test_stage2_runs_never_hold_a_deploy_and_stage2_wont_stop_its_runs(staging, monkeypatch, capsys):
    cfg, _, calls = staging
    (cfg['stage2_data']/'runs/devexp-s2').mkdir(parents=True)
    monkeypatch.setattr(abctl, 'workers', lambda:(1, ['devexp-s2']))
    assert abctl.busy(cfg)[0] == 0, 'a stage 2 run does not hold a deploy'
    assert abctl.cmd_stage2(cfg, options(target='down', now=False)) == 1 and not calls
    assert 'stage 2 runs executing' in capsys.readouterr().out


def test_install_leaves_stage2_off_at_boot(host, monkeypatch):
    cfg, _ = host
    abctl.point_live(cfg, abctl.release_for(cfg, 'main')[1])
    calls = []
    monkeypatch.setattr(abctl, 'systemctl', lambda *a, check=True:calls.append(a) or 'enabled')
    monkeypatch.setattr(abctl, 'cmd_doctor', lambda cfg, args:0)
    cfg['key_file'].parent.mkdir(parents=True);cfg['key_file'].write_text('k\n')
    assert abctl.cmd_install(cfg, abctl.argparse.Namespace(dry_run=False)) == 0
    for unit in cfg['stage2_units']:assert ('disable', unit) in calls and ('enable', unit) not in calls


# ---------- 11-24: do not test the same code twice ----------
def test_a_pass_is_remembered_by_tree_and_live_commit(host, monkeypatch):
    cfg, _ = host
    commit, tree = abctl.release_for(cfg, 'main');abctl.point_live(cfg, tree)
    ran = []
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:ran.append(1));monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.release_checks(cfg, tree) is None and abctl.release_checks(cfg, tree) is None and len(ran) == 1, 'second time skipped'
    _, older = abctl.release_for(cfg, 'main~1')
    abctl.point_live(cfg, older);assert abctl.release_checks(cfg, tree) is None and len(ran) == 2, 'a new live release: checked again'
    passes = abctl.read_passes(cfg);key = abctl.passed_key(cfg, tree)
    passes[key] -= abctl.PASS_FOR_SECONDS + 1;(cfg['state']/'passed.json').write_text(json.dumps(passes))
    assert abctl.release_checks(cfg, tree) is None and len(ran) == 3, 'an old pass expires'


def test_a_pass_is_not_remembered_when_live_moves_during_the_checks(host, monkeypatch, capsys):
    """11-30: a deploy while the checks ran left a pass that compared against two live releases; it must not be kept."""
    cfg, _ = host
    commit, tree = abctl.release_for(cfg, 'main');_, older = abctl.release_for(cfg, 'main~1');abctl.point_live(cfg, older)
    ran = []
    def deploy_meanwhile(*a):ran.append(1);abctl.point_live(cfg, tree)
    monkeypatch.setattr(abctl, 'test_tree', deploy_meanwhile);monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.release_checks(cfg, tree) is None and abctl.read_passes(cfg) == {}
    assert 'live moved from' in capsys.readouterr().out
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:ran.append(1))
    assert abctl.release_checks(cfg, tree) is None and len(ran) == 2, 'checked again against the new live release'
    assert list(abctl.read_passes(cfg)) == [abctl.passed_key(cfg, tree)]


def test_a_failure_is_never_remembered(host, monkeypatch):
    cfg, _ = host
    commit, tree = abctl.release_for(cfg, 'main');abctl.point_live(cfg, tree)
    monkeypatch.setattr(abctl, 'test_tree', lambda *a:'gateway tests failed');monkeypatch.setattr(abctl, 'perf_tree', lambda *a:None)
    monkeypatch.setattr(abctl, 'old_run_tree', lambda *a:None)
    assert abctl.release_checks(cfg, tree) == 'gateway tests failed' == abctl.release_checks(cfg, tree)
    assert abctl.read_passes(cfg) == {}
