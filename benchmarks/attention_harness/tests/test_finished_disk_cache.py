"""11-28: finished runs' first-screen files and run-list rows survive restarts and deploys (owner: "从根本解决").

Deploys were refused by the page budget again and again because a cold start rebuilt every first-screen compat/ file
and every run-list row from the run's own files. These check the disk layer: a fresh process (empty memory caches)
reads them back without rebuilding; any change to the inputs or the code rebuilds; one cache kind never evicts another.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmarks.attention_harness import daily_dev_v2, dev_agent_view, view_cache


@pytest.fixture
def cache(tmp_path, monkeypatch):
    folder = tmp_path / 'view-cache'
    monkeypatch.setenv('ATTENTIONBENCH_VIEW_CACHE', str(folder))
    return folder


def store_at(tmp_path):
    run = tmp_path / 'runs' / 'devexp-aaaaaaaaaaaaaaaaaaaaaaaa'
    run.mkdir(parents=True)
    (run / 'ledger.sqlite3').write_bytes(b'ledger')
    return SimpleNamespace(path=run / 'ledger.sqlite3')


def test_namespaces_have_their_own_folder_and_bounds(tmp_path, cache):
    store = store_at(tmp_path)
    view_cache.save(store, ['view'], {'v': 1})
    for i in range(200):
        view_cache.save(store, ['compat', i], {'i': i}, namespace='terminal-compat', max_entries=64, max_bytes=10**9)
    assert view_cache.load(store, ['view']) == {'v': 1}  # the /view entry is never evicted by another kind
    left = len(list((cache / 'terminal-compat').glob('*.json')))
    assert 64 <= left < 64 + 64  # trimmed every 64th write
    assert view_cache.load(store, ['compat', 199], namespace='terminal-compat') == {'i': 199}
    assert view_cache.load(store, ['compat', 199]) is None  # namespaces do not see each other


def test_a_finished_cells_compat_file_is_read_back_from_disk_without_rebuilding(tmp_path, cache, monkeypatch):
    store = store_at(tmp_path)
    cell = {'key': 'k' * 64, 'state': 'completed'}
    built = []
    monkeypatch.setattr(dev_agent_view, 'terminal_signature', lambda s, c, api: ('sig', c['key'], 'code-1'))
    def artifact(c, n, wire_json=False):
        built.append((n, wire_json))
        value = {'rows': [1, 2]}
        return (json.dumps(value).encode() if wire_json else value), 'application/json'
    monkeypatch.setattr(dev_agent_view, 'artifact', artifact)
    name = 'compat/v0013/bundle.json'
    assert daily_dev_v2._terminal_compat(store, cell, name) == ({'rows': [1, 2]}, 'application/json')
    daily_dev_v2._COMPAT_JSON.clear()  # a new process: memory is empty, the disk copy is not
    assert daily_dev_v2._terminal_compat(store, cell, name) == ({'rows': [1, 2]}, 'application/json')
    assert built == [(name, False)]
    # The wire form is its own entry (bytes as the builder made them), also kept on disk.
    assert daily_dev_v2._terminal_compat(store, cell, name, wire_json=True)[0] == json.dumps({'rows': [1, 2]}).encode()
    daily_dev_v2._COMPAT_JSON.clear()
    assert daily_dev_v2._terminal_compat(store, cell, name, wire_json=True)[0] == json.dumps({'rows': [1, 2]}).encode()
    assert built == [(name, False), (name, True)]
    # Changed run files or code = another signature: rebuilt, never the old copy.
    monkeypatch.setattr(dev_agent_view, 'terminal_signature', lambda s, c, api: ('sig', c['key'], 'code-2'))
    daily_dev_v2._COMPAT_JSON.clear()
    daily_dev_v2._terminal_compat(store, cell, name)
    assert built == [(name, False), (name, True), (name, False)]


def test_a_signature_that_moves_while_building_is_not_saved(tmp_path, cache, monkeypatch):
    store = store_at(tmp_path)
    cell = {'key': 'k' * 64, 'state': 'completed'}
    calls = iter([('a',), ('b',), ('b',), ('b',)])
    monkeypatch.setattr(dev_agent_view, 'terminal_signature', lambda s, c, api: next(calls))
    monkeypatch.setattr(dev_agent_view, 'artifact', lambda c, n, wire_json=False: ({'x': 1}, 'application/json'))
    daily_dev_v2._COMPAT_JSON.clear()
    daily_dev_v2._terminal_compat(store, cell, 'compat/v0001/trace.json')
    assert not list((cache / 'terminal-compat').glob('*.json'))


def test_finished_run_rows_come_from_disk_and_a_ledger_write_rebuilds_them(tmp_path, cache, monkeypatch):
    store = store_at(tmp_path)
    reads = []
    monkeypatch.setattr(daily_dev_v2.experiments, 'list_experiments', lambda s: (reads.append(1), [{'experiment_id': 'e'}])[1])
    monkeypatch.setattr(daily_dev_v2.experiments, 'snapshot', lambda s, eid: {'cells': [{'state': state[0]}]})
    monkeypatch.setattr(daily_dev_v2.DevV2Store, 'open_readonly', staticmethod(lambda path: None))
    state = ['completed']
    lister = daily_dev_v2.DailyDevV2.__new__(daily_dev_v2.DailyDevV2)
    lister.sessions = lambda snap: [{'session_id': 'v2-x', 'state': snap['cells'][0]['state']}]
    assert lister._ledger_rows(store.path) == [{'session_id': 'v2-x', 'state': 'completed'}]
    assert lister._ledger_rows(store.path) == [{'session_id': 'v2-x', 'state': 'completed'}]
    assert len(reads) == 1  # the second listing did not open the ledger
    store.path.write_bytes(b'ledger changed')
    lister._ledger_rows(store.path)
    assert len(reads) == 2


def test_a_running_runs_rows_are_never_kept(tmp_path, cache, monkeypatch):
    store = store_at(tmp_path)
    reads = []
    monkeypatch.setattr(daily_dev_v2.experiments, 'list_experiments', lambda s: (reads.append(1), [{'experiment_id': 'e'}])[1])
    monkeypatch.setattr(daily_dev_v2.experiments, 'snapshot', lambda s, eid: {'cells': [{'state': 'running'}]})
    monkeypatch.setattr(daily_dev_v2.DevV2Store, 'open_readonly', staticmethod(lambda path: None))
    lister = daily_dev_v2.DailyDevV2.__new__(daily_dev_v2.DailyDevV2)
    lister.sessions = lambda snap: [{'session_id': 'v2-x', 'state': 'running', 'human_wait': {'seconds': 3}}]
    lister._ledger_rows(store.path);lister._ledger_rows(store.path)
    assert len(reads) == 2
