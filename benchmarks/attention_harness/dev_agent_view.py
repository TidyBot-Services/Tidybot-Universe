"""Read-only operator projection. Never used by Dev/Eval or as a file browser."""
import copy
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import quote
from .dev_agent_workspace import read_beneath, stat_beneath, shared_name
from .dev_agent_ledger import LIMITS
from .frame_cleanup import was_cleaned, CleanedFrame, CLEANED, receipt_for, cleaned_files

# Preserve error wording except host paths/credentials. Relative evidence names stay readable.
HOST_PATH = re.compile(r'(?<![\w:])/(?:[^\s\"\'<>:,;\]\[()]+)|[A-Za-z]:\\[^\s\"\']+')
SECRET = re.compile(r'(?i)(Bearer\s+|(?:api[_-]?key|token|password|secret)\s*[=:]\s*)[^\s,;]+')
DROP = {'uri','artifact_dir','manifest','ledger_path','owner','runtime_root','planner_deployment',
        'identity_lock','codex_identity','source_root','authorization'}


def clean(value):
    if isinstance(value,str):
        # Most strings are labels, hashes or numbers. These predicates are necessary
        # conditions for the unchanged patterns, so their output is exactly the same.
        text=HOST_PATH.sub('[host path]',value) if '/' in value or '\\' in value else value
        return SECRET.sub(lambda m:m[1]+'[redacted]',text) if '=' in text or ':' in text or 'bearer' in text.lower() else text
    if isinstance(value,list):return [clean(v) for v in value]
    if isinstance(value,dict):
        result={k:clean(v) for k,v in value.items() if k not in DROP}
        if 'agent_provider' in value and 'model_source' in result:
            from .dev_agent_config import display_source
            result['model_source']=display_source(value)
        return result
    return value


# Without JSON escapes, keys and string values have their literal spelling in
# the input. A C regex scan can prove that the recursive scrub is the identity.
# Escaped input always takes the original recursive path (including Unicode escapes).
_SCRUB_KEYS=re.compile(r'"(?:'+ '|'.join(re.escape(k) for k in sorted(DROP|{'agent_provider'})) +r')"\s*:')

def clean_json(text):
    value=json.loads(text)
    lower=text.lower()
    secret_possible=any(word in lower for word in ('bearer','api_key','api-key','apikey','token','password','secret'))
    if (text.isascii() and '\\' not in text and not _SCRUB_KEYS.search(text)
            and ('/' not in text or not HOST_PATH.search(text)) and (not secret_possible or not SECRET.search(text))):
        return value
    return clean(value)


def is_agent(value):
    return value.get('dev_mode')=='agent' or value.get('selection',{}).get('dev_mode')=='agent'


def display(value):
    return clean(value) if is_agent(value) else value


VIEW_LIMIT=32*1024*1024       # inlined into the view
DOWNLOAD_LIMIT=256*1024*1024  # one public file download; clean() needs the whole text (10-30: sol3 state logs 42 MB)
FRAME_SUFFIXES=('.png','.jpg')  # .png: runs before 11-08; .jpg: exported frames since (about 28% of the PNG bytes)


# 11-25 (user): what the Dev agent is doing in its running model turn, for the run page's live steps. Transient on
# purpose: only while that turn runs, only its latest items, and only the agent's own short messages plus a plain kind
# of each action. Command text, outputs, prompts, reasoning and file contents are never returned.
LIVE_ITEMS=8
LIVE_TEXT=320
LIVE_TOOL={'run':'Started a practice','submit':'Made a submission','observe':'Looked through the robot camera',
           'segment_camera_3d':'Located objects in the camera view','ik_check':'Checked the arm can reach',
           'plan_dry_run':'Dry-ran a motion plan','base_placement':'Looked for a base position','diagnose':'Diagnosed the last run','status':'Checked on the robot',
           'wait':'Waited for the robot','ask_help':'Asked for help','notes':'Read its notes'}
_LIVE_DEVTOOL=re.compile(r'devtool\.py\s+([a-z0-9_]+)')
_LIVE_WRITE=re.compile(r'(?:\bcat\s*>|\bsed\s+-i|\bcp\b|\bmv\b|\btee\b|>>?\s*[\w./-]+\.(?:py|json|md|txt))')
_LIVE_SCRIPT=re.compile(r'(?:^|[\s;&|(\'"=])(?:[\w./]*/)?python3?(?:[\s\'"]|$)')


def live_action(item):
    """A plain kind of one action, never its text."""
    if item.get('type')=='file_change':return 'Edited files'
    command=str(item.get('command') or '')
    tool=_LIVE_DEVTOOL.search(command)
    if tool:return LIVE_TOOL.get(tool[1],'Used the robot tools')
    if _LIVE_WRITE.search(command):return 'Edited files'
    if _LIVE_SCRIPT.search(command):return 'Ran a script'
    return 'Looked at files'


def live_activity(private,turn,started_at=None):
    """The running turn's latest items: {'turn','started_at','items':[{kind:'say',text}|{kind:'act',label,state,n}]}."""
    if not re.fullmatch(r't\d{6}',turn or ''):return None
    try:raw=read_beneath(private,f'turns/{turn}/events.jsonl',VIEW_LIMIT)
    except (OSError,ValueError):return None
    items,where=[],{}
    for line in raw.splitlines():
        try:event=json.loads(line)
        except ValueError:continue
        item=event.get('item') if isinstance(event,dict) else None
        if not isinstance(item,dict):continue
        kind,started=item.get('type'),event.get('type')=='item.started'
        if kind=='agent_message' and not started:
            text=' '.join(str(item.get('text') or '').split())
            if text:items.append(dict(kind='say',text=clean(text if len(text)<=LIVE_TEXT else text[:LIVE_TEXT-1].rstrip()+'\u2026')))
        elif kind in ('command_execution','file_change'):
            failed=item.get('status')=='failed' or item.get('exit_code') not in (0,None)
            state='running' if started else 'failed' if failed else 'done'
            key=item.get('id')
            if key in where:items[where[key]]['state']=state;continue
            where[key]=len(items);items.append(dict(kind='act',label=live_action(item),state=state,n=1))
    merged=[]
    for item in items:  # "Looked at files" x5 reads as one line
        last=merged[-1] if merged else None
        if item['kind']=='act' and last and last['kind']=='act' and last['label']==item['label'] and last['state']!='running':
            last.update(n=last['n']+1,state=item['state'])
        else:merged.append(dict(item))
    shown=merged[-LIVE_ITEMS:]
    said=[m for m in merged if m['kind']=='say']
    if said and not any(m['kind']=='say' for m in shown):shown=[said[-1]]+shown[1-LIVE_ITEMS:]  # its latest words stay in view
    return dict(turn=turn,started_at=started_at,items=shown,total=len(merged))


NOTE_TEXT=600       # characters kept per Dev message in its notes
NOTE_LINES=16       # messages kept per submission (the newest)
_NOTES_CACHE={}     # private folder -> (signature, notes)
_NOTES_LOCK=threading.Lock()
_SUBMIT=re.compile(r'devtool\.py[^\n]*?\bsubmit\b[^\n]*?--request-id[ =]\\?["\']?([A-Za-z0-9._-]{1,100})')


def dev_notes(private,ws):
    """11-27 (user: "is there a reasoning of its own mistakes on the ui?"): what Dev said while working toward each
    submission, in order: [{'version': N, 'texts': [...]}, ..., {'version': None, 'texts': [...]}] (None = after the
    last submission). A message belongs to the first submission sent after it; a submit is matched to its version
    through its request id and the broker's response (rpc/responses/<id>.json). Codex keeps no private reasoning, so
    these are Dev's spoken notes only. Cached by the turn files' sizes and times."""
    turns=sorted(p for p in Path(private).glob('turns/t[0-9]*') if re.fullmatch(r't\d{6}',p.name))
    sig=[]
    for t in turns:
        try:st=(t/'events.jsonl').stat();sig.append((t.name,st.st_size,st.st_mtime_ns))
        except OSError:pass
    sig=tuple(sig)
    with _NOTES_LOCK:
        hit=_NOTES_CACHE.get(str(private))
        if hit and hit[0]==sig:return hit[1]
    groups,pending,seen=[],[],set()
    def version_of(request_id):
        try:row=json.loads(read_beneath(ws,f'rpc/responses/{request_id}.json',VIEW_LIMIT))
        except (OSError,ValueError):return None
        m=re.fullmatch(r'v(\d{4})',str(row.get('version_id') or '')) if isinstance(row,dict) else None
        return int(m[1]) if m else None
    for t,_,_ in sig:
        try:raw=read_beneath(private,f'turns/{t}/events.jsonl',VIEW_LIMIT)
        except (OSError,ValueError):continue
        for line in raw.splitlines():
            try:event=json.loads(line)
            except ValueError:continue
            item=event.get('item') if isinstance(event,dict) else None
            if not isinstance(item,dict):continue
            kind=item.get('type')
            if kind=='agent_message' and event.get('type')=='item.completed':
                text=' '.join(str(item.get('text') or '').split())
                if text:pending.append(clean(text if len(text)<=NOTE_TEXT else text[:NOTE_TEXT-1].rstrip()+'\u2026'))
            elif kind=='command_execution':
                for request_id in _SUBMIT.findall(str(item.get('command') or '')):
                    if request_id in seen:continue
                    version=version_of(request_id)
                    if version is None:continue   # not sent yet, refused, or not a submission
                    seen.add(request_id)
                    groups.append(dict(version=version,texts=pending[-NOTE_LINES:]));pending=[]
    if pending:groups.append(dict(version=None,texts=pending[-NOTE_LINES:]))
    with _NOTES_LOCK:
        if len(_NOTES_CACHE)>256:_NOTES_CACHE.clear()
        _NOTES_CACHE[str(private)]=(sig,groups)
    return groups


def _read(root,name,default=None):
    try:return json.loads(read_beneath(root,name,VIEW_LIMIT,shared=shared_name(name)))
    except FileNotFoundError:return default


def _size(value):
    return f'{value/1e6:.1f} MB'


def _link(base,label,root,name):
    """Availability without reading: an unsafe or oversize file marks only its own link."""
    try:size=stat_beneath(root,name,shared=shared_name(name))
    except FileNotFoundError:
        if was_cleaned(Path(root)/name):return dict(label=CLEANED,available=False,reason=CLEANED)
        return dict(label=label+' (not yet available)',available=False)
    except (OSError,ValueError) as exc:
        return dict(label=label+' (unavailable: unsafe file)',available=False,reason=f'unsafe file ({exc})')
    if size>DOWNLOAD_LIMIT:
        return dict(label=f'{label} (too large to open: {_size(size)})',available=False,size_bytes=size,
                    reason=f'{_size(size)} exceeds the {_size(DOWNLOAD_LIMIT)} download limit')
    entry=dict(label=label,available=True,url=base+quote(name,safe='/'),size_bytes=size)
    if size>VIEW_LIMIT:entry.update(label=f'{label} ({_size(size)}, large)',large=True)
    return entry


def _public_name(name):
    if re.fullmatch(r'(?:events/forced-fallback\.json|history/help\.jsonl|executions/e\d+/(?:help|execution|evidence)\.json|versions/v\d+/(?:evidence|decision)\.json)',name):return True
    if re.fullmatch(r'executions/e\d+/human-hint\.(?:jpg|png)',name):return True  # 11-28: a person's marked-up picture
    if re.fullmatch(r'executions/e\d+/(?:frames\.json|frames/(?:overview|side|top|left_wrist|right_wrist)-\d+-sim-\d+\.\d+s\.(?:png|jpg))',name):return True
    return bool(re.fullmatch(r'(?:events/demo\.json|probes/p\d+\.json|rpc/responses/[A-Za-z0-9_-]{1,64}\.json|history/(?:versions|executions|probes)\.jsonl|history/version_history\.json|versions/v\d+/(?:policy\.py|bundle\.py|bundle-map\.json|submission\.json|eval\.json|help\.json|continue\.json|sources/[A-Za-z0-9_-]+\.py)|executions/e\d+/(?:policy\.py|stdout\.txt|stderr\.txt|trace\.json|state_log\.json|result\.json|initial_observation\.json|final_observation\.json|diagnostics/planner\.json))',name))


# Keep only immutable, parsed public lists internally. Every request still reads
# and compares BOTH safe public copies before consulting this content-addressed
# cache. External callers always receive a copy. No seal/stat check is skipped.
from collections import OrderedDict
_PUBLIC_LISTS=OrderedDict()
_PUBLIC_LIST_GUARD=threading.RLock()
_PUBLIC_LIST_BYTES=64*1024*1024


def public_list_wire(value):
    """Canonical bytes of an internally borrowed, immutable public list only."""
    with _PUBLIC_LIST_GUARD:
        for entry in _PUBLIC_LISTS.values():
            if entry['value'] is value:
                if 'wire' not in entry:
                    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()
                    entry['wire']=raw;entry['bytes']+=len(raw)
                    _bound_public_lists()
                return entry['wire']
    return None


def _bound_public_lists():
    while len(_PUBLIC_LISTS)>128 or sum(v['bytes'] for v in _PUBLIC_LISTS.values())>_PUBLIC_LIST_BYTES:
        _PUBLIC_LISTS.popitem(last=False)


def public_list_digest(value):
    raw=public_list_wire(value)
    if raw is not None:
        import hashlib
        return hashlib.sha256(raw).hexdigest()
    return None


def artifact(cell,name,*,_internal=False,wire_json=False):
    """Verified public copies and enumerated operator display evidence only."""
    if not is_agent(cell):raise FileNotFoundError('Not an agent public artifact')
    if name.startswith(('compat/','replays/')):
        from .dev_agent_ui_projection import evidence
        return evidence(cell,name,wire_json=wire_json)
    if name.startswith('free-view/'):
        # 3D replay of a finished attempt, for people only; built on first use (free_view.py).
        from .free_view import bundle_file
        return bundle_file(cell,name)
    if name.startswith('code-outline/'):
        # 11-26 (user): the replay panel reads like the code. The outline of the code an execution ran, built from the
        # same verified public policy.py (owner-only on the public site: the lobby never lists it for other viewers).
        m=re.fullmatch(r'code-outline/(?:(e\d+)|x(\d{4})-[1-9]|v(\d{4}))\.json',name)
        if not m:raise FileNotFoundError('Not an agent public artifact')
        # Parsed from the original bytes (both public copies must match, as for policy.py itself): the served policy.py
        # goes through the host-path scrub, which also rewrites code such as `x/d` and leaves it unparseable.
        # The scrub is applied to every row's text instead.
        source_name=f'executions/{m[1]}/policy.py' if m[1] else f'versions/v{m[2] or m[3]}/policy.py'
        root=Path(cell['artifact_dir'])/'agent'
        try:
            linked=shared_name(source_name)
            raw=read_beneath(root/'ws',source_name,DOWNLOAD_LIMIT,shared=linked)
            if raw!=read_beneath(root/'private/public',source_name,DOWNLOAD_LIMIT,shared=linked):
                raise FileNotFoundError('Agent public evidence digest mismatch')
        except (OSError,ValueError) as exc:
            raw=_running_policy(root,m[1]) if m[1] else None
            if raw is None:raise FileNotFoundError(f'Code outline unavailable: {exc}') from None
        from .code_outline import outline
        rows=outline(raw.decode('utf-8','replace'))
        if rows is None:raise FileNotFoundError('Code outline unavailable')
        # 11-26 (user): about ten lines of pseudo-code for the main flow by GLM, matched to recorded lines by range
        # (code_steps); until then, or without it, the outline's main-flow rows.
        from .code_steps import pseudo,main_rows
        source=raw.decode('utf-8','replace')
        state,lines=pseudo(cell,source,rows)
        # moves: some source line it stands for calls the robot (only those can show "did not run")
        acts=[r for r in rows if r.get('calls')]
        lines=[dict(l,text=clean(l['text']),moves=any(a<=r['line']<=b for r in acts for a,b in l['src'])) for l in lines] if lines else None
        rows=[dict(r,text=clean(r['text'])) for r in main_rows(source,rows)]
        # The robot tools the agent was given (its published docs/sdk.json), for the list under the code.
        try:
            ops=json.loads(read_beneath(root/'ws','docs/sdk.json',DOWNLOAD_LIMIT)).get('operations')
            tools={g:[o for o in v if isinstance(o,str)] for g,v in ops.items() if isinstance(g,str) and isinstance(v,list)} if isinstance(ops,dict) else None
        except (OSError,ValueError,AttributeError):tools=None
        return json.dumps({'rows':rows,'pseudo':lines,'pseudo_state':state,'tools':tools},separators=(',',':')).encode(),'application/json'
    if not _public_name(name):raise FileNotFoundError('Not an agent public artifact')
    root=Path(cell['artifact_dir'])/'agent'
    try:
        linked=shared_name(name)
        raw=read_beneath(root/'ws',name,DOWNLOAD_LIMIT,shared=linked)
        canonical=read_beneath(root/'private/public',name,DOWNLOAD_LIMIT,shared=linked)
    except FileNotFoundError:
        if was_cleaned(root/'ws'/name) or was_cleaned(root/'private/public'/name):raise CleanedFrame(CLEANED) from None
        raise FileNotFoundError('Agent public evidence unavailable') from None
    except (OSError,ValueError) as exc:raise FileNotFoundError(f'Agent public evidence unavailable: {exc}') from None
    if raw!=canonical:raise FileNotFoundError('Agent public evidence digest mismatch')
    if re.fullmatch(r'executions/e\d+/human-hint\.(?:jpg|png)',name):return raw,'image/png' if name.endswith('.png') else 'image/jpeg'
    if name.endswith(FRAME_SUFFIXES):
        import hashlib
        folder,filename=name.split('/frames/',1)
        manifest=_read(root/'private/public',folder+'/frames.json',[])
        entry=next((r for r in manifest if r.get('filename')=='frames/'+filename),None)
        if not entry or hashlib.sha256(raw).hexdigest()!=entry.get('sha256'):
            raise FileNotFoundError('Agent frame digest mismatch')
        return raw,'image/png' if name.endswith('.png') else 'image/jpeg'
    list_key=None
    if name.endswith(('/frames.json','/state_log.json','/trace.json')):
        import hashlib
        cleanup_root,receipt=receipt_for(root) if name.endswith('/frames.json') else (None,None)
        stamp=None
        if receipt:
            info=(cleanup_root/'frame-cleanup.json').stat();stamp=(str(cleanup_root),info.st_size,info.st_mtime_ns)
        # An in-progress cleanup changes availability without a receipt rewrite.
        if not receipt or receipt.get('status')!='in_progress':
            list_key=(name,hashlib.sha256(raw).digest(),stamp)
            with _PUBLIC_LIST_GUARD:
                hit=_PUBLIC_LISTS.get(list_key)
                if hit is not None:_PUBLIC_LISTS.move_to_end(list_key)
            if hit is not None:return (hit['value'] if _internal else copy.deepcopy(hit['value'])),'application/json'
    text=raw.decode('utf-8')
    # Scrub any paths from text too. This endpoint cannot download private/raw logs.
    if name.endswith('.json'):
        value = clean_json(text)
        if name.endswith('/frames.json') and isinstance(value, list):
            folder = Path(name).parent
            cleanup_root, receipt = receipt_for(root)
            # 11-18: compare receipt-relative names as strings. Building a Path for every cleaned frame (146k in a
            # long run) cost ~1.4 s on each compat/ request, since every version's evidence reads frames.json.
            removed = cleaned_files(cleanup_root, receipt) if receipt else set()
            base = root/'private/public'/folder
            prefix = str(base.relative_to(cleanup_root))+'/' if receipt and base.is_relative_to(cleanup_root) else None
            plain = re.compile(r'(?!\.{1,2}/)[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/(?!\.{1,2}(?:/|$))[A-Za-z0-9_.-]+)*')
            def gone(row):
                if not removed:return False
                name = row['filename']
                if prefix is not None and isinstance(name, str) and plain.fullmatch(name):
                    return prefix+name in removed
                full = base/name
                return full.is_relative_to(cleanup_root) and str(full.relative_to(cleanup_root)) in removed
            value = [dict(row, available=False, label=CLEANED) if gone(row) else row for row in value]
        if list_key is not None and isinstance(value,list) and len(raw)<=_PUBLIC_LIST_BYTES:
            with _PUBLIC_LIST_GUARD:
                _PUBLIC_LISTS[list_key]=dict(value=value,bytes=len(raw))
                _bound_public_lists()
            return (value if _internal else copy.deepcopy(value)),'application/json'
        return value, 'application/json'
    return clean(text),'text/plain; charset=utf-8'


def _scene_seeds(slots,cell,selection):
    """Scene number -> seed for the operator's try chips (seeds are shown to people, never to Dev). Scene 1 is the cell's own seed; the
    others are the cell's scene slots (scenes.json, which follows scene replacements). Franka draws its three scenes from one base
    seed, so it has no per-scene seeds to show."""
    if selection.get('embodiment')=='franka' or type(cell.get('seed')) is not int:return None
    rows=slots.get('slots') if isinstance(slots,dict) else None
    if not isinstance(rows,dict):return None
    seeds={'1':cell['seed']}
    for number,row in rows.items():
        if isinstance(row,dict) and type(row.get('seed')) is int and str(number).isdigit():seeds[str(number)]=row['seed']
    return {int(k):v for k,v in seeds.items()} if len(seeds)>1 else None


def _projection(store,cell,*,api='/api/dev-v2',now=None):
    if not is_agent(cell):raise ValueError('agent_view_requires_agent')
    now=time.time() if now is None else now
    key=cell['key'];root=Path(cell.get('artifact_dir','/missing'))/'agent';private=root/'private'
    public=private/'public';errors=[];jobs=[];run={};quota={}
    with sqlite3.connect('file:'+str(store.path.resolve())+'?mode=ro',uri=True) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'v2_agent_runs' in tables:
            row=db.execute('SELECT payload FROM v2_agent_runs WHERE cell=?',(key,)).fetchone()
            if row:run=json.loads(row[0])
            jobs=[dict(json.loads(p),id=i,state=s) for i,s,p in db.execute('SELECT id,state,payload FROM v2_agent_jobs WHERE cell=? ORDER BY rowid',(key,))]
            row=db.execute('SELECT payload FROM v2_agent_quota WHERE cell=? ORDER BY seq DESC LIMIT 1',(key,)).fetchone()
            if row:quota=json.loads(row[0])
        row=db.execute('SELECT payload FROM v2_experiments WHERE id=?',(cell['experiment_id'],)).fetchone()
        experiment=json.loads(row[0]);selection=experiment['selection']
    fallback=dict(LIMITS,help=selection.get('help_budget',1))
    frozen_budget={}
    if not run and experiment.get('manifest'):
        # A created run has no ledger yet. Its manifest, including old numeric caps,
        # remains the budget authority until the first start.
        try:frozen_budget=json.loads(Path(experiment['manifest']['uri']).read_bytes()).get('agent_budget',{})
        except (OSError,ValueError,KeyError,TypeError):pass
        fallback.update({k:frozen_budget[k] for k in fallback if k in frozen_budget})
    fallback.update(cell.get('agent_resources',{}).get('limits',{}))
    limits=run.get('limits',fallback)
    used={k:sum(j['resources'].get(k,0) for j in jobs if j['state'] not in ('reserved','released')) for k in limits}
    held={k:sum(j['resources'].get(k,0) for j in jobs if j['state']=='reserved') for k in limits}
    stopped=cell.get('state') not in ('running','planned') or (cell.get('state')=='planned' and bool(cell.get('reason')) and cell.get('reason')!='operator_paused')
    end=run.get('paused_at') or (max((j.get('settled_at',0) for j in jobs),default=0) if stopped else now)
    wall_limit=run.get('wall_seconds',frozen_budget.get('active_wall_seconds',21600))
    wall=max(0,min(wall_limit,wall_limit-(run['deadline']-(end or now)) if run.get('deadline') else 0))
    if stopped and cell.get('agent_resources',{}).get('wall_remaining') is not None:
        wall=max(0,min(wall_limit,wall_limit-cell['agent_resources']['wall_remaining']))
    if run.get('wall_unlimited'):
        # Remote time-share: no time limit. Time shown is active time; waits for the robot and pauses are not in it.
        from .dev_agent_ledger import AgentLedger
        saved=cell.get('agent_resources',{}) if stopped else {}
        wall=saved.get('active_seconds') if saved.get('active_seconds') is not None else AgentLedger._active_seconds(run,end or now)
        wall_limit=None
    def error(source,value):
        if value not in (None,False,'',{},[]):errors.append(dict(source=source,error=clean(value)))
    if cell.get('artifact_dir'):
        cleanup_error = Path(cell['artifact_dir'])/'frame-cleanup-error.json'
        if cleanup_error.is_file():error('frame cleanup',json.loads(cleanup_error.read_bytes()))
        cleanup_receipt = Path(cell['artifact_dir'])/'frame-cleanup.json'
        if cleanup_receipt.is_file():
            # 11-27: through the receipt cache (a finished receipt can be 349 MB; this parsed it in full).
            from .frame_cleanup import read_receipt
            try:receipt = read_receipt(cleanup_receipt)
            except ValueError:receipt = json.loads(cleanup_receipt.read_bytes())   # a path the cleanup guard refuses: as before
            if receipt.get('error'):error('frame cleanup',receipt['error'])
            for group in receipt.get('views',[]):
                if group.get('skipped'):error('frame cleanup '+group['execution']+'/'+group['view'],group['skipped'])
    error('controller',cell.get('error'))
    error('controller result',(cell.get('result') or {}).get('error'))
    error('Memory staging',cell.get('agent_memory_staging_failure'))
    for failure in cell.get('memory_errors',[]):error('Memory',failure)
    for failure in cell.get('memory_use_errors',[]):error('Memory analysis',failure)
    for failure in (cell.get('result') or {}).get('export_errors',[]):error('Version export',failure)
    if quota.get('error'):error('quota',quota['error'])
    base=f'{api}/experiments/{cell["experiment_id"]}/cells/{key}/agent/files/'
    def soft(root,name,default=None):
        # One unreadable evidence file is reported, never a failed view (10-30 sol3).
        try:return _read(root,name,default)
        except (OSError,ValueError) as exc:error(name,f'unreadable: {exc}');return default
    def links(names):
        result=[]
        for label,name in names:
            if not _public_name(name):continue
            entry=_link(base,label,public,name)
            if entry.get('reason') and not entry['available']:error(name,entry['reason'])
            result.append(entry)
        return result
    records=[]
    for path in sorted((private/'journal').glob('*.json')):
        record=_read(private,'journal/'+path.name)
        response=record['response'];op=response['op']
        if op in ('status','wait'):continue
        rid=response['request_id'];job=next((j for j in jobs if j['id']=='request:'+rid),{})
        result=response.get('result',{});vid=response.get('version_id');eid=response.get('execution_id');pid=response.get('probe_id')
        names=[('receipt','rpc/responses/'+rid+'.json')]
        if pid:names.append(('diagnostics','probes/'+pid+'.json'))
        if eid:
            names += [(label,'executions/'+eid+'/'+name) for label,name in
                      [('stdout','stdout.txt'),('stderr','stderr.txt'),('diagnostics','diagnostics/planner.json'),('code','policy.py'),('trace','trace.json'),('state log','state_log.json')]]
        if eid:
            try:
                stderr=read_beneath(public,'executions/'+eid+'/stderr.txt',VIEW_LIMIT).decode('utf-8')
                if stderr.strip():error(eid+' stderr',stderr)
            except FileNotFoundError:pass
            except (OSError,ValueError) as exc:error(eid+' stderr',f'unreadable: {exc}')
            for event in soft(public,'executions/'+eid+'/trace.json',[]) or []:
                if isinstance(event,dict) and (event.get('error') or event.get('rejected') or event.get('status') in ('failed','rejected','timeout')):
                    error(eid+' action',{k:event[k] for k in ('status','rejected','error','reason','diagnostics') if k in event})
        if vid:
            names += [(label,'versions/'+vid+'/'+name) for label,name in [('code bundle','bundle.py'),('Eval verdict + advice','eval.json'),('help','help.json')]]
            current_help=soft(public,'versions/'+vid+'/help.json')
            if current_help is not None:result={**result,'help':current_help}
        elif op=='ask_help' and re.fullmatch(r'v\d+',str(result.get('version_id',''))):
            names.append(('help','versions/'+result['version_id']+'/help.json'))
        error(rid,response.get('validation_error'));error(rid,response.get('error'));error(rid,record.get('validation_error'));error(rid,result.get('outcome',{}).get('error'))
        error(rid,result.get('eval',{}).get('error'))
        if op=='ask_help' and result.get('status') not in (None,'delivered'):error(rid,result.get('reason') or result.get('error'))
        records.append(dict(id=rid,kind='formal_version' if op=='submit' else 'no_eval_execution' if op=='run' else 'help' if op=='ask_help' else 'probe',
            op=op,status=response['status'],sequence=response.get('sequence'),at=job.get('reserved_at'),version_id=vid or result.get('version_id'),execution_id=eid or result.get('execution_id'),probe_id=pid,
            result=clean(result),error=clean(response.get('error')),links=links(names)))
        if op=='ask_help':
            question=record.get('request',{}).get('payload',{}).get('question')
            if isinstance(question,str) and question.strip():records[-1]['question']=clean(question)
    demo=soft(public,'events/demo.json')
    if demo is not None:
        job=next((j for j in jobs if j['id']=='help:demo'),{})
        records.append(dict(id='help:demo',kind='help',op='demo',status=demo.get('status'),at=job.get('reserved_at'),
            result=clean(demo),links=links([('help','events/demo.json')])))
    records.sort(key=lambda r:(r.get('sequence') is None,r.get('sequence') or 0,r['at'] is None,r['at'] or 0,r['id']))
    # Controller error fields only: never return command/prompt/event/session logs.
    error_files=['settlement-error.json']+[str(p.relative_to(private)) for p in (private/'errors').glob('*.json')]
    error_files += [str(p.relative_to(private)) for p in (private/'eval').glob('v*/error.json')]
    error_files += [str(p.relative_to(private)) for p in (private/'help').glob('[ve]*/error.json')]
    error_files += [str(p.relative_to(private)) for p in (private/'executions').glob('e*/controller-error.json')]
    for name in error_files:
        value=soft(private,name)
        if value:error(name,{k:value[k] for k in ('error','error_class','error_text') if k in value})
    for folder in ('turns','eval'):
        for directory in sorted((private/folder).glob('*')):
            if not directory.is_dir() or directory.is_symlink():continue
            prefix=folder+'/'+directory.name+'/'
            try:
                stderr=read_beneath(private,prefix+'stderr.txt',VIEW_LIMIT).decode('utf-8',errors='replace')
                if stderr.strip():error(prefix+'stderr',stderr)
            except FileNotFoundError:pass
            except (OSError,ValueError) as exc:error(prefix+'stderr',f'unreadable: {exc}')
            try:
                raw=read_beneath(private,prefix+'events.jsonl',VIEW_LIMIT)
                for line in raw.splitlines():
                    try:event=json.loads(line)
                    except ValueError:continue
                    if event.get('type') in ('error','turn.failed'):
                        error(prefix+'error',event.get('error') or event.get('message') or event)
            except FileNotFoundError:pass
            except (OSError,ValueError) as exc:error(prefix+'events',f'unreadable: {exc}')
    saved=cell.get('agent_resources',{}).get('used')
    if stopped and saved is not None and saved!=used:
        error('accounting',dict(error='persisted_count_disagreement',ledger=used,persisted=saved))
    for job in jobs:
        receipt=job.get('receipt') or {}
        error(job['id'],receipt.get('error'))
    active=[j for j in jobs if j['state'] in ('claimed','reserved')]
    phase='stopped' if stopped else 'turn running' if any(j['kind']=='model_turn' for j in active) else 'planned'
    if not stopped:
        if any(j['resources'].get('moving_executions') for j in active):phase='waiting on execution'
        if any(j['kind']=='eval' for j in active):phase='Eval'
        if any(j['kind']=='help' for j in active):phase='help'
    # Remote time-share: an execution that is waiting its turn for the robot, or holding it.
    from .sim_timeshare import read_state as sim_state
    robot=None if stopped else sim_state(private)
    if robot and robot['state']=='waiting' and phase=='waiting on execution':phase='waiting for GPU memory' if robot.get('reason')=='gpu_memory' else 'waiting for a simulator'
    # Advisor model: configured (10-29+), else the model recorded by the run's own Advisor calls,
    # else the advisor_proxy setting; runs before 10-29 used the fixed gpt-6-astra Advisor.
    recorded=[r.get('model') for r in (soft(private,str(p.relative_to(private))) for p in sorted((private/'help').glob('[ve]*/advisor.json')))
              if isinstance(r,dict) and isinstance(r.get('model'),str)]
    advisor_model=(selection.get('advisor_model') or (recorded[-1] if recorded else None)
                   or (selection.get('advisor_proxy') or {}).get('model')
                   or ('gpt-6-astra' if selection.get('model_source')=='codex' else None))
    version_rows=[dict(v,**v.get('agent',{})) for v in cell.get('versions',[])]
    memory_use=[]
    from .memory_use import analyse_version, validate_report
    for version in version_rows:
        number=version['version'];name=f'v{number}/memory_use.json'
        read_errors=[]
        try:audit=_read(Path(cell['artifact_dir']),name)
        except (OSError,ValueError) as exc:
            audit=None;read_errors.append(dict(file=name,error=f'unreadable: {exc}'))
        if audit is None:
            # Historical runs are analysed read-only. Never backfill a live run.
            audit=analyse_version(Path(cell['artifact_dir']),number)
        try:validate_report(audit)
        except ValueError as exc:
            audit=dict(notes=[],errors=[dict(error=str(exc))])
        if read_errors:audit={**audit,'errors':[*audit.get('errors',[]),*read_errors]}
        memory_use.append(dict(version=number,**clean(audit)))
        for failure in audit.get('errors',[]):error('Memory analysis',dict(version=number,**failure))
    versions=[{k:v[k] for k in ('version','version_id','execution_id','valid','eval','eval_verdict','native_success','agree','agreement','cross_seed','scenes_passed','scenes_total','scenes_verdict') if k in v} for v in version_rows]
    result=clean({k:cell.get(k) for k in ('key','experiment_id','state','reason','error','task_id','seed','policy_id','mode','budget','used','versions','jobs','first_success','best_scene','pending_seed_drawn','tiers_unknown')})
    result.update(dev_mode='agent',versions=clean(versions),jobs=[],agent=dict(
        phase=phase,reason=clean(cell.get('reason')),fatal_cause=clean(cell.get('fatal_cause')),errors=errors,counts=used,held=held,limits=limits,
        remaining={k:None if cap is None else cap-used[k]-held[k] for k,cap in limits.items()},wall_seconds=wall,wall_limit=wall_limit,
        quota=clean(quota),dev_model=selection.get('dev_model','gpt-6-astra'),eval_model=selection.get('eval_model','gpt-6-astra'),
        advisor_model=advisor_model,
        quota_stop_percent=selection.get('quota_stop_percent',90),timeline=records,versions=clean(versions),
        memory_use=memory_use,history=links([('version history','history/version_history.json')]),state_basis='reset_scene'))
    notes=dev_notes(private,root/'ws')
    if notes:result['agent']['notes']=notes
    turn=next((j for j in active if j['kind']=='model_turn' and str(j['id']).startswith('turn:')),None)
    if turn and not stopped:
        live=live_activity(private,str(turn['id'])[5:],turn.get('reserved_at'))
        if live:result['agent']['live']=live
    if run.get('wall_unlimited'):
        result['agent'].update(wall_unlimited=True,sim_wait_seconds=round(run.get('sim_wait_seconds',0)),no_progress_seconds=7200,
            robot=clean({k:robot[k] for k in ('state','ahead','waited_seconds','reason','slot','slots') if k in robot}) if robot else None)
    if cell.get('stop_detail'):result['agent']['stop_detail']=clean(cell['stop_detail'])
    if selection.get('agent_provider'):
        from .dev_agent_config import display_source
        result['agent']['model_source']=display_source(selection)
        result['agent']['agent_provider']=clean(selection['agent_provider'])
        from .dev_agent_config import text_only
        result['agent']['text_only_roles']=[role for role in ('eval','advisor') if text_only(selection['agent_provider'].get('roles',{}).get(role))]
    if selection.get('agent_limits'):
        result['agent']['reduced_budget']=dict(selection['agent_limits'],default_versions=10,default_wall_seconds=21600)
    if selection.get('agent_policy_version','agent-policy-v1')=='agent-policy-v2':
        from .dev_agent_human_reply import pending as human_pending
        from .dev_agent_try_story import active_execution as story_active, tries as story_tries
        attention=soft(private,'attention.json',{}) or {}
        result['agent'].update(agent_policy_version='agent-policy-v2',
            pending_ask=clean(attention.get('pending_ask')), active_help=clean(attention.get('active_help')),
            human_wait=clean(human_pending(private,cell=key)),help_mode=selection.get('help_mode'),
            tries=clean(story_tries(private)),executing=None if stopped else story_active(private),
            scene_seeds=_scene_seeds(soft(private,'scenes.json',None),cell,selection),
            forced_fallback=clean(soft(public,'events/forced-fallback.json')),
            ask_required=[r for r in records if r.get('error')=='ask_required'])
        if cell.get('policy_id')=='shared_help':
            # 11-29 ("You or the agent, anytime"): the person's messages with queued / delivered / acknowledged, and Dev's replies.
            from .dev_agent_steer import thread as steer_thread
            result['agent']['steer']=clean(steer_thread(private)) or dict(rows=[],open=not stopped,count=0,compose_seconds=0)
            if stopped:result['agent']['steer']['open']=False
    from .dev_agent_ui_projection import compat, error_groups, scenes_of
    if selection.get('agent_policy_version','agent-policy-v1')=='agent-policy-v2':
        try:
            frozen=json.loads(Path(experiment['manifest']['uri']).read_bytes()).get('cross_seed') if experiment.get('manifest') else None
        except (OSError,ValueError,KeyError,TypeError):frozen=None
        result['agent']['cross_seed']=dict(extra=frozen['extra'],required=frozen.get('required',frozen['extra']+1),visibility=frozen.get('visibility')) if isinstance(frozen,dict) and 'extra' in frozen else None
    if selection.get('agent_policy_version','agent-policy-v1')=='agent-policy-v2':result['agent']['scenes']=clean(scenes_of(cell))
    result['agent']['failure_errors'], result['agent']['details'] = error_groups(errors, records)
    from .dev_agent_ledger import attention_summary
    result['agent']['attention'] = attention_summary(jobs)
    result['dev_v2_compat']=compat(cell,result['agent'],jobs)
    if not cell.get('artifact_dir') and not run and experiment.get('manifest') and cell.get('state')=='planned' and not experiment.get('cancelled'):
        # Creation has no cell workspace yet. Read configuration from the frozen
        # manifest; never fabricate artifact paths or initialize agent tables.
        from .dev_loop import sha
        from .core.dev_store import DevConflict
        ref=experiment['manifest']
        if sha(ref['uri'])!=ref['sha256']:raise DevConflict('Display evidence digest mismatch')
        manifest=json.loads(Path(ref['uri']).read_bytes())
        result.update(state='created',status='not started',
            configuration=clean(manifest['configs'][f"{cell['task_id']}:{cell['seed']}"]))
        result['agent']['phase']='not started'
        result['dev_v2_compat'].update(state='created',status='not started',
            configuration=result['configuration'],# Same shape the page already renders as "Prepared / Not started" with a Start button.
            lifecycle=dict(phase='prepared',can_start=True,can_stop=False,start_label='Start run',experiment_id=experiment['experiment_id'],
                scope=[dict(task_id=cell['task_id'],seed=cell['seed'],state=cell['state'])],scope_count=1,scheduler_active=False),
            run_controls=dict(state='created',can_start=True,can_pause=False,can_resume=False,
                can_keep_running=False,resume_blocked_reason=None,current_step=None,
                paused_since=None,paused_seconds_total=0,interrupted_by_stop=None))
    pausing=bool(experiment.get('pause_requested_at') or experiment.get('state')=='paused')
    if pausing or (experiment.get('state')=='running' and not experiment.get('cancelled')):
        # An agent run pauses like a one-call run (the loop stops with operator_paused after its
        # current step), so a running one gets the real controls: Pause for a live worker.
        from .daily_dev_v2 import DailyDevV2
        bridge=object.__new__(DailyDevV2);bridge.workers={};bridge.root=Path(experiment.get('disk_root') or experiment.get('artifact_dir','/missing'))
        result['dev_v2_compat']['run_controls']=bridge.run_controls(store,cell)
        if pausing:result['dev_v2_compat']['lifecycle']=None
    # The UI needs only identity, status and links per timeline row; full probe
    # results (about 90% of the r6 payload) stay behind each row's links.
    result['agent']['timeline']=[r if r.get('kind')=='help' else {k:v for k,v in r.items() if k!='result'}|({'version_id':r['result']['version_id']}
        if isinstance(r.get('result'),dict) and r['result'].get('version_id') and not r.get('version_id') else {}) for r in records]
    for record in result['agent']['timeline']:
        record.pop('sequence', None)  # Ordering is projected; do not duplicate its bookkeeping.
    return result


_CACHE={}
TERMINAL=('completed','failed','cancelled','needs_review','stopped','condition_invalid','budget_exhausted','not_started')


LIVE_TTL=3.0  # the page asks every 3 s; every open tab of one run shares the answer built for the first
_LIVE={}
_LIVE_GUARD=threading.Lock()


def _live_projection(store,cell,api):
    """11-11: a run that is still going was rebuilt in full for every tab on every refresh, several at once; with a few
    pages open the host sat at 100% CPU and one view took up to 28 s. One answer per run is now built at a time and
    kept for LIVE_TTL seconds. The run's own controls (pause asked, paused, resumed, stopped) are part of the key, so
    pressing Pause, Resume or Stop shows at once; anything else (new steps, free disk) shows within LIVE_TTL."""
    with sqlite3.connect('file:'+str(Path(store.path).resolve())+'?mode=ro',uri=True) as db:
        row=db.execute('SELECT payload FROM v2_experiments WHERE id=?',(cell['experiment_id'],)).fetchone()
    run=json.loads(row[0]) if row else {}
    key=(str(store.path),cell['key'],api,cell.get('state'),cell.get('reason'))+tuple(run.get(k) for k in ('state','pause_requested_at','paused_at','cancelled','pause_reason'))+(json.dumps(run.get('owner'),sort_keys=True),)
    with _LIVE_GUARD:
        if len(_LIVE)>32:
            for old in [k for k,v in _LIVE.items() if not v['lock'].locked() and time.monotonic()-v['at']>60]:del _LIVE[old]
        slot=_LIVE.setdefault(key,dict(lock=threading.Lock(),at=float('-inf'),value=None))
    with slot['lock']:  # later readers wait for the one being built instead of building their own
        if time.monotonic()-slot['at']>=LIVE_TTL:
            slot['value']=_projection(store,cell,api=api);slot['at']=time.monotonic()
        return copy.deepcopy(slot['value'])


class _SignatureWalk:
    def __init__(self):
        self.started=None
        self.done=False
        self.value=None
        self.error=None


_SIGNATURE_CHANGED=threading.Condition()
_SIGNATURE_WALKS={}


def terminal_signature(store,cell,api):
    """Share only a walk started at/after this call's arrival; never reuse a finished walk."""
    arrived=time.monotonic_ns()
    source=Path(getattr(store,'view_source_path',store.path))
    # Keep the exact per-call JSON in the key: different cell snapshots cannot
    # share a walk, even when they name the same ledger/cell/API.
    # Preserve the original spelling too: a ledger symlink can select a
    # different '<source>-wal' sidecar in the unchanged walk below.
    key=(str(source.resolve()),cell['key'],api,json.dumps(cell,sort_keys=True,default=str),str(source))
    with _SIGNATURE_CHANGED:
        slot=_SIGNATURE_WALKS.setdefault(key,[_SignatureWalk(),None])
        walk=slot[0]
        if walk.started is not None and walk.started<arrived:
            if slot[1] is None:slot[1]=_SignatureWalk()
            walk=slot[1]
        while not walk.done:
            if slot[0] is walk and walk.started is None:
                # Elect one waiting caller to run this generation. All its
                # existing waiters arrived before this start marker.
                walk.started=time.monotonic_ns()
                break
            _SIGNATURE_CHANGED.wait()
        else:
            if walk.error is not None:raise walk.error
            return walk.value
    try:
        walk.value=_terminal_signature_walk(store,cell,api)
    except BaseException as error:
        # Wake every joined waiter even for an interrupted/failed leader.
        walk.error=error
    finally:
        with _SIGNATURE_CHANGED:
            walk.done=True
            if slot[1] is None:del _SIGNATURE_WALKS[key]
            else:slot[0],slot[1]=slot[1],None
            _SIGNATURE_CHANGED.notify_all()
    if walk.error is not None:raise walk.error
    return walk.value


def _terminal_signature_walk(store,cell,api):
    """The old memory key, using directory-only traversal, plus code and source identity."""
    from .view_cache import code_digest
    import os
    source=Path(getattr(store,'view_source_path',store.path))
    stat=source.stat()
    root=Path(cell.get('artifact_dir','/missing'))/'agent'
    dirs=[]
    for top in (root/'ws/versions',root/'ws/executions',root/'private/versions',root/'private/help',root/'private/public'):
        if top.is_dir():
            dirs.append((str(top),top.stat().st_mtime_ns))
            pending=[str(top)]
            while pending:
                # Reuse DirEntry's type/stat information instead of constructing
                # a Path and issuing another stat for every directory. As with
                # os.walk, include directory symlinks but do not descend them.
                try:entries=os.scandir(pending.pop())
                except OSError:continue
                with entries:
                    for entry in entries:
                        try:is_dir=entry.is_dir()
                        except OSError:is_dir=False
                        if is_dir:
                            dirs.append((entry.path,entry.stat().st_mtime_ns))
                            if not entry.is_symlink():pending.append(entry.path)
    trims=tuple((str(p),p.stat().st_mtime_ns) for p in sorted((root/'private/executions').glob('e*/*/replay_trim/segments.json')))
    # WAL changes matter before a checkpoint as well.
    wal=Path(str(source)+'-wal')
    try:ws=wal.stat();wal_stat=(ws.st_size,ws.st_mtime_ns)
    except FileNotFoundError:wal_stat=None
    return (str(source.resolve()),cell.get('experiment_id'),cell['key'],api,stat.st_size,stat.st_mtime_ns,
            json.dumps(cell,sort_keys=True,default=str),tuple(sorted(dirs)),trims,wal_stat,code_digest())


def projection(store,cell,*,api='/api/dev-v2',now=None):
    """Terminal projections survive process restarts; live cells retain their bounded TTL."""
    if now is not None:return _projection(store,cell,api=api,now=now)
    if cell.get('state') not in TERMINAL:return _live_projection(store,cell,api)
    from .view_cache import load,save
    key=terminal_signature(store,cell,api)
    if key not in _CACHE:
        if len(_CACHE)>16:_CACHE.clear()
        value=load(store,key)
        if not isinstance(value,dict) or value.get('key')!=cell['key'] or not isinstance(value.get('agent'),dict):value=None
        if value is None:
            value=_projection(store,cell,api=api)
            # Do not publish a value if settlement/backfill changed its inputs mid-build.
            if terminal_signature(store,cell,api)==key:save(store,key,value)
        _CACHE[key]=value
    return copy.deepcopy(_CACHE[key])


def _running_policy(root,execution_id):
    """11-29 (owner: the plan follows a running practice): while a practice runs its code is not published yet, so the outline of
    the practice running now (and only that one) is built from its private copy after the same screening publishing applies
    (dev_agent_eval.feedback) plus the scene-seed strip, so nothing reaches the page that publishing would not let through."""
    from .dev_agent_try_story import active_execution
    from .dev_agent_eval import feedback
    from .dev_agent_cross_seed import strip_seed
    private=root/'private'
    if active_execution(private)!=execution_id:return None
    try:raw=read_beneath(private,f'executions/{execution_id}/policy.py',DOWNLOAD_LIMIT)
    except (OSError,ValueError):return None
    text=raw.decode('utf-8','replace');shown=strip_seed(feedback(text))
    if not isinstance(shown,str) or shown.startswith('[withheld') or 'withheld by public screening' in shown:return None
    return shown.encode()
