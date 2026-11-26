"""Per-run token use for the Analysis page (11-23, yishao: price runs by tokens, per model).

The run list carries `token_usage` for agent runs, read from what the quota monitor already keeps:
- Dev's persistent Codex sessions (agent/private/quota-own.json "threads"): the newest total_token_usage of each
  session's rollout file under CODEX_HOME/sessions, split into input, cached input and output.
- One-shot calls (Eval, Advisor): quota-own.json "call_tokens", a total only (no split is recorded).
Results are cached in memory by the quota file's size and mtime, so the run list reads one stat per run and a
rollout tail only when a run's usage changed. Nothing is written.
"""
import json
import os
import threading
from pathlib import Path

from .dev_agent_quota import ROLLOUT_TAIL_BYTES

_CACHE = {}
_LOCK = threading.Lock()
_INDEX = {'root': None, 'paths': {}}


def _codex_sessions(home=None):
    root = Path(home).expanduser() if home is not None else Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    return root / 'sessions'


def _rollout(thread_id, sessions):
    """The rollout file of a Codex session; the index is rebuilt when a thread is not in it."""
    if _INDEX['root'] != sessions or thread_id not in _INDEX['paths']:
        paths = {}
        if sessions.is_dir():
            for path in sessions.rglob('rollout-*.jsonl'):
                paths[path.name[-42:-6]] = path
        _INDEX.update(root=sessions, paths=paths)
    return _INDEX['paths'].get(thread_id)


def _last_usage(path):
    """The newest total_token_usage in a rollout (read from the end), or None."""
    try:
        size = path.stat().st_size
        for span in (ROLLOUT_TAIL_BYTES, size):
            with path.open('rb') as stream:
                stream.seek(max(0, size - span));lines = stream.read().split(b'\n')
            for line in reversed(lines):
                if b'"total_token_usage"' not in line:continue
                try:usage = ((json.loads(line).get('payload') or {}).get('info') or {}).get('total_token_usage')
                except ValueError:continue  # the first line of a tail can be cut
                if isinstance(usage, dict):return usage
            if span >= size:break
    except OSError:
        return None
    return None


def eval_usage(private):
    """{input, cached_input, output} of every Eval call of a run (11-26, user: a run's cost is Dev + Eval, not the Advisor).

    Each Eval call keeps its own split: private/eval/<version>/usage.json ({"usage": {...}}), the extra scenes'
    scene-N/usage.json, and the short plain-language summaries (plain-usage.json, bare). quota-own.json keeps only a
    total, which priced every token as new input (a run showed $128 for about $33)."""
    total = dict(input=0, cached_input=0, output=0)
    root = Path(private) / 'eval'
    for path in list(root.glob('**/usage.json')) + list(root.glob('**/plain-usage.json')):
        try:row = json.loads(path.read_bytes())
        except (OSError, ValueError):continue
        usage = row.get('usage') if isinstance(row, dict) and isinstance(row.get('usage'), dict) else row
        if not isinstance(usage, dict) or type(usage.get('input_tokens')) is not int:continue
        total['input'] += usage['input_tokens'];total['cached_input'] += int(usage.get('cached_input_tokens') or 0)
        total['output'] += int(usage.get('output_tokens') or 0)
    return total


def token_usage(private, home=None):
    """{'dev': {input, cached_input, output, unsplit}, 'calls': total, 'eval': {input, cached_input, output}} for one
    run's agent/private folder, or None. calls (Eval + Advisor, a total only) is kept for older pages."""
    own = Path(private) / 'quota-own.json'
    images = Path(private) / 'image-usage.json'
    try:stat = own.stat()
    except OSError:stat=None
    try:image_stat=images.stat()
    except OSError:image_stat=None
    if stat is None and image_stat is None:return None
    key = (str(own), stat.st_size if stat else 0, stat.st_mtime_ns if stat else 0,
           image_stat.st_size if image_stat else 0,image_stat.st_mtime_ns if image_stat else 0)
    with _LOCK:
        if key in _CACHE:return _CACHE[key]
        try:data = json.loads(own.read_bytes()) if stat else {}
        except (OSError, ValueError):return None
        sessions = _codex_sessions(home)
        dev = dict(input=0, cached_input=0, output=0, unsplit=0)
        for thread_id, thread in (data.get('threads') or {}).items():
            path = _rollout(thread_id, sessions)
            usage = _last_usage(path) if path else None
            if usage and isinstance(usage.get('input_tokens'), int):
                dev['input'] += usage['input_tokens'];dev['cached_input'] += int(usage.get('cached_input_tokens') or 0)
                dev['output'] += int(usage.get('output_tokens') or 0)
            else:
                dev['unsplit'] += int(thread.get('tokens') or 0)
        calls = int(data.get('call_tokens') or 0)
        result = dict(dev=dev, calls=calls, eval=eval_usage(private))
        if image_stat:result.update(json.loads(images.read_bytes())['usage'])
        _CACHE[key] = result
        return result
