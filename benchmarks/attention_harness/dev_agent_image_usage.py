"""Additive image accounting, separate from the ledger's numeric token receipts.

Fallback estimate per image: 85 + 170 * ceil(width/512) * ceil(height/512).
This is a comparison estimate, not billing: no provider-specific resizing is assumed.
Unreadable/missing dimensions use 640x480 and are counted explicitly. Bridge costs
include images retransmitted in context; views count distinct tool/image inputs.
"""
import base64
import fcntl
import hashlib
import io
import json
import math
import re
from pathlib import Path
from PIL import Image
from .dev_agent_workspace import atomic_write, encode

FIELDS=('dev_images_viewed','dev_image_tokens','dev_image_tokens_estimated',
        'dev_image_tokens_reported','dev_image_dimensions_unknown','dev_observe_images_saved')


def record_usage(private, source, values):
    private=Path(private);private.mkdir(parents=True,exist_ok=True)
    with (private/'image-usage.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=private/'image-usage.json'
        state=json.loads(path.read_bytes()) if path.exists() else dict(sources={})
        state['sources'][source]=values
        totals={key:sum(row.get(key,0) for row in state['sources'].values()) for key in FIELDS}
        method=('mixed' if totals['dev_image_tokens_estimated'] and totals['dev_image_tokens_reported'] else
                'estimated' if totals['dev_image_tokens_estimated'] else 'provider_reported' if totals['dev_image_tokens_reported'] else 'none')
        totals.update(dev_image_tokens_method=method,
                      dev_image_token_formula='85 + 170 * ceil(width/512) * ceil(height/512); unknown size: 640x480')
        state['usage']=totals
        atomic_write(private,'image-usage.json',encode(state))
    return totals


def estimate_image(source):
    unknown=0
    try:
        raw=io.BytesIO(base64.b64decode(source.split(',',1)[1])) if isinstance(source,str) and source.startswith('data:') else source
        with Image.open(raw) as image:width,height=image.size
    except (OSError,ValueError,TypeError,IndexError,AttributeError):width,height=640,480;unknown=1
    return 85+170*math.ceil(width/512)*math.ceil(height/512),unknown


def bridge_images(body):
    """Metadata only: never persist image payloads or paths in bridge logs."""
    ids=[];tokens=unknown=0
    def visit(value, identity):
        nonlocal tokens,unknown
        if isinstance(value,list):
            for i,item in enumerate(value):visit(item,identity+':'+str(i))
        elif isinstance(value,dict):
            identity=value.get('call_id') or value.get('id') or identity
            if value.get('type') in ('input_image','image_url'):
                url=value.get('image_url') or value.get('url')
                if isinstance(url,dict):url=url.get('url')
                digest=hashlib.sha256((identity+str(url)).encode()).hexdigest()
                ids.append(digest);cost,missing=estimate_image(url);tokens+=cost;unknown+=missing
            else:
                for key in ('content','output'):visit(value.get(key),identity)
    visit(body.get('input',[]),'input')
    return dict(image_ids=ids,image_inputs=len(ids),image_tokens_estimated=tokens,image_dimensions_unknown=unknown)


def refresh_dev_usage(private, workspace, thread_id):
    """Incremental event/rollout scan. Rollouts cover Codex builds omitting view_image in stdout JSONL."""
    from .run_usage import _codex_sessions, _rollout
    private,workspace=Path(private),Path(workspace)
    state_path=private/'dev-image-scan.json'
    state=json.loads(state_path.read_bytes()) if state_path.exists() else dict(files={})
    paths=list((private/'turns').glob('t*/events.jsonl'))
    rollout=_rollout(thread_id,_codex_sessions()) if thread_id else None
    if rollout:paths.append(rollout)
    for path in paths:
        key=str(path);saved=state['files'].setdefault(key,dict(offset=0,views={}))
        with path.open('rb') as stream:
            stream.seek(saved['offset'])
            while True:
                offset=stream.tell();line=stream.readline()
                if not line or not line.endswith(b'\n'):break
                saved['offset']=stream.tell()
                try:event=json.loads(line)
                except ValueError:continue
                if event.get('type')=='turn.completed':
                    usage=event.get('usage') or {}
                    reported=(usage.get('input_tokens_details') or {}).get('image_tokens',usage.get('image_tokens'))
                    if type(reported) is int and reported>=0:saved['reported']=saved.get('reported',0)+reported
                item=event.get('payload') if event.get('type')=='response_item' else event.get('item',event)
                if not isinstance(item,dict):continue
                # Codex 0.165 Dev calls view_image from its JS exec tool: tools.view_image({path:"..."}) inside one call.
                source=item.get('input') if item.get('type')=='custom_tool_call' else None
                if isinstance(source,str) and 'view_image' in source:
                    for n,name in enumerate(re.findall(r'view_image\(\s*\{\s*["\']?path["\']?\s*:\s*["\']([^"\']+)["\']',source)):
                        cost,missing=estimate_image(workspace/name)
                        saved['views'][f"{item.get('call_id') or item.get('id') or offset}:{n}"]=dict(tokens=cost,unknown=missing)
                    continue
                if (str(item.get('name','')).split('.')[-1]!='view_image'
                        and item.get('type') not in ('image_view','view_image')):continue
                if event.get('type')=='item.started':continue
                arguments=item.get('arguments') or item.get('input') or {}
                if isinstance(arguments,str):
                    try:arguments=json.loads(arguments)
                    except ValueError:arguments={}
                if not isinstance(arguments,dict):arguments={}
                name=arguments.get('path') or item.get('path')
                if not isinstance(name,str):name=None
                cost,missing=estimate_image(workspace/name if name else None)
                identity=item.get('call_id') or item.get('id') or str(offset)
                saved['views'][identity]=dict(tokens=cost,unknown=missing)
    atomic_write(private,'dev-image-scan.json',encode(state))
    # The two logs describe the same calls, with potentially different IDs; choose the richer source.
    events=[row for key,saved in state['files'].items() if key!=str(rollout) for row in saved['views'].values()]
    views=list(state['files'].get(str(rollout),{}).get('views',{}).values())
    if len(events)>len(views):views=events
    values=dict(dev_images_viewed=len(views),dev_image_tokens=sum(r['tokens'] for r in views),
                dev_image_tokens_estimated=sum(r['tokens'] for r in views),
                dev_image_dimensions_unknown=sum(r['unknown'] for r in views))
    reported_files=[saved for saved in state['files'].values() if 'reported' in saved]
    if reported_files:
        reported=sum(saved['reported'] for saved in reported_files)
        covered=sum(row['tokens'] for saved in reported_files for row in saved['views'].values())
        estimated=max(0,values['dev_image_tokens_estimated']-covered)
        values.update(dev_image_tokens=reported+estimated,dev_image_tokens_reported=reported,dev_image_tokens_estimated=estimated)
    ids=set();reported=estimated=unknown=0
    for path in (private/'parcc-bridge').glob('calls.jsonl'):
        for line in path.read_text().splitlines():
            row=json.loads(line)
            if row.get('role','dev') not in ('dev','parcc-lab'):continue
            ids.update(row.get('image_ids',[]))
            usage=row.get('usage') or {}
            cost=(usage.get('prompt_tokens_details') or {}).get('image_tokens',usage.get('image_tokens'))
            if type(cost) is int and cost>=0 and row.get('image_inputs'):reported+=cost
            else:estimated+=row.get('image_tokens_estimated',0)
            unknown+=row.get('image_dimensions_unknown',0)
    if ids:
        values.update(dev_images_viewed=max(len(ids),len(views)),dev_image_tokens=reported+estimated,
            dev_image_tokens_reported=reported,dev_image_tokens_estimated=estimated,dev_image_dimensions_unknown=unknown)
    return record_usage(private,'dev',values)
