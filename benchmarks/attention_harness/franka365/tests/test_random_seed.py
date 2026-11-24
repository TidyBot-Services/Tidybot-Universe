"""11-23 (user): every new Franka run gets a random scene seed from the server; clients cannot choose one."""
import contextlib
import hashlib
import json
import sqlite3

from benchmarks.attention_harness.franka365.selection import draw_seed


class Store:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE v2_experiments (id TEXT PRIMARY KEY, payload TEXT)')

    @contextlib.contextmanager
    def tx(self):
        yield self.db

    def remember(self, key, seed):
        self.db.execute('INSERT INTO v2_experiments VALUES (?, ?)',
                        ('devexp-' + hashlib.sha256(key.encode()).hexdigest()[:24], json.dumps(dict(selection=dict(seeds=[seed])))))


def franka(**extra):
    return dict(dict(embodiment='franka', tasks=['close_fridge'], seeds=[7], request_key='k-0123456789'), **extra)


def test_new_franka_run_ignores_the_client_seed_and_draws_a_random_one():
    store = Store()
    drawn = {draw_seed(store, franka(request_key=f'k-{i:010d}'))['seeds'][0] for i in range(40)}
    assert all(type(s) is int and 0 <= s < 2**32 for s in drawn)
    assert len(drawn) > 30, 'seeds vary between runs'
    assert drawn != {7}, 'the client seed 7 is not used'


def test_a_retry_with_the_same_request_key_keeps_the_seed_of_the_first_attempt():
    store = Store()
    store.remember('k-0123456789', 424242)
    assert draw_seed(store, franka(seeds=[7]))['seeds'] == [424242]
    assert draw_seed(store, franka(seeds=[1]))['seeds'] == [424242]


def test_forks_and_openarm_are_left_alone():
    store = Store()
    fork = franka(fork=dict(experiment_id='devexp-' + 'a' * 24))
    assert draw_seed(store, fork) is fork
    openarm = dict(tasks=['open_cabinet'], seeds=[101], request_key='k-0123456789')
    assert draw_seed(store, openarm) is openarm
    assert draw_seed(store, dict(openarm, embodiment='openarm'))['seeds'] == [101]


def test_the_creation_endpoint_draws_the_seed_before_creating():
    import pathlib
    source = (pathlib.Path(__file__).parents[2] / 'dev_ui_server.py').read_text()
    assert 'experiments.create(store,artifact_root,draw_seed(store,body))' in source
