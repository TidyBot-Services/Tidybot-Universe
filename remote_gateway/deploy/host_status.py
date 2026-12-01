#!/usr/bin/env python3
"""host_status: one JSON object describing the Remote host now, for the notes log page's Now bar.

People on live and staging (users with an unfinished or queued run, read-only from each site's gateway
database), the simulator slots in use, whether staging is free or whose branch it runs, disk free against
the 60 GB no-new-runs line and the gateway floor, and the live and staging data sizes. Anything it cannot
read is null with the reason in `errors`, so the page shows the error instead of a wrong number.

Runs from the live release, like abctl:  /usr/bin/python3 -B <live>/remote_gateway/deploy/host_status.py
(hail-status.timer on qifei writes the output to ~/ab-notes-site/status.json every minute). It reuses
abctl's paths and helpers and changes nothing. It is a separate file because abctl.py is pinned
byte-for-byte (test_localctl.py: Remote must stay unchanged). Stdlib only.
"""
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abctl  # noqa: E402

NO_NEW_RUNS_GB = 60  # people and agents start no new real runs below this (notes 04-rules); the gateway's own floor is lower


def site_counts(db_path):
    """People and runs on one site. People = users with an unfinished or queued run."""
    db = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=2)
    try:
        one = lambda sql: db.execute(sql).fetchone()[0]
        return dict(
            people=one('SELECT COUNT(*) FROM (SELECT user_id FROM runs WHERE ended_at IS NULL UNION SELECT user_id FROM queue)'),
            runs_going=one('SELECT COUNT(*) FROM runs WHERE started_at IS NOT NULL AND ended_at IS NULL'),
            runs_not_started=one('SELECT COUNT(*) FROM runs WHERE started_at IS NULL AND ended_at IS NULL'),
            queued=one('SELECT COUNT(*) FROM queue'))
    finally:db.close()


def sim_slots(cfg):
    """(in use now, total) for the host-wide simulator slots; either is None when it cannot be read."""
    tree = cfg['live'].resolve()
    total = None
    try:
        found = re.search(r'--sim-slots (\d+)', (tree/'remote_gateway/deploy/host/ab-harness-live.service.in').read_text())
        total = int(found[1]) if found else None
    except OSError:pass
    code = 'import sys;from benchmarks.attention_harness.sim_timeshare import in_use;print(in_use(sys.argv[1]))'
    done = abctl.run([sys.executable, '-B', '-c', code, str(cfg['stage_data']/'sim.lock')], cwd=tree, capture_output=True, timeout=20)
    used = done.stdout.strip()
    return (int(used) if done.returncode == 0 and used.isdigit() else None), total


def dir_gb(path):
    done = abctl.run(['du', '-sk', str(Path(path).resolve())], capture_output=True, timeout=60)
    if done.returncode != 0 or not done.stdout.split():raise RuntimeError(f'du {path}: {done.stderr.strip() or "failed"}')
    return round(int(done.stdout.split()[0]) / 1e6, 1)


def status_value(cfg):
    """Never raises: what it cannot read is null, with the reason in `errors`."""
    errors = []
    def safe(name, fn, default=None):
        try:return fn()
        except Exception as exc:errors.append(f'{name}: {exc}');return default
    unit = lambda u: safe(u, lambda: abctl.systemctl('is-active', u, check=False))
    commit = safe('live commit', lambda: abctl.live_commit(cfg))
    live = dict(commit=commit[:12] if commit else None, url=safe('url', lambda: abctl.public_url(cfg)),
                units={u: unit(u) for u in [*cfg['units'], cfg['tunnel_unit']]},
                new_runs='paused' if cfg['stop_file'].exists() else 'open',
                **safe('live gateway database', lambda: site_counts(cfg['data']/'gateway-state/gateway.sqlite3'),
                       dict(people=None, runs_going=None, runs_not_started=None, queued=None)))
    state = abctl.stage_state(cfg)
    stage = dict(up=bool(state), ref=state.get('ref'), commit=(state.get('commit') or '')[:12] or None, by=state.get('by'), since=state.get('at'),
                 units={u: unit(u) for u in cfg['stage_units']})
    stage_db = cfg['stage_data']/'gateway-state/gateway.sqlite3'
    if stage_db.exists():stage.update(safe('staging gateway database', lambda: site_counts(stage_db), {}))
    # 11-24 (yishao): stage 2, the live runs read-only next to its own (abctl stage2). Counts are its own runs only.
    state2 = abctl.stage2_state(cfg)
    stage2 = dict(up=bool(state2), ref=state2.get('ref'), commit=(state2.get('commit') or '')[:12] or None, by=state2.get('by'), since=state2.get('at'),
                  port=cfg['ports']['stage2'], units={u: unit(u) for u in cfg['stage2_units']})
    stage2_db = cfg['stage2_data']/'gateway-state/gateway.sqlite3'
    if stage2_db.exists():stage2.update(safe('stage 2 gateway database', lambda: site_counts(stage2_db), {}))
    used, total = safe('simulator slots', lambda: sim_slots(cfg), (None, None))
    count, _ = safe('workers', abctl.workers, (None, []))
    usage = shutil.disk_usage(cfg['data'])
    disk = dict(free_gb=round(usage.free / 1e9), total_gb=round(usage.total / 1e9), no_new_runs_gb=NO_NEW_RUNS_GB,
                gateway_floor_gb=safe('gateway config', lambda: json.loads(cfg['gateway_json'].read_text()).get('min_free_gb')),
                live_data_gb=safe('live data size', lambda: dir_gb(cfg['data'])),
                stage_data_gb=safe('staging data size', lambda: dir_gb(cfg['stage_data'])),
                stage2_data_gb=safe('stage 2 data size', lambda: dir_gb(cfg['stage2_data'])) if cfg['stage2_data'].exists() else 0)
    # 11-30: the hourly run janitor's last pass (run_janitor.py); its alerts go on the Now bar.
    jpath = cfg['data']/'janitor/status.json'  # absent until the janitor's first pass: not an error
    janitor = (safe('run janitor', lambda: json.loads(jpath.read_text()), {}) if jpath.exists() else {}) or {}
    return dict(at=abctl.now(), host=os.uname().nodename, live=live, stage=stage, stage2=stage2, executing_workers=count,
                sim=dict(in_use=used, slots=total), disk=disk, errors=errors,
                janitor=dict(at=janitor.get('at'), actions=len(janitor.get('actions', [])), errors=janitor.get('errors', [])),
                alerts=janitor.get('alerts', []))


def main():
    print(json.dumps(status_value(abctl.config()), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
