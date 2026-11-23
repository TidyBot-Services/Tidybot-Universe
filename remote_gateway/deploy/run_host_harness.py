#!/usr/bin/env python3
"""Start the public harness in an installed workspace, on a run host: its own data, no Memory, loopback only.

DATA holds the harness store, artifacts and runs. --secret defaults to DATA/gateway.secret;
the secret is passed through a file descriptor, never in an environment or command line.
Runs share N simulator slots (--sim-slots, default 5; --sim-per-run, default 2) using --sim-lock (default DATA/sim.lock), up to --run-slots
(default 3) open at once. The legacy port default is 8860; campus units use 8870.
--code is the checkout to run (default WS/repos/attentionbench, the live release); the staging
harness passes WS/repos/attentionbench-stage (11-22, abctl stage).
--read-only serves DATA without changing it (11-23, abctl stage: staging over the live data, its default). Its view cache
and AttentionStore go in --scratch, outside DATA: a public harness keeps its runs under DATA/runs and nothing in
DATA/attention.sqlite3 (0 rows on live, 11-23), which a read-only mount cannot open while it has no -shm file.
--key-source chooses home (~/.litellm-key), stdin (first line), credential (systemd's
$CREDENTIALS_DIRECTORY/parcc-key), or none. Only home permits a home-file fallback.
Without --key-source, the legacy home or --key-stdin behavior remains available.
"""
import argparse
import os
from pathlib import Path
import sys


def build_env(workspace, *, key_source=None, key=None, code=None):
    ws = Path(workspace).resolve()
    code = Path(code) if code else ws/'repos/attentionbench'
    sys.path.insert(0, str(code/'scripts/attentionbench'))
    import hostenv
    env = hostenv.clean_env(ws)
    env.update(ATTENTIONBENCH_WORKSPACE=str(ws), PYTHONPATH=str(code), PYTHONDONTWRITEBYTECODE='1',
               ATTENTION_ALLOW_CUSTOM_PROVIDER_URL='1')
    source = key_source or ('stdin' if key is not None else 'home')
    if source not in ('home', 'stdin', 'credential', 'none'):
        raise ValueError('invalid key source')
    if source != 'home':
        env.pop('PARCC_API_KEY', None)
        env.pop('LITELLM_KEY', None)
        env['ATTENTION_NO_HOME_LAB_KEY'] = '1'
        if source == 'stdin':
            key = sys.stdin.readline().strip() if key is None else key
        elif source == 'credential':
            directory = os.environ.get('CREDENTIALS_DIRECTORY')
            if not directory:raise SystemExit('credential key source requires CREDENTIALS_DIRECTORY')
            key = (Path(directory)/'parcc-key').read_text().strip()
        else:
            key = None
    # home: as before, the launcher reads no file; the harness itself may fall back to ~/.litellm-key.
    if key:env['PARCC_API_KEY'] = key
    return env


def main(workspace, data, port='8860', key=None, sim_lock=None, run_slots='3', secret=None, key_source=None, code=None, sim_slots='5', sim_per_run='2',
         read_only=False, scratch=None):
    data_arg = data
    ws, data = Path(workspace).resolve(), Path(data).resolve()
    code = Path(code) if code else ws/'repos/attentionbench'  # not resolved: a release link, like the live one
    secret = Path(secret).resolve() if secret is not None else data/'gateway.secret'
    if secret.stat().st_mode & 0o077:raise SystemExit(f'{secret} must be readable by its owner only')
    env = build_env(ws, key_source=key_source, key=key, code=code)
    # 11-23: the data dir may be reached through a renamed parent (ab-campus-data -> ab-live-data). Runs keep the old
    # absolute paths; declare old -> real so frame_cleanup.safe() reads them without accepting any other symlink.
    given = Path(data_arg).absolute()
    if given != data:env['ATTENTIONBENCH_DATA_ROOT_ALIAS'] = f'{given}={data}'
    store = data/'attention.sqlite3'
    if not read_only and not store.exists():store.touch()  # a fresh staging data folder: the harness makes the tables
    if read_only:
        if scratch is None:raise SystemExit('--read-only needs --scratch outside the data it reads')
        scratch = Path(scratch).resolve();scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
        store = scratch/'attention.sqlite3';store.touch()
        env['ATTENTIONBENCH_VIEW_CACHE'] = str(scratch/'view-cache')
    fd = os.open(secret, os.O_RDONLY)
    if fd != 3:
        os.dup2(fd, 3);os.close(fd)
    os.set_inheritable(3, True)
    os.chdir(code)
    python = str(ws/'envs/ui/bin/python')
    os.execve(python, [python, '-B', '-u', '-m', 'benchmarks.attention_harness.ui_server', '--store', str(store),
                       '--artifact-root', str(data/'artifacts'), '--dev-v2-root', str(data/'runs'), '--dev-v2-per-run-budget',
                       '--port', port, '--public-gateway-mode', '--gateway-secret-fd', '3',
                       '--sim-lock', str(Path(sim_lock).resolve() if sim_lock else data/'sim.lock'), '--run-slots', str(int(run_slots)), '--sim-slots', str(int(sim_slots)), '--sim-per-run', str(int(sim_per_run)),
                       *(['--read-only'] if read_only else [])], env)


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace')
    parser.add_argument('data')
    parser.add_argument('port', nargs='?', default='8860')
    parser.add_argument('--secret', help='gateway secret path (default: DATA/gateway.secret)')
    parser.add_argument('--sim-lock')
    parser.add_argument('--sim-slots', default='5')
    parser.add_argument('--sim-per-run', default='2')
    parser.add_argument('--run-slots', default='3')
    parser.add_argument('--code', help='checkout to run (default: WORKSPACE/repos/attentionbench)')
    parser.add_argument('--read-only', action='store_true', help="serve DATA without changing it (staging over the live data)")
    parser.add_argument('--scratch', help='with --read-only: a folder outside DATA for the view cache and an empty store')
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument('--key-source', choices=('home', 'stdin', 'credential', 'none'))
    sources.add_argument('--key-stdin', dest='key_source', action='store_const', const='stdin', help='alias for --key-source stdin')
    main(**vars(parser.parse_args(argv)))


if __name__ == '__main__':
    cli()
