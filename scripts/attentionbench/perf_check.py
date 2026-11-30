#!/usr/bin/env python3
"""Read-only page budget gate. Cold workers are fresh processes; OS page cache may be warm.
No sockets, recovery workers or provider probes in in-process mode. SQLite is backed up
from mode=ro connections into temporary ledgers; display artifacts remain read-only.
"""
import argparse
from contextlib import ExitStack
import io
import json
import re
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from urllib.parse import urlencode

LOCAL = Path('/home/truares/Documents/Codex/2026-10-14/goal-attentionbench-robocasa365-dev-v2-home/outputs/daily-experiments')
LOCAL_STORE = Path('/home/truares/Documents/Codex/2026-10-06/docs-live-human-ui-validation-plan/work/mac-ui-debug-20261006-154731/attention.sqlite3')
LOCAL_CATALOG = Path('/home/truares/Documents/Codex/2026-10-12/new-chat-2/outputs/daily-v2-33/catalog.json')


def registry_paths(workspace):
    path=workspace/'paths.json'
    if not path.exists():return {}
    registry=json.loads(path.read_text())['paths']
    return {k:str(p if p.is_absolute() else workspace/p) for k,v in registry.items()
            for p in [Path(v).expanduser()]}


def backup(source, dest):
    """Prefer SQLite's consistent RO backup; fence any fallback file copy."""
    import shutil
    if source.resolve()==dest.resolve():raise ValueError('snapshot destination must differ from source')
    needed=sum(p.stat().st_size for p in (source,Path(str(source)+'-wal')) if p.exists())
    if shutil.disk_usage(dest.parent).free-needed < 20*1024**3:  # owner 11-23: preview-copy floor 130 -> 20 GiB
        raise RuntimeError('read-only ledger snapshot would breach the 20 GiB preview-copy floor')
    def stamp():
        result=[]
        for path in (source,Path(str(source)+'-wal')):
            try:
                st=path.stat();result.append((st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
            except FileNotFoundError:result.append(None)
        return result
    before=after=None
    for attempt in range(10):
        # Only our disposable destination can be removed, never the source.
        for suffix in ('','-wal','-shm','-journal'):Path(str(dest)+suffix).unlink(missing_ok=True)
        try:
            with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(dest) as dst:
                src.backup(dst)
            return
        except sqlite3.OperationalError:pass  # RO WAL may require unavailable source shm creation.
        before=stamp();shutil.copy2(source,dest)
        for suffix in ('-wal','-shm','-journal'):
            side=Path(str(source)+suffix);target=Path(str(dest)+suffix)
            if side.exists():shutil.copy2(side,target)
            else:target.unlink(missing_ok=True)
        after=stamp()
        if after==before:return
        time.sleep(.01*(attempt+1))
    raise RuntimeError(f'ledger changed while copying; no stable RO snapshot: {before} -> {after}')


def first_screen_scope(code_root, view):
    """(versions, tries) live.js's firstScreenScope reads before the first draw, or None when it reads everything (a run
    within FIRST_SCREEN_VERSIONS + FIRST_SCREEN_TRIES, or a release before 11-27 without the constants)."""
    source=(Path(code_root)/'benchmarks/attention_harness/ui/live.js').read_text()
    found=re.search(r'const FIRST_SCREEN_VERSIONS=(\d+),FIRST_SCREEN_TRIES=(\d+);',source)
    if not found:return None
    nv,nt=int(found[1]),int(found[2])
    compat=view.get('dev_v2_compat') or {};agent=view.get('agent') or {}
    executed={j['version'] for j in compat.get('jobs',[]) if j.get('kind')=='execute' and (j.get('receipt') or j.get('review_evidence') or {}).get('bundle')}
    versions=sorted(v['version'] for v in compat.get('versions',[]) if v['version'] in executed)[-nv:] if nv else []
    tries=sorted(t['number'] for t in agent.get('tries',[]))[-nt:] if nt else []
    if len(compat.get('versions',[]))+len(agent.get('tries',[]))<=nv+nt:return None
    return set(versions),set(tries)


def make_handler(args, tmp, stack):
    from benchmarks.attention_harness import ui_server as ui, daily_dev_v2 as daily, dev_loop, frame_cleanup, home_status
    from benchmarks.attention_harness.core.store import AttentionStore
    bridge = object.__new__(daily.DailyDevV2)
    bridge.root = Path(args.runs_root);bridge.profiles = ui.load_catalog(Path(args.catalog)) if args.catalog else [];bridge.workers = {};bridge.memory = None
    bridge.authorization = None;bridge.per_run_budget = True;bridge.sim_lock = None;bridge.run_slots = None
    import threading
    bridge.mutex = threading.Lock()
    original=daily.DevV2Store
    bridge.root=bridge.root.resolve()
    try:  # what DailyDevV2.__init__ does in a real server (the release under test may predate run_paths)
        from benchmarks.attention_harness import run_paths;run_paths.register_runs_root(bridge.root)
    except ImportError:pass
    requested=json.loads(args.batch) if args.batch else [args.request]
    # Paused-run controls and poll schedules can inspect other runs too. Map
    # every ledger up front, rather than copying lazily inside request timers.
    all_ledgers=any(u.startswith(('/api/','gateway:')) for u in requested)
    ids=set()
    for url in requested:
        parts=url.split('/')
        if len(parts)>4 and parts[1:4]==['api','dev-v2','experiments']:ids.add(parts[4])
    sources=sorted(bridge.root.glob('devexp-*/ledger.sqlite3')) if all_ledgers else [bridge.root/eid/'ledger.sqlite3' for eid in ids]
    paths={}
    # Snapshot setup is deliberately OUTSIDE all request timers. Constructors
    # and SELECTs still run on every request exactly as the release implements them.
    for index,source in enumerate(sources):
        target=tmp/(f'run-{index}.sqlite3');backup(source,target);paths[source]=target
    def copied(path,*a,**kw):
        source=Path(path);result=original(paths[source],*a,**kw);result.view_source_path=source;return result
    def readonly(path):
        source=Path(path);result=original.open_readonly(paths[source]);result.view_source_path=source;return result
    copied.open_readonly=readonly
    stack.enter_context(patch.object(daily,'DevV2Store',copied))
    # NoticeReader opens RO ledgers directly instead of going through the bridge.
    # Redirect those URIs to the very same snapshots without replacing its logic.
    uris={}
    for source,target in paths.items():
        uris[source.as_uri()]=target.as_uri();uris['file:'+str(source)]='file:'+str(target)
        uris[str(source)]=str(target)
    connect=sqlite3.connect
    def snapshot_connect(database,*a,**kw):
        path,separator,query=str(database).partition('?')
        return connect(uris.get(path,path)+(separator+query if separator else ''),*a,**kw)
    stack.enter_context(patch.object(sqlite3,'connect',snapshot_connect))
    store = AttentionStore(tmp/'empty-attention.sqlite3')
    if args.store:
        target = tmp/'attention.sqlite3';backup(Path(args.store), target);store = AttentionStore(target)
    # Server startup normally reconciles/spawns workers. Those are not GET work and
    # must never run against real artifacts during a performance check.
    for module, name in [(ui,'recover_lost_runs'),(dev_loop,'recover_sessions'),(dev_loop,'spawn_worker'),(frame_cleanup,'startup_sweep')]:
        stack.enter_context(patch.object(module, name, lambda *a, **k: None))
    stack.enter_context(patch.object(home_status.ProviderProbe, '_run', lambda self: None))
    from benchmarks.attention_harness import notices
    stack.enter_context(patch.object(notices,'parcc_probe',lambda:False))
    stack.enter_context(patch.object(ui, 'ThreadingHTTPServer', lambda addr, handler: SimpleNamespace(RequestHandlerClass=handler)))
    server = ui.create_server(store=store, dev_v2_bridge=bridge, run_catalog=Path(args.catalog) if args.catalog else None)
    def call(url):
        result={}
        handler=object.__new__(server.RequestHandlerClass)
        handler.server=server;handler.command='GET';handler.client_address=('127.0.0.1',0)
        handler.requestline='GET / HTTP/1.1';handler.request_version='HTTP/1.1'
        def send(body,content_type,status=200,*a,**kw):result.update(body=body,status=int(status))
        handler._send=send
        url,_,range_header=url.partition(' #Range: ')
        handler.headers={'Range':range_header} if range_header else {}
        if url.startswith('/login'):
            from remote_gateway.server import Handler as GatewayHandler
            login=object.__new__(GatewayHandler);login.path=url;login.command='GET';login.send_bytes=send
            # 11-25: the login page reads the Google sign-in settings; a stand-in gateway with Google off (no client file).
            login.server=SimpleNamespace(gateway=SimpleNamespace(config=SimpleNamespace(google_email_suffixes=('upenn.edu',)),google=lambda:None))
            login.route()  # Real gateway login route; GET needs no registry or upstream.
        elif url=='gateway:/api/lobby':
            from remote_gateway.server import Gateway
            from remote_gateway.config import Config
            if not hasattr(call,'gateway'):
                call.gateway=Gateway(Config(state_dir=tmp/'gateway',upstream='http://127.0.0.1:1',ui_dir=ui.UI_DIR),secret=b'p'*48)
                def upstream(owner,method,target,value=None):
                    if method!='GET':raise RuntimeError('performance checks are read-only')
                    raw,status=call(target);return status,json.loads(raw)
                call.gateway.upstream.json=upstream
            raw=json.dumps(call.gateway.board(None),ensure_ascii=False).encode();send(raw,'application/json')
        else:
            handler.path=url;handler.do_GET()
        return result['body'],result['status']
    call.bridge=bridge
    return call


def counters(stack):
    """Count completed raw-file reads and expanded logical-file reads, not SQLite page I/O."""
    from benchmarks.attention_harness import run_storage as rs, dev_agent_workspace as ws
    import stat
    import threading
    from collections.abc import MutableMapping
    class Counts(MutableMapping):
        def __init__(self):self.local=threading.local()
        def data(self):
            if not hasattr(self.local,'value'):self.local.value=dict(decompress=0,derive=0,whole_file_reads=0,metadata_decompress=0,metadata_derive=0)
            return self.local.value
        def __getitem__(self,key):return self.data()[key]
        def __setitem__(self,key,value):self.data()[key]=value
        def __delitem__(self,key):del self.data()[key]
        def __iter__(self):return iter(self.data())
        def __len__(self):return len(self.data())
    counts=Counts();metadata=threading.local()
    for name,key in [('_decompress','decompress'),('_derive','derive')]:
        original=getattr(rs,name)
        def wrapped(*a,_fn=original,_key=key,**kw):
            counts[_key]+=1;counts['whole_file_reads']+=1
            if getattr(metadata,'value',False):counts['metadata_'+_key]+=1
            return _fn(*a,**kw)
        stack.enter_context(patch.object(rs,name,wrapped))
    original_open=Path.open
    class Meter:
        def __init__(self,file):
            self.file=file;self.counted=False;self.from_start=True;self.bytes_read=0
            self.size=os.fstat(file.fileno()).st_size
        def __getattr__(self,name):return getattr(self.file,name)
        def __enter__(self):self.file.__enter__();return self
        def __exit__(self,*a):return self.file.__exit__(*a)
        def mark(self,eof=False):
            if not self.counted and self.from_start and (eof or self.bytes_read>=self.size):
                counts['whole_file_reads']+=1;self.counted=True
        def read(self,*a):
            result=self.file.read(*a)
            if isinstance(result,bytes):self.bytes_read+=len(result)
            self.mark(not a or a[0] is None or a[0]<0);return result
        def readline(self,*a):
            result=self.file.readline(*a)
            if isinstance(result,bytes):self.bytes_read+=len(result)
            self.mark(not result);return result
        def seek(self,*a):
            result=self.file.seek(*a);self.from_start=result==0;self.bytes_read=0;return result
        def __iter__(self):return self
        def __next__(self):
            try:return next(self.file)
            except StopIteration:self.mark(True);raise
    def opened(path,mode='r',*a,**kw):
        file=original_open(path,mode,*a,**kw)
        return Meter(file) if 'r' in mode and '+' not in mode else file
    stack.enter_context(patch.object(Path,'open',opened))
    # These verified readers always consume the complete file. Count at their
    # boundaries, without adding fstat/lseek syscalls to every 64 KiB chunk.
    # Older releases (BEFORE measurements) may lack a newer helper; count what exists.
    for name in ('_read_raw_beneath','_digest_raw_beneath'):
        if not hasattr(ws,name):continue
        original=getattr(ws,name)
        def whole_read(*a,_fn=original,**kw):
            value=_fn(*a,**kw);counts['whole_file_reads']+=1;return value
        stack.enter_context(patch.object(ws,name,whole_read))
    for module,name in [(ws,'stat_beneath'),(rs,'logical_size'),(rs,'stat_compacted_beneath')]:
        if not hasattr(module,name):continue
        original=getattr(module,name)
        def stat_beneath(*a,_fn=original,**kw):
            previous=getattr(metadata,'value',False);metadata.value=True
            try:return _fn(*a,**kw)
            finally:metadata.value=previous
        stack.enter_context(patch.object(module,name,stat_beneath))
    return counts


def worker(args):
    sys.path.insert(0,str(Path(args.code_root).resolve()))
    with tempfile.TemporaryDirectory(prefix='ab-perf-') as directory, ExitStack() as stack:
        tmp=Path(directory)
        os.environ['ATTENTIONBENCH_VIEW_CACHE']=args.cache_dir or str(tmp/'view-cache')
        counts=counters(stack)
        call=make_handler(args,tmp,stack)
        signature=None
        if args.signature:
            from benchmarks.attention_harness import dev_agent_view as v
            if hasattr(v,'terminal_signature'):
                parts=args.request.split('/');eid,key=parts[4],parts[6]
                s=call.bridge.store(eid,read_only=True);cell=s.cell(key)
                start=time.perf_counter();v.terminal_signature(s,cell,'/api/dev-v2');cold=time.perf_counter()-start
                start=time.perf_counter()
                for _ in range(10):v.terminal_signature(s,cell,'/api/dev-v2')
                signature=dict(cold_seconds=cold,warm_seconds=(time.perf_counter()-start)/10)
        urls=json.loads(args.batch) if args.batch else [args.request]
        rows=[dict(request=url,run=args.run_id or '-') for url in urls]
        from concurrent.futures import ThreadPoolExecutor
        import hashlib
        elapsed={};cpu_elapsed={}
        client=Path(args.code_root)/'benchmarks/attention_harness/ui/live.js'
        source=client.read_text()
        parallel_experiment='const experimentPending=fetch(' in source
        blocks_orchestrator='await refreshOrchestrator();' in source or 'await orchestratorPending;' in source
        def fetch(url):
            if not args.url:return call(url)
            target=url.split(' #Range: ')[0].removeprefix('gateway:')
            headers={'Range':url.split(' #Range: ')[1]} if ' #Range: ' in url else {}
            try:
                with urlopen(Request(args.url.rstrip('/')+target,headers=headers),timeout=120) as r:return r.read(),r.status
            except HTTPError as error:return error.read(),error.code
        def request(index,label):
            url=urls[index]
            for k in counts:counts[k]=0
            cpu=time.process_time();start=time.perf_counter()
            raw,status=fetch(url)
            rows[index][label]=dict(seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu,
                bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),status=status,
                **(dict(counts) if not args.url else {k:None for k in counts}))
            if args.discover:rows[index]['value']=json.loads(raw)
        if args.prime:
            # 11-29 (deploy speed): cache preparation only. One process snapshots the ledgers once and requests every
            # URL in order (cold, then warm), instead of one fresh process (and one copy of every ledger) per URL.
            # Not a measurement: these rows feed no budget.
            for index,url in enumerate(urls):
                parts=url.split('/');rows[index]['run']=parts[4] if len(parts)>4 and parts[1:4]==['api','dev-v2','experiments'] else '-'
                request(index,'cold');request(index,'warm')
            print(json.dumps(rows));return 0
        for label in ('cold','warm'):
            start=time.perf_counter();cpu=time.process_time()
            if not args.batch:request(0,label)
            else:
                # Reproduce the dependencies in live.js rather than serially
                # adding independent HTTP requests. Every call gets a fresh
                # Handler object; the server's closures/caches are shared.
                with ThreadPoolExecutor(max_workers=12) as pool:
                    def parallel(indices):
                        for future in [pool.submit(request,i,label) for i in indices]:future.result()
                    html=[i for i,u in enumerate(urls) if u=='/ui/'];parallel(html)
                    assets=[i for i,u in enumerate(urls) if u.startswith('/ui/') and i not in html];parallel(assets)
                    global_api=[i for i,u in enumerate(urls) if u.startswith('/api/') and '/experiments/' not in u]
                    orch=[i for i in global_api if '/orchestrator/' in urls[i]]
                    if blocks_orchestrator:
                        parallel(orch);global_api=[i for i in global_api if i not in orch]
                    parallel(global_api)
                    run_api=[i for i,u in enumerate(urls) if '/experiments/' in u and '/agent/files/' not in u and '/live' not in u]
                    if parallel_experiment:parallel(run_api)
                    else:
                        for i in sorted(run_api,key=lambda i:not urls[i].endswith('/view')):request(i,label)
                    evidence=[i for i,u in enumerate(urls) if '/agent/files/' in u]
                    import re
                    formal={}
                    for i in evidence:
                        match=re.search(r'/compat/(v\d+)/([^/]+)$',urls[i])
                        if match:formal.setdefault(match[1],{})[match[2]]=i
                    def packet(group):
                        early=pool.submit(request,group['trace.json'],label) if 'trace.json' in group else None
                        if 'bundle.json' in group:request(group['bundle.json'],label)
                        if 'camera_views.json' in group:request(group['camera_views.json'],label)
                        if early:early.result()
                    with ThreadPoolExecutor(max_workers=6) as lanes:
                        for f in [lanes.submit(packet,g) for g in formal.values()]:f.result()
                    formal_ids={i for group in formal.values() for i in group.values()}
                    packets=[i for i in evidence if i not in formal_ids and ' #Range: ' not in urls[i] and '/replays/' not in urls[i]]
                    parallel(packets)
                    parallel([g['frames.json'] for g in formal.values() if 'frames.json' in g])
                    parallel([i for i,u in enumerate(urls) if u.split('?')[0].endswith('/live')])
                    parallel([i for i,u in enumerate(urls) if '/live/frame' in u])
                    parallel([i for i in evidence if ' #Range: ' in urls[i] or '/replays/' in urls[i]])
                    parallel([i for i,row in enumerate(rows) if label not in row])
            elapsed[label]=time.perf_counter()-start;cpu_elapsed[label]=time.process_time()-cpu
        if args.poll:
            schedule=json.loads(args.poll);started=time.monotonic();cpu=time.process_time();due={url:started for url in schedule};calls=0
            server_before=server_cpu(args.server_pid) if args.url and args.server_pid else None
            while time.monotonic()-started<args.poll_seconds:
                now=time.monotonic()
                for url,interval in schedule.items():
                    if now>=due[url]:
                        if url.endswith(' #bound-frame'):
                            state_url=url.removesuffix(' #bound-frame');raw,status=fetch(state_url);calls+=1
                            meta=json.loads(raw)
                            fields={'episode':'episode_id','version':'version','seq':'sequence','sha':'frame_sha256'}
                            if meta.get('state') in ('live','stale') and all(meta.get(f) is not None for f in fields.values()):
                                fetch(state_url+'/frame?'+urlencode({p:meta[f] for p,f in fields.items()}));calls+=1
                        else:fetch(url);calls+=1
                        due[url]=max(due[url]+interval,time.monotonic())
                time.sleep(.01)
            duration=time.monotonic()-started
            cpu_used=None if args.url else time.process_time()-cpu
            if server_before is not None:
                after=server_cpu(args.server_pid)
                if after[0]!=server_before[0]:raise RuntimeError('server PID changed during CPU measurement')
                cpu_used=after[1]-server_before[1]
            rows[0]['poll']=dict(seconds=duration,cpu_seconds=cpu_used,calls=calls,
                cpu_percent=None if cpu_used is None else 100*cpu_used/duration,
                source='same-host /proc server PID' if server_before else 'unavailable: --url needs --server-pid' if args.url else 'in-process server handler CPU')
        if args.signature:rows[0]['signature']=signature
        print(json.dumps(dict(rows=rows,elapsed=elapsed,cpu_seconds=cpu_elapsed,client_graph=dict(parallel_experiment=parallel_experiment,blocks_orchestrator=blocks_orchestrator,formal_lanes=6)) if args.batch else rows[0]))


_INVENTORY={}
def inventory(ledger):
    """(size, cells) of one run, read once per check: largest() is called up to three times per gate and each call
    used to copy every ledger and walk every run directory again (~10 s for 200 GB, 11-29)."""
    if ledger not in _INVENTORY:
        with tempfile.TemporaryDirectory(prefix='ab-perf-inventory-') as directory:
            copy=Path(directory)/'ledger.sqlite3';backup(ledger,copy)
            with sqlite3.connect(copy) as db:
                cells=[json.loads(p) for p, in db.execute('SELECT payload FROM v2_cells')]
        size=sum(p.stat().st_size for p in ledger.parent.rglob('*') if p.is_file() and not p.is_symlink())
        _INVENTORY[ledger]=(size,cells)
    return _INVENTORY[ledger]


def largest(root,n,finished_only=False,exclude=()):
    rows=[]
    for ledger in sorted(root.glob('devexp-*/ledger.sqlite3')):
        if not (ledger.parent/'authorization.json').is_file() or ledger.parent.name in exclude:continue
        size,cells=inventory(ledger)
        for cell in cells:
            rows.append((size,ledger.parent.name,cell))
    terminal={'completed','failed','cancelled','needs_review','stopped','condition_invalid','budget_exhausted','not_started'}
    def pick(candidates):
        selected=[];ids=set()
        for row in sorted(candidates,reverse=True,key=lambda r:r[0]):
            if row[1] not in ids and len(ids)>=n:continue
            selected.append(row);ids.add(row[1])
        return selected
    finished=pick(r for r in rows if r[2]['state'] in terminal)
    live=[] if finished_only else pick(r for r in rows if r[2]['state']=='running')
    paused=[] if finished_only else pick(r for r in rows if r[2]['state']=='planned' and r[2].get('reason')=='operator_paused')
    return finished+live+paused


def same_old_failure(candidate,baseline):
    """Skip only when both releases fail this request with one and the same non-200 status, cold and warm."""
    statuses={candidate['cold']['status'],candidate['warm']['status'],baseline['cold']['status'],baseline['warm']['status']}
    return len(statuses)==1 and 200 not in statuses


def server_cpu(pid):
    fields=Path(f'/proc/{int(pid)}/stat').read_text().rsplit(') ',1)[1].split()
    return fields[19],(int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK')


def budget_violations(rows,totals,polling,*,network=False):
    if not rows or not totals:return ['no complete page measurements']
    errors=[p['run']+' server poll CPU unmeasured' if p['cpu_percent'] is None else p['run']+' poll CPU >50%' for p in polling if p['cpu_percent'] is None or p['cpu_percent']>50]
    for row in rows:
        url=row['request'];cold,warm=row['cold'],row['warm']
        if url=='/api/runs' and max(cold['seconds'],warm['seconds'])>1:errors.append('run list >1s')
        if not network and any(sample.get('metadata_decompress') or sample.get('metadata_derive') for sample in (cold,warm)):
            errors.append(url+' expanded metadata')
        if url.endswith('/view') and cold['seconds']>2:errors.append(row['run']+' view >2s')
        for label,sample in [('cold',cold),('warm',warm)]:
            if sample['status']>=400 and not (url=='/api/orchestrator/snapshot' and sample['status']==503):
                errors.append(url+' '+label+' HTTP '+str(sample['status']))
    for total in totals:
        if total['cold']>3 or total['warm']>1:
            errors.append(f"{total['run']} first screen cold {total['cold']:.3f}s / warm {total['warm']:.3f}s exceeds 3s / 1s")
    return errors


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--code-root',required=True)
    p.add_argument('--baseline-code-root',help='live release: a cell it cannot render either is recorded and skipped, not a refusal')
    p.add_argument('--runs-root');p.add_argument('--store');p.add_argument('--catalog')
    p.add_argument('--include-run',action='append',default=[])
    p.add_argument('-n',type=int,default=3);p.add_argument('--finished-only',action='store_true');p.add_argument('--url')
    p.add_argument('--cache-dir',help='outside runs; default temporary empty cache per worker')
    p.add_argument('--json',action='store_true');p.add_argument('--output',type=Path)
    p.add_argument('--signature',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--poll',help=argparse.SUPPRESS)
    p.add_argument('--poll-seconds',type=float,default=9)
    p.add_argument('--server-pid',type=int,help='same-host server PID for --url polling CPU; otherwise CPU is unknown')
    p.add_argument('--batch',help=argparse.SUPPRESS)
    p.add_argument('--prepare-cache',action='store_true',help='materialize terminal projections before restart measurement; report fill separately')
    p.add_argument('--request',help=argparse.SUPPRESS);p.add_argument('--run-id',help=argparse.SUPPRESS)
    p.add_argument('--discover',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--prime',action='store_true',help=argparse.SUPPRESS)
    args=p.parse_args()
    ws=Path(os.environ.get('ATTENTIONBENCH_WORKSPACE',Path.home()/'ab-remote-20261107')).expanduser().resolve()
    registry=registry_paths(ws)
    # Explicit candidate data paths must still use the installed UI catalog.
    args.catalog=args.catalog or registry.get('ui.run_catalog')
    if not args.runs_root:
        if (ws/'paths.json').exists():
            # Installed layout is selected by ATTENTIONBENCH_WORKSPACE; data is a sibling of the workspace.
            data=Path.home()/'ab-campus-data/harness'
            args.runs_root=registry.get('ui.dev_v2_root',str(data/'runs'))
            args.store=args.store or registry.get('ui.store',str(data/'attention.sqlite3'))
            args.catalog=args.catalog or registry.get('ui.run_catalog')
        else:
            args.runs_root=str(LOCAL);args.store=args.store or str(LOCAL_STORE);args.catalog=args.catalog or str(LOCAL_CATALOG)
    # A long URL list (cache preparation: every finished cell) comes as @file; it would not fit in argv.
    if args.batch and args.batch.startswith('@'):args.batch=Path(args.batch[1:]).read_text()
    if args.request or args.batch:return worker(args)
    root=Path(args.runs_root).resolve()
    if root==LOCAL and 'ATTENTIONBENCH_WORKSPACE' not in os.environ:
        os.environ['ATTENTIONBENCH_WORKSPACE']='/home/truares/桌面/AttentionBench-Workspace'
    for path in (args.cache_dir,args.output):
        if path and Path(path).resolve().is_relative_to(root):
            relative=Path(path).resolve().relative_to(root)
            if relative.parts and relative.parts[0].startswith('devexp-'):p.error('outputs/cache must be outside run directories')
    skipped=[]
    def choose():
        # Runs the live release cannot render either are left out; the next largest takes their place.
        gone={s['run'] for s in skipped}
        picked=largest(root,args.n,args.finished_only,exclude=gone)
        for eid in args.include_run:
            if eid in gone:continue
            with tempfile.TemporaryDirectory(prefix='ab-perf-inventory-') as directory:
                target=Path(directory)/'ledger.sqlite3';backup(root/eid/'ledger.sqlite3',target)
                with sqlite3.connect(target) as db:cells=[json.loads(p) for p, in db.execute('SELECT payload FROM v2_cells')]
            size=sum(p.stat().st_size for p in (root/eid).rglob('*') if p.is_file() and not p.is_symlink())
            for cell in cells:
                if not any(r[2]['key']==cell['key'] for r in picked):picked.append((size,eid,cell))
        return picked
    picked=choose()
    if not picked:p.error('no eligible runs: refusing an empty performance gate')
    # Capture the shared UI ledger once; all cold workers see the same data,
    # and no route measurement races its mutable journal sidecars.
    import atexit
    shared_snapshot=tempfile.TemporaryDirectory(prefix='ab-perf-shared-store-')
    atexit.register(shared_snapshot.cleanup)
    original_store=args.store
    if args.store:
        target=Path(shared_snapshot.name)/'attention.sqlite3';backup(Path(args.store),target);args.store=str(target)
    base=[sys.executable,'-B',str(Path(__file__).resolve()),'--code-root',args.code_root,'--runs-root',str(root)]
    for key in ('store','catalog','url','cache_dir','server_pid'):
        if getattr(args,key):base+=['--'+key.replace('_','-'),str(getattr(args,key))]
    rows=[];fills=[];signatures=[];warmed=[]
    def old_failure(url,run,row,value):
        """True only when the live release returns the same non-200 status for this exact request:
        a pre-existing data problem, recorded in the report, not a regression of the candidate."""
        if not args.baseline_code_root or row['cold']['status']==200:return False
        old=[sys.executable,'-B',str(Path(__file__).resolve()),'--code-root',args.baseline_code_root,'--runs-root',str(root)]
        for key in ('store','catalog'):
            if getattr(args,key):old+=['--'+key,str(getattr(args,key))]
        done=subprocess.run(old+['--request',url,'--run-id',run,'--discover'],capture_output=True,text=True)
        if done.returncode:return False
        before=json.loads(done.stdout)
        if not same_old_failure(row,before):return False
        text=lambda v:(v.get('error') if isinstance(v,dict) else None) or ''
        skipped.append(dict(run=run,request=url,status=row['cold']['status'],baseline_status=before['cold']['status'],
            baseline_code_root=args.baseline_code_root,error=str(text(value))[:500],baseline_error=str(text(before.get('value')))[:500]))
        print(f'{url}: skipped, live release also returns HTTP {before["cold"]["status"]}',file=sys.stderr,flush=True)
        return True
    def first_screen_names(view):
        """The finished cell's files the page reads before its first draw (also warmed for every finished cell, 11-28)."""
        compat=view.get('dev_v2_compat',{})
        names=set()
        executed={j['version'] for j in compat.get('jobs',[]) if j.get('kind')=='execute' and (j.get('receipt') or j.get('review_evidence') or {}).get('bundle')}
        scope=first_screen_scope(args.code_root,view)  # 11-27: what live.js reads before its first draw (None: all)
        in_scope=lambda version:scope is None or version in scope[0]
        for v in compat.get('versions',[]):
            if not in_scope(v['version']):continue
            for key in ('frames',*(['bundle','trace'] if v['version'] in executed else [])):
                ref=v.get(key)
                if ref and ref['uri'].startswith('agent-view/'):names.add(ref['uri'][11:])
            if v.get('execution_id') and v['version'] in executed:names.add('compat/'+v['version_id']+'/camera_views.json')
            h=v.get('help_content') or {}
            if h and not h.get('rejected') and h.get('provider')!='cache' and h.get('content') and v.get('model_input'):
                ref=v['model_input']
                if ref['uri'].startswith('agent-view/'):names.add(ref['uri'][11:])
        for row in view.get('agent',{}).get('tries',[]):
            if scope is not None and row.get('number') not in scope[1]:continue
            if not row.get('submitted') and row.get('video') and row.get('execution_id'):names.add('compat/'+row['execution_id']+'/replay.json')
        for vid,group in view.get('agent',{}).get('scenes',{}).items():
            if scope is not None and not in_scope(int(str(vid)[1:])):continue
            for row in group:
                if row.get('video') and row.get('execution_id'):names.add('compat/'+row['execution_id']+'/replay.json')
        return names
    def measure(url,run='-',discover=False):
        done=subprocess.run(base+['--request',url,'--run-id',run]+(['--discover'] if discover else []),capture_output=True,text=True)
        if done.returncode:raise RuntimeError(f'{url}: worker failed\n{done.stderr[-4000:]}')
        row=json.loads(done.stdout);value=row.pop('value',None);rows.append(row)
        print(f"{url}: {row['cold']['seconds']:.3f}/{row['warm']['seconds']:.3f}s",file=sys.stderr,flush=True)
        return value
    for url in ['/login','/login?mode=admin','gateway:/api/lobby','/ui/','/ui/live.js','/ui/lite_model.js','/ui/lobby.js','/ui/chat02.js','/ui/human_reply.js','/ui/notices.js','/ui/shell.js','/ui/shell.css','/ui/home.html','/ui/home.js','/ui/home.css','/api/orchestrator/snapshot','/api/run-options','/api/runs','/api/home/status','/api/notices']:
        measure(url)
    polling=[]
    home=measure('/api/home/status?refresh=1',discover=True)
    if home.get('scenes'):
        first=home['scenes'][0];measure('/api/home/scene?run='+first['experiment_id']+'&view='+first['view'])
    measure('/api/dev-v2/automatic-checks')
    if args.prepare_cache:
        if not args.cache_dir:p.error('--prepare-cache requires --cache-dir outside run dirs')
        # Prepare every accessible finished cell, so a deploy does not move the
        # cold miss to the fourth-largest run. Measurement is a NEW process.
        prime=largest(root,10**9,True);warm=[]
        # 11-29 (deploy speed): all views in ONE worker, then all first-screen files in ONE worker. Before, each of
        # ~140 cells and ~140 file groups had its own process, and every process first copied all ~155 run ledgers
        # (~2 s each), which was most of a 12-minute gate. Same requests, same refusal rules.
        cells=[(eid,cell) for _,eid,cell in reversed(prime) if cell.get('dev_mode')=='agent' and not any(s['run']==eid for s in skipped)]
        def prime_worker(urls,parts=4):
            # Four workers, each with its own ledger snapshot (~2 s) and a quarter of the URLs, results in input order.
            if not urls:return []
            if parts>1 and len(urls)>parts:
                size=-(-len(urls)//parts)
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(parts) as pool:
                    return [row for chunk in pool.map(lambda c:prime_worker(c,1),[urls[i:i+size] for i in range(0,len(urls),size)]) for row in chunk]
            with tempfile.NamedTemporaryFile('w',prefix='ab-perf-prime-',suffix='.json',delete=False) as handle:json.dump(urls,handle)
            try:done=subprocess.run(base+['--prime','--discover','--batch','@'+handle.name],capture_output=True,text=True)
            finally:Path(handle.name).unlink(missing_ok=True)
            if done.returncode:raise RuntimeError(f'cache preparation worker failed\n{done.stderr[-4000:]}')
            return json.loads(done.stdout)
        views=prime_worker([f'/api/dev-v2/experiments/{eid}/cells/{cell["key"]}/view' for eid,cell in cells])
        for (eid,cell),row in zip(cells,views):
            value=row.pop('value',None)
            print(f"{row['request']}: {row['cold']['seconds']:.3f}/{row['warm']['seconds']:.3f}s (cache)",file=sys.stderr,flush=True)
            if row['cold']['status']!=200:
                if old_failure(row['request'],eid,row,value):continue
                raise RuntimeError('cache preparation failed: '+row['request'])
            fills.append(dict(run=eid,cell=cell['key'],seconds=row['cold']['seconds']))
            # 11-28: also the files its first screen reads (disk-cached for finished cells, daily_dev_v2._terminal_compat),
            # so after a deploy no finished run's first screen rebuilds them from its run files.
            names=first_screen_names(value or {})
            if names:warm.append((eid,[f'/api/dev-v2/experiments/{eid}/cells/{cell["key"]}/agent/files/'+n for n in sorted(names)]))
        files=prime_worker([u for _,urls in warm for u in urls])
        status={row['request']:row['cold']['status'] for row in files}
        for eid,urls in warm:
            bad=[u for u in urls if status.get(u)!=200]
            warmed.append(dict(run=eid,files=len(urls),ok=True,error=None,**({'not_200':len(bad)} if bad else {})))
    if skipped:picked=choose()
    if not picked:p.error('no eligible runs: refusing an empty performance gate')
    index=0
    while index<len(picked):
        size,eid,cell=picked[index];index+=1
        if any(s['run']==eid for s in skipped):continue
        prefix=f'/api/dev-v2/experiments/{eid}'
        measure(prefix,eid)
        view_url=prefix+'/cells/'+cell['key']+'/view'
        view=measure(view_url,eid,True)
        if rows[-1]['cold']['status']!=200 and old_failure(view_url,eid,rows[-1],view):
            rows[:]=[r for r in rows if r['run']!=eid]
            signatures[:]=[s for s in signatures if s['run']!=eid]
            done_ids={r[1] for r in picked[:index]}
            picked=picked[:index]+[r for r in choose() if r[1] not in done_ids]
            continue
        measure('/api/notices?exp='+eid,eid)
        rows[-1]['poll_only']=True
        done=subprocess.run(base+['--request',view_url,'--signature'],capture_output=True,text=True)
        if done.returncode:raise RuntimeError(done.stderr[-4000:])
        signatures.append(dict(run=eid,measurement=json.loads(done.stdout).get('signature')))
        files=prefix+'/cells/'+cell['key']+'/agent/files/'
        # Exact public evidence consumed by agentWorkspaceSnapshot: formal packets,
        # frame manifests, and try/extra-scene replay packets. Downloads are excluded.
        compat=view.get('dev_v2_compat',{})
        names=first_screen_names(view)
        for name in sorted(names):measure(files+name,eid)
        # The default selected attempt requests its recording with a browser-style
        # open-ended Range. Transfer the entire response (conservative vs browser abort).
        for version in reversed(compat.get('versions',[])):
            replay=(version.get('replays') or {}).get('advisor_replay.mp4')
            if replay:
                measure(files+replay['uri'][11:]+' #Range: bytes=0-',eid)
                break
        if cell['state'] not in {'completed','failed','cancelled','needs_review','stopped','condition_invalid','budget_exhausted','not_started'}:
            live_url=prefix+'/cells/'+cell['key']+'/live'
            schedule={'/api/runs':3,prefix:3,view_url:3,'/api/notices?exp='+eid:10}
            # agentWorkspaceSnapshot installs a camera only for an active try.
            if cell.get('dev_mode')!='agent' or view.get('agent',{}).get('executing'):
                meta=measure(live_url,eid,True)
                fields={'episode':'episode_id','version':'version','seq':'sequence','sha':'frame_sha256'}
                if meta.get('state') in ('live','stale') and all(meta.get(f) is not None for f in fields.values()):
                    measure(live_url+'/frame?'+urlencode({p:meta[f] for p,f in fields.items()}),eid)
                schedule.update({live_url:1,live_url+' #bound-frame':.2})
            done=subprocess.run(base+['--request',view_url,'--poll',json.dumps(schedule),'--poll-seconds',str(args.poll_seconds)],capture_output=True,text=True)
            if done.returncode:raise RuntimeError(done.stderr[-4000:])
            polling.append(dict(run=eid,**json.loads(done.stdout)['poll']))
    # Execute the frontend request dependency graph in one fresh server process.
    global_rows=[r for r in rows if r['run']=='-' and not r['request'].startswith(('/login','gateway:','/api/home/')) and r['request'] not in {'/ui/home.html','/ui/home.js','/ui/home.css','/api/home/status'}]
    totals=[]
    picked=[r for r in picked if not any(s['run']==r[1] for s in skipped)]
    if not picked:p.error('no eligible runs: every candidate run is also broken on the live release')
    for size,eid,cell in picked:
        group=global_rows+[r for r in rows if r['run']==eid and not r.get('poll_only')]
        done=subprocess.run(base+['--batch',json.dumps([r['request'] for r in group]),'--run-id',eid],capture_output=True,text=True)
        if done.returncode:raise RuntimeError(done.stderr[-4000:])
        batch=json.loads(done.stdout)
        total=dict(run=eid,disk_bytes=size,**batch['elapsed'],cpu_seconds=batch['cpu_seconds'],client_graph=batch['client_graph'])
        total['batch_rows']=batch['rows']
        totals.append(total)
    violations=budget_violations(rows,totals,polling,network=bool(args.url))
    payload=dict(source_store=original_store,cold_definition='first observed request; running-server caches cannot be reset' if args.url else 'fresh process and empty in-process caches',page_cache='may be warm',provider_probes='running server unchanged' if args.url else 'paid/provider and network health probes disabled; local quota reads real',polling=polling,signatures=signatures,cache_fills=fills,cache_warmed=warmed,skipped_old_failures=skipped,rows=rows,totals=totals,violations=violations)
    if args.output:args.output.write_text(json.dumps(payload,indent=2)+'\n')
    if args.json:print(json.dumps(payload))
    else:
        print('request | run | cold s | warm s | bytes | reads cold/warm | decompress cold/warm | derive cold/warm | metadata expansions cold/warm')
        for r in rows:
            c,w=r['cold'],r['warm'];print(f"{r['request']} | {r['run']} | {c['seconds']:.4f} | {w['seconds']:.4f} | {c['bytes']} | {c['whole_file_reads']}/{w['whole_file_reads']} | {c['decompress']}/{w['decompress']} | {c['derive']}/{w['derive']} | {None if args.url else c['metadata_decompress']+c['metadata_derive']}/{None if args.url else w['metadata_decompress']+w['metadata_derive']}")
        for t in totals:print('TOTAL',json.dumps({k:v for k,v in t.items() if k!='batch_rows'}))
        for v in violations:print('FAIL',v)
    return bool(violations)

if __name__=='__main__':sys.exit(main())
