"""Disposable operator projections, outside run directories. No authoritative evidence lives here."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from functools import lru_cache

MAX_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 128
_WRITES = {}


@lru_cache(maxsize=1)
def code_digest():
    # Include all harness builders and their local helpers, not just the entry point.
    root = Path(__file__).parent
    h = hashlib.sha256()
    for path in sorted(root.rglob('*.py')):
        if 'tests' in path.parts or 'protocol' in path.parts:continue
        h.update(str(path.relative_to(root)).encode());h.update(path.read_bytes())
    return h.hexdigest()


def directory(store):
    configured = os.environ.get('ATTENTIONBENCH_VIEW_CACHE')
    source = Path(getattr(store, 'view_source_path', store.path)).resolve()
    target=Path(configured).expanduser() if configured else source.parent.parent/'.view-cache'
    if target.resolve().is_relative_to(source.parent):raise ValueError('view cache must be outside the run directory')
    return target


def cache_key(key):
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()


def _folder(store, namespace):
    base = directory(store)
    return base/namespace if namespace else base


def load(store, key, *, namespace=None):
    """namespace: a subfolder with its own bounds (11-28: finished runs' first-screen files and run-list rows), so one
    kind of entry never evicts another."""
    try:
        path = _folder(store, namespace)/(cache_key(key)+'.json')
        if path.stat().st_size > MAX_BYTES:return None
        entry = json.loads(path.read_bytes())
        if entry['key'] != cache_key(key):return None
        value = entry['value']
        if hashlib.sha256(json.dumps(value,ensure_ascii=False,allow_nan=False).encode()).hexdigest()!=entry['sha256']:return None
        return value
    except (OSError, ValueError, KeyError, TypeError, RecursionError):return None


def save(store, key, value, *, namespace=None, max_entries=None, max_bytes=None):
    max_entries = MAX_ENTRIES if max_entries is None else max_entries  # read at call time (tests and callers may lower them)
    max_bytes = MAX_BYTES if max_bytes is None else max_bytes
    try:target = _folder(store, namespace)
    except (OSError,ValueError):return
    try:
        raw = json.dumps(value,ensure_ascii=False,allow_nan=False).encode()
        entry = json.dumps(dict(key=cache_key(key),sha256=hashlib.sha256(raw).hexdigest(),value=value),ensure_ascii=False,allow_nan=False).encode()
    except (ValueError,TypeError,RecursionError,OverflowError):return
    if len(entry)>min(MAX_BYTES,max_bytes):return
    temporary=None
    try:
        target.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.NamedTemporaryFile(dir=target,prefix='.pending-',delete=False) as f:
            temporary=Path(f.name);f.write(entry);f.flush()
            if not namespace:os.fsync(f.fileno())  # a namespace entry is re-checked by its digest on load; a torn one is a miss
        os.replace(temporary,target/(cache_key(key)+'.json'))
        # A namespace holds thousands of entries and a deploy warms them in a row: listing the folder on every write
        # would be quadratic, so it is trimmed on every 64th write (bounds overshoot by at most 63 entries).
        if namespace:
            _WRITES[namespace]=_WRITES.get(namespace,0)+1
            if _WRITES[namespace]%64:return
        entries=sorted(((p.stat().st_mtime_ns,p,p.stat().st_size) for p in target.glob('*.json')),reverse=True)
        total=0
        for index,(_,path,size) in enumerate(entries):
            total+=size
            if index>=max_entries or total>max_bytes:path.unlink(missing_ok=True)
    except (OSError,ValueError):pass  # Cache failures never prevent the verified projection.
    finally:
        if temporary is not None:
            try:temporary.unlink(missing_ok=True)
            except OSError:pass
