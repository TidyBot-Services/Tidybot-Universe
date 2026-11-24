"""One read-only response supplies the live JPEG and the state for either Dev route."""
import hashlib
import json
from urllib.parse import unquote

import pytest

from benchmarks.attention_harness import dev_live_monitor as monitor


@pytest.fixture(params=['cell','agent'])
def camera(tmp_path,monkeypatch,request):
    monkeypatch.setattr(monitor.time,'time',lambda:1000.)
    monkeypatch.setattr('benchmarks.attention_harness.dev_agent_try_story.active_execution',lambda root:'e000001')
    ep=tmp_path/('agent/private/executions/e000001/native' if request.param=='agent' else 'v1/native')
    for view,seq in [('external',13),('side',15)]:
        folder=ep/('live' if view=='external' else 'live/views/'+view);folder.mkdir(parents=True)
        raw=(view+' JPEG').encode();name=f'frame-{seq:06d}.jpg';(folder/name).write_bytes(raw)
        row=dict(file=name,sequence=seq,version=2,episode_id='e'*32,sha256=hashlib.sha256(raw).hexdigest(),
                 wall_time=999.5,source_width=1280 if view=='external' else 960,source_height=720 if view=='external' else 540)
        (folder/'latest.json').write_text(json.dumps(row))
    cell=dict(state='running',experiment_id='exp',artifact_dir=str(tmp_path),active_episode=str(ep),active_version=2)
    class Store:
        def cell(self,key):return dict(cell)
    call=(lambda **kw:monitor.agent_response(cell,**kw)) if request.param=='agent' else (lambda **kw:monitor.response(Store(),'exp','key',**kw))
    return call,cell,ep


@pytest.mark.parametrize('view,seq,size',[('external',13,(1280,720)),('side',15,(960,540))])
def test_combined_image_has_full_ascii_state_and_ignores_old_identity_constraints(camera,view,seq,size):
    call,_,_=camera;query=dict(view=[view])
    state=call(query=query)[0]
    raw,mime,status,headers=call(image=True,query=dict(query,combined=['1'],after=['12'],seq=['0'],sha=['wrong']))
    assert (raw,mime,status)==((view+' JPEG').encode(),'image/jpeg',200)
    assert headers['X-Live-State'].isascii()
    assert json.loads(unquote(headers['X-Live-State']))==state
    assert (state['source_width'],state['source_height'])==size
    assert headers['X-Frame-Sequence']==str(seq) and headers['X-Frame-Sha256']==hashlib.sha256(raw).hexdigest()
    assert call(image=True,query=dict(query,seq=['0']))[2]==409
    assert 'X-Live-State' not in call(image=True,query=query)[3]
    assert call(image=True,query=dict(query,combined=['1']))[1:3]==('image/jpeg',200)


@pytest.mark.parametrize('after',['13','14'])
def test_combined_unchanged_returns_the_same_state_as_live(camera,after):
    call,_,_=camera
    body,mime,status,headers=call(image=True,query=dict(combined=['1'],after=[after]))
    assert (body,mime,status,headers)==(call()[0],'application/json',200,{})


@pytest.mark.parametrize('state',['waiting','terminal'])
def test_combined_waiting_and_terminal_are_state_only_and_old_frame_keeps_404(camera,state):
    call,cell,ep=camera
    if state=='terminal':cell['state']='completed'
    else:(ep/'live/latest.json').unlink()
    body,mime,status,headers=call(image=True,query=dict(combined=['1']))
    assert (body,mime,status,headers)==(call()[0],'application/json',200,{})
    assert body['state']==('terminal_saved' if state=='terminal' else 'waiting_first_frame')
    assert call(image=True)[2]==404


def test_combined_monitor_error_is_json_and_old_error_status_is_unchanged(camera):
    call,_,_=camera
    body,mime,status,_=call(image=True,query=dict(combined=['1'],view=['unknown']))
    assert (mime,status)==('application/json',200) and body['state']=='error' and body['code']=='unknown_view'
    assert call(image=True,query=dict(view=['unknown']))[2]==404


def test_state_header_escapes_non_ascii_and_newlines():
    row=dict(state='error',error='camera \u4e0d\u53ef\u7528\nretry')
    header=monitor._state_header(row)
    assert header.isascii() and '\n' not in header and json.loads(unquote(header))==row


@pytest.mark.parametrize('camera',['cell'],indirect=True)
def test_combined_corrupt_frame_reports_the_same_error_as_the_state_endpoint(camera):
    call,_,ep=camera
    # The cell monitor verifies the published digest; the Agent monitor computes its digest from the bytes.
    (ep/'live/frame-000013.jpg').write_bytes(b'changed')
    old=call();body,mime,status,_=call(image=True,query=dict(combined=['1']))
    assert body==old[0] and body['state']=='error' and body['code']=='digest_mismatch'
    assert (mime,status)==('application/json',200) and old[2]==400


@pytest.mark.parametrize('camera',['cell'],indirect=True)
def test_combined_execution_transition_returns_new_state_without_an_identity_409(camera):
    _,cell,_=camera
    calls=[]
    class Store:
        def cell(self,key):
            calls.append(key)
            return dict(cell,state='completed') if len(calls)>1 else dict(cell)
    body,mime,status,_=monitor.response(Store(),'exp','key',image=True,query=dict(combined=['1']))
    assert (body['state'],mime,status)==('terminal_saved','application/json',200)
