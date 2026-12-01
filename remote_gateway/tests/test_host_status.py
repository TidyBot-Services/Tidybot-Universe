"""host_status: the log page's Now bar data (people on live and staging, simulator slots, disk)."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('host_status', ROOT/'remote_gateway/deploy/host_status.py')
hs = importlib.util.module_from_spec(spec);spec.loader.exec_module(hs)
abctl = hs.abctl


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    ws, data = tmp_path/'ws', tmp_path/'data'
    (ws/'repos').mkdir(parents=True);data.mkdir()
    monkeypatch.setattr(abctl, 'HOME', tmp_path)
    monkeypatch.setattr(abctl, 'DEFAULTS', dict(abctl.DEFAULTS, ws=str(ws), data=str(data), stage_data=str(tmp_path/'stage'), stage2_data=str(tmp_path/'stage2')))
    monkeypatch.setattr(abctl, 'live_commit', lambda cfg: 'a'*40)
    monkeypatch.setattr(abctl, 'systemctl', lambda *a, **kw: 'active')
    monkeypatch.setattr(abctl, 'workers', lambda: (2, ['devexp-a', 'devexp-b']))
    monkeypatch.setattr(hs, 'sim_slots', lambda cfg: (3, 5))
    monkeypatch.setattr(hs, 'dir_gb', lambda path: 1.5)
    return abctl.config()


def gateway_db(path, runs=(), queue=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE runs(experiment_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, host_id TEXT NOT NULL, created_at REAL NOT NULL, '
               'lab_codex INTEGER NOT NULL DEFAULT 0, started_at REAL, ended_at REAL)')
    db.execute('CREATE TABLE queue(experiment_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, queued_at REAL NOT NULL)')
    db.executemany('INSERT INTO runs(experiment_id,user_id,host_id,created_at,started_at,ended_at) VALUES (?,?,?,?,?,?)', runs)
    db.executemany('INSERT INTO queue VALUES (?,?,?)', queue)
    db.commit();db.close()


def test_counts_people_runs_and_staging(cfg):
    cfg['gateway_json'].write_text(json.dumps(dict(min_free_gb=20)))
    gateway_db(cfg['data']/'gateway-state/gateway.sqlite3',
               runs=[('devexp-1', 'u1', 'h', 1, 2, None), ('devexp-2', 'u1', 'h', 1, 2, None), ('devexp-3', 'u2', 'h', 1, None, None), ('devexp-4', 'u3', 'h', 1, 2, 3)],
               queue=[('devexp-5', 'u4', 1)])
    gateway_db(cfg['stage_data']/'gateway-state/gateway.sqlite3', runs=[('devexp-9', 's1', 'stage', 1, 2, None)])
    cfg['stage_state'].parent.mkdir(parents=True, exist_ok=True)
    cfg['stage_state'].write_text(json.dumps(dict(ref='yifei', commit='b'*40, by='qifei', at='2026-11-22T20:00:00-05:00')))
    value = hs.status_value(cfg)
    assert value['errors'] == []
    assert {k: value['live'][k] for k in ('people', 'runs_going', 'runs_not_started', 'queued')} == dict(people=3, runs_going=2, runs_not_started=1, queued=1)
    assert value['live']['commit'] == 'a'*12
    assert value['stage']['up'] and value['stage']['ref'] == 'yifei' and value['stage']['commit'] == 'b'*12 and value['stage']['people'] == 1
    assert value['sim'] == dict(in_use=3, slots=5) and value['executing_workers'] == 2
    assert value['disk']['gateway_floor_gb'] == 20 and value['disk']['no_new_runs_gb'] == 60 and value['disk']['live_data_gb'] == 1.5


def test_reports_what_it_cannot_read(cfg, monkeypatch):
    monkeypatch.setattr(hs, 'dir_gb', lambda path: (_ for _ in ()).throw(RuntimeError('du failed')))
    value = hs.status_value(cfg)  # no gateway database, no gateway.json, staging down
    assert value['live']['people'] is None and value['disk']['live_data_gb'] is None and value['disk']['gateway_floor_gb'] is None
    assert not value['stage']['up'] and 'people' not in value['stage']
    assert any(e.startswith('live gateway database:') for e in value['errors'])
    assert any('du failed' in e for e in value['errors']) and any(e.startswith('gateway config:') for e in value['errors'])


def test_main_prints_one_json_object(cfg, monkeypatch, capsys):
    monkeypatch.setattr(abctl, 'config', lambda: cfg)
    assert hs.main() == 0
    assert set(json.loads(capsys.readouterr().out)) == {'at', 'host', 'live', 'stage', 'stage2', 'executing_workers', 'sim', 'disk', 'errors', 'janitor', 'alerts'}


def test_sim_slots_reads_the_live_template_and_in_use(tmp_path, monkeypatch):
    live = tmp_path/'release';(live/'remote_gateway/deploy/host').mkdir(parents=True)
    (live/'remote_gateway/deploy/host/ab-harness-live.service.in').write_text('ExecStart=x --sim-slots 5 --run-slots 5\n')
    monkeypatch.setattr(abctl, 'run', lambda *a, **kw: subprocess.CompletedProcess([], 0, stdout='2\n', stderr=''))
    assert hs.sim_slots(dict(live=live, stage_data=tmp_path)) == (2, 5)
    monkeypatch.setattr(abctl, 'run', lambda *a, **kw: subprocess.CompletedProcess([], 1, stdout='', stderr='boom'))
    assert hs.sim_slots(dict(live=live, stage_data=tmp_path)) == (None, 5)


def test_reports_stage2_with_its_own_runs(cfg):
    cfg['gateway_json'].write_text(json.dumps(dict(min_free_gb=20)))
    gateway_db(cfg['data']/'gateway-state/gateway.sqlite3', runs=[('devexp-1', 'u1', 'h', 1, 2, None)])
    value = hs.status_value(cfg)
    assert value['stage2']['up'] is False and value['stage2']['port'] == 8863 and value['disk']['stage2_data_gb'] == 0
    gateway_db(cfg['stage2_data']/'gateway-state/gateway.sqlite3', runs=[('devexp-s', 'u1', 'stage2', 1, 2, None)], queue=[('devexp-q', 'u2', 1)])
    cfg['stage2_state'].parent.mkdir(parents=True, exist_ok=True)
    cfg['stage2_state'].write_text(json.dumps(dict(ref='stage2', commit='c'*40, by='yishao', at='2026-11-23T22:00:00-05:00')))
    value = hs.status_value(cfg)
    assert value['errors'] == []
    s2 = value['stage2']
    assert s2['up'] and s2['ref'] == 'stage2' and s2['commit'] == 'c'*12 and s2['by'] == 'yishao'
    assert (s2['people'], s2['runs_going'], s2['queued']) == (2, 1, 1), 'its own runs, not the live ones it shows'
    assert set(s2['units']) == {'ab-harness-stage2-live', 'ab-harness-stage2', 'ab-gateway-stage2'} and value['disk']['stage2_data_gb'] == 1.5
