"""11-30 (owner): the hourly run janitor's decisions on synthetic runs (no gateway, no simulator)."""
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'deploy'))
import run_janitor as rj  # noqa: E402

NOW = 1_000_000_000.0
DAY = 86400


def make_run(root, eid, *, state='completed', reason=None, exp=None, cleaned=False, agent=True, ledger_age=0):
    run = root/eid; cell = run/'artifacts'/eid/'cells'/('c'*64)
    (cell/'agent' if agent else cell).mkdir(parents=True)
    with sqlite3.connect(run/'ledger.sqlite3') as db:
        db.execute('CREATE TABLE v2_cells(payload TEXT)'); db.execute('CREATE TABLE v2_experiments(payload TEXT)')
        db.execute('INSERT INTO v2_cells VALUES (?)', (json.dumps(dict(state=state, reason=reason, artifact_dir=str(cell), owner=None)),))
        db.execute('INSERT INTO v2_experiments VALUES (?)', (json.dumps(dict(experiment_id=eid, **(exp or {}))),))
    if cleaned:
        (cell/'frame-cleanup.json').write_text(json.dumps(dict(status='completed')))
        (cell/'run-compact.json').write_text(json.dumps(dict(status='complete')))
    os.utime(run/'ledger.sqlite3', (NOW-ledger_age, NOW-ledger_age))
    return run, cell


def plan(tmp_path, name, runs, rows, *, keep=(), queued=()):
    site = rj.Site(name, tmp_path, tmp_path/'none.json', tmp_path)
    return [(a, p.name, d) for a, p, d in rj.plan_site(site, now=NOW, keep=set(keep), alive=lambda o: False, gateway=(rows, set(queued)))]


def eid(n):return 'devexp-'+str(n)*24


def test_ended_runs_are_cleaned_once(tmp_path, monkeypatch):
    monkeypatch.setenv('ATTENTIONBENCH_RUN_COMPACT', '1')
    make_run(tmp_path, eid(1), state='failed')
    make_run(tmp_path, eid(2), state='cancelled', exp=dict(cancelled=True, pause_requested_at=1.0))  # paused then cancelled
    make_run(tmp_path, eid(3), state='completed', cleaned=True)
    got = plan(tmp_path, 'live', None, {e: dict(user='u', created=NOW, started=NOW, ended=NOW) for e in (eid(1), eid(2), eid(3))})
    assert [(a, n) for a, n, _ in got] == [('cleanup', 'c'*64), ('cleanup', 'c'*64)]


def test_paused_runs_sweep_warn_then_end(tmp_path):
    rows = {e: dict(user='u', created=0, started=0, ended=None) for e in (eid(4), eid(5), eid(6), eid(7))}
    make_run(tmp_path, eid(4), state='planned', reason='operator_paused', exp=dict(state='paused', paused_at=NOW-1*DAY))
    make_run(tmp_path, eid(5), state='planned', reason='operator_paused', exp=dict(state='paused', paused_at=NOW-4*DAY))
    make_run(tmp_path, eid(6), state='planned', reason='operator_paused', exp=dict(state='paused', paused_at=NOW-8*DAY))
    make_run(tmp_path, eid(7), state='planned', reason='operator_paused', exp=dict(state='paused', paused_at=NOW-8*DAY))
    got = plan(tmp_path, 'live', None, rows, keep=[eid(7)])
    acts = {}
    for a, n, d in got:acts.setdefault(n if a in ('cancel', 'alert', 'review') else a, []).append((a, d))
    assert [a for a, _, _ in got].count('sweep') == 4
    assert acts[eid(5)][0][0] == 'alert' and '4.0 days' in acts[eid(5)][0][1]
    assert acts[eid(6)] == [('review', 'paused over 7 days (8.0 d) (waiting for owner review; nothing done)')]
    assert acts[eid(7)][0][0] == 'alert' and 'kept' in acts[eid(7)][0][1]  # janitor-keep.txt: never cancelled
    assert eid(4) not in acts


def test_abandoned_runs(tmp_path):
    rows = {e: dict(user='u', created=0, started=1, ended=None) for e in (eid(1), eid(2), eid(3), eid(4))}
    make_run(tmp_path, eid(1), state='running', ledger_age=25*3600)          # no worker, quiet a day: ended
    make_run(tmp_path, eid(2), state='running', ledger_age=2*3600)           # quiet 2 h: left alone
    make_run(tmp_path, eid(3), state='planned', ledger_age=60, reason='worker_lost_no_automatic_redispatch')
    make_run(tmp_path, eid(4), state='running', ledger_age=30*3600)          # waiting in line: left alone
    live = {n: a for a, n, _ in plan(tmp_path, 'live', None, rows, queued=[eid(4)])}
    assert live == {eid(1): 'review'}  # live: listed for the owner, never ended by the janitor
    stage = {n: a for a, n, _ in plan(tmp_path, 'staging', None, rows, queued=[eid(4)])}
    assert stage == {eid(1): 'cancel', eid(3): 'cancel'}  # a staging restart's lost worker: at once


def test_staging_retention_deletes_only_old_ended_runs(tmp_path):
    make_run(tmp_path, eid(1), state='failed', cleaned=True)
    make_run(tmp_path, eid(2), state='failed', cleaned=True)
    make_run(tmp_path, eid(3), state='running')
    make_run(tmp_path, eid(5), state='failed', cleaned=True)
    rows = {eid(1): dict(user='u', created=NOW-8*DAY, started=1, ended=1), eid(2): dict(user='u', created=NOW-2*DAY, started=1, ended=1),
            eid(3): dict(user='u', created=NOW-9*DAY, started=1, ended=None), eid(5): dict(user='u', created=NOW-30*DAY, started=1, ended=1)}
    got = {n: a for a, n, _ in plan(tmp_path, 'staging', None, rows, keep=[eid(5)])}
    assert got.get(eid(1)) == 'delete' and eid(2) not in got and got.get(eid(3)) != 'delete' and eid(5) not in got
    assert not any(a == 'delete' for a, _, _ in plan(tmp_path, 'live', None, rows))  # live runs are never deleted


def test_pass_writes_status_alert_and_never_acts_in_dry_run(tmp_path, monkeypatch):
    runs = tmp_path/'runs'; runs.mkdir()
    make_run(runs, eid(6), state='planned', reason='operator_paused', exp=dict(state='paused', paused_at=0))
    site = rj.Site('live', runs, tmp_path/'none.json', tmp_path)
    monkeypatch.setattr(rj, 'site_rows', lambda s: ({eid(6): dict(user='u', created=0, started=0, ended=None)}, set()))
    monkeypatch.setattr(rj, 'ALARM_GB', 10**9)
    record = rj.run_pass([site], tmp_path, dry_run=True, now=NOW, alive=lambda o: False, say=lambda r: None)
    assert record['alerts'][0].startswith('disk free') and any(a['action'] == 'review' for a in record['actions'])
    assert record['review'][0]['run'] == eid(6) and 'review' in record['alerts'][-1]
    assert not (tmp_path/'janitor').exists()  # dry run: nothing written, nothing done


def test_units_and_timer_registered():
    deploy = Path(rj.__file__).parent
    assert 'run_janitor.py' in (deploy/'host/ab-janitor.service.in').read_text()
    assert 'OnUnitInactiveSec=1h' in (deploy/'host/ab-janitor.timer.in').read_text()
    assert "'ab-janitor.timer'" in (deploy/'abctl.py').read_text()
    assert "alerts=janitor.get('alerts', [])" in (deploy/'host_status.py').read_text()


def test_live_runs_are_never_cancelled_or_deleted_even_if_planned(tmp_path, monkeypatch):
    # Owner 11-30: live results wait for the owner's review; the apply step refuses even a hand-made plan.
    run, _ = make_run(tmp_path, eid(8), state='failed', cleaned=True)
    site = rj.Site('live', tmp_path, tmp_path/'none.json', tmp_path)
    monkeypatch.setattr(rj, 'site_rows', lambda s: ({eid(8): dict(user='u')}, set()))
    monkeypatch.setattr(site, 'cancel', lambda *a: (_ for _ in ()).throw(AssertionError('cancel called')))
    monkeypatch.setattr(site, 'delete', lambda *a: (_ for _ in ()).throw(AssertionError('delete called')))
    done = rj.apply_site(site, [('cancel', run, 'x'), ('delete', run, 'y')], dry_run=False, say=lambda r: None)
    assert all('never cancelled or deleted' in d['error'] for d in done) and run.is_dir()
