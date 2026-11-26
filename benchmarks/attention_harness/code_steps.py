"""About ten lines of pseudo-code for the main flow of an agent's policy, tracked as the replay plays (11-26, user:
no function definitions, nothing collapsed; real loops and ifs kept as indentation; readable at a glance).

GLM (PARCC, parcc/GLM) reads the numbered policy once and writes the main flow as short pseudo-code. Each pseudo line
names the source line ranges it stands for. The answer is checked here (ranges inside the file, indentation steps of
one, every main-flow statement that moves the robot inside some line's ranges) and asked once more with the problem
when it fails. Highlighting stays exact: a recorded step carries its call stack of main.py lines (policy_stack), and
the page lights the pseudo line whose ranges contain the innermost of those lines.

Made lazily the first time the Code tab asks for a version, in a background thread, and kept on disk by the code's
sha256 (the same code always gets the same lines; nothing is evicted). While it is being written, or with no key or a
failed answer, the page shows the main flow from the code outline instead.
"""
import ast
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from .code_outline import SDK_GROUPS, outline

MODEL = 'parcc/GLM'
MAX_SOURCE_LINES = 3000
MAX_SOURCE_CHARS = 160_000
MIN_LINES, MAX_LINES = 3, 16
TEXT = 70
RETRY_AFTER_FAILURE = 3600.0
SCHEMA = 'attentionbench.code-pseudo.v5'  # v2: gap before a phase; v3: digits; v4: ~40 characters; v5: [objects]

_RUNNING = set()
_GUARD = threading.Lock()

PROMPT = """You are writing the main flow of a robot policy program as short pseudo-code, so a person watching the
robot's replay video can follow which part is running.

Write about 8 to 12 lines (at most {max_lines}). Rules:
- Describe only what the main flow does, in order. Do not show function definitions, imports or constants; a call
  to a helper is written as what it makes the robot do ("grasp the handle"), not as code.
- Keep the real control flow: write the program's major loops and branches as loops and ifs ("for each stage in
  pre-grasp, descend, lift:", "repeat up to 28 times:", "if the grasp failed:"), and indent the lines inside them by
  one level ("depth" + 1). Minor loops inside helpers are not shown.
- Plain words, short like code: at most 7 words and about 40 characters a line (the panel is narrow), starting
  with the verb ("open the gripper", "push the door 3 cm"). No variable names unless they are words.
- Write every number as digits ("repeat 10 times", "lift 5 cm"), never as words ("ten").
- Put every object, part or place name in square brackets: "open the [gripper]", "push the [fridge door]",
  "drive near the [handle]" (the brackets are shown as colour, not counted in the 40 characters).
- "src" lists the source line ranges the line stands for: for a loop or if, its header line; for an action, the
  main-flow lines that do it (the calls), and the helper's lines if it is a helper.
- Every main-flow line that calls the robot ({calls}) or a helper that moves it must be inside some "src" range.
- Group the lines into 2 to 4 phases (e.g. look, approach, act, check) and put "gap": true on the first line of
  every phase after the first; a blank line is shown there.
- Write it like Python: loops and ifs end with ":" ("for each stage in pre-grasp, descend, lift:", "if not grasped:",
  "else:"), and an early exit is written "stop".

Answer with JSON only, no prose, in exactly this shape:
{{"lines": [{{"depth": 0, "text": "find the [bowl] with the overview camera", "src": [[40, 52]]}},
           {{"depth": 0, "text": "for each stage in pre-grasp, descend, lift:", "src": [[60, 60]], "gap": true}},
           {{"depth": 1, "text": "move the [hand] to the stage pose", "src": [[61, 70], [12, 30]]}}]}}

Program ({n} lines):
{numbered}
"""


def _sdk_call(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
            and node.func.value.id in SDK_GROUPS)


def _main_body(source):
    """[(first, last, moves)] of the main-flow statements; moves: it reaches the robot (an SDK call, directly or through the
    program's own functions). The main flow is the module's top level, or main()'s body when the top level only
    calls it."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    defs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    moving = {name for name, node in defs.items() if any(_sdk_call(s) for s in ast.walk(node))}
    while True:
        more = {name for name, node in defs.items() if name not in moving and any(
            isinstance(s, ast.Call) and isinstance(s.func, ast.Name) and s.func.id in moving for s in ast.walk(node))}
        if not more:
            break
        moving |= more

    def moves(node):
        return any(_sdk_call(s) or (isinstance(s, ast.Call) and isinstance(s.func, ast.Name) and s.func.id in moving)
                   for s in ast.walk(node))

    def only_call(stmt):
        """`main()` or `if __name__ == '__main__': main()` -> 'main'."""
        if isinstance(stmt, ast.If) and len(stmt.body) == 1:
            stmt = stmt.body[0]
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Name) \
                and stmt.value.func.id in defs:
            return stmt.value.func.id
        return None
    top = [s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import,
                                                      ast.ImportFrom))]
    movers = [s for s in top if moves(s)]
    body = top
    if len(movers) == 1 and only_call(movers[0]):
        body = defs[only_call(movers[0])].body
    return [(s.lineno, s.end_lineno, moves(s)) for s in body]


def main_flow(source):
    return [(a, b) for a, b, moving in _main_body(source) if moving]


def main_rows(source, rows):
    """The outline rows of the main flow only (no function definitions), indentation from 0: the page's lines while
    GLM's are not there."""
    spans = [(a, b) for a, b, _ in _main_body(source)]
    kept = [r for r in rows if any(a <= r['line'] <= b for a, b in spans)]
    base = min((r['depth'] for r in kept), default=0)
    return [dict(r, depth=r['depth'] - base) for r in kept]


def prompt(source, rows):
    lines = source.splitlines()
    numbered = '\n'.join(f'{i:>4}| {text}' for i, text in enumerate(lines, 1))
    calls = sorted({c.split('.')[0] + '.…' for r in rows for c in r.get('calls') or ()}) or ['the robot SDK']
    return PROMPT.format(max_lines=MAX_LINES, calls=', '.join(calls), n=len(lines), numbered=numbered)


def _parse(content):
    text = content.strip()
    fence = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('no JSON object in the answer')
    return json.loads(text[start:end + 1])


def check(value, n_lines, flow):
    """The cleaned pseudo-code [{depth, text, src: [[a, b], ...]}], or ValueError naming the first problem."""
    items = value.get('lines') if isinstance(value, dict) else None
    if not isinstance(items, list) or not MIN_LINES <= len(items) <= MAX_LINES + 4:
        raise ValueError(f'"lines" must be a list of {MIN_LINES} to {MAX_LINES} lines')
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f'line {i + 1} is not an object')
        text, depth, src = item.get('text'), item.get('depth', 0), item.get('src')
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f'line {i + 1} has no text')
        if not isinstance(depth, int) or isinstance(depth, bool) or depth < 0:
            raise ValueError(f'line {i + 1} "{text}": depth must be a whole number from 0')
        # Indentation follows the line above: at most one deeper (a slip of more is pulled back, not refused).
        depth = min(depth, (out[-1]['depth'] + 1) if out else 0)
        ranges = []
        for rng in src if isinstance(src, list) else []:
            if isinstance(rng, int) and not isinstance(rng, bool):
                rng = [rng, rng]
            if not (isinstance(rng, list) and len(rng) == 2 and all(isinstance(v, int) and not isinstance(v, bool)
                                                                    for v in rng)):
                continue
            a, b = max(1, min(rng)), min(n_lines, max(rng))
            if a <= b:
                ranges.append([a, b])
        if not ranges:
            raise ValueError(f'line {i + 1} "{text}": "src" needs at least one [first, last] range inside 1-{n_lines}')
        line = dict(depth=depth, text=' '.join(text.split())[:TEXT], src=ranges[:8])
        if item.get('gap') is True and out:
            line['gap'] = True
        out.append(line)
    missing = [f'{a}-{b}' if a != b else str(a) for a, b in flow
               if not any(x <= b and a <= y for line in out for x, y in line['src'])]
    if missing:
        raise ValueError('main-flow lines ' + ', '.join(missing[:10]) + ' move the robot but are in no line\'s "src"')
    return out


def _ask(source, rows, chat):
    flow = main_flow(source)
    n = len(source.splitlines())
    messages = [{'role': 'user', 'content': prompt(source, rows)}]
    problem = None
    for _ in range(2):
        content = chat(messages)
        try:
            return check(_parse(content), n, flow)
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
            lines = _ask(source, rows, chat)
            value = dict(schema=SCHEMA, model=MODEL, made_at=started, seconds=round(time.time() - started, 1),
                         lines=lines)
        except Exception as exc:  # model, network or answer failure: remembered for an hour, the page falls back
            value = dict(schema=SCHEMA, model=MODEL, made_at=started, failed=type(exc).__name__ + ': ' + str(exc)[:300])
        try:
            _write(path, value)
        except OSError:
            pass
    finally:
        with _GUARD:
            _RUNNING.discard(str(path))


def pseudo(cell, source, rows, *, chat=None, wait=False):
    """(state, lines): ('ready', lines) | ('pending', None) | ('unavailable', None). Starts the model at most once
    per code version at a time; a failure is retried after an hour."""
    if source.count('\n') + 1 > MAX_SOURCE_LINES or len(source) > MAX_SOURCE_CHARS or not rows:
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
    if isinstance(value, dict) and isinstance(value.get('lines'), list):
        return 'ready', value['lines']
    if isinstance(value, dict) and value.get('failed') and time.time() - float(value.get('made_at') or 0) < RETRY_AFTER_FAILURE:
        return 'unavailable', None
    with _GUARD:
        if str(path) in _RUNNING:
            return 'pending', None
        _RUNNING.add(str(path))
    if wait:
        _make(path, source, rows, chat)
        return pseudo(cell, source, rows, chat=chat)
    threading.Thread(target=_make, args=(path, source, rows, chat), daemon=True, name='code-pseudo').start()
    return 'pending', None


WATCH_EVERY = 15.0
WATCH_RECENT = 6 * 3600.0
_WATCHING = set()


def _watch_once(runs_root, seen, since):
    """Pseudo-code for every practice and submission policy published since `since`, one at a time (oldest first)."""
    found = []
    for run in runs_root.glob('devexp-*'):
        try:
            if run.stat().st_mtime < since and (run / 'ledger.sqlite3').stat().st_mtime < since:
                continue
        except OSError:
            continue
        for pattern in ('artifacts/*/cells/*/agent/ws/executions/e*/policy.py',
                        'artifacts/*/cells/*/agent/ws/versions/v[0-9][0-9][0-9][0-9]/policy.py'):
            for path in run.glob(pattern):
                if str(path) in seen:
                    continue
                try:
                    mtime = path.stat().st_mtime
                except OSError:
                    continue
                if mtime < since:
                    seen.add(str(path))
                    continue
                found.append((mtime, path))
    for _, path in sorted(found):
        seen.add(str(path))
        try:
            source = path.read_bytes().decode('utf-8', 'replace')
            rows = outline(source)
            if rows:
                pseudo({'artifact_dir': str(path.parents[4])}, source, rows, wait=True)
        except Exception:  # one bad file never stops the watch
            pass


def watch(runs_root):
    """Background: write the pseudo-code of each newly published policy within seconds (needs the PARCC key)."""
    if not (os.environ.get('PARCC_API_KEY') or os.environ.get('LITELLM_KEY')):
        return None
    with _GUARD:
        if str(runs_root) in _WATCHING:
            return None
        _WATCHING.add(str(runs_root))
    since = time.time() - WATCH_RECENT

    def loop():
        seen = set()
        while True:
            try:
                _watch_once(runs_root, seen, since)
            except Exception:
                pass
            time.sleep(WATCH_EVERY)
    thread = threading.Thread(target=loop, daemon=True, name='code-pseudo-watch')
    thread.start()
    return thread


def try_file(path):
    """Manual check: python -m benchmarks.attention_harness.code_steps POLICY.py"""
    source = Path(path).read_text()
    started = time.time()
    lines = _ask(source, outline(source), _parcc_chat)
    print(f'{time.time() - started:.1f}s')
    for line in lines:
        print('    ' * line['depth'] + line['text'] + '   ' + ' '.join(f'{a}-{b}' for a, b in line['src']))


if __name__ == '__main__':
    import sys
    try_file(sys.argv[1])
