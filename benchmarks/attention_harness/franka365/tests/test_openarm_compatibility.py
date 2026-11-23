"""Compare absent-embodiment creation/config bytes against the worktree's starting code."""
import json
from pathlib import Path
import subprocess
import types

from benchmarks.attention_harness.tests.c21_fixtures import base, r4_deployment, offline_dev_identity
from benchmarks.attention_harness.tests.test_dev_agent_configuration import SELECTION
from benchmarks.attention_harness.dev_ledger import DevV2Store
from benchmarks.attention_harness import dev_experiment as current
from openarm365_dev_v2 import dev_config


BASELINE_REVISION='df69ac59c8eb1400553df390a80eecb790aee8a3'

def original(path,package):
    text=subprocess.check_output(['git','show',BASELINE_REVISION+':'+path],text=True)
    module=types.ModuleType(package+'._franka_baseline')
    module.__package__=package
    module.__file__=str(dev_config.ROOT/path)
    exec(compile(text,module.__file__,'exec'),module.__dict__)
    return module


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()


def test_absent_embodiment_make_dev_config_unchanged(tmp_path,offline_dev_identity,monkeypatch):
    old=original('openarm365_dev_v2/dev_config.py','openarm365_dev_v2')
    monkeypatch.setattr(old,'model_sources',dev_config.model_sources)
    monkeypatch.setattr(old,'sha',dev_config.sha)
    settings=dev_config.new_execution_settings()
    lock=dev_config.make_lock(tmp_path/'lock.json',execution_settings=settings)
    before_lock=old.make_lock(tmp_path/'before-lock.json',execution_settings=settings)
    assert Path(before_lock['path']).read_bytes()==Path(lock['path']).read_bytes()
    before=old.make_dev_config('open_cabinet',102,lock)
    after=dev_config.make_dev_config('open_cabinet',102,lock)
    assert canonical(before)==canonical(after)
    assert 'embodiment' not in after


def test_absent_and_explicit_openarm_create_selection_unchanged(tmp_path,offline_dev_identity):
    old=original('benchmarks/attention_harness/dev_experiment.py','benchmarks.attention_harness')
    root=tmp_path/'runs';database=tmp_path/'ledger.db'
    store=DevV2Store(database)
    result=old.create(store,root,SELECTION)
    before=Path(result['manifest']['uri']).read_bytes()
    database.unlink()
    store=DevV2Store(database)
    result=current.create(store,root,SELECTION)
    assert Path(result['manifest']['uri']).read_bytes()==before
    assert 'embodiment' not in result['selection']
    assert current.create(store,root,dict(SELECTION,embodiment='openarm'))['manifest']==result['manifest']


def test_openarm_options_and_matrix_payloads_unchanged():
    from benchmarks.attention_harness.daily_dev_v2 import DailyDevV2
    old=original('benchmarks/attention_harness/daily_dev_v2.py','benchmarks.attention_harness')
    def bridge(cls):
        b=object.__new__(cls);b.memory=None;b.profiles=[];b.per_run_budget=True
        return b
    before=bridge(old.DailyDevV2).options()
    after=bridge(DailyDevV2).options()
    assert 'franka' not in before
    after.pop('franka');after['matrix']=after['matrix'][:-1]
    assert canonical(before)==canonical(after)
