"""Offline page guards: sanitizer parity, durable invalidation, read locks, metadata I/O."""
import copy
import json
import os
from pathlib import Path
import random
import sqlite3
from types import SimpleNamespace

import pytest

from benchmarks.attention_harness import dev_agent_view as view, view_cache
from benchmarks.attention_harness.dev_ledger import DevV2Store
from benchmarks.attention_harness.tests.test_dev_agent_workspace import workspace_run, offline_dev_identity, r4_deployment, base


def legacy_clean(value):
    if isinstance(value,str):return view.SECRET.sub(r'\1[redacted]',view.HOST_PATH.sub('[host path]',value))
    if isinstance(value,list):return [legacy_clean(v) for v in value]
    if isinstance(value,dict):
        result={k:legacy_clean(v) for k,v in value.items() if k not in view.DROP}
        if 'agent_provider' in value and 'model_source' in result:
            from benchmarks.attention_harness.dev_agent_config import display_source
            result['model_source']=display_source(value)
        return result
    return value


def test_clean_exact_byte_parity():
    rng=random.Random(27)
    corpus=['paſſword=x','apİkey=x','apiKey=x','Bearer abcd','api_key=x','TOKEN : secret','/tmp/private','C:\\private\\x','relative/file.json',
            'x:/not-a-host','abc\\x','bEaReR\tstuff','filename','a'*64,'bearer\nSECRET']
    corpus += [''.join(rng.choices('abc/\\: =\t\nBearerToken012_-',k=rng.randrange(200))) for _ in range(10000)]
    value=[dict(filename=s,secret=s,token=s,uri=s,values=[s,None,True,3.5]) for s in corpus]
    assert json.dumps(view.clean(value),ensure_ascii=False)==json.dumps(legacy_clean(value),ensure_ascii=False)
    for item in value:
        raw=json.dumps(item,ensure_ascii=False)
        assert json.dumps(view.clean_json(raw))==json.dumps(legacy_clean(item))
    for raw in ['{"\\u0075ri":1}', '{"x":"\\u002ftmp/x"}', '[{"qpos":[0,1,3.5]}]', '[{"filename":"frames/overview.jpg","sha256":"abc"}]']:
        assert view.clean_json(raw)==legacy_clean(json.loads(raw))


@pytest.fixture
def durable(tmp_path,monkeypatch):
    ledger=tmp_path/'runs/run/ledger.sqlite3';ledger.parent.mkdir(parents=True);ledger.write_text('ledger')
    store=SimpleNamespace(path=ledger)
    cell=dict(state='completed',experiment_id='run',key='cell',artifact_dir=str(tmp_path/'artifacts'))
    monkeypatch.setenv('ATTENTIONBENCH_VIEW_CACHE',str(tmp_path/'cache'))
    view._CACHE.clear()
    calls=[]
    monkeypatch.setattr(view,'_projection',lambda *a,**k:calls.append(1) or dict(agent={'timeline':[]},key='cell'))
    return store,cell,calls


def test_restart_hit_and_corrupt_miss(durable):
    store,cell,calls=durable
    first=view.projection(store,cell);view._CACHE.clear()
    assert json.dumps(view.projection(store,cell))==json.dumps(first) and len(calls)==1
    entry=next(view_cache.directory(store).glob('*.json'));entry.write_text('{broken')
    view._CACHE.clear();assert view.projection(store,cell)==first and len(calls)==2
    first['agent']['timeline'].append('caller mutation')
    assert view.projection(store,cell)['agent']['timeline']==[]


@pytest.mark.parametrize('change',['ledger','cell','directory','trim','code','api','wal'])
def test_durable_cache_invalidates_every_input(durable,monkeypatch,change):
    store,cell,calls=durable
    view.projection(store,cell)
    api='/api/dev-v2'
    if change=='ledger':store.path.write_text('changed ledger')
    if change=='cell':cell['reason']='changed'
    if change=='directory':(Path(cell['artifact_dir'])/'agent/private/public/versions/v0001').mkdir(parents=True)
    if change=='trim':
        trim=Path(cell['artifact_dir'])/'agent/private/executions/e000001/episode/replay_trim/segments.json'
        trim.parent.mkdir(parents=True);trim.write_text('{}')
    if change=='code':monkeypatch.setattr(view_cache,'code_digest',lambda:'new-code')
    if change=='api':api='/new-api'
    if change=='wal':Path(str(store.path)+'-wal').write_text('new wal')
    view._CACHE.clear();view.projection(store,cell,api=api)
    assert len(calls)==2


def test_cache_write_failure_is_a_miss(durable,monkeypatch):
    store,cell,calls=durable
    monkeypatch.setattr(view_cache.os,'replace',lambda *a:(_ for _ in ()).throw(PermissionError()))
    view.projection(store,cell);view._CACHE.clear();view.projection(store,cell)
    assert len(calls)==2
    assert not list(view_cache.directory(store).glob('.pending-*'))


def test_cache_is_bounded(durable,monkeypatch):
    store,_,_=durable
    monkeypatch.setattr(view_cache,'MAX_ENTRIES',2)
    for i in range(6):view_cache.save(store,[i],{'i':i})
    assert len(list(view_cache.directory(store).glob('*.json')))==2


def test_existing_ledger_get_uses_no_writer_lock(tmp_path):
    path=tmp_path/'ledger.sqlite3';store=DevV2Store(path)
    before=path.read_bytes()
    with store.tx() as writer:
        reader=DevV2Store.open_readonly(path)
        with reader.read() as db:
            assert db.execute('PRAGMA query_only').fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM v2_experiments').fetchone()[0]==0
    assert path.read_bytes()==before


def test_compacted_view_metadata_never_expands(workspace_run,monkeypatch,tmp_path):
    """5b: real view build; only actual displayed JSON content may expand.

    This fixture's small frame manifest and result are displayed evidence. Only
    the large state log is compressed; its download link must not expand it.
    """
    from benchmarks.attention_harness import run_storage as storage
    store,cell,ws=workspace_run
    # Keep the real stat/receipt safety implementation. Compact a >1 MiB state log
    # using the existing compactor, including provenance and sealed identities.
    payload=b'['+b'{"qpos":[0,1]},'*100000+b'{}]'
    ws.publish('executions/e000001/state_log.json',payload)
    receipt=storage.compact(Path(cell['artifact_dir']))
    assert receipt['status']=='complete'
    monkeypatch.setenv('ATTENTIONBENCH_VIEW_CACHE',str(tmp_path/'outside-cache'))
    calls=[]
    for name in ('_decompress','_derive'):
        original=getattr(storage,name)
        def counted(*a,_name=name,_fn=original,**kw):calls.append(_name);return _fn(*a,**kw)
        monkeypatch.setattr(storage,name,counted)
    view._CACHE.clear();view.projection(store,cell)
    assert calls==[], 'view requested only state-log metadata, so no compressed content is justified'


def test_compacted_formal_content_digest_is_separate_from_metadata(workspace_run,monkeypatch,tmp_path):
    from benchmarks.attention_harness import run_storage as storage
    store,cell,ws=workspace_run
    eid=cell['versions'][0]['execution_id']
    ws.publish(f'executions/{eid}/state_log.json',b'['+b'{"qpos":[0,1]},'*100000+b'{}]')
    assert storage.compact(Path(cell['artifact_dir']))['status']=='complete'
    monkeypatch.setenv('ATTENTIONBENCH_VIEW_CACHE',str(tmp_path/'outside-cache'))
    metadata=[False];calls=[];original_link=view._link
    def link(*a,**kw):
        metadata[0]=True
        try:return original_link(*a,**kw)
        finally:metadata[0]=False
    monkeypatch.setattr(view,'_link',link)
    for name in ('_decompress','_derive'):
        original=getattr(storage,name)
        def counted(*a,_name=name,_fn=original,**kw):
            calls.append((_name,metadata[0]));return _fn(*a,**kw)
        monkeypatch.setattr(storage,name,counted)
    view._CACHE.clear();result=view.projection(store,cell)
    assert result['dev_v2_compat']['versions'][0]['instrument']['sha256']
    assert calls and not any(in_metadata for _,in_metadata in calls)
    # The formal instrument reference is the SHA of cleaned canonical JSON,
    # not the compaction receipt's raw-byte SHA. Preserve that reader contract.


def test_planner_reads_without_lock_but_expiry_still_commits(tmp_path,monkeypatch):
    from benchmarks.attention_harness.dev_planner import PlannerControl
    from benchmarks.attention_harness.dev_ledger import encoded
    import time
    store=DevV2Store(tmp_path/'ledger.sqlite3');control=PlannerControl(store)
    deadline=time.time()+100
    row=dict(request_id='r',cell='c',version=1,request_type='approval',binding={'code_sha256':'s'},state='approved',deadline_epoch=deadline)
    with store.tx() as db:
        store.put(db,'experiments','e',{'cancelled':False})
        db.execute('INSERT INTO v2_cells VALUES (?,?,?)',('c','e',encoded({'experiment_id':'e'})))
        db.execute('INSERT INTO v2_versions VALUES (?,?,?)',('c',1,encoded({'source':{'sha256':'s'}})))
        db.execute('INSERT INTO v2_planner_requests VALUES (?,?,?)',('r','c',encoded(row)))
    original=store.tx;calls=[]
    def tx():calls.append(1);return original()
    monkeypatch.setattr(store,'tx',tx)
    assert control.snapshot('c')['requests'][0]['state']=='approved'
    assert control.get('r')['state']=='approved'
    assert calls==[]
    monkeypatch.setattr(time,'time',lambda:deadline+1)
    assert control.snapshot('c')['requests'][0]['state']=='timed_out'
    assert len(calls)==1
    assert control.get('r')['state']=='timed_out' and len(calls)==1
    with store.read() as db:
        assert db.execute("SELECT count(*) FROM v2_events WHERE kind='planner_request_timed_out'").fetchone()[0]==1


def test_public_list_cache_never_skips_comparison_or_leaks_mutation(workspace_run):
    store,cell,ws=workspace_run
    name='executions/'+cell['versions'][0]['execution_id']+'/frames.json'
    a,_=view.artifact(cell,name);expected=copy.deepcopy(a)
    a.clear();assert view.artifact(cell,name)[0]==expected
    # A changed workspace copy must still fail, even though the canonical value is cached.
    from benchmarks.attention_harness.dev_agent_workspace import atomic_write
    atomic_write(ws.ws,name,b'[]')
    with pytest.raises(FileNotFoundError,match='digest mismatch'):view.artifact(cell,name)


def test_quota_prefilter_preserves_escaped_keys_and_conservative_readings(tmp_path):
    from benchmarks.attention_harness.codex_quota import read_quota
    import time
    root=tmp_path/'.codex/sessions';root.mkdir(parents=True)
    rows=[]
    for i,used in enumerate([12,71,69]):
        value={'timestamp':f'2026-11-22T01:00:0{i}Z','payload':{'rate_limits':{
            'primary':{'used_percent':used,'window_minutes':10080,'resets_at':time.time()+86400},'plan_type':'pro'}}}
        # The reset identity must be exactly the same across these observations.
        value['payload']['rate_limits']['primary']['resets_at']=2000000000
        text=json.dumps(value)
        if i==1:text=text.replace('rate_limits','rate_\\u006cimits')
        if i==2:text=text.replace('payload','pay\\u006coad')
        rows.append(text)
    (root/'rollout-a.jsonl').write_text('\n'.join(['garbled','{"payload":{"text":"unrelated conversation"}}',*rows])+'\n')
    assert read_quota(tmp_path)['used_percent']==71



def test_video_digest_rechecks_bytes_even_when_file_stamps_repeat(tmp_path,monkeypatch):
    import hashlib
    from benchmarks.attention_harness import dev_agent_workspace as workspace
    from benchmarks.attention_harness.dev_agent_ui_projection import episode_digest
    cell={'artifact_dir':str(tmp_path)}
    root=tmp_path/'agent/private/executions/e000001/openarm365-dev-test';root.mkdir(parents=True)
    path=root/'advisor_replay.mp4';path.write_bytes(b'first video')
    reads=[];original=workspace.os.read
    def read(fd,n):reads.append(n);return original(fd,n)
    monkeypatch.setattr(workspace.os,'read',read)
    assert episode_digest(cell,'e000001','advisor_replay.mp4')==hashlib.sha256(b'first video').hexdigest()
    reads.clear();episode_digest(cell,'e000001','advisor_replay.mp4');assert reads
    old=path.stat();path.write_bytes(b'other video');os.utime(path,ns=(old.st_atime_ns,old.st_mtime_ns))
    assert episode_digest(cell,'e000001','advisor_replay.mp4')==hashlib.sha256(b'other video').hexdigest()
    alias=root/'alias';os.link(path,alias)
    with pytest.raises(FileNotFoundError):episode_digest(cell,'e000001','advisor_replay.mp4')
    alias.unlink();path.unlink();path.symlink_to(tmp_path/'outside')
    with pytest.raises(FileNotFoundError):episode_digest(cell,'e000001','advisor_replay.mp4')



def test_deeply_corrupt_cache_is_a_miss(durable):
    store,cell,calls=durable
    view.projection(store,cell)
    next(view_cache.directory(store).glob('*.json')).write_text('['*10000+']'*10000)
    view._CACHE.clear();view.projection(store,cell)
    assert len(calls)==2


def test_agent_summary_keeps_a_deferred_read_snapshot(tmp_path,monkeypatch):
    from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
    ledger=AgentLedger(tmp_path/'ledger.sqlite3','cell')
    statements=[];original=sqlite3.connect
    def connect(*a,**kw):
        db=original(*a,**kw);db.set_trace_callback(statements.append);return db
    monkeypatch.setattr(sqlite3,'connect',connect)
    ledger.snapshot()
    assert 'BEGIN' in statements
    assert not any('IMMEDIATE' in sql or sql.startswith(('INSERT','UPDATE','CREATE')) for sql in statements)


def test_durable_projection_is_used_by_a_new_python_process(durable):
    import subprocess
    import sys
    store,cell,calls=durable
    expected=view.projection(store,cell)
    code='''import json,sys
from pathlib import Path
from types import SimpleNamespace
from benchmarks.attention_harness import dev_agent_view as view
def forbidden(*a,**kw):raise AssertionError("disk cache missed in fresh process")
view._projection=forbidden
print(json.dumps(view.projection(SimpleNamespace(path=Path(sys.argv[1])),json.loads(sys.argv[2]))))
'''
    done=subprocess.run([sys.executable,'-B','-c',code,str(store.path),json.dumps(cell)],capture_output=True,text=True,check=True)
    assert json.loads(done.stdout)==expected and calls==[1]


def test_virtual_json_fast_transport_is_byte_identical(workspace_run,monkeypatch):
    from benchmarks.attention_harness.daily_dev_v2 import DailyDevV2
    from benchmarks.attention_harness import ui_server
    store,cell,_=workspace_run
    bridge=object.__new__(DailyDevV2);bridge.store=lambda eid,**kw:store
    base=f'/api/dev-v2/experiments/{cell["experiment_id"]}/cells/{cell["key"]}/agent/files/compat/v0001/'
    monkeypatch.setattr(ui_server,'ThreadingHTTPServer',lambda address,handler:SimpleNamespace(handler=handler))
    server=ui_server.create_server(dev_v2_bridge=bridge)
    handler=object.__new__(server.handler);handler.headers={};handler.command='GET'
    captured=[];handler._send=lambda raw,kind,*a,**kw:captured.append((raw,kind))
    for name in ('bundle.json','trace.json','frames.json','camera_views.json','policy.py'):
        value,kind=bridge.get(base+name)
        expected=json.dumps(value,ensure_ascii=False).encode() if kind.startswith('application/json') else value.encode()
        handler.path=base+name
        assert handler._v2_get()
        assert captured[-1][0]==expected
    # The ordinary Python reader is still structured, not pre-encoded.
    assert isinstance(bridge.get(base+'frames.json')[0],list)


def test_cached_trace_encoding_is_exact_and_public_values_are_independent(workspace_run):
    from benchmarks.attention_harness.dev_agent_ui_projection import wire
    _,cell,ws=workspace_run
    name='executions/'+cell['versions'][0]['execution_id']+'/trace.json'
    value=[dict(operation='move',arguments=dict(path='/tmp/private',token='token=abc'),text='雪\\n')]
    ws.publish(name,value)
    borrowed=view.artifact(cell,name,_internal=True)[0]
    trace=dict(run_id='run:雪',sdk_events=borrowed,error=None)
    expected=json.dumps(trace,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()
    assert wire(trace)==wire(trace)==expected
    external=view.artifact(cell,name)[0];external[0]['text']='changed'
    assert wire(trace)==expected and view.artifact(cell,name)[0]==borrowed
    from benchmarks.attention_harness.dev_agent_workspace import atomic_write
    atomic_write(ws.ws,name,b'[]')
    with pytest.raises(FileNotFoundError,match='digest mismatch'):view.artifact(cell,name,_internal=True)


def test_snapshot_note_cache_still_reads_and_checks_manifest_and_object(tmp_path,monkeypatch):
    import hashlib
    from benchmarks.attention_harness import dev_agent_ui_projection as ui
    root=tmp_path/'agent/private/snapshots';(root/'objects').mkdir(parents=True)
    note=b'authored note';digest=hashlib.sha256(note).hexdigest()
    obj=root/'objects'/digest;obj.write_bytes(note)
    path=root/'pre-submit-v1.json'
    path.write_text(json.dumps(dict(files={'work/notes.md':dict(sha256=digest,bytes=len(note))})))
    cell=dict(artifact_dir=str(tmp_path));calls=[];original=ui.read_beneath
    def read(*a,**kw):calls.append(a[1]);return original(*a,**kw)
    monkeypatch.setattr(ui,'read_beneath',read)
    assert ui.snapshot_notes(cell,1)==ui.snapshot_notes(cell,1)==note.decode()
    assert calls==['pre-submit-v1.json','objects/'+digest]*2
    obj.write_bytes(b'tampered note')
    assert ui.snapshot_notes(cell,1) is None
    path.write_text(json.dumps(dict(files={})))
    assert ui.snapshot_notes(cell,1)==''


@pytest.fixture
def terminal_bridge(workspace_run,monkeypatch):
    from collections import OrderedDict
    from benchmarks.attention_harness import daily_dev_v2 as daily
    store,cell,ws=workspace_run
    store.update_cell(cell['key'],state='completed')
    cell=store.cell(cell['key'])
    bridge=object.__new__(daily.DailyDevV2);bridge.store=lambda *a,**kw:store
    monkeypatch.setattr(daily,'_COMPAT_JSON',OrderedDict())
    monkeypatch.setattr(daily,'_COMPAT_BYTES',0)
    prefix=f'/api/dev-v2/experiments/{cell["experiment_id"]}/cells/{cell["key"]}/agent/files/'
    return bridge,store,cell,ws,prefix


@pytest.mark.parametrize('wire_json',[False,True])
@pytest.mark.parametrize('name',['compat/v0001/bundle.json','compat/v0001/camera_views.json'])
def test_terminal_compat_hit_skips_builders(terminal_bridge,monkeypatch,wire_json,name):
    from benchmarks.attention_harness import dev_agent_ui_projection as ui
    bridge,_,_,_,prefix=terminal_bridge
    calls={n:0 for n in ('_version_evidence','recording')}
    for name_fn in calls:
        original=getattr(ui,name_fn)
        def counted(*a,_name=name_fn,_fn=original,**kw):
            calls[_name]+=1;return _fn(*a,**kw)
        monkeypatch.setattr(ui,name_fn,counted)
    first=bridge.get(prefix+name,wire_json=wire_json);before=dict(calls)
    assert all(before.values())
    assert bridge.get(prefix+name,wire_json=wire_json)==first
    assert calls==before


@pytest.mark.parametrize('change',['ledger','cell','ws/versions','ws/executions','private/versions','private/help','private/public'])
def test_terminal_compat_invalidates(terminal_bridge,monkeypatch,change):
    bridge,store,cell,_,prefix=terminal_bridge
    folder=Path(cell['artifact_dir'])/'agent'/change
    if '/' in change:folder.mkdir(parents=True,exist_ok=True)
    calls=[]
    monkeypatch.setattr(view,'artifact',lambda *a,**kw:(calls.append(1) or {'items':[]},'application/json'))
    url=prefix+'compat/v0001/bundle.json'
    bridge.get(url);bridge.get(url);assert len(calls)==1
    if change=='cell':store.update_cell(cell['key'],reason='changed')
    else:
        path=store.path if change=='ledger' else folder
        info=path.stat();os.utime(path,ns=(info.st_atime_ns,info.st_mtime_ns+1_000_000_000))
    bridge.get(url);assert len(calls)==2


@pytest.mark.parametrize('state',view.TERMINAL+('planned','running','paused'))
def test_terminal_compat_uses_exact_projection_terminal_set(terminal_bridge,monkeypatch,state):
    bridge,store,cell,_,prefix=terminal_bridge
    store.update_cell(cell['key'],state=state)
    calls=[]
    monkeypatch.setattr(view,'artifact',lambda *a,**kw:(calls.append(1) or {},'application/json'))
    for _ in range(2):bridge.get(prefix+'compat/v0001/frames.json')
    assert len(calls)==(1 if state in view.TERMINAL else 2)


def test_terminal_compat_exceptions_are_never_cached(terminal_bridge,monkeypatch):
    bridge,_,_,_,prefix=terminal_bridge
    calls=[]
    def broken(*a,**kw):
        calls.append(1);raise AttributeError('manifest files is a list')
    monkeypatch.setattr(view,'artifact',broken)
    for _ in range(2):
        with pytest.raises(AttributeError,match='manifest files'):bridge.get(prefix+'compat/v0001/bundle.json')
    assert len(calls)==2


@pytest.mark.parametrize('name',['compat/v0001/policy.py','free-view/manifest.json',
    'executions/e000001/frames.json','executions/e000001/state_log.json','versions/v0001/eval.json'])
def test_terminal_compat_excluded_paths_always_recompute(terminal_bridge,monkeypatch,name):
    bridge,_,_,_,prefix=terminal_bridge
    calls=[]
    monkeypatch.setattr(view,'artifact',lambda *a,**kw:(calls.append(1) or {},'application/json'))
    for _ in range(2):bridge.get(prefix+name)
    assert len(calls)==2


def test_terminal_replay_video_verifies_digest_on_every_serve(terminal_bridge,monkeypatch):
    from benchmarks.attention_harness import dev_agent_ui_projection as ui
    bridge,_,cell,_,prefix=terminal_bridge
    eid=cell['versions'][0]['execution_id'];path=ui.episode_path(cell,eid,'advisor_replay.mp4')
    original=ui.file_digest;digest=original(path);calls=[]
    def counted(*a,**kw):calls.append(1);return original(*a,**kw)
    monkeypatch.setattr(ui,'file_digest',counted)
    url=prefix+f'replays/{eid}/{digest}/advisor_replay.mp4'
    for _ in range(2):assert bridge.get(url)==(path,'video/mp4')
    assert len(calls)==2
    old=path.stat();path.write_bytes(b'X'*old.st_size)
    os.utime(path,ns=(old.st_atime_ns,old.st_mtime_ns+1_000_000_000))
    with pytest.raises(FileNotFoundError,match='digest mismatch'):bridge.get(url)
    assert len(calls)==3


def test_terminal_compat_structured_values_are_independent_and_wire_separate(terminal_bridge,monkeypatch):
    bridge,_,_,_,prefix=terminal_bridge
    calls=[];value={'nested':[{'text':'雪\\n'}]};raw=b'{"nested": [{"text": "wire"}]}'
    def artifact(*a,wire_json=False,**kw):
        calls.append(wire_json);return (raw if wire_json else copy.deepcopy(value)),'application/json'
    monkeypatch.setattr(view,'artifact',artifact)
    url=prefix+'compat/v0001/trace.json'
    first=bridge.get(url)[0];first['nested'][0]['text']='first mutation'
    second=bridge.get(url)[0];assert second==value;second['nested'].clear()
    assert bridge.get(url)[0]==value
    assert bridge.get(url,wire_json=True)[0]==raw
    assert bridge.get(url,wire_json=True)[0] is raw
    assert calls==[False,True]


def test_terminal_compat_changed_during_build_is_not_published(terminal_bridge,monkeypatch):
    from benchmarks.attention_harness import daily_dev_v2 as daily
    bridge,_,cell,_,prefix=terminal_bridge
    path=Path(cell['artifact_dir'])/'agent/private/public';calls=[]
    def artifact(*a,**kw):
        calls.append(1);info=path.stat();os.utime(path,ns=(info.st_atime_ns,info.st_mtime_ns+1_000_000_000))
        return {},'application/json'
    monkeypatch.setattr(view,'artifact',artifact)
    for _ in range(2):bridge.get(prefix+'compat/v0001/bundle.json')
    assert calls==[1,1] and not daily._COMPAT_JSON


def test_terminal_compat_lru_entries_and_bytes(terminal_bridge,monkeypatch):
    from benchmarks.attention_harness import daily_dev_v2 as daily
    bridge,_,_,_,prefix=terminal_bridge;calls=[]
    monkeypatch.setattr(view,'artifact',lambda *a,**kw:(calls.append(1) or {'x':'a'*100},'application/json'))
    monkeypatch.setattr(daily,'_COMPAT_MAX_ENTRIES',2)
    def get(name):return bridge.get(prefix+'compat/v0001/'+name+'.json')
    for name in ('bundle','trace','bundle','frames','trace'):get(name)
    # 11-28: the evicted 'trace' comes back from the finished cell's disk copy (daily_dev_v2._terminal_compat), not a rebuild.
    assert len(calls)==3 and len(daily._COMPAT_JSON)==2
    assert daily._COMPAT_BYTES==sum(v[2] for v in daily._COMPAT_JSON.values())
    monkeypatch.setattr(daily,'_COMPAT_MAX_BYTES',max(v[2] for v in daily._COMPAT_JSON.values())+10)
    get('help');assert len(daily._COMPAT_JSON)==1
    monkeypatch.setattr(daily,'_COMPAT_MAX_BYTES',1)
    # Too big for memory: the first eval is built, the second read from the disk copy (11-28), not rebuilt.
    get('eval');get('eval');assert len(calls)==5
    # Oversize responses are never retained, including in an empty cache.
    daily._COMPAT_JSON.clear();daily._COMPAT_BYTES=0
    get('eval');assert daily._COMPAT_BYTES==0 and not daily._COMPAT_JSON


def test_terminal_compat_concurrent_bounds_and_copy_isolation(terminal_bridge,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from benchmarks.attention_harness import daily_dev_v2 as daily
    bridge,_,_,_,prefix=terminal_bridge
    monkeypatch.setattr(view,'artifact',lambda *a,**kw:({'items':[]},'application/json'))
    monkeypatch.setattr(daily,'_COMPAT_MAX_ENTRIES',3)
    def get(i):
        value=bridge.get(prefix+f'compat/v000{i%5}/frames.json')[0]
        assert value=={'items':[]};value['items'].append(i)
    with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(get,range(80)))
    assert len(daily._COMPAT_JSON)<=3
    assert daily._COMPAT_BYTES==sum(v[2] for v in daily._COMPAT_JSON.values())<=daily._COMPAT_MAX_BYTES


def test_terminal_signature_scandir_equals_original_walk(durable):
    store,cell,_=durable
    root=Path(cell['artifact_dir'])/'agent'
    for name in ('ws/versions/v0001/sources','ws/executions/e000001/frames','private/versions/v0001',
                 'private/help/v0001','private/public/executions/e000001/frames',
                 'private/executions/e000001/episode/replay_trim'):
        folder=root/name;folder.mkdir(parents=True);(folder/'file.json').write_text('{}')
    (root/'private/executions/e000001/episode/replay_trim/segments.json').write_text('{}')
    (root/'ws/versions/alias').symlink_to(root/'private/public',target_is_directory=True)
    (root/'private/public/cycle').symlink_to(root/'private/public',target_is_directory=True)
    (root/'private/public/dangling').symlink_to(root/'absent')
    key=view.terminal_signature(store,cell,'/api/dev-v2')
    expected=[]
    for top in (root/'ws/versions',root/'ws/executions',root/'private/versions',root/'private/help',root/'private/public'):
        if top.is_dir():
            expected.append((str(top),top.stat().st_mtime_ns))
            for parent,names,_ in os.walk(top):
                for name in sorted(names):
                    path=Path(parent)/name;expected.append((str(path),path.stat().st_mtime_ns))
    assert key[7]==tuple(sorted(expected))
    trims=tuple((str(p),p.stat().st_mtime_ns) for p in sorted((root/'private/executions').glob('e*/*/replay_trim/segments.json')))
    assert key[8]==trims


@pytest.fixture
def signature_waits(monkeypatch):
    """Observe callers parking under the real condition lock, without timing sleeps."""
    import queue
    import threading
    waits=queue.Queue()
    class ObservedCondition(threading.Condition):
        def wait(self,timeout=None):
            waits.put(threading.get_ident())
            return super().wait(timeout)
    assert not view._SIGNATURE_WALKS
    monkeypatch.setattr(view,'_SIGNATURE_CHANGED',ObservedCondition())
    return waits


def test_signature_arrival_during_walk_requires_a_later_walk(durable,monkeypatch,signature_waits):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    store,cell,_=durable
    entered=threading.Event();release=threading.Event();starts=[]
    def walk(*args):
        starts.append(time.monotonic_ns())
        if len(starts)==1:
            entered.set();assert release.wait(5)
        return (len(starts),)
    monkeypatch.setattr(view,'_terminal_signature_walk',walk)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(view.terminal_signature,store,cell,'api')
        assert entered.wait(5)
        arrival=time.monotonic_ns()
        later=pool.submit(view.terminal_signature,store,cell,'api')
        try:
            signature_waits.get(timeout=5)
            assert not later.done() and len(starts)==1
        finally:release.set()
        assert first.result(timeout=5)==(1,)
        assert later.result(timeout=5)==(2,)
    assert starts[1]>=arrival
    # Completed results are never retained, even for immediate serial calls.
    assert view.terminal_signature(store,cell,'api')==(3,)
    assert not view._SIGNATURE_WALKS


@pytest.mark.parametrize('fail',[False,True])
def test_signature_concurrent_arrivals_share_next_walk_and_error(durable,monkeypatch,signature_waits,fail):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    store,cell,_=durable
    entered=threading.Event();release=threading.Event();calls=[]
    error=ValueError('controlled walk failure')
    def walk(*args):
        calls.append(1);number=len(calls)
        if number==1:
            entered.set();assert release.wait(5)
        if fail and number==2:raise error
        return (number,)
    monkeypatch.setattr(view,'_terminal_signature_walk',walk)
    n=12
    with ThreadPoolExecutor(max_workers=n+1) as pool:
        first=pool.submit(view.terminal_signature,store,cell,'api')
        assert entered.wait(5)
        following=[pool.submit(view.terminal_signature,store,cell,'api') for _ in range(n)]
        try:
            # Each caller has selected the pending generation and parked while
            # walk 1 is still blocked. No scheduler-speed assumption is needed.
            for _ in range(n):signature_waits.get(timeout=5)
            assert calls==[1]
        finally:release.set()
        assert first.result(timeout=5)==(1,)
        if fail:
            for future in following:
                with pytest.raises(ValueError,match='controlled walk failure') as caught:future.result(timeout=5)
                assert caught.value is error
        else:assert [f.result(timeout=5) for f in following]==[(2,)]*n
    assert len(calls)==2 and not view._SIGNATURE_WALKS
    assert view.terminal_signature(store,cell,'api')==(3,)


@pytest.mark.parametrize('different',['cell_json','api','ledger','wal_alias'])
def test_signature_different_inputs_do_not_share(durable,monkeypatch,signature_waits,tmp_path,different):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    store,cell,_=durable
    entered=threading.Event();release=threading.Event();calls=[]
    def walk(*args):
        calls.append(args)
        if len(calls)==1:
            entered.set();assert release.wait(5)
        return (len(calls),)
    monkeypatch.setattr(view,'_terminal_signature_walk',walk)
    other_store,other_cell,api=store,dict(cell),'api'
    if different=='cell_json':other_cell['reason']='different snapshot'
    if different=='api':api='other-api'
    if different=='ledger':other_store=SimpleNamespace(path=tmp_path/'another-ledger')
    if different=='wal_alias':
        alias=tmp_path/'alias.sqlite3';alias.symlink_to(store.path)
        other_store=SimpleNamespace(path=alias)
        Path(str(alias)+'-wal').write_text('distinct WAL')
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(view.terminal_signature,store,cell,'api')
        assert entered.wait(5)
        try:assert pool.submit(view.terminal_signature,other_store,other_cell,api).result(timeout=5)==(2,)
        finally:release.set()
        first.result(timeout=5)
    assert len(calls)==2 and not view._SIGNATURE_WALKS


def test_signature_entire_tuple_equals_original(durable):
    store,cell,_=durable
    root=Path(cell['artifact_dir'])/'agent'
    for name in ('ws/versions/v0001/source','ws/executions/e000001','private/versions/v0001',
                 'private/help/v0001','private/public/a/b','private/executions/e000001/episode/replay_trim'):
        (root/name).mkdir(parents=True)
    (root/'private/executions/e000001/episode/replay_trim/segments.json').write_text('{}')
    source=store.path;Path(str(source)+'-wal').write_text('wal')
    stat=source.stat();ws=Path(str(source)+'-wal').stat();dirs=[]
    for top in (root/'ws/versions',root/'ws/executions',root/'private/versions',root/'private/help',root/'private/public'):
        dirs.append((str(top),top.stat().st_mtime_ns))
        for parent,names,_ in os.walk(top):
            for name in names:
                path=Path(parent)/name;dirs.append((str(path),path.stat().st_mtime_ns))
    trims=tuple((str(p),p.stat().st_mtime_ns) for p in sorted((root/'private/executions').glob('e*/*/replay_trim/segments.json')))
    expected=(str(source.resolve()),cell['experiment_id'],cell['key'],'api',stat.st_size,stat.st_mtime_ns,
              json.dumps(cell,sort_keys=True,default=str),tuple(sorted(dirs)),trims,
              (ws.st_size,ws.st_mtime_ns),view_cache.code_digest())
    assert view.terminal_signature(store,cell,'api')==expected


def test_signature_arrival_during_following_walk_requires_third(durable,monkeypatch,signature_waits):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    store,cell,_=durable
    entered=[threading.Event(),threading.Event()]
    release=[threading.Event(),threading.Event()];calls=[]
    def walk(*args):
        calls.append(1);number=len(calls)
        if number<=2:
            entered[number-1].set();assert release[number-1].wait(5)
        return (number,)
    monkeypatch.setattr(view,'_terminal_signature_walk',walk)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first=pool.submit(view.terminal_signature,store,cell,'api')
        try:
            assert entered[0].wait(5)
            second=pool.submit(view.terminal_signature,store,cell,'api')
            signature_waits.get(timeout=5);release[0].set()
            assert entered[1].wait(5)
            third=pool.submit(view.terminal_signature,store,cell,'api')
            signature_waits.get(timeout=5)
            assert not third.done() and len(calls)==2
        finally:
            for event in release:event.set()
        assert [f.result(timeout=5) for f in (first,second,third)]==[(1,),(2,),(3,)]
    assert not view._SIGNATURE_WALKS
