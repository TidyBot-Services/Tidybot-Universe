#!/usr/bin/env python3
"""Hourly run janitor for live and staging (owner 11-30: "一劳永逸 ... 没人管 没人清理").

Cleanup used to happen only when a run's worker exits. A run that missed that moment (paused then cancelled, a
worker killed by a staging restart, a run left paused) kept its frames forever; on 11-30 that took qifei to 14 GB.
Every pass, for each run of each site:

- ended (completed / failed / cancelled / needs_review ...) but not cleaned or compacted: schedule the same
  end-of-run cleanup (frame_cleanup.schedule; it also compacts when ATTENTIONBENCH_RUN_COMPACT=1);
- paused: delete its raw recording frames now (frame_cleanup.sweep_recordings); paused for PAUSE_WARN_DAYS: an
  alert on the log page; for PAUSE_END_DAYS: cancelled ("paused over 7 days"), which frees its run slot;
- started, not paused, not ended, no live worker and no activity for ABANDON_HOURS (on staging: a worker lost to
  a staging restart, at once): cancelled as abandoned;
- staging only: a run created more than STAGE_KEEP_DAYS ago and ended is deleted (test data);
- free disk under ALARM_GB: an alert.

LIVE IS REVIEW-ONLY (owner 11-30: "所有live的先不删 就算过了7天也是 给我审核"): on live the janitor never cancels or
deletes a run. A live run that would be ended (paused 7 days, abandoned) is listed for review instead
(<data>/janitor/review.json and the Now bar); the owner decides. Cleaning frames that the run's videos keep is unchanged.

Runs listed in <data>/janitor-keep.txt (one experiment id per line) are never cancelled or deleted. Nothing outside
the sites' run folders is touched. Every action and error goes to <data>/janitor/log.jsonl; the latest pass to
<data>/janitor/status.json, which host_status.py puts on the log page's Now bar.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PAUSE_WARN_DAYS = 3
PAUSE_END_DAYS = 7
ABANDON_HOURS = 24
STAGE_KEEP_DAYS = 7
ALARM_GB = 100
SCHEDULE_PER_PASS = 8   # end-of-run cleanups started per pass (each decodes videos; spread the load)
DAY = 86400
TERMINAL = {'completed', 'failed', 'cancelled', 'needs_review', 'not_started', 'condition_invalid', 'stopped'}


def ledger_state(run):
    """(cells, experiment) from the run's own ledger, or ([], None) when it has none yet."""
    path = run/'ledger.sqlite3'
    if not path.is_file():return [], None
    with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
        cells = [json.loads(p) for p, in db.execute('SELECT payload FROM v2_cells')]
        exps = [json.loads(p) for p, in db.execute('SELECT payload FROM v2_experiments')]
    return cells, (exps[0] if exps else None)


def gateway_rows(db_path):
    if not Path(db_path).is_file():return {}, set()
    with sqlite3.connect(Path(db_path).as_uri()+'?mode=ro', uri=True) as db:
        rows = {e: dict(user=u, created=c, started=s, ended=n) for e, u, c, s, n in
                db.execute('SELECT experiment_id, user_id, created_at, started_at, ended_at FROM runs')}
        queued = {e for e, in db.execute('SELECT experiment_id FROM queue')}
    return rows, queued


def needs_cleanup(cell_dir):
    from benchmarks.attention_harness.frame_cleanup import load
    receipt = cell_dir/'frame-cleanup.json'
    if not receipt.exists() or load(receipt).get('status') == 'in_progress':return True
    if os.environ.get('ATTENTIONBENCH_RUN_COMPACT') == '1':
        compact = cell_dir/'run-compact.json'
        return not (compact.exists() and load(compact).get('status') == 'complete')
    return False


class Site:
    def __init__(self, name, runs, gateway_json, data):
        self.name, self.runs, self.gateway_json, self.data = name, Path(runs), Path(gateway_json), Path(data)
        self._gateway = None

    def gateway(self):
        if self._gateway is None:
            from remote_gateway.config import load
            from remote_gateway.server import Gateway
            self._gateway = Gateway(load(self.gateway_json))
        return self._gateway

    def cancel(self, eid, owner):
        """Through the site's gateway, as the owner's own Stop does (the run leaves the line; its slot frees)."""
        g = self.gateway()
        g.store.dequeue(eid)
        connection, response = g.upstream.open(owner, 'POST', f'/api/dev-v2/experiments/{eid}/cancel', b'{}')
        try:
            body = response.read()
            if response.status != 200:raise RuntimeError(f'cancel refused: {response.status} {body[:200]!r}')
        finally:connection.close()

    def delete(self, run):
        from remote_gateway.prune import directory
        from remote_gateway.store import Store
        from remote_gateway.config import load
        directory(run, self.runs.resolve())
        shutil.rmtree(run)
        Store(load(self.gateway_json).database).forget_run(run.name)


def site_rows(site):
    from remote_gateway.config import load
    return gateway_rows(load(site.gateway_json).database) if site.gateway_json.is_file() else ({}, set())


def plan_site(site, *, now, keep, alive, gateway=None):
    """[(action, run, detail)] for one site; reading only."""
    rows, queued = gateway if gateway is not None else site_rows(site)
    out = []
    if not site.runs.is_dir():return out
    for run in sorted(p for p in site.runs.iterdir() if p.name.startswith('devexp-') and p.is_dir() and not p.is_symlink()):
        try:out += plan_run(site, run, rows=rows, queued=queued, now=now, keep=keep, alive=alive)
        except Exception as exc:out.append(('error', run, f'{type(exc).__name__}: {exc}'))  # one bad run never stops a pass
    if site.name == 'live':
        # Owner 11-30: live runs are experiment results; ending or deleting one waits for the owner's review.
        out = [('review', p, d+' (waiting for owner review; nothing done)') if a in ('cancel', 'delete') else (a, p, d) for a, p, d in out]
    return out


def plan_run(site, run, *, rows, queued, now, keep, alive):
    out = []
    if True:
        eid = run.name
        try:
            cells, exp = ledger_state(run)
        except sqlite3.Error as exc:
            out.append(('error', run, f'ledger unreadable: {exc}'));return out
        gw = rows.get(eid, {})
        cell_dirs = sorted(p for p in run.glob('artifacts/*/cells/*') if p.is_dir() and not p.is_symlink())
        cancelled = bool(exp and exp.get('cancelled'))
        ended = bool(cells) and (cancelled or all(c.get('state') in TERMINAL for c in cells))
        paused = not ended and bool(exp) and (exp.get('state') == 'paused' or any(c.get('reason') == 'operator_paused' for c in cells))
        if site.name == 'staging' and ended and gw.get('created') and now-gw['created'] > STAGE_KEEP_DAYS*DAY and eid not in keep:
            out.append(('delete', run, f'staging run older than {STAGE_KEEP_DAYS} days'));return out
        if ended:
            for cell in cell_dirs:
                if needs_cleanup(cell):out.append(('cleanup', cell, 'ended, not cleaned or compacted'))
            return out
        if paused:
            since = next((v for v in (exp.get('paused_at'), exp.get('pause_requested_at')) if isinstance(v, (int, float))),
                         (run/'ledger.sqlite3').stat().st_mtime)
            days = (now-since)/DAY
            for cell in cell_dirs:out.append(('sweep', cell, 'paused: raw recording frames'))
            if days >= PAUSE_END_DAYS and eid not in keep and gw.get('user'):
                out.append(('cancel', run, f'paused over {PAUSE_END_DAYS} days ({days:.1f} d)'))
            elif days >= PAUSE_WARN_DAYS:
                out.append(('alert', run, f'paused {days:.1f} days ({gw.get("user") or "?"}); ends automatically at {PAUSE_END_DAYS} days'
                            + (' — kept (janitor-keep.txt)' if eid in keep else '')))
            return out
        started = bool(gw.get('started')) or any((c/'agent').is_dir() for c in cell_dirs)
        if not started or eid in queued or eid in keep or not gw.get('user'):return out
        owners = [c.get('owner') for c in cells] + [exp.get('owner') if exp else None]
        if any(alive(o) for o in owners if o):return out
        idle_h = (now-(run/'ledger.sqlite3').stat().st_mtime)/3600 if (run/'ledger.sqlite3').exists() else None
        lost = any(c.get('reason') == 'worker_lost_no_automatic_redispatch' for c in cells)
        if (site.name == 'staging' and lost) or (idle_h is not None and idle_h >= ABANDON_HOURS):
            out.append(('cancel', run, 'abandoned: no worker' + (f', no activity for {idle_h:.0f} h' if idle_h is not None else '')))
    return out


def apply_site(site, actions, *, dry_run, say):
    from benchmarks.attention_harness import frame_cleanup as fc
    rows, _ = site_rows(site)
    done, scheduled = [], 0
    for action, path, detail in actions:
        rec = dict(site=site.name, action=action, run=path.name if action in ('cancel', 'delete', 'alert', 'error', 'review') else str(path), detail=detail)
        if action == 'review':rec['owner'] = rows.get(path.name, {}).get('user')
        try:
            if dry_run or action in ('alert', 'error', 'review'):pass
            elif action == 'cleanup':
                if scheduled >= SCHEDULE_PER_PASS:rec['skipped'] = 'later pass'
                else:fc.schedule(path, wait_parent=False);scheduled += 1
            elif action == 'sweep':
                rec['result'] = fc.sweep_recordings(path, min_age=0, keep_latest=0)
            elif action in ('cancel', 'delete') and site.name == 'live':
                raise RuntimeError('live runs are never cancelled or deleted by the janitor (owner review only)')
            elif action == 'cancel':
                site.cancel(path.name, rows[path.name]['user'])
            elif action == 'delete':
                site.delete(path)
        except Exception as exc:
            rec['error'] = f'{type(exc).__name__}: {exc}'
        done.append(rec);say(rec)
    return done


def sites_from_abctl():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import abctl  # same as host_status.py
    cfg = abctl.config()
    return [Site('live', cfg['data']/'harness/runs', cfg['gateway_json'], cfg['data']),
            Site('staging', cfg['stage_data']/'runs', cfg['stage_gateway_json'], cfg['stage_data'])], cfg['data']


def run_pass(sites, data, *, dry_run=False, now=None, alive=None, say=print):
    from benchmarks.attention_harness.frame_cleanup import _owner_alive
    now = time.time() if now is None else now
    alive = alive or _owner_alive
    keep_file = Path(data)/'janitor-keep.txt'
    keep = {line.split('#')[0].strip() for line in keep_file.read_text().splitlines()} - {''} if keep_file.is_file() else set()
    record = dict(at=time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(now)), dry_run=dry_run, actions=[], alerts=[], errors=[])
    for site in sites:
        try:
            actions = plan_site(site, now=now, keep=keep, alive=alive)
            record['actions'] += apply_site(site, actions, dry_run=dry_run, say=say)
        except Exception as exc:
            record['errors'].append(f'{site.name}: {type(exc).__name__}: {exc}')
    record['alerts'] = [f'{a["site"]} {a["run"]}: {a["detail"]}' for a in record['actions'] if a['action'] == 'alert']
    review = [dict(run=a['run'], owner=a.get('owner'), why=a['detail']) for a in record['actions'] if a['action'] == 'review']
    record['review'] = review
    if review:record['alerts'].append(f'{len(review)} live run(s) wait for the owner\'s review (janitor/review.json)')
    record['errors'] += [f'{a["site"]} {a["run"]}: {a.get("error") or a["detail"]}' for a in record['actions'] if a.get('error') or a['action'] == 'error']
    free_gb = shutil.disk_usage(data).free/1e9
    record['free_gb'] = round(free_gb)
    if free_gb < ALARM_GB:record['alerts'].insert(0, f'disk free {free_gb:.0f} GB, under {ALARM_GB} GB')
    if not dry_run:
        folder = Path(data)/'janitor';folder.mkdir(parents=True, exist_ok=True)
        with (folder/'log.jsonl').open('a') as stream:stream.write(json.dumps(record, ensure_ascii=False)+'\n')
        tmp = folder/'.status.json.tmp';tmp.write_text(json.dumps(record, ensure_ascii=False));os.replace(tmp, folder/'status.json')
        tmp = folder/'.review.json.tmp';tmp.write_text(json.dumps(dict(at=record['at'], runs=review), ensure_ascii=False, indent=1));os.replace(tmp, folder/'review.json')
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--dry-run', action='store_true', help='list what a pass would do; change nothing')
    args = parser.parse_args(argv)
    sites, data = sites_from_abctl()
    record = run_pass(sites, data, dry_run=args.dry_run, say=lambda r: print(json.dumps(r, ensure_ascii=False), flush=True))
    print(json.dumps({k: record[k] for k in ('at', 'free_gb', 'alerts', 'errors')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
