#!/usr/bin/env python3
"""Release control for the local serial harness; never installs or operates Remote units.

Config: ~/.config/localctl.json. All data paths remain where they are. Use --port,
--unit and a separate config (including independent data paths and environment) to
verify a second instance. install never starts/restarts a service. No secrets are read.
"""
import argparse
import contextlib
import datetime
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import types
import urllib.request

if __package__:
    from . import abctl
else:
    import abctl

HOME = Path.home()
WORKSPACE = HOME/'桌面/AttentionBench-Workspace'
DAILY = HOME/'Documents/Codex/2026-10-14/goal-attentionbench-robocasa365-dev-v2-home/outputs'
DATA = HOME/'Documents/Codex/2026-10-06/docs-live-human-ui-validation-plan/work/mac-ui-debug-20261006-154731'
MEMORY = WORKSPACE/'development/memory-m3'
DEFAULTS = dict(
    repo=str(WORKSPACE/'development/Tidybot-Universe-attention-native'),
    ws=str(WORKSPACE), environment_root=str(WORKSPACE/'environments/8769'),
    python=str(HOME/'.cache/tidybot-attention/venv/bin/python'),
    with_litellm=str(HOME/'bin/with-litellm.sh'), remote='hail', unit='attentionbench-8769', port=8769,
    store=str(DATA/'attention.sqlite3'), artifact_root=str(DATA/'artifacts'),
    run_catalog=str(HOME/'Documents/Codex/2026-10-12/new-chat-2/outputs/daily-v2-33/catalog.json'),
    dev_v2_root=str(DAILY/'daily-experiments'), host='127.0.0.1',
    robosuite_url='http://127.0.0.1:8082', camera_name='agentview',
    memory_service_url='http://127.0.0.1:8878',
    dev_v2_memory_store_id='6c7295f2-1fb9-446a-a5e8-cb4e193ebf5f',
    dev_v2_memory_namespace='attentionbench-dev-v2-c',
    environment_file='%h/.config/attentionbench-8769/memory-online.env',
    environment=dict(ATTENTION_MEMORY_AUTO_IMPORT_KEYS=str(MEMORY/'keys.env'),
                     ATTENTIONBENCH_PRESPAWN='local', ATTENTIONBENCH_RUN_COMPACT='1',
                     ATTENTIONBENCH_MEMORY_STORES=str(MEMORY/'store.sqlite3'),
                     ATTENTION_MEMORY_VALIDATION_STATE=str(MEMORY/'validation-state')),
    unit_dir=str(HOME/'.config/systemd/user'), idle_wait_hours=6, keep_releases=3,
    copy_allowlist=['openarm365/model', 'openarm_mobile/model', 'openarm_bimanual/launch_configs',
                    'openarm_phase0_recheck/model', 'openarm_phase0/model', 'openarm_phase1'],
)
run, out, say = abctl.run, abctl.out, abctl.say
ui_failures, baseline = abctl.ui_failures, abctl.baseline
RUN_ENDED = abctl.RUN_ENDED


def config(path=None, *, unit=None, port=None):
    cfg = dict(DEFAULTS, environment=dict(DEFAULTS['environment']))
    path = Path(path) if path else HOME/'.config/localctl.json'
    overrides = json.loads(path.read_text()) if path.exists() else {}
    cfg.update(overrides)
    cfg['environment'] = dict(DEFAULTS['environment'], **overrides.get('environment', {}))
    if unit: cfg['unit'] = unit
    if port: cfg['port'] = int(port)
    if cfg['port'] != 8769 and 'environment_root' not in overrides:
        cfg['environment_root'] = str(WORKSPACE/'environments'/str(cfg['port']))
    if cfg['port'] != 8769 and 'unit' not in overrides and not unit:
        cfg['unit'] = f'attentionbench-{cfg["port"]}'
    if not re.fullmatch(r'[A-Za-z0-9_-]+', cfg['unit']):
        raise ValueError('unit must be a plain service name without .service')
    if not 1 <= int(cfg['port']) <= 65535: raise ValueError('invalid port')
    for key in ('repo', 'ws', 'environment_root', 'python', 'with_litellm', 'store',
                'artifact_root', 'run_catalog', 'dev_v2_root', 'unit_dir'):
        cfg[key] = Path(cfg[key]).expanduser().absolute()
    root = cfg['environment_root']
    cfg.update(releases=root/'releases', live=root/'live', state=root/'state', runs_roots=[cfg['dev_v2_root']])
    if cfg['repo'].resolve().is_relative_to(cfg['releases'].resolve()):
        raise ValueError('the main checkout must be outside releases')
    # Fail closed for a spare instance: changing only its port must never reuse live data/jobs.
    if cfg['port'] != 8769 or cfg['unit'] != 'attentionbench-8769':
        for key in ('store', 'artifact_root', 'dev_v2_root'):
            if cfg[key] == Path(DEFAULTS[key]): raise ValueError(f'a second instance requires its own {key}')
        for name in ('ATTENTION_MEMORY_AUTO_IMPORT_KEYS', 'ATTENTIONBENCH_RUN_COMPACT'):
            if cfg['environment'].get(name) not in (None, '', '0'):
                raise ValueError(f'a second instance must disable {name}')
    return cfg


def git(cfg, *args):
    return out(['git', '-C', str(cfg['repo']), *map(str, args)])


def stamp():
    return datetime.datetime.now().astimezone().isoformat(timespec='microseconds')


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    os.replace(temp, path)


def history(cfg):
    path = cfg['state']/'history.json'
    return json.loads(path.read_text()) if path.exists() else []


def log(cfg, **row):
    cfg['state'].mkdir(parents=True, exist_ok=True)
    with (cfg['state']/'localctl.jsonl').open('a') as stream:
        stream.write(json.dumps(dict(at=stamp(), **row)) + '\n')


@contextlib.contextmanager
def locked(cfg):
    cfg['state'].mkdir(parents=True, exist_ok=True)
    with (cfg['state']/'localctl.lock').open('a+') as stream:
        try: fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit('another localctl operation is running')
        try: yield
        finally: fcntl.flock(stream, fcntl.LOCK_UN)


def live_commit(cfg):
    return git_at(cfg['live'], 'rev-parse', 'HEAD') if cfg['live'].is_symlink() else None


def baseline_tree(cfg):
    # Before adopt, the current local service runs the main checkout.
    return cfg['live'].resolve() if cfg['live'].is_symlink() else cfg['repo']


def git_at(tree, *args):
    return out(['git', '-C', str(tree), *args])


def _safe_relative(value):
    path = Path(value)
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError(f'unsafe copy path: {value}')
    return path


def copy_plan(cfg):
    """The new_worktree_copy.py filter, including its 100 MiB untracked cutoff.

    Root AGENTS.md is a Codex instruction, not a harness runtime input. The harness
    launches agents in isolated workspaces, so it is deliberately not copied here.
    """
    main = cfg['repo']
    status = subprocess.run(['git', '-C', str(main), 'status', '--porcelain', '-z', '--untracked-files=normal'],
                            check=True, capture_output=True,
                            env=dict(os.environ, GIT_OPTIONAL_LOCKS='0')).stdout.split(b'\0')
    allowlist = [_safe_relative(p) for p in cfg['copy_allowlist']]

    def size(p):
        if p.is_symlink() or not p.is_dir(): return p.lstat().st_size
        return sum(size(child) for child in p.iterdir())

    def visit(rel, untracked):
        source = main/rel
        if ('evidence' in rel.parts or '__pycache__' in rel.parts or
                rel.parts[0] in {'outputs', '.codex'} or str(rel) in {'MUJOCO_LOG.TXT', 'AGENTS.md'}): return []
        if source.is_dir() and not source.is_symlink():
            allowed = any(rel == a or a in rel.parents for a in allowlist)
            if untracked and size(source) > 100*1024**2 and not allowed:
                return [p for child in sorted(source.iterdir())
                        if any(rel in a.parents and (child.relative_to(main) == a or child.relative_to(main) in a.parents)
                               for a in allowlist) for p in visit(child.relative_to(main), untracked)]
            children = [p for child in sorted(source.iterdir()) for p in visit(child.relative_to(main), untracked)]
            return children or ([rel] if not any(source.iterdir()) else [])
        return [rel]

    result, i = [], 0
    while i < len(status):
        entry = status[i]; i += 1
        if not entry: continue
        code, rel = entry[:2].decode(), _safe_relative(os.fsdecode(entry[3:]).rstrip('/'))
        if code[0] in 'RC': i += 1; continue
        if code in {' M', 'M ', 'MM', '??'}: result.extend(visit(rel, code == '??'))
    return sorted(set(result))


def fingerprint(path):
    if path.is_symlink(): return dict(kind='link', target=os.readlink(path))
    if path.is_dir(): return dict(kind='directory')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''): digest.update(block)
    return dict(kind='file', sha256=digest.hexdigest(), mode=path.stat().st_mode & 0o777)


def manifest(cfg, paths):
    return {str(p): fingerprint(cfg['repo']/p) for p in paths}


def copy_changes(cfg, tree, paths, expected):
    for rel in paths:
        source, target = cfg['repo']/rel, tree/rel
        for parent in target.parents:
            if parent == tree: break
            if parent.is_symlink(): raise ValueError(f'symlink destination parent: {parent}')
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.is_file(): target.unlink()
        elif target.is_dir(): shutil.rmtree(target)
        if source.is_symlink(): target.symlink_to(os.readlink(source))
        elif source.is_dir(): target.mkdir()
        else: shutil.copy2(source, target)
        if fingerprint(target) != expected[str(rel)] or fingerprint(source) != expected[str(rel)]:
            raise ValueError(f'COPY MISMATCH {rel}')


def release_for(cfg, ref):
    commit = git(cfg, 'rev-parse', '--verify', f'{ref}^{{commit}}')
    tree = cfg['releases']/commit[:12]
    paths = copy_plan(cfg)
    expected = manifest(cfg, paths)
    receipt = cfg['state']/f'overlay-{commit[:12]}.json'
    if tree.exists() or tree.is_symlink():
        if tree.is_symlink() or git_at(tree, 'rev-parse', 'HEAD') != commit:
            raise ValueError(f'release identity mismatch: {tree}')
        if not receipt.exists() or json.loads(receipt.read_text()) != expected:
            raise ValueError('machine-local inputs changed; refusing to overwrite an existing release')
        if any(fingerprint(tree/p) != value for p, value in expected.items()):
            raise ValueError('COPY MISMATCH in existing release')
        return commit, tree
    cfg['releases'].mkdir(parents=True, exist_ok=True)
    git(cfg, 'worktree', 'add', '--detach', str(tree), commit)
    # A failed copy leaves an unreceipted release which can never be reused silently.
    copy_changes(cfg, tree, paths, expected)
    atomic_json(receipt, expected)
    return commit, tree


def systemctl(*args, check=True):
    runtime = f'/run/user/{os.getuid()}'
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime, DBUS_SESSION_BUS_ADDRESS=f'unix:path={runtime}/bus')
    done = run(['systemctl', '--user', *args], capture_output=True, env=env)
    if check and done.returncode: raise RuntimeError(f'systemctl {args[0]} failed: {done.stderr.strip()}')
    return done.stdout.strip()


def quote(value):
    value = str(value)
    if any(c in value for c in '\r\n\x00$%'):
        raise ValueError('unit values must not contain control characters, $ or %')
    return value.replace('\\', '\\\\').replace('"', '\\"')


def render_unit(cfg, source=None):
    source = Path(source) if source else Path(__file__).resolve().parents[2]
    template = (source/'remote_gateway/deploy/local/attentionbench-8769.service.in').read_text()
    values = {key.upper(): quote(value) for key, value in cfg.items()
              if key in {'live', 'port', 'with_litellm', 'python', 'store', 'artifact_root', 'run_catalog',
                         'host', 'robosuite_url', 'camera_name', 'dev_v2_root'}}
    envfile = cfg.get('environment_file')
    # Only the leading systemd home specifier is allowed; this path is never opened.
    if envfile and envfile.startswith('%h/'):
        envfile = '%h/' + quote(envfile[3:])
    elif envfile: envfile = quote(envfile)
    values['ENVIRONMENT_FILE'] = f'EnvironmentFile="{envfile}"' if envfile else ''
    names = dict(AUTO_IMPORT_ENV='ATTENTION_MEMORY_AUTO_IMPORT_KEYS', PRESPAWN_ENV='ATTENTIONBENCH_PRESPAWN',
                 COMPACT_ENV='ATTENTIONBENCH_RUN_COMPACT', MEMORY_STORES_ENV='ATTENTIONBENCH_MEMORY_STORES',
                 VALIDATION_ENV='ATTENTION_MEMORY_VALIDATION_STATE')
    extra = set(cfg['environment']) - set(names.values())
    if extra: raise ValueError('unknown environment names: ' + ', '.join(sorted(extra)))
    for placeholder, name in names.items():
        value = cfg['environment'].get(name)
        values[placeholder] = f'Environment="{name}={quote(value)}"' if value is not None else ''
    memory = [cfg.get(k) for k in ('memory_service_url', 'dev_v2_memory_store_id', 'dev_v2_memory_namespace')]
    if any(memory) and not all(memory): raise ValueError('all three Memory settings are required together')
    values['MEMORY_FLAGS'] = ' '.join(f'--{k.replace("_", "-")} "{quote(cfg[k])}"'
                                    for k in ('memory_service_url', 'dev_v2_memory_store_id', 'dev_v2_memory_namespace')) if all(memory) else ''
    for key, value in values.items(): template = template.replace(f'@{key}@', value)
    if re.search(r'@[A-Z_]+@', template): raise ValueError('unexpanded unit placeholder')
    return template


def ledger_states(folder):
    path = folder/'ledger.sqlite3'
    with sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=5) as db:
        return [json.loads(row[0]) for row in db.execute('SELECT payload FROM v2_experiments')]


def busy(cfg):
    details = []
    proc_root = Path(cfg.get('proc_root', '/proc'))
    for proc, argv in abctl._processes(proc_root):
        pairs = set(zip(argv, argv[1:]))
        if ('-m', 'benchmarks.attention_harness.daily_dev_v2') in pairs and '--worker' in argv:
            details.append(f'worker pid {proc.name}')
        if ('-m', 'benchmarks.attention_harness.memory_auto_import') in pairs:
            details.append(f'Memory auto-import pid {proc.name}')
    # Rebind only this call's namespace to support a fake /proc. Never mutate abctl globals.
    cleanup = types.FunctionType(abctl.cleanup_workers.__code__,
                                dict(vars(abctl), _processes=lambda: abctl._processes(proc_root)))
    # abctl eagerly evaluates dict.get's Remote fallback even with runs_roots set.
    # Supply local-only fallback keys without changing its function or globals.
    cleaning, ids = cleanup(dict(cfg, data=cfg['store'].parent, stage_data=cfg['dev_v2_root']))
    if cleaning: details.append('cleanup: ' + ', '.join(ids))
    try:
        if not cfg['dev_v2_root'].is_dir():
            raise OSError('daily experiments root is missing')
        for folder in cfg['dev_v2_root'].glob('devexp-*'):
            if not folder.is_dir(): continue
            try:
                states = ledger_states(folder)
                if not states: raise ValueError('empty experiment ledger')
                for row in states:
                    if not isinstance(row, dict): raise ValueError('invalid experiment payload')
                    # Unlike worker presence this persists while Codex is thinking or waiting for a reply.
                    if not row.get('cancelled') and row.get('state') == 'running':
                        details.append(f'ledger running: {folder.name}')
            except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
                details.append(f'unreadable ledger {folder.name}: {exc}')
    except OSError as exc: details.append(f'ledger scan failed: {exc}')
    return len(details), '; '.join(details) or 'idle (no workers, cleanup, import or running ledgers)'


def wait_idle(cfg, args):
    count, detail = busy(cfg)
    if not count: return
    if args.now:
        if not sys.stdin.isatty() or input(detail + '; interrupt active work? Type yes: ').strip() != 'yes':
            raise SystemExit('not switched: --now requires a person to type yes')
        return
    hours = args.wait_hours if args.wait_hours is not None else cfg['idle_wait_hours']
    deadline = time.monotonic() + float(hours)*3600
    while count:
        remaining = deadline - time.monotonic()
        if remaining <= 0: raise SystemExit(f'still busy after {hours} h: {detail}; not switched')
        say('waiting: ' + detail + '; checking again in 2 min')
        time.sleep(min(120, remaining))
        count, detail = busy(cfg)


def point_live(cfg, tree):
    tree = Path(tree).resolve()
    if tree.parent != cfg['releases'].resolve() or not tree.is_dir():
        raise ValueError('live target must be an immediate release directory')
    cfg['live'].parent.mkdir(parents=True, exist_ok=True)
    temp = cfg['live'].with_name(f'.live-{os.getpid()}.next')
    try:
        temp.symlink_to(tree)
        os.replace(temp, cfg['live'])
    finally:
        if temp.is_symlink(): temp.unlink()


def http_ok(url, timeout):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response: return response.status == 200
    except (OSError, ValueError): return False


def restart_and_check(cfg):
    systemctl('restart', cfg['unit'])
    deadline = time.monotonic() + 120
    urls = ['/ui/', '/api/runs']
    # No separate status route exists. This read-only catalogue returns 502 if Memory is unreachable.
    if cfg.get('memory_service_url'): urls.append('/api/dev-memories')
    while time.monotonic() < deadline:
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0: break
            with socket.create_connection((cfg['host'], int(cfg['port'])), timeout=min(1, remaining)): pass
            healthy = True
            for path in urls:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not http_ok(f'http://{cfg["host"]}:{cfg["port"]}{path}', min(5, remaining)):
                    healthy = False; break
            if healthy: return None
        except OSError: pass
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    return f'health check failed after 120 s (port {cfg["port"]}, {", ".join(urls)})'


def switch(cfg, args, commit, tree, action):
    previous = cfg['live'].resolve() if cfg['live'].is_symlink() else None
    wait_idle(cfg, args)
    point_live(cfg, tree)
    try:
        problem = restart_and_check(cfg)
        if problem: raise RuntimeError(problem)
    except (Exception, SystemExit) as exc:
        recovery = None
        if previous:
            point_live(cfg, previous)
            try: recovery = restart_and_check(cfg)
            except (Exception, SystemExit) as error: recovery = str(error)
        else:
            cfg['live'].unlink()
            try: systemctl('stop', cfg['unit'])
            except Exception as error: recovery = str(error)
        log(cfg, action=action, commit=commit, result='rolled back', error=str(exc), rollback_error=recovery)
        raise SystemExit(f'switch failed: {exc}; rolled back' + (f'; rollback unhealthy: {recovery}' if recovery else ''))
    row = dict(at=stamp(), action=action, commit=commit, release=str(tree), previous=str(previous) if previous else None)
    atomic_json(cfg['state']/'history.json', [*history(cfg), row])
    log(cfg, action=action, commit=commit, result='live', previous=row['previous'])
    return 0


def releases_in_use(cfg):
    used = set()
    for folder in cfg['dev_v2_root'].glob('devexp-*'):
        try:
            states = ledger_states(folder)
            ended = bool(states) and all(row.get('cancelled') or row.get('state') in RUN_ENDED for row in states)
        except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError): ended = False
        if ended: continue
        for lock in folder.glob('artifacts/devexp-*/identity-lock.json'):
            try: used.add(Path(json.loads(lock.read_text())['source_root']).resolve())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                # An unreadable identity could reference any release. Refuse pruning instead of guessing.
                raise ValueError(f'unreadable identity lock: {lock}') from exc
    return used


def prune(cfg):
    if not cfg['releases'].exists(): return []
    rows = history(cfg)
    keep = releases_in_use(cfg)
    if cfg['live'].is_symlink(): keep.add(cfg['live'].resolve())
    if rows and rows[-1].get('previous'): keep.add(Path(rows[-1]['previous']).resolve())
    trees = sorted((p for p in cfg['releases'].iterdir() if p.is_dir() and not p.is_symlink()),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    keep.update(p.resolve() for p in trees[:int(cfg['keep_releases'])])
    removed = []
    for tree in trees:
        if tree.resolve() in keep: continue
        if tree.resolve() == cfg['repo'].resolve(): raise ValueError('refusing to prune the main checkout')
        if tree.resolve().parent != cfg['releases'].resolve(): raise ValueError('unsafe prune target')
        if not re.fullmatch(r'[0-9a-f]{12}', tree.name) or not (tree/'.git').is_file(): continue
        # A forged .git file must never cause git to remove a checkout outside releases.
        # Ubuntu's Git does not support worktree list -z. Disable Unicode quoting
        # so the owner's Desktop path compares literally; unusual quoted paths fail closed.
        registered = git(cfg, '-c', 'core.quotePath=false', 'worktree', 'list', '--porcelain').splitlines()
        if f'worktree {tree.resolve()}' not in registered: raise ValueError('unregistered release')
        git(cfg, 'worktree', 'remove', '--force', str(tree))
        removed.append(tree.name)
    return removed


# Local path adapters copied from abctl: Remote has hardcoded interpreter and data paths.
def test_tree(cfg, tree):
    """Gateway tests must all pass; UI tests may not fail anywhere the live release passes."""
    say('gateway tests …')
    # The harness-link tests resolve paths.json through the installed workspace, as the services do.
    env = dict(os.environ, ATTENTIONBENCH_WORKSPACE=str(cfg['ws']), PYTHONDONTWRITEBYTECODE='1')
    done = run([str(cfg['python']), '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'remote_gateway/tests'], capture_output=True, cwd=tree, env=env)
    say(done.stdout.strip())
    if done.stderr.strip():say(done.stderr.strip())
    if done.returncode:return f'gateway tests failed:\n{done.stdout}{done.stderr}'
    say('UI tests …')
    base = baseline_tree(cfg)
    commit = git_at(base, 'rev-parse', 'HEAD')
    known = set(baseline(cfg, commit, base))
    new = [name for name in ui_failures(tree) if name not in known]
    if new:return 'UI tests that pass on the live release fail here:\n  ' + '\n  '.join(new)
    say('tests ok (no new UI failures)')
    return None



def perf_tree(cfg, tree):
    """Measure the candidate on this host before the live symlink or services change."""
    script=Path(tree)/'scripts/attentionbench/perf_check.py'
    if not script.is_file():return 'Performance gate refused deploy: candidate has no perf_check.py'
    say('page performance gate (candidate release, largest finished runs, fresh processes) …')
    env=dict(os.environ,ATTENTIONBENCH_WORKSPACE=str(cfg['ws']),PYTHONDONTWRITEBYTECODE='1')
    # The local layout keeps the original data paths and needs no renamed-data alias.
    env.pop('ATTENTIONBENCH_DATA_ROOT_ALIAS', None)
    alias=declared_alias(cfg)
    if alias:env['ATTENTIONBENCH_DATA_ROOT_ALIAS']=alias
    command=[str(cfg['python']),'-B',str(script),'--code-root',str(tree),
             '--runs-root',str(cfg['dev_v2_root']),'--store',str(cfg['store']),
             '--finished-only','-n','3','--prepare-cache','--cache-dir',str(cfg['dev_v2_root']/'.view-cache'),'--json']
    # A run the live release cannot render either (old data problem) is recorded and skipped, not a refusal.
    live=baseline_tree(cfg)
    if live and live.is_dir() and live!=Path(tree).resolve():command+=['--baseline-code-root',str(live)]
    try:
        done=run(command,capture_output=True,cwd=tree,env=env,timeout=1800)
        if done.returncode:return 'Performance gate refused deploy (over budget or check failed):\n'+(done.stdout+done.stderr)[-3000:]
        report=json.loads(done.stdout)
        if (not isinstance(report,dict) or not isinstance(report.get('rows'),list) or not report['rows']
                or not isinstance(report.get('totals'),list) or not report['totals']
                or report.get('violations')!=[]):
            return 'Performance gate refused deploy: missing measurements or budget violations'
        cfg['state'].mkdir(parents=True,exist_ok=True)
        (cfg['state']/('perf-'+Path(tree).name+'.json')).write_text(done.stdout)
        for item in report.get('skipped_old_failures') or []:
            say(f"  skipped {item.get('run')}: live release also returns HTTP {item.get('baseline_status')} ({item.get('error','')[:200]})")
    except (OSError,subprocess.SubprocessError,ValueError,TypeError) as error:
        return f'Performance gate refused deploy: check crashed: {error}'
    say('page performance budgets passed')
    return None



def old_run_tree(cfg, tree):
    """Old-run gate (standards/data-paths.md): the candidate must open every old run the live release opens (page, replay
    videos, frame manifests) for the largest 3 finished runs plus the earliest and the latest. The candidate and the live
    release runs as the services do (with the alias the live unit declares); the candidate gets NO alias and must open the
    old runs by their run id alone (run_paths)."""
    script=Path(tree)/'scripts/attentionbench/old_run_check.py'
    if not script.is_file():return 'Old-run gate refused deploy: candidate has no old_run_check.py'
    say('old-run gate (candidate release opens the runs the live release opens: page, replay video, frames) …')
    live=baseline_tree(cfg)
    command=[str(cfg['python']),'-B',str(script),'--code-root',str(tree),'--runs-root',str(cfg['dev_v2_root']),
             '--store',str(cfg['store']),'--json']
    if live and live.is_dir() and live!=Path(tree).resolve():command+=['--baseline-code-root',str(live),'--baseline-alias',declared_alias(cfg)]
    env=dict(os.environ,ATTENTIONBENCH_WORKSPACE=str(cfg['ws']),PYTHONDONTWRITEBYTECODE='1')
    env.pop('ATTENTIONBENCH_DATA_ROOT_ALIAS',None)
    try:
        done=run(command,capture_output=True,cwd=tree,env=env,timeout=1800)
        try:report=json.loads(done.stdout)
        except ValueError:report=None
        if report is None or not isinstance(report,dict):return 'Old-run gate refused deploy: check failed:\n'+(done.stdout+done.stderr)[-3000:]
        if done.returncode or report.get('regressions'):
            lines=[f"  {r['run']} {r['kind']} -> HTTP {r['status']} {r['url']}" for r in report.get('regressions',[])[:20]]
            return 'Old-run gate refused deploy: runs that open on the live release do not open on the candidate:\n'+'\n'.join(lines)
        for r in report.get('broken_on_both',[])[:10]:say(f"  also broken on the live release: {r['run']} {r['kind']} HTTP {r['status']}")
        say(f"old runs open: {report['opened']}/{report['checked']} requests, {len(report['picked'])} runs")
    except (OSError,subprocess.SubprocessError,ValueError,TypeError) as error:
        return f'Old-run gate refused deploy: check crashed: {error}'
    return None



def declared_alias(cfg):
    # Data stays in place; do not inherit Remote's renamed-data exception.
    return ''


def release_checks(cfg, tree):
    # Use exactly Remote's dispatch/order, with local copies of its three path-bound
    # functions. A private globals dictionary avoids monkeypatching the Remote module.
    checks = types.FunctionType(abctl.release_checks.__code__,
                               dict(vars(abctl), test_tree=test_tree, perf_tree=perf_tree, old_run_tree=old_run_tree,
                                    # 11-24: Remote remembers passes by tree + live commit; local mode always checks.
                                    passed_key=lambda cfg, tree: None))
    problem = checks(cfg, tree)
    if problem: return problem
    done = run([str(cfg['python']), '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                'openarm365_dev_v2/tests/test_worker_inputs.py'], cwd=tree, capture_output=True,
               env=dict(os.environ, ATTENTIONBENCH_WORKSPACE=str(cfg['ws']), PYTHONDONTWRITEBYTECODE='1'))
    say(done.stdout.strip())
    if done.stderr.strip(): say(done.stderr.strip())
    if done.returncode: return 'worker input tests failed:\n' + done.stdout + done.stderr
    return None


def cmd_test(cfg, args):
    commit, tree = release_for(cfg, args.ref or f'{cfg["remote"]}/main')
    say(f'testing {commit} in {tree}')
    problem = release_checks(cfg, tree)
    log(cfg, action='test', commit=commit, result='failed' if problem else 'passed', detail=problem)
    if problem: say(problem); return 1
    return 0


def cmd_update(cfg, args):
    git(cfg, 'fetch', cfg['remote'])
    ref = args.ref or f'{cfg["remote"]}/main'
    commit = git(cfg, 'rev-parse', '--verify', f'{ref}^{{commit}}')
    live = live_commit(cfg)
    if live == commit: say('already live: ' + commit); return 0
    if live and not args.allow_drop:
        done = run(['git', '-C', str(cfg['repo']), 'merge-base', '--is-ancestor', live, commit], capture_output=True)
        if done.returncode:
            if done.returncode != 1: raise RuntimeError(done.stderr.strip())
            log(cfg, action='update', commit=commit, result='refused', detail='drops live changes')
            say('refused: ref drops changes that are live now (use --allow-drop deliberately)')
            return 1
    commit, tree = release_for(cfg, commit)
    problem = release_checks(cfg, tree)
    if problem:
        say(problem); log(cfg, action='update', commit=commit, result='tests failed', detail=problem)
        return 1
    return switch(cfg, args, commit, tree, 'update')


def cmd_rollback(cfg, args):
    rows = history(cfg)
    target = args.release or (rows[-1].get('previous') if rows else None)
    if not target: raise SystemExit('no previous release in history')
    target = Path(target)
    if not target.is_absolute(): target = cfg['releases']/target
    if target.is_symlink(): raise ValueError('rollback target must not be a symlink')
    target = target.resolve()
    if target.parent != cfg['releases'].resolve() or not target.is_dir():
        raise ValueError('rollback target must be an existing release directory')
    commit = git_at(target, 'rev-parse', 'HEAD')
    if commit[:12] != target.name: raise ValueError('rollback release identity mismatch')
    return switch(cfg, args, commit, target, 'rollback')


def cmd_adopt(cfg, args):
    if cfg['live'].exists() or cfg['live'].is_symlink(): raise SystemExit('live already exists; use update')
    # Default: what the main checkout runs now. Pass a ref (e.g. hail/main) to adopt a commit that has this launcher.
    ref = getattr(args, 'ref', None) or 'HEAD'
    commit = git(cfg, 'rev-parse', '--verify', f'{ref}^{{commit}}')
    commit, tree = release_for(cfg, commit)
    problem = release_checks(cfg, tree)
    if problem:
        say(problem); log(cfg, action='adopt', commit=commit, result='tests failed', detail=problem)
        return 1
    return switch(cfg, args, commit, tree, 'adopt')


def redact(text):
    # show/diffs may contain historical inline credentials. Keep key file paths,
    # but never show the value of a key, token, password or secret environment variable.
    pattern = r'\b([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)=([^\s"\']+|"[^"\n]*"|\x27[^\x27\n]*\x27)'
    def replace(match):
        if match[1] == 'ATTENTION_MEMORY_AUTO_IMPORT_KEYS': return match[0]
        return match[1] + '=<redacted>'
    return re.sub(pattern, replace, text)


def cmd_install(cfg, args):
    text = render_unit(cfg)
    target = cfg['unit_dir']/(cfg['unit'] + '.service')
    old = target.read_text() if target.exists() else ''
    if args.dry_run:
        say(redact(''.join(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                             fromfile=str(target), tofile='proposed unit'))))
        say('Proposed effective ExecStart/environment (EnvironmentFile contents are never read):')
        say(redact('\n'.join(line for line in text.splitlines() if line.startswith(('ExecStart=', 'Environment')))))
        say('Current systemctl --user show (secrets redacted):')
        say(redact(systemctl('show', cfg['unit'], '-p', 'ExecStart', '-p', 'Environment', check=False)))
        return 0
    dropins = target.with_name(target.name + '.d')
    backup = None
    if old:  # keep the unit file we replace: the manual rollback of the first install needs it
        cfg['state'].mkdir(parents=True, exist_ok=True)
        (cfg['state']/('unit-backup-' + datetime.datetime.now().strftime('%Y%m%dT%H%M%S%f') + '.service')).write_text(old)
    if dropins.exists() or dropins.is_symlink():
        cfg['state'].mkdir(parents=True, exist_ok=True)
        backup = cfg['state']/('dropins-backup-' + datetime.datetime.now().strftime('%Y%m%dT%H%M%S%f'))
        shutil.move(str(dropins), str(backup))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + '.localctl.tmp')
        temp.write_text(text)
        os.replace(temp, target)
        systemctl('daemon-reload')
    except (Exception, SystemExit):
        if old: target.write_text(old)
        elif target.exists(): target.unlink()
        if backup: shutil.move(str(backup), str(dropins))
        raise
    log(cfg, action='install', result='installed without restart', dropins_backup=str(backup) if backup else None)
    say(f'installed {target}; no restart; drop-ins backup: {backup}')
    return 0


def cmd_status(cfg, args):
    commit = live_commit(cfg)
    count, detail = busy(cfg)
    rows = history(cfg)
    value = dict(live=str(cfg['live'].resolve()) if commit else None, commit=commit,
                 unit=systemctl('show', cfg['unit'], '-p', 'ActiveState', '-p', 'SubState', check=False),
                 idle=count == 0, idle_detail=detail, last_history=rows[-1] if rows else None)
    say(json.dumps(value, indent=2))
    return 0


def cmd_releases(cfg, args):
    live = cfg['live'].resolve() if cfg['live'].is_symlink() else None
    for tree in sorted(cfg['releases'].glob('*')):
        if tree.is_dir() and not tree.is_symlink():
            say(f'{"*" if tree == live else " "} {tree.name} {git_at(tree, "log", "-1", "--format=%H %s")}')
    return 0


def cmd_prune(cfg, args):
    say('pruned releases: ' + ', '.join(prune(cfg)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--unit')
    parser.add_argument('--port', type=int)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('update', 'test', 'rollback', 'adopt', 'status', 'releases', 'prune', 'install'):
        sub = commands.add_parser(name)
        if name in {'update', 'test', 'adopt'}: sub.add_argument('ref', nargs='?')
        if name == 'rollback': sub.add_argument('release', nargs='?')
        if name == 'update': sub.add_argument('--allow-drop', action='store_true')
        if name == 'install': sub.add_argument('--dry-run', action='store_true')
        if name in {'update', 'rollback', 'adopt'}:
            sub.add_argument('--now', action='store_true')
            sub.add_argument('--wait-hours', type=float)
    args = parser.parse_args(argv)
    cfg = config(args.config, unit=args.unit, port=args.port)
    handler = globals()['cmd_' + args.command]
    try:
        if args.command in {'status', 'releases'}: return handler(cfg, args)
        with locked(cfg): return handler(cfg, args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        say(f'ERROR: {error}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
