"""A short, Python-shaped outline of an agent's policy for the replay panel (11-26, user: the step list should read
like the code that was written, with indentation, but without every detail).

Kept: functions, loops, ifs, try/except, returns, every robot SDK call, calls to the policy's own functions, the
agent's comments and its print messages (often the clearest statement of intent). Folded: runs of other statements
(maths, variable setup) become one grey row naming what they set. Each row keeps its source line range, so a recorded
step's policy_line (agent_policy_worker records it, 11-26) lands on exactly one row.

Pure function of the source text; no model, no execution. Unparseable code returns None (the page keeps the step list).
"""
import ast
import io
import tokenize

SDK_GROUPS = frozenset({'sensors', 'arm', 'gripper', 'base', 'yolo', 'left_arm', 'right_arm', 'left_gripper',
                        'right_gripper', 'bimanual', 'torso', 'head'})
MAX_ROWS = 800
TEXT = 110


def _short(node, limit=TEXT):
    try:
        text = ast.unparse(node)
    except Exception:  # pragma: no cover - ast.unparse handles every parsed node
        return '…'
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _robot_calls(node):
    """SDK calls inside a node, outermost first: ['arm.move_to_pose', ...]."""
    out = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name) \
                and sub.func.value.id in SDK_GROUPS:
            out.append(f'{sub.func.value.id}.{sub.func.attr}')
    return out


def _own_calls(node, own):
    return [sub.func.id for sub in ast.walk(node)
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in own]


def _print_text(node):
    """The literal text of print("...") / print(f"...", x), or None."""
    if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
            and node.value.func.id == 'print' and node.value.args):
        return None
    parts = []
    for arg in node.value.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            parts.append(arg.value)
        elif isinstance(arg, ast.JoinedStr):
            parts.append(''.join(v.value if isinstance(v, ast.Constant) else '{' + _short(v.value, 30) + '}'
                                 for v in arg.values))
        else:
            parts.append('{' + _short(arg, 30) + '}')
    text = ' '.join(p.strip() for p in parts if p.strip())
    return text[:TEXT] if text else None


def _targets(node):
    names = []
    for target in getattr(node, 'targets', None) or [getattr(node, 'target', None)]:
        if target is None:
            continue
        for sub in ast.walk(target):
            if isinstance(sub, ast.Name) and sub.id not in names:
                names.append(sub.id)
    return names


def _labelled_items(iterable):
    """('Side approach', 0.1, ...), ('Insert ...', ...) -> ['Side approach', 'Insert ...'] when every item starts with text."""
    if not isinstance(iterable, (ast.Tuple, ast.List)) or len(iterable.elts) < 2:
        return None
    labels = []
    for item in iterable.elts:
        head = item.elts[0] if isinstance(item, (ast.Tuple, ast.List)) and item.elts else item
        if not (isinstance(head, ast.Constant) and isinstance(head.value, str)):
            return None
        labels.append(head.value)
    return labels


def _comments(source):
    """Whole-line comments: {line: (column, text)}."""
    found = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT and not tok.line[:tok.start[1]].strip():
                text = tok.string.lstrip('#').strip()
                if text and not text.startswith('!'):
                    found[tok.start[0]] = (tok.start[1], text[:TEXT])
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return found


def outline(source):
    """Rows {line, end, depth, kind, text[, calls]} in source order, or None when the source does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    defs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    own = set(defs)
    # Functions that reach the robot, directly or through other own functions; the rest are helpers and fold to one row.
    moving = {name for name, node in defs.items() if _robot_calls(node)}
    while True:
        more = {name for name, node in defs.items() if name not in moving and set(_own_calls(node, own)) & moving}
        if not more:
            break
        moving |= more
    comments = _comments(source)
    rows = []

    def add(node_or_line, end, depth, kind, text, calls=None):
        line = node_or_line if isinstance(node_or_line, int) else node_or_line.lineno
        row = dict(line=line, end=max(line, end), depth=depth, kind=kind, text=text)
        if calls:
            row['calls'] = calls
        rows.append(row)

    lines = source.splitlines()

    def header_end(node):
        """Last line of a compound statement's header: the first line from its start whose code ends with ':'
        (a header can span lines; comments between the header and the body belong to the body)."""
        body = getattr(node, 'body', None)
        last = (body[0].lineno - 1) if body else node.lineno
        for n in range(node.lineno, max(node.lineno, last) + 1):
            code = lines[n - 1].split('#', 1)[0].rstrip() if n - 1 < len(lines) else ''
            if code.endswith(':'):
                return n
        return node.lineno

    def comments_between(lo, hi, depth):
        for line in sorted(k for k in comments if lo <= k < hi):
            add(line, line, depth, 'comment', comments.pop(line)[1])

    def body(stmts, depth, after_line):
        pending = []  # folded statements waiting to become one row

        def flush():
            if not pending:
                return
            names = []
            for s in pending:
                for n in _targets(s):
                    if n not in names:
                        names.append(n)
            lines = sum(s.end_lineno - s.lineno + 1 for s in pending)
            label = ('set ' + ', '.join(names[:4]) + (' …' if len(names) > 4 else '')) if names else 'compute'
            add(pending[0].lineno, pending[-1].end_lineno, depth, 'fold',
                f'{label}  ({lines} line{"s" if lines != 1 else ""})')
            pending.clear()

        cursor = after_line
        for stmt in stmts:
            if any(cursor < k < stmt.lineno for k in comments):
                flush()
                comments_between(cursor + 1, stmt.lineno, depth)
            cursor = stmt.end_lineno
            robot, mine = _robot_calls(stmt), _own_calls(stmt, own)
            said = _print_text(stmt)
            simple = not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.For, ast.AsyncFor,
                                           ast.While, ast.If, ast.Try, ast.With, ast.AsyncWith)) and \
                not (hasattr(ast, 'TryStar') and isinstance(stmt, ast.TryStar))
            if simple and not robot and not mine and said is None and not isinstance(
                    stmt, (ast.Return, ast.Break, ast.Continue, ast.Raise)):
                if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    continue
                pending.append(stmt)
                continue
            flush()
            if said is not None and not robot:
                add(stmt, stmt.end_lineno, depth, 'say', said)
            elif simple:
                kind = 'robot' if robot else 'call' if mine else 'flow'
                add(stmt, stmt.end_lineno, depth, kind, _short(stmt), robot or None)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name not in moving:
                args = ', '.join(a.arg for a in stmt.args.args)
                lines = stmt.end_lineno - stmt.lineno + 1
                for line in [k for k in comments if stmt.lineno <= k <= stmt.end_lineno]:
                    comments.pop(line)
                add(stmt, stmt.end_lineno, depth, 'fold', f'def {stmt.name}({args}):  helper, {lines} lines')
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = ', '.join(a.arg for a in stmt.args.args)
                add(stmt, header_end(stmt), depth, 'def', f'def {stmt.name}({args}):')
                body(stmt.body, depth + 1, header_end(stmt))
            elif isinstance(stmt, ast.ClassDef):
                add(stmt, header_end(stmt), depth, 'def', f'class {stmt.name}:')
                body(stmt.body, depth + 1, header_end(stmt))
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                labels = _labelled_items(stmt.iter)
                target = _short(stmt.target, 40)
                text = (f'for {target} in: ' + ' → '.join(labels))[:TEXT * 2] if labels else \
                    f'for {target} in {_short(stmt.iter, 70)}:'
                add(stmt, header_end(stmt), depth, 'loop', text, _robot_calls(stmt.iter) or None)
                body(stmt.body, depth + 1, header_end(stmt))
                if stmt.orelse:
                    add(stmt.orelse[0].lineno, stmt.orelse[0].lineno, depth, 'flow', 'else:')
                    body(stmt.orelse, depth + 1, stmt.orelse[0].lineno - 1)
            elif isinstance(stmt, ast.While):
                add(stmt, header_end(stmt), depth, 'loop', f'while {_short(stmt.test, 80)}:',
                    _robot_calls(stmt.test) or None)
                body(stmt.body, depth + 1, header_end(stmt))
            elif isinstance(stmt, ast.If):
                node, word = stmt, 'if'
                while True:
                    add(node, header_end(node), depth, 'if', f'{word} {_short(node.test, 90)}:',
                        _robot_calls(node.test) or None)
                    body(node.body, depth + 1, header_end(node))
                    if node.orelse:
                        nested = node.orelse[0]
                        if len(node.orelse) == 1 and isinstance(nested, ast.If) and _is_elif(source, nested):
                            node, word = nested, 'elif'
                            continue
                        line = node.orelse[0].lineno - 1
                        add(line, line, depth, 'if', 'else:')
                        body(node.orelse, depth + 1, line)
                    break
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                add(stmt, header_end(stmt), depth, 'flow', f'with {", ".join(_short(i, 50) for i in stmt.items)}:')
                body(stmt.body, depth + 1, header_end(stmt))
            else:  # Try / TryStar
                add(stmt, stmt.lineno, depth, 'flow', 'try:')
                body(stmt.body, depth + 1, stmt.lineno)
                for handler in stmt.handlers:
                    what = f' {_short(handler.type, 50)}' if handler.type is not None else ''
                    add(handler, handler.lineno, depth, 'flow', f'except{what}:')
                    body(handler.body, depth + 1, handler.lineno)
                for part, word in ((stmt.orelse, 'else:'), (stmt.finalbody, 'finally:')):
                    if part:
                        line = part[0].lineno - 1
                        add(line, line, depth, 'flow', word)
                        body(part, depth + 1, line)
        flush()

    body(tree.body, 0, 0)
    for line in sorted(comments):  # trailing comments at the end of a block
        col, text = comments[line]
        add(line, line, 0, 'comment', text)
    rows.sort(key=lambda r: (r['line'], r['depth']))
    if len(rows) > MAX_ROWS:
        rows = rows[:MAX_ROWS] + [dict(line=rows[MAX_ROWS]['line'], end=rows[-1]['end'], depth=0, kind='fold',
                                       text=f'… {len(rows) - MAX_ROWS} more rows not shown')]
    return rows


def _is_elif(source, node):
    """An If in an else branch that was written as `elif` (same line starts with 'elif')."""
    try:
        line = source.splitlines()[node.lineno - 1]
    except IndexError:
        return False
    return line.lstrip().startswith('elif')
