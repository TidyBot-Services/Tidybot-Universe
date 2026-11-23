"""Offline overview generation and worker lifecycle; no simulator or sockets."""
import io
import json
import subprocess
import sys
import types
from types import SimpleNamespace as NS

import numpy as np
import pytest

from benchmarks.attention_harness.franka365 import scene_overview as overview, worker
from benchmarks.attention_harness.franka365.tests.test_yolo import scene
from benchmarks.attention_harness.dev_advisor_overview import (
    LIMIT, advisor_evidence, read_overview, write_overview,
)
from benchmarks.attention_harness.dev_advisor_proxy import default_config
from openarm365_dev_v2.agent_probe import state_fingerprint


@pytest.fixture
def layout(scene):
    s = scene
    m, d = s.env.sim.model, s.env.sim.data
    m.body_name2id = {'mobilebase0_base':0,'apple_root':1,'drawer_root':2,
                     'robot0_openarm_body_link0':0}.__getitem__
    m.body_id2name = lambda bid: ['mobilebase0_base','apple_root','drawer_root','drawer_handle'][bid]
    d.body_xmat = np.tile(np.eye(3).ravel(), (4,1))
    return s


@pytest.mark.parametrize('position,heading,expected,band', [
    ([.3,.2,.5],0,'front-left','within reach'),
    ([-1.,-1.,.5],0,'behind-right','a step away'),
    ([3.,0.,.5],0,'front','across the room'),
    ([1.,0.,.5],np.pi/2,'right','a step away'),
])
def test_directions_digit_free_read_only_and_real_provider(layout,position,heading,expected,band,tmp_path):
    from scipy.spatial.transform import Rotation
    s = layout
    origin = np.array([2.,-3.,0.])
    s.env.sim.data.body_xpos[0] = origin
    s.env.sim.data.body_xpos[1] = np.asarray(position) + origin
    s.env.sim.data.body_xmat[0] = Rotation.from_euler('z',heading).as_matrix().ravel()
    s.env.get_obj_lang = lambda name: 'apple seven 7'
    before = state_fingerprint(s.env,s.executor)
    text = overview.build_scene_overview(s.env,s.executor,'Put apple seven 7 near the drawer',oracle=s.provider)
    assert f'- apple seven: {expected}; {band};' in text
    assert '- task drawer:' in text
    assert all(word in text for word in ('overview: visible now','wrist: visible now','left overview:','right overview:'))
    assert not any(c.isdigit() for c in text)
    assert state_fingerprint(s.env,s.executor) == before and s.provider.calls == 0
    assert {call[2] for call in s.calls} == set(overview.FrankaPerception(s.env,s.executor,tmp_path).cameras.values())
    overview.save_scene_overview(s.env,s.executor,'Find apple seven 7',tmp_path,'initial',oracle=s.provider)
    assert read_overview(tmp_path,phases=('initial',))
    assert (tmp_path/'scene-overview.json').stat().st_size <= LIMIT
    assert not (tmp_path/'perception').exists()


def test_failure_replaces_stale_overview_and_contains_write_fault(layout,tmp_path,monkeypatch):
    s = layout
    write_overview(tmp_path,'apple: front.','initial')
    monkeypatch.setattr(s.provider,'_targets',lambda **kw: (_ for _ in ()).throw(RuntimeError('broken')))
    overview.save_scene_overview(s.env,s.executor,'Find apple',tmp_path,'final',oracle=s.provider)
    assert json.loads((tmp_path/'scene-overview.json').read_text())['phase'] == 'unavailable'
    with pytest.raises(ValueError):read_overview(tmp_path)
    # The fallback writer can fail as well, without escaping to the worker.
    import benchmarks.attention_harness.dev_advisor_overview as sidecar
    monkeypatch.setattr(sidecar,'write_overview',lambda *a: (_ for _ in ()).throw(OSError('unwritable')))
    overview.save_scene_overview(s.env,s.executor,'Find apple',tmp_path,'final',oracle=s.provider)


def test_oversized_overview_becomes_unavailable(tmp_path,monkeypatch):
    monkeypatch.setattr(overview,'build_scene_overview',lambda *a,**kw: 'a' * LIMIT)
    overview.save_scene_overview(None,None,'Find apple',tmp_path,'final')
    assert json.loads((tmp_path/'scene-overview.json').read_text())['phase'] == 'unavailable'


def test_shared_openarm_defaults_are_byte_identical(layout):
    import openarm365_dev_v2.scene_overview as current
    source = subprocess.check_output(['git','show','4afd89e:openarm365_dev_v2/scene_overview.py'],text=True)
    old = types.ModuleType('openarm365_dev_v2._overview_before')
    old.__package__ = 'openarm365_dev_v2'
    exec(compile(source,'baseline-overview','exec'),old.__dict__)
    s = layout
    # Use OpenArm's original camera labels with identical provider results.
    oracle = NS(_targets=s.provider._targets,
                overview_visibility=lambda targets,occluders: [[('overview','visible',None)] for _ in targets])
    args = (s.env,s.executor,'Put apple near drawer')
    assert current.build_scene_overview(*args,oracle=oracle).encode() == old.build_scene_overview(*args,oracle=oracle).encode()


@pytest.mark.parametrize('enabled,fail_execution',[(True,False),(True,True),(False,False)])
def test_worker_overview_lifecycle_and_advisor_paths(layout,tmp_path,monkeypatch,enabled,fail_execution):
    s = layout
    private = tmp_path/'private'
    evidence = private/'executions/e000001'
    config_path = tmp_path/'config.json'
    config_path.write_text(json.dumps(dict(embodiment='franka',planner={},
        advisor_proxy=default_config() if enabled else {},scene={'instruction':'Find apple near drawer'})))
    events = []
    class Output(io.StringIO):
        def close(self):pass
    output = Output()
    fdopen = worker.os.fdopen
    monkeypatch.setattr(worker.os,'fdopen',lambda fd,*a,**kw: output if fd == 123 else fdopen(fd,*a,**kw))
    monkeypatch.setattr(worker.os,'dup',lambda *a: 123)
    monkeypatch.setattr(worker.os,'dup2',lambda *a: None)
    monkeypatch.setattr(worker.sys,'stdout',NS(fileno=lambda:1))
    monkeypatch.setattr(worker.ctypes,'CDLL',lambda *a,**kw:NS(prctl=lambda *a:0))
    monkeypatch.setattr(worker.signal,'signal',lambda *a:None)
    monkeypatch.setattr(worker,'recording_context',lambda *a:{})
    monkeypatch.setattr(worker,'recording_capture',lambda *a:lambda *a,**kw:None)
    monkeypatch.setattr(worker,'observe',lambda *a: {})
    monkeypatch.setattr(s.env,'close',lambda:events.append('close'),raising=False)
    monkeypatch.setattr(s.executor,'close',lambda:None,raising=False)
    from benchmarks.attention_harness.franka365 import environment
    monkeypatch.setattr(environment,'create_env',lambda *a,**kw:s.env)
    planner = NS(owner=NS(process=NS(pid=42)),prepare=lambda:None,close=lambda:None)
    monkeypatch.setitem(sys.modules,'benchmarks.attention_harness.franka365.planner',NS(FrankaPlanner=lambda *a,**kw:planner))
    monkeypatch.setitem(sys.modules,'benchmarks.attention_harness.franka365.executor',NS(FrankaExecutor=lambda *a,**kw:s.executor))
    def serve(stream,send,env,executor,episode,path,*a,**kw):
        assert any(json.loads(line)['kind']=='ready' for line in output.getvalue().splitlines())
        assert (path/'scene-overview.json').exists() == enabled
        if enabled:
            text = read_overview(path,phases=('initial',))
            write_overview(private/'initial-overview',text,'initial')
            assert advisor_evidence({},default_config(),private)['scene_overview'] == text
        events.append('execute')
        s.env.sim.data.body_xpos[1] = [-.3,0.,.5]
        if fail_execution:raise RuntimeError('execution interrupted')
    monkeypatch.setattr(worker,'serve_requests',serve)
    code = worker.main(['--config',str(config_path),'--evidence',str(evidence),
                        '--deadline','999999999','--owner-pid',str(worker.os.getppid()),'--agent-mode'])
    assert code == int(fail_execution) and events == ['execute','close']
    if enabled:
        text = read_overview(evidence,phases=('final',))
        assert '- apple: behind;' in text
        assert advisor_evidence({},default_config(),private,'e000001')['scene_overview'] == text
    else:
        assert not (evidence/'scene-overview.json').exists()
