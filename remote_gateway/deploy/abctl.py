#!/usr/bin/env python3
"""abctl: run the Remote service on its host (qifei) — status, invites, deploy, rollback.

Everything runs as the service account. The live code is the symlink WS/repos/attentionbench, which points
at one release under WS/releases/<commit>; releases are git worktrees of the central repo WS/git/attentionbench.git.
A deploy tests the new release, waits until no run is executing, switches the symlink, restarts the harnesses
and the gateway (never the tunnel, so the public URL stays), checks health and switches back on failure.

Only main goes live (11-22): every successful switch is tagged deploy/<time> or rollback/<time>, the branch `live`
points at what runs, and main, live and the tag are pushed to the remote `origin` (GitHub) when it exists.
`abctl autodeploy run` (a systemd timer, a minute after the last run ended; 5 min before 11-25) fast-forwards main from origin and deploys it when it moves, skipping changes limited to notes/ and root *.md files.

Staging (11-22): for hand testing a branch. `abctl stage <branch>` starts the staging harness (8860) and its own gateway
(8862) on WS/repos/attentionbench-stage, a second link, with the public site's settings and key but its own data
(reach it with ssh -L 8862:127.0.0.1:8862); `abctl stage down` stops both. Deploys never touch staging.

The public gateway's settings live in git (deploy/host/gateway.json.in, 11-22): a deploy writes them to DATA/gateway.json
before restarting (the old file is backed up) and puts the old file back if it rolls back. Edit the template, not the file.

Paths come from ~/.config/abctl.json when present; the defaults are the qifei layout. Stdlib only.
Read README-abctl.md (short) or README-abctl-full.md next to this file.
"""
import argparse
import datetime
import fcntl
import getpass
import json
import os
from pathlib import Path
import shutil
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request

HOME = Path.home()
DEFAULTS = dict(
    ws=str(HOME/'ab-remote-20261107'),            # installed workspace: envs, tools, sim, deployments
    data=str(HOME/'ab-live-data'),                # public site: gateway state, harness store, secrets (was ab-campus-data, 11-22)
    old_data=str(HOME/'ab-campus-data'),           # the live data dir's name before 11-22, now a symlink: old runs record it
    stage_data=str(HOME/'ab-stage-data'),          # staging (8860/8862) store; holds the shared sim.lock (was ab-remote-data)
    keep_releases=3,
    ports=dict(live=8871, live_harness=8870, stage=8862, stage_harness=8860, stage2=8863, stage2_harness=8866, stage2_live_harness=8868),
    stage2_data=str(HOME/'ab-stage2-data'),        # stage 2 (11-24): its own runs and logins; reads the live ones read-only
    units=['ab-harness-live', 'ab-gateway-live'],  # the public site: restarted by deploy, in this order
    stage_units=['ab-harness-stage', 'ab-gateway-stage'],  # staging: started by abctl stage, stopped by abctl stage down; never at boot
    stage2_units=['ab-harness-stage2-live', 'ab-harness-stage2', 'ab-gateway-stage2'],  # stage 2: abctl stage2 <branch> / down; never at boot
    tunnel_unit='ab-tunnel-live',
    public_host='hail-bench.com',                 # fixed public address (11-22) once DATA/secrets/cloudflare-tunnel.json exists
    tunnel_name='hail-live',                      # the named Cloudflare tunnel behind it; without its credentials: a quick tunnel
    timers=['ab-autodeploy.timer', 'ab-janitor.timer'],  # 11-30: hourly run janitor (run_janitor.py)               # enabled and started by install
    idle_wait_hours=6,
    deploy_branch='main',                         # the only branch that goes live
    live_branch='live',                           # moved by abctl to whatever is live; nobody commits to it
    remote='origin',                              # backup and merge point (GitHub); skipped when the repo has none
)


def config():
    cfg = dict(DEFAULTS)
    path = HOME/'.config/abctl.json'
    if path.exists():cfg.update(json.loads(path.read_text()))
    ws, data = Path(cfg['ws']), Path(cfg['data'])
    cfg.update(ws=ws, data=data, stage_data=Path(cfg['stage_data']), bare=ws/'git/attentionbench.git', releases=ws/'releases',
               live=ws/'repos/attentionbench', state=ws/'abctl', gateway_json=data/'gateway.json', stop_file=data/'stop-new-runs',
               url_file=data/'public-url.txt', key_file=data/'secrets/parcc.key', secret=data/'gateway-state/gateway.secret',
               gateway_db=data/'gateway-state/gateway.sqlite3', autodeploy_off=ws/'abctl/autodeploy-off',
               autodeploy_state=ws/'abctl/autodeploy.json', stage=ws/'repos/attentionbench-stage', stage_state=ws/'abctl/stage.json',
               stage_gateway_json=Path(cfg['stage_data'])/'gateway.json',
               stage2_data=Path(cfg['stage2_data']), stage2=ws/'repos/attentionbench-stage2', stage2_state=ws/'abctl/stage2.json',
               stage2_gateway_json=Path(cfg['stage2_data'])/'gateway.json')
    return cfg


# ---------- small helpers ----------
def run(cmd, **kw):
    kw.setdefault('text', True)
    return subprocess.run(cmd, **kw)


def out(cmd, **kw):
    done = run(cmd, capture_output=True, **kw)
    if done.returncode:raise SystemExit(f'failed: {" ".join(map(str, cmd))}\n{done.stderr.strip()}')
    return done.stdout.strip()


def git(cfg, *args, cwd=None):
    return out(['git', *(['--git-dir', str(cfg['bare'])] if cwd is None else []), *args], cwd=cwd)


def systemctl(*args, check=True):
    env = dict(os.environ, XDG_RUNTIME_DIR=f'/run/user/{os.getuid()}')
    done = run(['systemctl', '--user', *args], capture_output=True, env=env)
    if check and done.returncode:raise SystemExit(f'systemctl {" ".join(args)} failed: {done.stderr.strip()}')
    return done.stdout.strip()


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def say(message):
    print(message, flush=True)


def confirm(question):
    if not sys.stdin.isatty():raise SystemExit(f'{question} — needs a person at the terminal (type yes).')
    return input(f'{question} Type yes to go on: ').strip() == 'yes'


def workers():
    """Run workers executing on this host (both harnesses). A run between executions has none."""
    done = run(['pgrep', '-af', '[d]aily_dev_v2 --worker'], capture_output=True)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    ids = sorted({part for line in lines for part in line.split() if part.startswith('devexp-')})
    return len(lines), ids


def _processes(proc_root=Path('/proc')):
    for proc in proc_root.glob('[0-9]*/cmdline'):
        if int(proc.parent.name) == os.getpid(): continue
        try: args = proc.read_bytes().decode(errors='replace').split('\0')
        except OSError: continue
        if args and args[-1] == '': args.pop()
        if args: yield proc.parent, args


def _is_cleanup_process(args):
    return (any(a == '-m' and b in {'benchmarks.attention_harness.frame_cleanup', 'benchmarks.attention_harness.run_storage'}
                for a, b in zip(args, args[1:])) or
            bool(args and Path(args[0]).name.startswith('python') and
                 any(Path(arg).name in {'frame_cleanup_backfill.py', 'state_log_dedupe.py', 'run_storage.py'} for arg in args)))


def cleanup_workers(cfg):
    """Count cleanup runs once across processes and bounded run/cell receipts."""
    ids = set()
    for proc, args in _processes():
        if not _is_cleanup_process(args): continue
        run_ids = {match[0] for arg in args for match in re.finditer(r'devexp-[A-Za-z0-9_-]+', arg)}
        ids.update(run_ids or {'pid:'+proc.name})
    roots = cfg.get('runs_roots', [cfg['data']/'harness/runs', cfg['stage_data']/'runs', *([cfg['stage2_data']/'runs'] if cfg.get('stage2_data') else [])])
    budget = 100000
    def entries(path):
        nonlocal budget
        try:
            with os.scandir(path) as rows:
                for entry in rows:
                    budget -= 1
                    if budget < 0: raise ValueError('receipt scan limit exceeded')
                    if entry.is_dir(follow_symlinks=False): yield Path(entry.path)
        except FileNotFoundError: return
    def inspect(path, run_id):
        try:
            # Refuse oversize/malformed receipts instead of declaring idle.
            with path.open('rb') as stream: raw = stream.read(1024*1024*1024+1)
            if len(raw) > 1024*1024*1024: raise ValueError('receipt too large')
            value = json.loads(raw)
            if not isinstance(value, dict):raise ValueError('cleanup receipt must be an object')
            if value.get('status') == 'in_progress': ids.add(run_id)
        except FileNotFoundError: pass
        except (OSError, ValueError): ids.add(run_id+':unreadable-cleanup')
    def inspect_run(folder, run_id):
        for name in ('frame-cleanup.json', 'run-compact.json', 'run-compact-pending.json'):
            inspect(folder/name, run_id)
        for cell in entries(folder/'cells'):
            for name in ('frame-cleanup.json', 'run-compact.json', 'run-compact-pending.json'):
                inspect(cell/name, run_id)
    for root in roots:
        try:
            for folder in entries(Path(root)):
                inspect_run(folder, folder.name)
                for artifact in entries(folder/'artifacts'):
                    inspect_run(artifact, folder.name)
        except (OSError, ValueError) as exc: ids.add('cleanup-scan:'+str(exc))
    return len(ids), sorted(ids)


def listening(port):
    return f':{port} ' in run(['ss', '-ltn'], capture_output=True).stdout


def http_ok(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:return response.status == 200
    except Exception:
        return False


def key_loaded(cfg):
    """True when the live harness process carries the PARCC key (counted, never shown)."""
    # The data dir may be a symlink (11-22: ab-campus-data -> ab-live-data) and the harness runs with the real
    # path, so match either spelling; a mismatch here failed every deploy's health check and rolled it back.
    roots = sorted({str(Path(cfg['data'])), str(Path(cfg['data']).resolve())})
    alternatives = '|'.join(root.replace('.', r'\.') for root in roots)
    done = run(['pgrep', '-f', f'[u]i_server --store ({alternatives})/harness'], capture_output=True)
    for pid in done.stdout.split():
        try:
            if any(item.startswith(b'PARCC_API_KEY=') and len(item) > 14 for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')):return True
        except OSError:
            pass
    return False


def live_commit(cfg):
    target = cfg['live'].resolve()
    try:return out(['git', 'rev-parse', 'HEAD'], cwd=target)
    except SystemExit:return None


def public_url(cfg):
    try:return cfg['url_file'].read_text().split()[0]
    except (OSError, IndexError):return None


def log(cfg, **row):
    cfg['state'].mkdir(parents=True, exist_ok=True)
    with open(cfg['state']/'deploy.log', 'a') as f:f.write(json.dumps(dict(at=now(), **row), ensure_ascii=False) + '\n')


def who(args):
    ssh = os.environ.get('SSH_CONNECTION', '').split()
    return dict(by=getattr(args, 'by', None) or os.environ.get('ABCTL_USER') or getpass.getuser(), from_ip=ssh[0] if ssh else None)


# ---------- main, live and the remote (11-22) ----------
def is_ancestor(cfg, older, newer):
    return run(['git', '--git-dir', str(cfg['bare']), 'merge-base', '--is-ancestor', older, newer], capture_output=True).returncode == 0


def on_main(cfg, commit):
    """Only commits on main go live, so main always contains what runs."""
    return is_ancestor(cfg, commit, cfg['deploy_branch'])


def has_remote(cfg):
    return cfg['remote'] in git(cfg, 'remote').split()


def checked_out(cfg, branch):
    """Whether some worktree has this branch checked out (moving it under that worktree would confuse its owner)."""
    return f'branch refs/heads/{branch}' in git(cfg, 'worktree', 'list', '--porcelain').splitlines()


def sync_main(cfg):
    """Bring main here and on the remote together, fast-forward only, in either direction.
    Returns a reason when main must not be deployed (they diverged), else None. A failed fetch is reported, not fatal."""
    if not has_remote(cfg):return None
    main, remote = cfg['deploy_branch'], cfg['remote']
    tracking = f'refs/remotes/{remote}/{main}'
    done = run(['git', '--git-dir', str(cfg['bare']), 'fetch', '--quiet', remote, f'+refs/heads/{main}:{tracking}'], capture_output=True, timeout=300)
    if done.returncode:say(f'!! could not fetch {main} from {remote} (deploying the local {main}): {done.stderr.strip()[-300:]}');return None
    local, theirs = git(cfg, 'rev-parse', main), git(cfg, 'rev-parse', tracking)
    if local == theirs:return None
    if is_ancestor(cfg, local, theirs):
        if checked_out(cfg, main):return f'{remote}/{main} is ahead, but {main} is checked out in a worktree; switch that worktree off {main}'
        git(cfg, 'update-ref', f'refs/heads/{main}', theirs, local)
        say(f'{main} fast-forwarded from {remote}: {local[:12]} -> {theirs[:12]}')
        return None
    if is_ancestor(cfg, theirs, local):return None  # ahead of the remote: pushed after the next switch
    return f'{main} here ({local[:12]}) and on {remote} ({theirs[:12]}) have diverged; merge them by hand'


def push_live(cfg, *tags):
    """Back up main, live and the given tags. main goes up only as a fast-forward; live may move back (rollback)."""
    if not has_remote(cfg):return
    main, live = cfg['deploy_branch'], cfg['live_branch']
    refs = [f'refs/heads/{main}:refs/heads/{main}', f'+refs/heads/{live}:refs/heads/{live}', *(f'refs/tags/{t}:refs/tags/{t}' for t in tags)]
    try:done = run(['git', '--git-dir', str(cfg['bare']), 'push', '--quiet', cfg['remote'], *refs], capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:say(f'!! push to {cfg["remote"]} timed out');return
    say(f'pushed {main}, {live} and {" ".join(tags)} to {cfg["remote"]}' if not done.returncode else f'!! push to {cfg["remote"]} failed: {done.stderr.strip()[-500:]}')


def record_live(cfg, commit, action):
    """After a good switch: tag it, point `live` at it, push. Problems here are reported; they never undo the switch."""
    tag = f'{"rollback" if action == "rollback" else "deploy"}/{datetime.datetime.now():%Y%m%d-%H%M%S}'
    try:
        git(cfg, 'tag', tag, commit)
        git(cfg, 'branch', '-f', cfg['live_branch'], commit)
    except SystemExit as exc:
        say(f'!! could not tag or mark the live commit: {exc}');return
    say(f'tagged {tag}; branch {cfg["live_branch"]} -> {commit[:12]}')
    push_live(cfg, tag)


# ---------- read-only commands ----------
def cmd_status(cfg, args):
    say(f'live      {cfg["live"]} -> {cfg["live"].resolve()}')
    commit = live_commit(cfg)
    if commit:say(f'commit    {out(["git", "log", "-1", "--format=%h %s (%an, %ar)"], cwd=cfg["live"].resolve())}')
    say(f'url       {public_url(cfg) or "(none yet)"}')
    for unit in [*cfg['units'], cfg['tunnel_unit'], *cfg['stage_units'], *cfg['stage2_units']]:
        say(f'{unit:20s} {systemctl("is-active", unit, check=False)}')
    for name, port in cfg['ports'].items():say(f'port {port} ({name}) {"listening" if listening(port) else "DOWN"}')
    say(f'PARCC key in live harness: {"yes" if key_loaded(cfg) else "NO"}')
    count, ids = workers()
    say(f'executing {count} worker(s) {" ".join(ids)}')
    cleaning, runs = cleanup_workers(cfg)
    say(f'cleaning frames {cleaning} ({" ".join(runs)})')
    say(f'new runs  {"PAUSED (" + str(cfg["stop_file"]) + ")" if cfg["stop_file"].exists() else "open"}')
    say(f'autodeploy {autodeploy_line(cfg)}')
    say(f'staging   {stage_line(cfg)}')
    say(f'stage 2   {stage2_line(cfg)}')
    free = shutil.disk_usage(cfg['data']).free / 1e9
    say(f'disk free {free:.0f} GB (gateway refuses new runs under {json.loads(cfg["gateway_json"].read_text()).get("min_free_gb")} GB)')
    path = cfg['state']/'deploy.log'
    if path.exists():
        say('recent deploys:')
        for line in path.read_text().splitlines()[-5:]:
            row = json.loads(line);say(f'  {row["at"]} {row.get("action")} {row.get("commit", "")[:12]} {row.get("result")} by {row.get("by")}')


def cmd_doctor(cfg, args):
    problems = []
    def check(ok, text):
        say(f'{"ok " if ok else "!! "} {text}')
        if not ok:problems.append(text)
    check(cfg['ws'].is_dir(), f'workspace {cfg["ws"]}')
    check((cfg['ws']/'envs/ui/bin/python').exists(), 'harness python envs/ui/bin/python')
    check(cfg['bare'].is_dir(), f'central repo {cfg["bare"]}')
    check(cfg['live'].is_symlink(), f'{cfg["live"]} is a release symlink (run "abctl adopt" once if not)')
    cloudflared = cfg['ws']/'tools/bin/cloudflared'
    check(cloudflared.exists() and os.access(cloudflared, os.X_OK), f'cloudflared at {cloudflared}')
    for path, mode in ((cfg['key_file'], 0o600), (cfg['secret'], 0o600)):
        ok = path.exists() and (path.stat().st_mode & 0o077) == 0
        check(ok, f'{path.name} exists and is owner-only ({oct(mode)})')
    check(cfg['gateway_json'].exists(), f'gateway config {cfg["gateway_json"]}')
    linger = run(['loginctl', 'show-user', getpass.getuser(), '-p', 'Linger'], capture_output=True).stdout.strip()
    check(linger == 'Linger=yes', 'systemd linger on (services survive logout)')
    for unit in cfg['stage_units']:check(systemctl('is-enabled', unit, check=False) != 'enabled', f'unit {unit} not started at boot (abctl stage starts it)')
    for unit in cfg['stage2_units']:check(systemctl('is-enabled', unit, check=False) != 'enabled', f'unit {unit} not started at boot (abctl stage2 starts it)')
    for unit in [*cfg['units'], cfg['tunnel_unit'], *cfg['timers']]:check(systemctl('is-enabled', unit, check=False) == 'enabled', f'unit {unit} enabled')
    check(has_remote(cfg), f'central repo has the remote {cfg["remote"]} (backups; merges from GitHub)')
    check(shutil.which('node') is not None, 'node (UI tests)')
    free = shutil.disk_usage(cfg['data']).free / 1e9
    check(free > 100, f'disk free {free:.0f} GB > 100 GB')
    say('all good' if not problems else f'{len(problems)} problem(s)')
    return 1 if problems else 0


def cmd_old_runs(cfg, args):
    """Patrol check: open old runs (page, replay video, frames) on the LIVE release and its data; report any that fail.
    abctl old-runs [RUN_ID …]; default sample = largest 3 finished runs + earliest + latest."""
    script=cfg['live']/'scripts/attentionbench/old_run_check.py'
    if not script.is_file():script=Path(__file__).resolve().parents[2]/'scripts/attentionbench/old_run_check.py'
    command=[str(cfg['ws']/'envs/ui/bin/python'),'-B',str(script),'--code-root',str(cfg['live'].resolve()),'--runs-root',str(cfg['data']/'harness/runs'),
             '--store',str(cfg['data']/'harness/attention.sqlite3')]+[x for r in args.run for x in ('--run',r)]
    env=dict(os.environ,ATTENTIONBENCH_WORKSPACE=str(cfg['ws']),PYTHONDONTWRITEBYTECODE='1')
    env.pop('ATTENTIONBENCH_DATA_ROOT_ALIAS',None)
    if declared_alias(cfg):env['ATTENTIONBENCH_DATA_ROOT_ALIAS']=declared_alias(cfg)   # the live service declares it
    return run(command,env=env,cwd=cfg['live'].resolve()).returncode


def cmd_url(cfg, args):
    say(public_url(cfg) or 'no public URL yet (is the tunnel running? abctl logs tunnel)')


def cmd_invite(cfg, args):
    say(out([sys.executable, '-B', '-m', 'remote_gateway', '--config', str(cfg['gateway_json']), 'invite', '--days', str(args.days)], cwd=cfg['live'].resolve()))
    say(f'site: {public_url(cfg)}')


def cmd_emails(cfg, args):
    """The email each person logged in with (operator only; no page shows them)."""
    say(out([sys.executable, '-B', '-m', 'remote_gateway', '--config', str(cfg['gateway_json']), 'emails'], cwd=cfg['live'].resolve()) or '(none yet)')


def cmd_manager(cfg, args):
    # 11-22 (user): keep membership and the private audit on the service host; propagate CLI errors.
    command = [sys.executable, '-B', '-m', 'remote_gateway', '--config', str(cfg['gateway_json']), 'manager', args.manager_command]
    if args.manager_command == 'add':
        if (args.user is None) == (args.name is None):raise SystemExit('abctl manager add: give either EMAIL/ID or --name, not both')
        command.extend([args.user] if args.user is not None else ['--name', args.name])
    elif args.manager_command in ('remove', 'code'):command.append(args.user)
    elif args.manager_command == 'log':
        if args.run:command.extend(['--run', args.run])
        command.extend(['-n', str(args.n)])
    say(out(command, cwd=cfg['live'].resolve()) or '(none yet)')


def cmd_pause(cfg, args):
    cfg['stop_file'].touch();say('new runs paused; runs already going continue')


def cmd_resume(cfg, args):
    cfg['stop_file'].unlink(missing_ok=True);say('new runs open')


def cmd_logs(cfg, args):
    unit = {'live': 'ab-harness-live', 'gateway': 'ab-gateway-live', 'tunnel': cfg['tunnel_unit'], 'stage': 'ab-harness-stage', 'stage-gateway': 'ab-gateway-stage'}.get(args.service, args.service)
    env = dict(os.environ, XDG_RUNTIME_DIR=f'/run/user/{os.getuid()}')
    return run(['journalctl', '--user', '-u', unit, '-n', str(args.lines), '--no-pager'], env=env).returncode


def cmd_releases(cfg, args):
    live = cfg['live'].resolve()
    for path in sorted(cfg['releases'].iterdir(), key=lambda p:p.stat().st_mtime):
        try:line = out(['git', 'log', '-1', '--format=%h %s (%ar)'], cwd=path)
        except SystemExit:line = '(not a git tree)'
        say(f'{"*" if path == live else " "} {path.name:16s} {line}')


# ---------- tests ----------
def ui_failures(tree):
    # Relative paths, so a failure has the same name in every release folder.
    done = run(['node', '--test', *sorted(str(p.relative_to(tree)) for p in (tree/'benchmarks/attention_harness/tests').glob('*.cjs'))], capture_output=True, cwd=tree)
    prefix = f'{Path(tree).resolve()}/'  # node prints whole-file failures with absolute paths
    return sorted({line.split(' - ', 1)[1].strip().replace(prefix, '') for line in done.stdout.splitlines() if line.lstrip().startswith('not ok') and ' - ' in line})


def baseline(cfg, commit, tree):
    """UI test failures of the live release, measured once on this host and cached (node versions differ by host)."""
    path = cfg['state']/f'ui-failures-v3-{commit}.json'
    if path.exists():return json.loads(path.read_text())
    say(f'measuring the UI test baseline of the live release {commit[:12]} …')
    value = ui_failures(tree);cfg['state'].mkdir(parents=True, exist_ok=True);path.write_text(json.dumps(value))
    return value


def test_tree(cfg, tree):
    """Gateway tests must all pass; UI tests may not fail anywhere the live release passes."""
    say('gateway tests …')
    # The harness-link tests resolve paths.json through the installed workspace, as the services do.
    env = dict(os.environ, ATTENTIONBENCH_WORKSPACE=str(cfg['ws']), PYTHONDONTWRITEBYTECODE='1')
    done = run([str(cfg['ws']/'envs/ui/bin/python'), '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'remote_gateway/tests'], capture_output=True, cwd=tree, env=env)
    say(done.stdout.strip().splitlines()[-1] if done.stdout.strip() else done.stderr.strip()[-400:])
    if done.returncode:return f'gateway tests failed:\n{done.stdout[-3000:]}'
    say('UI tests …')
    commit = live_commit(cfg)
    known = set(baseline(cfg, commit, cfg['live'].resolve())) if commit else set()
    new = [name for name in ui_failures(tree) if name not in known]
    if new:return 'UI tests that pass on the live release fail here:\n  ' + '\n  '.join(new)
    say('tests ok (no new UI failures)')
    return None


def declared_alias(cfg):
    """The ATTENTIONBENCH_DATA_ROOT_ALIAS value the live harness unit declares for the renamed data dir ('' if none)."""
    real=Path(cfg['data']/'harness').resolve()
    olds=[Path(os.path.abspath(cfg['data']/'harness'))]+([Path(cfg['old_data'])/'harness'] if cfg.get('old_data') else [])
    return os.pathsep.join(f'{old}={real}' for old in dict.fromkeys(olds) if old!=real and old.exists() and old.resolve()==real)


def perf_tree(cfg, tree):
    """Measure the candidate on this host before the live symlink or services change."""
    script=Path(tree)/'scripts/attentionbench/perf_check.py'
    if not script.is_file():return 'Performance gate refused deploy: candidate has no perf_check.py'
    say('page performance gate (candidate release, largest finished runs, fresh processes) …')
    env=dict(os.environ,ATTENTIONBENCH_WORKSPACE=str(cfg['ws']),PYTHONDONTWRITEBYTECODE='1')
    # 11-23: declare a renamed data dir like run_host_harness does, or the gate's fresh harness processes cannot open
    # old runs (their stored paths go through the old name) and the largest runs are skipped instead of measured.
    # 11-22: also the old name (cfg old_data) once cfg data is the real dir, as ab-harness-live.service declares it.
    alias=declared_alias(cfg)
    if alias:env['ATTENTIONBENCH_DATA_ROOT_ALIAS']=alias
    command=[str(cfg['ws']/'envs/ui/bin/python'),'-B',str(script),'--code-root',str(tree),
             '--runs-root',str(cfg['data']/'harness/runs'),'--store',str(cfg['data']/'harness/attention.sqlite3'),
             '--finished-only','-n','3','--prepare-cache','--cache-dir',str(cfg['data']/'harness/runs/.view-cache'),'--json']
    # A run the live release cannot render either (old data problem) is recorded and skipped, not a refusal.
    live=cfg['live'].resolve() if cfg['live'].is_symlink() else None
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
    live=cfg['live'].resolve() if cfg['live'].is_symlink() else None
    command=[str(cfg['ws']/'envs/ui/bin/python'),'-B',str(script),'--code-root',str(tree),'--runs-root',str(cfg['data']/'harness/runs'),
             '--store',str(cfg['data']/'harness/attention.sqlite3'),'--json']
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


PASS_FOR_SECONDS = 24*3600


def passed_key(cfg, tree):
    """What a pass is about: the code (git tree hash, so a --no-ff merge onto an unmoved main has the tested branch's tree)
    and the live release it was compared against (the UI baseline and the old-run gate both use it). None: cannot tell."""
    try:code, live = out(['git', 'rev-parse', 'HEAD^{tree}'], cwd=tree), live_commit(cfg)
    except (SystemExit, OSError):return None
    return f'{code}:{live}' if live else None


def read_passes(cfg):
    try:value = json.loads((cfg['state']/'passed.json').read_text())
    except (OSError, ValueError):return {}
    return value if isinstance(value, dict) else {}


def release_checks(cfg, tree):
    """Everything a release must pass before it may go live: the test gate, the page performance gate, the old-run gate.
    abctl test, abctl deploy and autodeploy all call this, so they run the same checks.
    11-24 (plans/stage-one-database.md, "do not test the same code twice"): a pass is remembered by tree hash plus the live
    commit for 24 h, so `abctl test <branch>` before a --no-ff merge spares autodeploy the same checks."""
    key = passed_key(cfg, tree)
    at = read_passes(cfg).get(key) if key else None  # no key (localctl, or live unreadable): nothing read or written
    if isinstance(at, (int, float)) and 0 <= time.time() - at < PASS_FOR_SECONDS:
        say(f'checks already passed for this code against the same live release {time.time()-at:.0f} s ago; not running them again')
        return None
    problem = test_tree(cfg, tree) or perf_tree(cfg, tree) or old_run_tree(cfg, tree)
    # 11-30: each check reads the live release when it starts, so a deploy during the checks (≈ 5 min) leaves a pass that
    # compared against two live releases. Remember it only when live did not move; else say so (the deploy checks again).
    if problem is None and key and passed_key(cfg, tree) != key:
        say(f'live moved from {key.split(":")[1][:12]} to {(live_commit(cfg) or "?")[:12]} during the checks; '
            'not remembering this pass (the deploy will check again against the new live release)')
        key = None
    if problem is None and key:
        passes = {k: v for k, v in read_passes(cfg).items() if isinstance(v, (int, float)) and time.time() - v < PASS_FOR_SECONDS}
        passes[key] = time.time();cfg['state'].mkdir(parents=True, exist_ok=True)
        temp = cfg['state']/'passed.json.tmp';temp.write_text(json.dumps(passes));temp.replace(cfg['state']/'passed.json')
    return problem


def release_for(cfg, ref):
    commit = git(cfg, 'rev-parse', '--verify', f'{ref}^{{commit}}')
    tree = cfg['releases']/commit[:12]
    if not tree.exists():
        cfg['releases'].mkdir(parents=True, exist_ok=True)
        git(cfg, 'worktree', 'add', '--detach', str(tree), commit)
    return commit, tree


def cmd_test(cfg, args):
    commit, tree = release_for(cfg, args.ref)
    say(f'testing {commit[:12]} in {tree}')
    problem = release_checks(cfg, tree)
    if problem:say(problem);return 1
    return 0


# ---------- deploy / rollback ----------
class Lock:
    def __init__(self, cfg, args, action):
        cfg['state'].mkdir(parents=True, exist_ok=True)
        self.path, self.info = cfg['state']/'deploy.lock', dict(action=action, at=now(), pid=os.getpid(), **who(args))
    def __enter__(self):
        self.f = open(self.path, 'a+')
        try:fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.f.seek(0);raise SystemExit(f'another deploy is running: {self.f.read().strip()}')
        self.f.seek(0);self.f.truncate();self.f.write(json.dumps(self.info));self.f.flush()
        return self
    def __exit__(self, *exc):
        self.f.seek(0);self.f.truncate();fcntl.flock(self.f, fcntl.LOCK_UN);self.f.close()


def busy(cfg):
    count, ids = workers()
    staged = set(stage_busy(cfg)) | set(stage2_busy(cfg))  # deploys never touch staging or stage 2, so their runs do not hold a deploy up
    if staged:ids = [i for i in ids if i not in staged];count = max(0, count - len(staged))
    cleaning, runs = cleanup_workers(cfg)
    return count + cleaning, f'{count} run worker(s) executing ({" ".join(ids)}); cleaning frames {cleaning} ({" ".join(runs)})'


def wait_idle(cfg, args):
    count, detail = busy(cfg)
    if not count:return
    if args.now:
        if not confirm(detail+'; restarting now stops workers and interrupts frame cleanup.'):raise SystemExit('not deployed')
        return
    deadline = time.time() + float(args.wait_hours or cfg['idle_wait_hours']) * 3600
    while count:
        if time.time() > deadline:raise SystemExit(f'still busy after {args.wait_hours or cfg["idle_wait_hours"]} h: {detail} — not deployed')
        say(f'{datetime.datetime.now():%H:%M} waiting: {detail}; checking again in 2 min')
        time.sleep(120);count, detail = busy(cfg)


def backup_db(cfg):
    folder = cfg['data']/'gateway-backups';folder.mkdir(exist_ok=True)
    target = folder/f'gateway-{datetime.datetime.now():%Y%m%d-%H%M%S}.sqlite3'
    with sqlite3.connect(cfg['gateway_db']) as source, sqlite3.connect(target) as copy:source.backup(copy)
    for old in sorted(folder.glob('gateway-*.sqlite3'))[:-10]:old.unlink()
    return target


def point_live(cfg, tree):
    link = cfg['live'].with_name('.attentionbench.next')
    link.unlink(missing_ok=True);link.symlink_to(tree);os.replace(link, cfg['live'])


def restart_and_check(cfg):
    for unit in cfg['units']:systemctl('restart', unit)
    deadline = time.time() + 120
    while time.time() < deadline:
        time.sleep(5)
        missing = [f'port {p}' for p in (cfg['ports']['live_harness'], cfg['ports']['live']) if not listening(p)]
        if not missing and not key_loaded(cfg):missing.append('PARCC key in live harness')
        gw = cfg['ports']['live']
        if not missing:
            missing = [path for path in ('/ui/', '/api/lobby') if not http_ok(f'http://127.0.0.1:{gw}{path}')]
        if not missing:return None
    return 'not healthy after 120 s: ' + ', '.join(missing)


def apply_gateway_config(cfg, tree):
    """Write the release's gateway.json (from its template) when it differs in content. Returns the old text to restore
    on a rollback, or None when nothing changed. A release without the template leaves the file as it is."""
    text = render_units(cfg, tree).get('gateway.json')
    if text is None:return None
    path = cfg['gateway_json']
    old = path.read_text() if path.exists() else None
    try:
        if old is not None and json.loads(old) == json.loads(text):return None
    except ValueError:pass  # an unreadable file is replaced
    if old is not None:
        folder = cfg['data']/'gateway-backups/config';folder.mkdir(parents=True, exist_ok=True)
        (folder/f'gateway.json.{datetime.datetime.now():%Y%m%d-%H%M%S}').write_text(old)
    tmp = path.with_name('.gateway.json.next');tmp.write_text(text);os.replace(tmp, path)
    say(f'gateway.json updated from {Path(tree).name}' + (' (old one in gateway-backups/config/)' if old is not None else ''))
    return old if old is not None else ''


def switch(cfg, args, commit, tree, action):
    was_paused = cfg['stop_file'].exists()
    # The gateway shows this line to visitors while the switch runs (11-10: say why, not just "paused").
    if not was_paused:cfg['stop_file'].write_text('Remote is updating. New runs open again in about a minute; runs already going keep going.\n')
    previous = cfg['live'].resolve()
    try:
        backup = backup_db(cfg);say(f'gateway database backed up: {backup}')
        old_config = apply_gateway_config(cfg, tree)
        point_live(cfg, tree);say(f'live -> {tree}')
        problem = restart_and_check(cfg)
        if problem:
            say(f'!! {problem}; switching back to {previous}')
            if old_config:cfg['gateway_json'].write_text(old_config);say('gateway.json put back')
            point_live(cfg, previous);again = restart_and_check(cfg)
            log(cfg, action=action, commit=commit, result='rolled back', error=problem, after_rollback=again or 'healthy', **who(args))
            raise SystemExit(f'deploy failed and was rolled back ({"healthy" if not again else again}): {problem}')
        history = cfg['state']/'history.json'
        rows = json.loads(history.read_text()) if history.exists() else []
        rows.append(dict(at=now(), release=str(tree), commit=commit, previous=str(previous)));history.write_text(json.dumps(rows[-50:], indent=1))
        log(cfg, action=action, commit=commit, result='ok', release=str(tree), **who(args))
        say(f'{action} done: {commit[:12]} is live at {public_url(cfg)}')
    finally:
        if not was_paused:cfg['stop_file'].unlink(missing_ok=True)
    if (tree/'.git').exists():record_live(cfg, commit, action)  # the adopted original is not a commit of the repo
    prune(cfg)


# A run that has not ended can still be resumed, and it resumes from the release it was frozen on.
RUN_ENDED = {'completed', 'failed', 'cancelled', 'condition_invalid', 'stopped', 'budget_exhausted', 'needs_review'}


def releases_in_use(cfg):
    """Releases that an unfinished run (running, paused, not started) is frozen on, on the live and the staging harness.
    11-18: a paused run could not resume after three deploys pruned its release ("frozen experiment runtime missing").
    A run whose state cannot be read counts as unfinished: keeping a release is cheap, losing one strands a run."""
    import sqlite3
    used = set()
    for runs in (cfg['data']/'harness/runs', cfg['stage_data']/'harness/runs', cfg['stage2_data']/'runs'):
        if not runs.is_dir():continue
        for run_dir in runs.glob('devexp-*'):
            for lock in run_dir.glob('artifacts/devexp-*/identity-lock.json'):
                try:root = Path(json.loads(lock.read_text())['source_root'])
                except (OSError, ValueError, KeyError, TypeError):continue
                ended = False
                try:
                    db = sqlite3.connect(f'file:{run_dir/"ledger.sqlite3"}?mode=ro', uri=True)
                    try:states = [json.loads(r[0]) for r in db.execute('SELECT payload FROM v2_experiments')]
                    finally:db.close()
                    ended = bool(states) and all(e.get('cancelled') or e.get('state') in RUN_ENDED for e in states)
                except (sqlite3.Error, ValueError):pass
                if not ended:used.add(root.resolve())
    return used


def prune(cfg):
    # Never removed: the live release, the one before it (the rollback target), and any release an unfinished run is
    # frozen on. Others: the newest are kept.
    live = cfg['live'].resolve()
    history = cfg['state']/'history.json'
    rows = json.loads(history.read_text()) if history.exists() else []
    keep = {live, *(Path(rows[-1]['previous']).resolve() for _ in [0] if rows), *releases_in_use(cfg),
            *([cfg['stage'].resolve()] if stage_up(cfg) else []), *([cfg['stage2'].resolve()] if stage2_state(cfg) and cfg['stage2'].is_symlink() else [])}
    trees = sorted((p for p in cfg['releases'].iterdir() if p.is_dir() and p.resolve() not in keep), key=lambda p:p.stat().st_mtime)
    for old in trees[:max(0, len(trees) - max(0, cfg['keep_releases'] - len(keep)))]:
        if (old/'.git').is_file():git(cfg, 'worktree', 'remove', '--force', str(old))
        # A non-worktree release (the adopted original) is kept: it is the oldest fallback and is removed only by hand.


def cmd_deploy(cfg, args):
    with Lock(cfg, args, 'deploy'):
        diverged = sync_main(cfg)
        if diverged:say(f'!! {diverged}')
        commit = git(cfg, 'rev-parse', '--verify', f'{args.ref}^{{commit}}')
        main = cfg['deploy_branch']
        if not on_main(cfg, commit):
            say(f'!! {args.ref} ({commit[:12]}) is not on {main}. Only {main} goes live, so {main} always contains what runs.')
            say(f'   Merge it into {main} first (a pull request on GitHub, or git merge locally); abctl test {args.ref} checks it without deploying.')
            if not args.allow_branch or not confirm(f'Deploy {args.ref} anyway, although it is not on {main}?'):return 1
        commit, tree = release_for(cfg, commit)
        live = live_commit(cfg)
        if live == commit:say(f'{commit[:12]} is already live');return 0
        if live and run(['git', '--git-dir', str(cfg['bare']), 'merge-base', '--is-ancestor', live, commit]).returncode:
            say(f'!! {args.ref} ({commit[:12]}) does not contain the live commit {live[:12]}: deploying it drops changes that are live now.')
            say('   Merge or rebase onto the live commit first (git merge main), or pass --allow-drop if that is intended.')
            if not args.allow_drop or not confirm('Deploy anyway and drop the live changes?'):return 1
        say(f'deploying {args.ref} = {commit[:12]} ({out(["git", "log", "-1", "--format=%s", commit], cwd=tree)})')
        problem = release_checks(cfg, tree)
        if problem:
            log(cfg, action='deploy', commit=commit, result='tests failed', error=problem[:2000], **who(args))
            say(problem);say('not deployed');return 1
        wait_idle(cfg, args)
        switch(cfg, args, commit, tree, 'deploy')
    return 0


def cmd_rollback(cfg, args):
    with Lock(cfg, args, 'rollback'):
        history = cfg['state']/'history.json'
        rows = json.loads(history.read_text()) if history.exists() else []
        live = cfg['live'].resolve()
        target = Path(args.release) if args.release else Path(rows[-1]['previous']) if rows and Path(rows[-1]['release']) == live else None
        if target and not target.is_absolute():target = cfg['releases']/target
        if not target or not target.exists():raise SystemExit('no previous release to roll back to (see abctl releases; abctl rollback <name>)')
        commit = out(['git', 'rev-parse', 'HEAD'], cwd=target) if (target/'.git').exists() else target.name
        say(f'rolling back {live.name} -> {target.name}')
        wait_idle(cfg, args)
        switch(cfg, args, commit, target, 'rollback')
        # Otherwise the next tick would deploy main again, the version just rolled back from.
        if not cfg['autodeploy_off'].exists():
            cfg['autodeploy_off'].write_text(f'rolled back from {live.name} at {now()} by {who(args)["by"]}\n')
            say('autodeploy is off until main has a fix: abctl autodeploy on')
    return 0


# ---------- autodeploy (11-22) ----------
def autodeploy_state(cfg):
    try:return json.loads(cfg['autodeploy_state'].read_text())
    except (OSError, ValueError):return {}


def save_autodeploy(cfg, commit, status, detail=''):
    cfg['state'].mkdir(parents=True, exist_ok=True)
    cfg['autodeploy_state'].write_text(json.dumps(dict(at=now(), commit=commit, status=status, detail=detail[:2000]), ensure_ascii=False))


def autodeploy_line(cfg):
    if cfg['autodeploy_off'].exists():return f'OFF ({cfg["autodeploy_off"].read_text().strip()}); abctl autodeploy on'
    state = autodeploy_state(cfg)
    if not state:return 'on (nothing deployed by it yet)'
    return f'on; last: {state["status"]} {state.get("commit", "")[:12]} at {state["at"]}' + (f' — {state["detail"].splitlines()[0]}' if state.get('detail') else '')


def autodeploy_tick(cfg, args):
    """One look: deploy main if it moved, skipping changes limited to notes/ and root *.md files. Never waits: when runs are executing it says so and the next tick tries again.
    A commit whose tests failed, or that was rolled back, is not tried again; the next commit on main is."""
    if cfg['autodeploy_off'].exists():say(f'autodeploy is off: {cfg["autodeploy_off"].read_text().strip()}');return 0
    args.by = args.by or 'autodeploy'
    try:lock = Lock(cfg, args, 'autodeploy').__enter__()
    except SystemExit as exc:say(f'{exc}; trying again next time');return 0
    try:
        diverged = sync_main(cfg)
        if diverged:save_autodeploy(cfg, '', 'blocked', diverged);say(f'!! {diverged}');return 1
        commit, live = git(cfg, 'rev-parse', cfg['deploy_branch']), live_commit(cfg)
        if commit == live:return 0
        state = autodeploy_state(cfg)
        if state.get('commit') == commit and state.get('status') in ('failed', 'docs-only'):return 0  # reported already
        if live and not is_ancestor(cfg, live, commit):
            save_autodeploy(cfg, commit, 'failed', f'{cfg["deploy_branch"]} does not contain the live commit {live[:12]}')
            say(f'!! {cfg["deploy_branch"]} ({commit[:12]}) does not contain the live commit {live[:12]}; not deploying');return 1
        if live:
            try:changed = git(cfg, 'diff', '--name-only', live, commit).splitlines()
            except (SystemExit, OSError):changed = []  # listing failure must not suppress a deploy
            if changed and all(path.startswith('notes/') or ('/' not in path and path.endswith('.md')) for path in changed):
                detail = f'{len(changed)} doc files changed since live {live[:12]}; live stays on the previous code release'
                save_autodeploy(cfg, commit, 'docs-only', detail)
                say(f'autodeploy: {commit[:12]} docs-only: {detail}');return 0
        commit, tree = release_for(cfg, commit)
        if not (state.get('commit') == commit and state.get('status') == 'waiting'):
            say(f'autodeploy: testing {commit[:12]} ({out(["git", "log", "-1", "--format=%s", commit], cwd=tree)})')
            problem = release_checks(cfg, tree)
            if problem:
                log(cfg, action='autodeploy', commit=commit, result='tests failed', error=problem[:2000], **who(args))
                save_autodeploy(cfg, commit, 'failed', problem);say(problem);return 1
        count, detail = busy(cfg)
        if count:save_autodeploy(cfg, commit, 'waiting', detail);say(f'autodeploy: {commit[:12]} tested, waiting: {detail}');return 0
        try:switch(cfg, args, commit, tree, 'autodeploy')
        except SystemExit as exc:save_autodeploy(cfg, commit, 'failed', str(exc));say(str(exc));return 1
        save_autodeploy(cfg, commit, 'live')
        return 0
    finally:
        lock.__exit__()


def cmd_autodeploy(cfg, args):
    if args.action == 'run':return autodeploy_tick(cfg, args)
    if args.action == 'off':
        cfg['state'].mkdir(parents=True, exist_ok=True)
        cfg['autodeploy_off'].write_text(f'turned off at {now()} by {who(args)["by"]}' + (f': {args.reason}' if args.reason else '') + '\n')
    elif args.action == 'on':cfg['autodeploy_off'].unlink(missing_ok=True)
    say(f'autodeploy {autodeploy_line(cfg)}')
    say(f'{cfg["deploy_branch"]} {git(cfg, "rev-parse", "--short=12", cfg["deploy_branch"])}, live {(live_commit(cfg) or "?")[:12]}')
    return 0


# ---------- setup ----------
def cmd_adopt(cfg, args):
    """One time: turn the plain checkout at repos/attentionbench into a release and the symlink."""
    live = cfg['live']
    if live.is_symlink():say(f'{live} is already a symlink');return 0
    commit = git(cfg, 'rev-parse', '--verify', f'{args.ref}^{{commit}}')
    expected = git(cfg, 'rev-parse', f'{commit}^{{tree}}')
    actual = out(['git', 'rev-parse', 'HEAD^{tree}'], cwd=live)
    if expected != actual and not confirm(f'the live checkout tree {actual[:12]} differs from {args.ref} {expected[:12]}.'):return 1
    with Lock(cfg, args, 'adopt'):
        wait_idle(cfg, args)
        cfg['releases'].mkdir(parents=True, exist_ok=True)
        original = cfg['releases']/f'original-{datetime.date.today():%Y%m%d}'
        os.rename(live, original)
        _, tree = release_for(cfg, commit)
        live.symlink_to(original)  # keep serving the exact original until the switch below
        switch(cfg, args, commit, tree, 'adopt')
    return 0


def cmd_workspace(cfg, args):
    """A personal worktree of the central repo for editing; commits land in the central repo directly."""
    path = HOME/'ab-dev'/args.name
    if path.exists():say(f'{path} exists');return 0
    branches = git(cfg, 'branch', '--list', args.name)
    git(cfg, 'worktree', 'add', str(path), *([args.name] if branches else ['-b', args.name, args.base]))
    say(f'workspace ready: {path} (branch {args.name}, from {args.base if not branches else "existing branch"})')
    say(f'  cd {path}; edit; git add -A; git -c user.name="Your Name" -c user.email=you@upenn.edu commit -m "..."')
    say(f'  abctl test {args.name}      # same checks as a deploy, nothing goes live')
    say(f'  git push origin {args.name}  # then a pull request into main on GitHub; main goes live by itself (abctl autodeploy)')
    return 0


# ---------- staging (11-22) ----------
# Up only while someone tests a branch. Same settings and model key as the public site, its own data, accounts and
# invites; it shares the simulator lock, the Codex login and the machine with the public site.
# 11-23 (yishao): by default it shows the live site's runs through a read-only mount (accounts stay its own), so pages are
# checked against real runs; --own-data runs it on its own data instead, where test runs can start.
STAGE_OWN = ('state_dir', 'upstream', 'ui_dir', 'host_id', 'listen_host', 'listen_port', 'cookie_secure', 'trusted_proxy', 'stop_files')


def stage_state(cfg):
    try:return json.loads(cfg['stage_state'].read_text())
    except (OSError, ValueError):return {}


def stage_up(cfg):
    return bool(stage_state(cfg))


def point_stage(cfg, tree):
    link = cfg['stage'].with_name('.attentionbench-stage.next')
    link.unlink(missing_ok=True);link.symlink_to(tree);os.replace(link, cfg['stage'])


def write_stage_config(cfg, live_data=None):
    """The public gateway's settings (limits, Lab Codex, disk floor, retention), with staging's own port, data and UI.
    live_data (11-23, the default): it also reads the live gateway's runs and names, read-only. None keeps the current mode."""
    if live_data is None:live_data = bool(stage_state(cfg).get('live_data'))
    public = json.loads(cfg['gateway_json'].read_text())
    value = {k: v for k, v in public.items() if k not in STAGE_OWN}
    state = cfg['stage_data']/'gateway-state'
    value.update(state_dir=str(state), upstream=f'http://127.0.0.1:{cfg["ports"]["stage_harness"]}',
                 ui_dir=str(cfg['stage']/'benchmarks/attention_harness/ui'), host_id='stage', listen_port=cfg['ports']['stage'],
                 cookie_secure=False,  # reached over plain http://127.0.0.1 through ssh -L, never through a tunnel
                 stop_files=[str(cfg['stage_data']/'stop-new-runs')])
    if live_data:value['live_view'] = str(Path(public['state_dir'])/'gateway.sqlite3')
    cfg['stage_data'].mkdir(parents=True, exist_ok=True)
    cfg['stage_gateway_json'].write_text(json.dumps(value, indent=1) + '\n')
    if not (state/'gateway.secret').exists():
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        old = cfg['stage_data']/'gateway.secret'
        secret = old.read_bytes() if old.exists() else os.urandom(32).hex().encode()
        fd = os.open(state/'gateway.secret', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:f.write(secret)
    copy_google_client(Path(public['state_dir']), state)


def write_stage_env(cfg, live_data):
    """What the staging units run on (11-23). Empty: staging's own data (--own-data). Default: both units see the live data through a
    read-only mount (bwrap), and the harness reads it with --read-only, its scratch kept in the staging folder."""
    lines = []
    if live_data:
        data = cfg['data'].resolve()
        lines = [f'STAGE_WRAP=/usr/bin/bwrap --dev-bind / / --ro-bind {data} {data} --proc /proc --unshare-pid --die-with-parent',
                 f'STAGE_SOURCE={data}/harness',
                 f'STAGE_HARNESS_ARGS=--read-only --scratch {cfg["stage_data"]}/live-view']
    cfg['stage_data'].mkdir(parents=True, exist_ok=True)
    # --own-data: its empty store went to the trash on 11-23; the harness needs the file and makes the tables.
    if not live_data:(cfg['stage_data']/'attention.sqlite3').touch()
    (cfg['stage_data']/'stage.env').write_text(''.join(line + '\n' for line in lines))


def stage_units_take_env(cfg):
    """Units installed before 11-23 ignore stage.env and would run on staging data (deploys do not rewrite units; abctl install does)."""
    paths = [HOME/'.config/systemd/user'/f'{unit}.service' for unit in cfg['stage_units']]
    return all(path.exists() and 'stage.env' in path.read_text() for path in paths)


def start_stage(cfg, live_data=False):
    write_stage_config(cfg, live_data);write_stage_env(cfg, live_data)
    for unit in cfg['stage_units']:systemctl('restart', unit)
    deadline, missing = time.time() + 90, ['no health check ran']
    while time.time() < deadline:
        time.sleep(3)
        missing = [f'port {p}' for p in (cfg['ports']['stage_harness'], cfg['ports']['stage']) if not listening(p)]
        if not missing and not http_ok(f'http://127.0.0.1:{cfg["ports"]["stage"]}/ui/'):missing = ['/ui/ on the staging gateway']
        if not missing:return None
    return 'not healthy after 90 s: ' + ', '.join(missing)


def stop_stage(cfg):
    for unit in reversed(cfg['stage_units']):systemctl('stop', unit, check=False)


def stage_busy(cfg):
    """Run workers executing on the staging harness (its runs live under the test data folder)."""
    _, ids = workers()
    mine = {p.name for root in (cfg['stage_data']/'runs', cfg['stage_data']/'harness/runs') if root.is_dir() for p in root.iterdir()}
    return [i for i in ids if i in mine]


def stage_line(cfg):
    state = stage_state(cfg)
    if not state:return 'down (abctl stage <branch> starts it)'
    port = cfg['ports']['stage']
    return (f'{state["ref"]} ({state.get("commit", "")[:12]}) by {state.get("by")} since {state.get("at")}: '
            f'http://127.0.0.1:{port}/ through ssh -L {port}:127.0.0.1:{port}' + (' · live data, read-only' if state.get('live_data') else ' · own data'))


def cmd_stage(cfg, args):
    """Hand testing: start staging on a branch, stop it, or make a staging invite code. Never touches the public site."""
    own_data = bool(getattr(args, 'own_data', False))
    if own_data and args.target in (None, 'down', 'invite', 'live'):raise SystemExit('--own-data goes with a branch: abctl stage <branch> --own-data')
    live_data = args.target not in (None, 'down', 'invite', 'live') and not own_data
    if live_data and not stage_units_take_env(cfg):
        raise SystemExit('the installed staging units predate live data on staging and would run on staging data: '
                         'abctl install, then try again (or abctl stage <branch> --own-data)')
    if args.target is None:say(f'staging {stage_line(cfg)}');return 0
    if args.target == 'invite':
        write_stage_config(cfg)
        say(out([sys.executable, '-B', '-m', 'remote_gateway', '--config', str(cfg['stage_gateway_json']), 'invite', '--days', str(args.days)], cwd=cfg['live'].resolve()))
        say(f'staging: ssh -L {cfg["ports"]["stage"]}:127.0.0.1:{cfg["ports"]["stage"]} <this host>, then open http://127.0.0.1:{cfg["ports"]["stage"]}/')
        return 0
    if args.target == 'live':raise SystemExit('staging no longer follows live: abctl stage down stops it, abctl stage <branch> starts it')
    with Lock(cfg, args, 'stage'):
        busy = stage_busy(cfg)
        if busy and not (args.now and confirm(f'staging runs executing ({" ".join(busy)}); this stops them.')):
            say(f'staging runs executing ({" ".join(busy)}); nothing changed (wait, or --now)');return 1
        if args.target == 'down':
            stop_stage(cfg);cfg['stage_state'].unlink(missing_ok=True)
            log(cfg, action='stage', ref='down', result='ok', **who(args));say('staging down');return 0
        before = stage_state(cfg)
        commit, tree = release_for(cfg, args.target)
        previous = cfg['stage'].resolve() if before and cfg['stage'].is_symlink() else None
        point_stage(cfg, tree);say(f'staging -> {tree}')
        problem = start_stage(cfg, live_data)
        if problem:
            if previous:say(f'!! {problem}; staging back on {before["ref"]}');point_stage(cfg, previous);start_stage(cfg, bool(before.get('live_data')))
            else:say(f'!! {problem}; staging stays down');stop_stage(cfg)
            log(cfg, action='stage', ref=args.target, commit=commit, result='failed', error=problem, **who(args));return 1
        cfg['stage_state'].write_text(json.dumps(dict(ref=args.target, commit=commit, at=now(), live_data=live_data, **who(args))))
        log(cfg, action='stage', ref=args.target, commit=commit, result='ok', **who(args))
        say(f'staging {stage_line(cfg)}')
    # 11-29 (owner, "what was tested is not tested again"): the release checks run in the background while people look
    # at staging. A pass is remembered by tree hash + live commit (release_checks), so merging this branch --no-ff onto
    # an unmoved main deploys without running them again. Same checks as abctl test; nothing is skipped here.
    if not getattr(args, 'no_checks', False):
        out_path = cfg['state']/f'stage-checks-{commit[:12]}.log';cfg['state'].mkdir(parents=True, exist_ok=True)
        with open(out_path, 'w') as handle:
            subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), 'test', commit], stdout=handle, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(Path(__file__).resolve().parents[2]))
        say(f'release checks for {commit[:12]} started in the background: {out_path} (a pass lets a --no-ff merge deploy without re-testing)')
    return 0


# ---------- stage 2 (11-24) ----------
# A second hand-testing site: the live runs read-only next to its own runs, which it starts and keeps in its own database
# (~/ab-stage2-data). Two harnesses: its own (writable) and a --read-only one over the live data; the gateway shows both and
# sends each run to the one that has it. All three processes see the live data through a read-only mount (bwrap), so the branch
# under test cannot change live whatever its code does. Sign in with a live account; limits count live and stage 2 runs together.
def stage2_state(cfg):
    try:return json.loads(cfg['stage2_state'].read_text())
    except (OSError, ValueError):return {}


def point_stage2(cfg, tree):
    link = cfg['stage2'].with_name('.attentionbench-stage2.next')
    link.unlink(missing_ok=True);link.symlink_to(tree);os.replace(link, cfg['stage2'])


def write_stage2_config(cfg):
    """The public gateway's settings, with stage 2's own port, data, UI, and the two harnesses."""
    public = json.loads(cfg['gateway_json'].read_text())
    value = {k: v for k, v in public.items() if k not in STAGE_OWN}
    data, state = cfg['stage2_data'], cfg['stage2_data']/'gateway-state'
    value.update(state_dir=str(state), upstream=f'http://127.0.0.1:{cfg["ports"]["stage2_harness"]}',
                 live_upstream=f'http://127.0.0.1:{cfg["ports"]["stage2_live_harness"]}', live_view=str(Path(public['state_dir'])/'gateway.sqlite3'),
                 ui_dir=str(cfg['stage2']/'benchmarks/attention_harness/ui'), host_id='stage2', listen_port=cfg['ports']['stage2'],
                 cookie_secure=False,  # reached over plain http://127.0.0.1 through ssh -L, never through a tunnel
                 stop_files=[str(data/'stop-new-runs')])
    for folder in (data, data/'runs', data/'artifacts', data/'live-view'):folder.mkdir(parents=True, exist_ok=True)
    (data/'attention.sqlite3').touch()  # the harness needs the file and makes the tables
    cfg['stage2_gateway_json'].write_text(json.dumps(value, indent=1) + '\n')
    if not (state/'gateway.secret').exists():
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(state/'gateway.secret', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:f.write(os.urandom(32).hex().encode())
    copy_google_client(Path(public['state_dir']), state)


def copy_google_client(live_state, state):
    """11-25: staging signs in with the live site's Google client (its own redirect address must be registered with Google).
    Copied owner-only when the live one is there; its content is never printed."""
    source = live_state/'google-client.json'
    if not source.is_file():return
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = source.read_bytes()
    tmp = state/'.google-client.json.next'
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:f.write(data)
    os.replace(tmp, state/'google-client.json')


def start_stage2(cfg):
    write_stage2_config(cfg)
    for unit in cfg['stage2_units']:systemctl('restart', unit)
    ports = [cfg['ports'][k] for k in ('stage2_live_harness', 'stage2_harness', 'stage2')]
    deadline, missing = time.time() + 120, ['no health check ran']
    while time.time() < deadline:
        time.sleep(3)
        missing = [f'port {p}' for p in ports if not listening(p)]
        if not missing and not http_ok(f'http://127.0.0.1:{cfg["ports"]["stage2"]}/ui/'):missing = ['/ui/ on the stage 2 gateway']
        if not missing:return None
    return 'not healthy after 120 s: ' + ', '.join(missing)


def stop_stage2(cfg):
    for unit in reversed(cfg['stage2_units']):systemctl('stop', unit, check=False)


def stage2_busy(cfg):
    """Run workers executing on stage 2's own harness."""
    _, ids = workers()
    root = cfg['stage2_data']/'runs'
    mine = {p.name for p in root.iterdir()} if root.is_dir() else set()
    return [i for i in ids if i in mine]


def stage2_line(cfg):
    state = stage2_state(cfg)
    if not state:return 'down (abctl stage2 <branch> starts it)'
    port = cfg['ports']['stage2']
    return (f'{state["ref"]} ({state.get("commit", "")[:12]}) by {state.get("by")} since {state.get("at")}: '
            f'http://127.0.0.1:{port}/ through ssh -L {port}:127.0.0.1:{port} · live runs read-only + its own')


def cmd_stage2(cfg, args):
    """Stage 2: start it on a branch, stop it, or show it. Never touches the public site or staging."""
    if args.target is None:say(f'stage 2 {stage2_line(cfg)}');return 0
    with Lock(cfg, args, 'stage2'):
        busy = stage2_busy(cfg)
        if busy and not (args.now and confirm(f'stage 2 runs executing ({" ".join(busy)}); this stops them.')):
            say(f'stage 2 runs executing ({" ".join(busy)}); nothing changed (wait, or --now)');return 1
        if args.target == 'down':
            stop_stage2(cfg);cfg['stage2_state'].unlink(missing_ok=True)
            log(cfg, action='stage2', ref='down', result='ok', **who(args));say('stage 2 down');return 0
        before = stage2_state(cfg)
        commit, tree = release_for(cfg, args.target)
        previous = cfg['stage2'].resolve() if before and cfg['stage2'].is_symlink() else None
        point_stage2(cfg, tree);say(f'stage 2 -> {tree}')
        problem = start_stage2(cfg)
        if problem:
            if previous:say(f'!! {problem}; stage 2 back on {before["ref"]}');point_stage2(cfg, previous);start_stage2(cfg)
            else:say(f'!! {problem}; stage 2 stays down');stop_stage2(cfg)
            log(cfg, action='stage2', ref=args.target, commit=commit, result='failed', error=problem, **who(args));return 1
        cfg['stage2_state'].write_text(json.dumps(dict(ref=args.target, commit=commit, at=now(), **who(args))))
        log(cfg, action='stage2', ref=args.target, commit=commit, result='ok', **who(args))
        say(f'stage 2 {stage2_line(cfg)}')
    return 0


def render_units(cfg, source):
    values = dict(WS=str(cfg['ws']), DATA=str(cfg['data']), OLD_DATA=str(cfg['old_data']), STAGE_DATA=str(cfg['stage_data']), STAGE2_DATA=str(cfg.get('stage2_data', DEFAULTS['stage2_data'])),
                  PUBLIC_HOST=cfg.get('public_host', DEFAULTS['public_host']), TUNNEL_NAME=cfg.get('tunnel_name', DEFAULTS['tunnel_name']),
                  **{f'PORT_{k.upper()}': str(v) for k, v in cfg['ports'].items()})
    units = {}
    for path in sorted((source/'remote_gateway/deploy/host').glob('*.in')):
        text = path.read_text()
        for key, value in values.items():text = text.replace(f'@{key}@', value)
        units[path.name[:-3]] = text
    return units


def cmd_install(cfg, args):
    """New host or repaired host: write the systemd units and tunnel script from the templates, check secrets."""
    source = Path(__file__).resolve().parents[2]
    units = render_units(cfg, source)
    units.pop('gateway.json', None)  # written by deploys (apply_gateway_config), with a backup, not here
    targets = {name: (cfg['ws']/'tools/bin'/name if name == 'abctl' else cfg['data']/name if name.endswith('.sh') else HOME/'.config/systemd/user'/name) for name in units}
    changed = [name for name in units if not targets[name].exists() or targets[name].read_text() != units[name]]
    for name in units:say(f'{"changed" if name in changed else "same   "} {targets[name]}')
    if args.dry_run:
        for name in changed:say(f'--- {name}\n{units[name]}')
        return 0
    if not cfg['gateway_json'].exists():apply_gateway_config(cfg, source)  # a new host: deploys keep it current
    if not cfg['key_file'].exists():
        cfg['key_file'].parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = getpass.getpass('PARCC key (not shown; Enter to skip, GLM then unavailable): ').strip()
        if key:
            fd = os.open(cfg['key_file'], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as f:f.write(key + '\n')
    for name in changed:
        targets[name].parent.mkdir(parents=True, exist_ok=True);targets[name].write_text(units[name])
        if name.endswith('.sh') or name == 'abctl':targets[name].chmod(0o755)
    systemctl('daemon-reload')
    for unit in [*cfg['units'], cfg['tunnel_unit']]:systemctl('enable', unit)
    for unit in [*cfg['stage_units'], *cfg['stage2_units']]:systemctl('disable', unit, check=False)  # staging and stage 2 run only while someone tests
    for timer in cfg['timers']:systemctl('enable', '--now', timer)
    say('units installed and enabled; timers started. Start the services with: abctl restart-all (or systemctl --user start <unit>)')
    return cmd_doctor(cfg, args)


def cmd_restart_all(cfg, args):
    with Lock(cfg, args, 'restart'):
        wait_idle(cfg, args)
        for unit in [*(cfg['stage_units'] if stage_up(cfg) else []), *(cfg['stage2_units'] if stage2_state(cfg) else []), *cfg['units'], cfg['tunnel_unit']]:systemctl('restart', unit)
        say('restarted; the tunnel restart gives a NEW public URL in a few seconds (abctl url)')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='abctl', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--by', help='your name for the deploy log (default: $ABCTL_USER or the login name)')
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('status', 'doctor', 'url', 'pause', 'resume', 'releases', 'emails'):sub.add_parser(name)
    manager = sub.add_parser('manager').add_subparsers(dest='manager_command', required=True)
    add = manager.add_parser('add');add.add_argument('user', nargs='?', help='email, user id or public name');add.add_argument('--name', help='create a new administrator account')
    for name in ('remove', 'code'):manager.add_parser(name).add_argument('user', help='email, user id or public name')
    manager.add_parser('list')
    log = manager.add_parser('log');log.add_argument('--run');log.add_argument('-n', type=int, default=100)
    sub.add_parser('invite').add_argument('--days', type=int, default=1)
    logs = sub.add_parser('logs');logs.add_argument('service', help='live | gateway | tunnel | stage | stage-gateway');logs.add_argument('-n', '--lines', type=int, default=80)
    sub.add_parser('test').add_argument('ref')
    sub.add_parser('old-runs', help='patrol: do old runs still open (page, replay video, frames)? exit 1 if not').add_argument('run', nargs='*')
    deploy = sub.add_parser('deploy');deploy.add_argument('ref')
    rollback = sub.add_parser('rollback');rollback.add_argument('release', nargs='?')
    adopt = sub.add_parser('adopt');adopt.add_argument('ref', nargs='?', default='main')
    restart = sub.add_parser('restart-all')
    for p in (deploy, rollback, adopt, restart):
        p.add_argument('--now', action='store_true', help='do not wait for workers or frame cleanup (asks you to type yes)')
        p.add_argument('--wait-hours', type=float)
    deploy.add_argument('--allow-drop', action='store_true')
    deploy.add_argument('--allow-branch', action='store_true', help='deploy a ref that is not on main (asks you to type yes)')
    auto = sub.add_parser('autodeploy', help='deploy main when it moves, skipping changes limited to notes/ and root *.md files (run by the ab-autodeploy timer)')
    auto.add_argument('action', choices=['run', 'status', 'on', 'off'], nargs='?', default='status')
    auto.add_argument('--reason', help='with off: why, shown in abctl status')
    stage = sub.add_parser('stage', help='hand testing on the staging site: abctl stage <branch> | down | invite')
    stage.add_argument('target', nargs='?', help="a branch or commit to start staging on, 'down', or 'invite'; nothing shows staging")
    stage.add_argument('--days', type=int, default=7, help='with invite: days the code works')
    stage.add_argument('--now', action='store_true', help='switch or stop although staging runs are executing (asks you to type yes)')
    stage.add_argument('--no-checks', action='store_true', help='do not start the release checks in the background')
    stage.add_argument('--own-data', action='store_true', help="run on staging's own data, where test runs can start (default: the live site's runs, read-only)")
    stage2 = sub.add_parser('stage2', help='stage 2: the live runs read-only next to its own: abctl stage2 <branch> | down')
    stage2.add_argument('target', nargs='?', help="a branch or commit to start stage 2 on, or 'down'; nothing shows stage 2")
    stage2.add_argument('--now', action='store_true', help='switch or stop although stage 2 runs are executing (asks you to type yes)')
    workspace = sub.add_parser('workspace');workspace.add_argument('name');workspace.add_argument('--base', default='main')
    sub.add_parser('install').add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    cfg = config()
    os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
    return globals()[f'cmd_{args.command.replace("-", "_")}'](cfg, args) or 0


if __name__ == '__main__':
    sys.exit(main())
