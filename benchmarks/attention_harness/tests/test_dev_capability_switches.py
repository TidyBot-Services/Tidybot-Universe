"""11-25 (owner): Group B capabilities are switchable, default ON for new Agent v2 runs, recorded in the manifest
and every config; configs without the block (all older runs) have every capability OFF."""
from pathlib import Path

import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness import dev_experiment as exp
from benchmarks.attention_harness.dev_ledger import DevV2Store
from benchmarks.attention_harness.franka365 import scene_files
from benchmarks.attention_harness.franka365.tests.test_dev_integration import (  # noqa: F401 (fixtures)
    SELECTION, config, identity, scenes)
from openarm365_dev_v2 import dev_config as dc


def test_defaults_overrides_and_rejections():
    assert caps.normalize(None, 'franka') == {k: k not in caps.DEFAULT_OFF for k in caps.CAPABILITIES}
    assert caps.normalize(None, 'openarm') == {'python_extras': True, 'fresh_session_per_version': True, 'uncapped_moves': True, 'live_frame_cleanup': True}
    assert caps.normalize({'motion_probes': False}, 'franka')['motion_probes'] is False
    assert caps.normalize({'motion_probes': False}, 'openarm') == {'python_extras': True, 'fresh_session_per_version': True, 'uncapped_moves': True, 'live_frame_cleanup': True}
    for bad in ({'teleport': True}, {'motion_probes': 1}, ['motion_probes']):
        with pytest.raises(ValueError):caps.normalize(bad, 'franka')
    with pytest.raises(ValueError):caps.normalize({'motion_probes': True}, 'openarm')
    assert not caps.enabled({}, 'motion_probes') and not caps.enabled(None, 'skill_notes')
    assert caps.enabled(dict(dev_capabilities={'motion_probes': True}), 'motion_probes')
    with pytest.raises(KeyError):caps.enabled({}, 'nope')


def create(tmp_path, identity, monkeypatch, **selection):
    pin, planner = identity
    monkeypatch.setattr(scene_files, 'generate', lambda directory, task, seed, root: dict(
        scenes=scenes(Path(directory) / 'scenes', task, seed), planner=planner))
    result = exp.create(DevV2Store(tmp_path / 'ledger.db'), tmp_path / 'runs', dict(SELECTION, seeds=[7], **selection))
    return exp.verify_manifest(result)


def test_new_franka_run_records_the_switches_everywhere(tmp_path, identity, monkeypatch):
    m = create(tmp_path, identity, monkeypatch)
    assert m['dev_capabilities']['switches'] == caps.default('franka')
    assert set(m['dev_capabilities']['descriptions']) == set(caps.CAPABILITIES)
    configs = [m['configs']['open_cabinet:7'], *m['cross_seed']['configs'].values()]
    assert all(c['dev_capabilities'] == caps.default('franka') for c in configs)
    for c in configs:assert dc.validate_franka_config(c) == c


def test_a_selection_switches_one_off(tmp_path, identity, monkeypatch):
    m = create(tmp_path, identity, monkeypatch, dev_capabilities={'base_placement': False})
    assert m['selection']['dev_capabilities'] == {'base_placement': False}
    assert m['configs']['open_cabinet:7']['dev_capabilities'] == dict(caps.default('franka'), base_placement=False)
    with pytest.raises(ValueError):create(tmp_path / 'x', identity, monkeypatch, dev_capabilities={'bogus': True})


def test_config_validation_requires_a_complete_block(config):
    from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, dev_sdk_seal
    good = dict(config, sdk_docs_revision=SDK_DOCS_REVISION, dev_capabilities=caps.default('franka'))
    good.update(dev_sdk_seal(good))
    assert dc.validate_franka_config(good) == good
    for block in ({'motion_probes': True}, dict(caps.default('franka'), motion_probes='yes')):
        bad = dict(good, dev_capabilities=block)
        bad.update(dev_sdk_seal(bad))
        with pytest.raises(ValueError):dc.validate_franka_config(bad)
    no_revision = {k: v for k, v in good.items() if k != 'sdk_docs_revision'}
    with pytest.raises(ValueError):dc.validate_franka_config(no_revision)
