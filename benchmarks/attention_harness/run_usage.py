"""Per-run token use for the Analysis page (11-23, yishao: price runs by tokens, per model).

The run list carries `token_usage` for agent runs, read from what the quota monitor already keeps:
- Dev's persistent Codex sessions (agent/private/quota-own.json "threads"): the newest total_token_usage of each
  session's rollout file under CODEX_HOME/sessions, split into input, cached input and output.
- One-shot calls (Eval, Advisor): quota-own.json "call_tokens", a total only (no split is recorded).
- Eval calls, split: private/eval/**/usage.json (eval_usage).
- Advisor answers, split (paper III-B, C_adv): private/help/<execution>/advisor.json (advisor_usage).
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


def _advisor_split(usage):
    """(input, cached_input, output) of one Advisor answer's usage, or None when only a total (or nothing) is recorded.
    Codex answers keep the CLI's own split (codex_usage); OpenAI-style answers say prompt / completion tokens, and their
    cached tokens in prompt_tokens_details (none recorded = none cached)."""
    if not isinstance(usage, dict):return None
    raw = usage.get('codex_usage')
    if isinstance(raw, dict) and type(raw.get('input_tokens')) is int and type(raw.get('output_tokens')) is int:
        return raw['input_tokens'], int(raw.get('cached_input_tokens') or 0), raw['output_tokens']
    if type(usage.get('prompt_tokens')) is int and type(usage.get('completion_tokens')) is int:
        cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens') if isinstance(usage.get('prompt_tokens_details'), dict) else 0
        return usage['prompt_tokens'], int(cached or 0), usage['completion_tokens']
    return None


def advisor_usage(private):
    """The AI Advisor's tokens for one run (paper III-B: C_adv, priced apart from Dev + Eval; 11-29 owner).

    {input, cached_input, output, answers, cached, unsplit, models}: answers = Advisor answers that used tokens, cached =
    answers served from the Advisor's cache (no tokens), unsplit = those
    whose record has no input/output split (the page then says the Advisor cost cannot be separated, it does not guess),
    models = {model: {input, cached_input, output}} so each part is priced at its own model. Not part of the run's $35 limit (TokenCaps.dollars)."""
    total = dict(input=0, cached_input=0, output=0, answers=0, cached=0, unsplit=0, models={})
    for path in sorted((Path(private) / 'help').glob('*/advisor.json')):
        try:row = json.loads(path.read_bytes())
        except (OSError, ValueError):total['unsplit'] += 1;continue
        if not isinstance(row, dict):total['unsplit'] += 1;continue
        usage = row.get('usage')
        if row.get('cache_hit') is True or (isinstance(usage, dict) and not usage):total['cached'] += 1;continue  # no tokens spent
        split = _advisor_split(usage)
        if split is None:total['unsplit'] += 1;continue
        model = str(row.get('model') or '')
        part = total['models'].setdefault(model, dict(input=0, cached_input=0, output=0))
        for key, value in zip(('input', 'cached_input', 'output'), split):
            total[key] += value;part[key] += value
        total['answers'] += 1
    return total


def _help_key(private):
    """Changes whenever an Advisor answer is written (a new help folder, or a file in one)."""
    root = Path(private) / 'help'
    try:entries = list(os.scandir(root))
    except OSError:return ()
    return tuple(sorted((e.name, e.stat().st_mtime_ns) for e in entries if e.is_dir()))


def token_usage(private, home=None):
    """{'dev': {input, cached_input, output, unsplit}, 'calls': total, 'eval': {input, cached_input, output},
    'advisor': advisor_usage(...)} for one run's agent/private folder, or None. calls (Eval + Advisor, a total only) is
    kept for older pages."""
    own = Path(private) / 'quota-own.json'
    images = Path(private) / 'image-usage.json'
    try:stat = own.stat()
    except OSError:stat=None
    try:image_stat=images.stat()
    except OSError:image_stat=None
    if stat is None and image_stat is None:return None
    key = (str(own), stat.st_size if stat else 0, stat.st_mtime_ns if stat else 0,
           image_stat.st_size if image_stat else 0,image_stat.st_mtime_ns if image_stat else 0, _help_key(private))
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
        result = dict(dev=dev, calls=calls, eval=eval_usage(private), advisor=advisor_usage(private))
        if image_stat:result.update(json.loads(images.read_bytes())['usage'])
        _CACHE[key] = result
        return result


def cost_split(usage, roles, dev_model=None):
    """Dollars of one run's tokens, Dev + Eval apart from the Advisor (paper III-B: C_DE and C_adv; 11-29 owner).

    usage is token_usage(); roles is the run's {role: {model}} (locked config agent_provider.roles). Prices are the
    built-in list (dev_agent_token_caps.PRICES); the pages price with the site's daily OpenRouter list instead.
    {c_de, c_adv, c_adv_status}: c_de is None without a price for Dev or Eval; c_adv_status is 'ok', 'none' (no Advisor
    answer used tokens), 'unsplit' (an answer's record has no token split, or the run predates the split: c_adv None,
    never guessed) or 'unpriced' (an Advisor model without a price: c_adv None)."""
    from .dev_agent_token_caps import price
    if not isinstance(usage, dict) or not isinstance(usage.get('dev'), dict):return None
    roles = roles if isinstance(roles, dict) else {}
    model = lambda role:(roles.get(role) or {}).get('model') if isinstance(roles.get(role), dict) else None
    part = lambda x, p:(max(0, int(x.get('input') or 0) - int(x.get('cached_input') or 0)) * p[0] + int(x.get('cached_input') or 0) * p[1]
                        + int(x.get('output') or 0) * p[2]) / 1e6
    dev_price, eval_price = price(dev_model or model('dev')), price(model('eval') or dev_model or model('dev'))
    c_de = None
    if dev_price and eval_price:
        dev = usage['dev']
        calls = part(usage['eval'], eval_price) if isinstance(usage.get('eval'), dict) else int(usage.get('calls') or 0) * eval_price[0] / 1e6
        c_de = part(dev, dev_price) + int(dev.get('unsplit') or 0) * dev_price[0] / 1e6 + calls
    adv = usage.get('advisor')
    if not isinstance(adv, dict) or adv.get('unsplit'):return dict(c_de=c_de, c_adv=None, c_adv_status='unsplit')
    if not adv.get('answers'):return dict(c_de=c_de, c_adv=0.0, c_adv_status='none')
    total = 0.0
    for name, tokens in (adv.get('models') or {}).items():
        p = price(name) or price(model('advisor'))
        if not p:return dict(c_de=c_de, c_adv=None, c_adv_status='unpriced')
        total += part(tokens, p)
    return dict(c_de=c_de, c_adv=total, c_adv_status='ok')
