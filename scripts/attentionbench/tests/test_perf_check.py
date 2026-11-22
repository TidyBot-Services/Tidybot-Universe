"""Offline gate mechanics: thresholds, read-only inventory and concurrent handler transport."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('perf_check',ROOT/'scripts/attentionbench/perf_check.py')
perf=importlib.util.module_from_spec(spec);spec.loader.exec_module(perf)


def sample(seconds=0,status=200,metadata_decompress=0,metadata_derive=0):
    return dict(seconds=seconds,status=status,metadata_decompress=metadata_decompress,metadata_derive=metadata_derive)


def test_budget_boundaries_and_all_refusals():
    rows=[dict(request='/api/runs',run='-',cold=sample(1),warm=sample(1)),
          dict(request='/api/x/view',run='r',cold=sample(2),warm=sample(.1))]
    totals=[dict(run='r',cold=3,warm=1)]
    assert perf.budget_violations(rows,totals,[dict(run='r',cpu_percent=50)])==[]
    rows[0]['warm']['seconds']=1.001
    rows[1]['cold']['seconds']=2.001
    rows[1]['warm']['metadata_derive']=1
    rows[1]['warm']['status']=500
    totals[0]['warm']=1.001
    errors=perf.budget_violations(rows,totals,[dict(run='r',cpu_percent=50.1)])
    assert len(errors)==6 and any('metadata' in e for e in errors)
    assert perf.budget_violations([],[],[])


def test_largest_inventory_is_readonly_and_requires_a_served_run(tmp_path):
    originals={}
    for i,(state,size,served) in enumerate([('completed',100,True),('completed',200,True),('running',150,True),('completed',300,False),('planned',250,True)]):
        root=tmp_path/('devexp-'+str(i)*24);root.mkdir()
        path=root/'ledger.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE v2_cells(payload TEXT)')
            db.execute('INSERT INTO v2_cells VALUES (?)',(json.dumps(dict(key=str(i),state=state,reason='operator_paused' if state=='planned' else None)),))
        (root/'payload').write_bytes(b'x'*size)
        if served:(root/'authorization.json').write_text('{}')
        originals[path]=path.read_bytes()
    selected=perf.largest(tmp_path,1)
    assert [r[2]['key'] for r in selected]==['1','2','4']
    assert [r[2]['key'] for r in perf.largest(tmp_path,1,True)]==['1']
    assert all(path.read_bytes()==raw for path,raw in originals.items())


def test_real_login_route_and_batch_transport_without_sockets(tmp_path):
    command=[sys.executable,'-B',str(ROOT/'scripts/attentionbench/perf_check.py'),'--code-root',str(ROOT),'--runs-root',str(tmp_path)]
    done=subprocess.run(command+['--request','/login'],capture_output=True,text=True,check=True)
    row=json.loads(done.stdout)
    assert row['cold']['status']==row['warm']['status']==200
    assert row['cold']['sha256']==row['warm']['sha256'] and row['cold']['bytes']>1000
    done=subprocess.run(command+['--batch',json.dumps(['/login','/ui/live.js','/api/orchestrator/snapshot'])],capture_output=True,text=True,check=True)
    batch=json.loads(done.stdout)
    assert len(batch['rows'])==3 and all('cold' in row and 'warm' in row for row in batch['rows'])
    assert batch['client_graph']['parallel_experiment'] and not batch['client_graph']['blocks_orchestrator']
    assert batch['elapsed']['cold']>0


def test_snapshot_refuses_to_cross_preview_disk_floor(tmp_path,monkeypatch):
    import shutil
    from types import SimpleNamespace
    source=tmp_path/'source.sqlite3';source.write_bytes(b'synthetic')
    monkeypatch.setattr(shutil,'disk_usage',lambda _:SimpleNamespace(free=20*1024**3))
    with pytest.raises(RuntimeError,match='20 GiB'):perf.backup(source,tmp_path/'copy.sqlite3')
    assert not (tmp_path/'copy.sqlite3').exists()


def test_network_probe_never_substitutes_client_cpu_for_server_cpu():
    errors=perf.budget_violations([dict(request='/api/runs',run='-',cold=sample(),warm=sample())],[dict(run='r',cold=0,warm=0)],[dict(run='r',cpu_percent=None)],network=True)
    assert errors==['r server poll CPU unmeasured']


def test_same_host_server_cpu_reads_process_identity():
    import os
    identity,seconds=perf.server_cpu(os.getpid())
    assert identity.isdigit() and seconds>=0


def test_installed_relative_registry_paths_resolve_from_workspace(tmp_path):
    (tmp_path/'paths.json').write_text(json.dumps(dict(paths={'ui.run_catalog':'data/catalog.json',
        'ui.dev_v2_root':'data/runs','ui.store':'/absolute/attention.sqlite3'})))
    values=perf.registry_paths(tmp_path)
    assert values=={'ui.run_catalog':str(tmp_path/'data/catalog.json'),
        'ui.dev_v2_root':str(tmp_path/'data/runs'),'ui.store':'/absolute/attention.sqlite3'}


def test_only_the_same_failure_on_the_live_release_is_skipped():
    row=lambda cold,warm:dict(cold=dict(status=cold),warm=dict(status=warm))
    assert perf.same_old_failure(row(409,409),row(409,409))
    assert not perf.same_old_failure(row(409,409),row(200,200))   # new failure: a regression, refuse
    assert not perf.same_old_failure(row(500,500),row(409,409))   # different failure: refuse
    assert not perf.same_old_failure(row(409,200),row(409,409))
    assert not perf.same_old_failure(row(200,200),row(200,200))


def test_largest_leaves_out_excluded_runs_and_takes_the_next(tmp_path):
    for i,size in enumerate([100,200,300]):
        root=tmp_path/('devexp-'+str(i)*24);root.mkdir()
        with sqlite3.connect(root/'ledger.sqlite3') as db:
            db.execute('CREATE TABLE v2_cells(payload TEXT)')
            db.execute('INSERT INTO v2_cells VALUES (?)',(json.dumps(dict(key=str(i),state='completed')),))
        (root/'payload').write_bytes(b'x'*size);(root/'authorization.json').write_text('{}')
    assert [r[2]['key'] for r in perf.largest(tmp_path,2,True)]==['2','1']
    assert [r[2]['key'] for r in perf.largest(tmp_path,2,True,exclude={'devexp-'+'2'*24})]==['1','0']
