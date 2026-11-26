"""Plain-English steps of an agent's policy for the replay panel (11-26, user: long code reads badly; functions closed,
and an LLM names the parts while code does the matching).

GLM (PARCC, parcc/GLM) reads the numbered policy once and returns a short tree of steps, each a title and a line range.
The answer is checked here (ranges inside the file, children inside their parent, siblings in order and apart, every
robot SDK call inside some top-level step) and asked once more with the problem when it fails. Highlighting stays
exact: a recorded step's policy_line belongs to whichever step range contains it; the model only names and groups.

Made lazily the first time the Code tab asks for a version, in a background thread, and kept on disk by the code's
sha256 (the same code always gets the same steps; nothing is evicted). While it is being written, or when there is no
key or the model fails, the page builds closed steps from the outline itself.
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from .code_outline import outline

MODEL = 'parcc/GLM'
MAX_SOURCE_LINES = 3000
MAX_SOURCE_CHARS = 160_000
MAX_STEPS = 14
MAX_CHILDREN = 8
TITLE = 70
RETRY_AFTER_FAILURE = 3600.0
SCHEMA = 'attentionbench.code-steps.v1'

_RUNNING = set()
_GUARD = threading.Lock()

PROMPT = """You are labelling a robot policy program so a person watching its replay can follow along.
Read the numbered Python below and split it into the few steps a person would name when describing what the robot
does, in the order it does them. Each step is a short plain-English title (at most 8 words, no code, no function
names unless they are words) and the inclusive range of source lines it covers.

Rules:
- 3 to {max_steps} top-level steps. A step may have up to {max_children} sub-steps when it has clear parts.
- Sub-step ranges lie inside their step. Siblings are in line order and do not overlap.
- Helper functions that the main flow calls may be their own steps (titled by what they make the robot do).
- Every line that calls the robot ({calls}) must be inside some top-level step.
- Skip imports and constants; you do not need to cover every line.

Answer with JSON only, no prose, in exactly this shape:
{{"steps": [{{"title": "Find the bowl", "lines": [12, 30]}},
           {{"title": "Pick it up", "lines": [31, 70], "children": [{{"title": "Open the hand", "lines": [33, 35]}}]}}]}}

Program ({n} lines):
{numbered}
"""


def _robot_lines(rows):
    return sorted({r['line'] for r in rows if r.get('calls')})


def prompt(source, rows):
    lines = source.splitlines()
    numbered = '\n'.join(f'{i:>4}| {text}' for i, text in enumerate(lines, 1))
    calls = sorted({c.split('.')[0] + '.…' for r in rows for c in r.get('calls') or ()}) or ['the robot SDK']
    return PROMPT.format(max_steps=MAX_STEPS, max_children=MAX_CHILDREN, calls=', '.join(calls), n=len(lines),
                         numbered=numbered)


def _parse(content):
    text = content.strip()
    fence = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('no JSON object in the answer')
    return json.loads(text[start:end + 1])


def check(value, n_lines, robot_lines):
    """The cleaned step tree, or ValueError naming the first problem (fed back to the model once)."""
    steps = value.get('steps') if isinstance(value, dict) else None
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS + 4:
        raise ValueError(f'"steps" must be a list of 1 to {MAX_STEPS} steps')

    def clean(items, lo, hi, depth, where):
        out, last = [], lo - 1
        items = sorted((x for x in items if isinstance(x, dict)), key=lambda x: (x.get('lines') or [0])[0]
                       if isinstance((x.get('lines') or [0])[0], int) else 0)
        for i, item in enumerate(items):
            title, rng = item.get('title'), item.get('lines')
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f'{where} item {i + 1} has no title')
            if not (isinstance(rng, list) and len(rng) == 2 and all(isinstance(v, int) and not isinstance(v, bool)
                                                                    for v in rng)):
                raise ValueError(f'{where} "{title}": "lines" must be [first, last] integers')
            a, b = rng
            if depth and (a > b or b < lo or a > hi):
                continue  # a sub-step outside its step (often the helper it calls): dropped, the step still stands
            if a > b or b < lo or a > hi:
                raise ValueError(f'{where} "{title}": lines {a}-{b} must lie within {lo}-{hi}')
            # Small slips are trimmed, not refused: a range spilling past its parent or into the previous sibling
            # keeps its own part; one left empty is dropped.
            a, b = max(a, lo, last + 1), min(b, hi)
            if a > b:
                continue
            last = b
            row = dict(title=' '.join(title.split())[:TITLE], line=a, end=b)
            kids = item.get('children') or []
            if kids and depth == 0 and isinstance(kids, list):  # deeper levels are ignored
                row['children'] = clean(kids[:MAX_CHILDREN + 4], a, b, depth + 1, f'sub-step of "{title}"')
                if not row['children']:
                    del row['children']
            out.append(row)
        return out

    tree = clean(steps, 1, n_lines, 0, 'step')
    if not tree:
        raise ValueError('no usable steps')
    missing = [line for line in robot_lines if not any(s['line'] <= line <= s['end'] for s in tree)]
    if missing:
        raise ValueError('robot calls on lines ' + ', '.join(map(str, missing[:12])) + ' are outside every step')
    return tree


def _ask(source, rows, chat):
    robot = _robot_lines(rows)
    n = len(source.splitlines())
    messages = [{'role': 'user', 'content': prompt(source, rows)}]
    problem = None
    for _ in range(2):
        content = chat(messages)
        try:
            return check(_parse(content), n, robot)
        except (ValueError, TypeError) as exc:
            problem = str(exc)
            messages += [{'role': 'assistant', 'content': content[:20000]},
                         {'role': 'user', 'content': f'That answer has a problem: {problem}. '
                                                     'Answer again with the corrected JSON only.'}]
    raise ValueError(problem or 'no valid answer')


def _parcc_chat(messages):
    from .parcc_client import ParccClient
    reply = ParccClient(timeout_seconds=240.0).chat(model=MODEL, messages=messages, max_tokens=6000,
                                                    temperature=0.0, reasoning_effort='low')
    return reply.content


def cache_dir(cell):
    """Kept beside the view cache but in its own folder (the view cache evicts; these are worth keeping)."""
    configured = os.environ.get('ATTENTIONBENCH_VIEW_CACHE')
    if configured:
        return Path(configured).expanduser() / 'code-steps'
    runs = [p for p in Path(cell.get('artifact_dir', '/missing')).parents if p.name.startswith('devexp-')]
    # artifact_dir is runs/devexp-X/artifacts/devexp-X/cells/..: the outermost devexp- folder is the run
    return runs[-1].parent / '.view-cache' / 'code-steps' if runs else None


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    pending = path.with_name('.pending-' + path.name + f'.{os.getpid()}.{threading.get_ident()}')
    pending.write_text(json.dumps(value, ensure_ascii=False))
    os.replace(pending, path)


def _make(path, source, rows, chat):
    try:
        started = time.time()
        try:
            tree = _ask(source, rows, chat)
            value = dict(schema=SCHEMA, model=MODEL, made_at=started, seconds=round(time.time() - started, 1),
                         steps=tree)
        except Exception as exc:  # model, network or answer failure: remembered for an hour, the page falls back
            value = dict(schema=SCHEMA, model=MODEL, made_at=started, failed=type(exc).__name__ + ': ' + str(exc)[:300])
        try:
            _write(path, value)
        except OSError:
            pass
    finally:
        with _GUARD:
            _RUNNING.discard(str(path))


def steps(cell, source, rows, *, chat=None, wait=False):
    """(state, steps): ('ready', tree) | ('pending', None) | ('unavailable', None). Starts the model at most once per
    code version at a time; a failure is retried after an hour."""
    lines = source.count('\n') + 1
    if lines > MAX_SOURCE_LINES or len(source) > MAX_SOURCE_CHARS or not rows:
        return 'unavailable', None
    if chat is None:
        if not (os.environ.get('PARCC_API_KEY') or os.environ.get('LITELLM_KEY')):
            return 'unavailable', None
        chat = _parcc_chat
    folder = cache_dir(cell)
    if folder is None:
        return 'unavailable', None
    path = folder / (hashlib.sha256((SCHEMA + MODEL + source).encode()).hexdigest() + '.json')
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        value = None
    if isinstance(value, dict) and isinstance(value.get('steps'), list):
        return 'ready', value['steps']
    if isinstance(value, dict) and value.get('failed') and time.time() - float(value.get('made_at') or 0) < RETRY_AFTER_FAILURE:
        return 'unavailable', None
    with _GUARD:
        if str(path) in _RUNNING:
            return 'pending', None
        _RUNNING.add(str(path))
    if wait:
        _make(path, source, rows, chat)
        return steps(cell, source, rows, chat=chat)
    threading.Thread(target=_make, args=(path, source, rows, chat), daemon=True, name='code-steps').start()
    return 'pending', None


def try_file(path):
    """Manual check: python -m benchmarks.attention_harness.code_steps POLICY.py"""
    source = Path(path).read_text()
    rows = outline(source)
    started = time.time()
    tree = _ask(source, rows, _parcc_chat)
    print(f'{time.time() - started:.1f}s')
    for s in tree:
        print(f"{s['line']:>4}-{s['end']:<4} {s['title']}")
        for c in s.get('children', []):
            print(f"      {c['line']:>4}-{c['end']:<4} {c['title']}")


if __name__ == '__main__':
    import sys
    try_file(sys.argv[1])
