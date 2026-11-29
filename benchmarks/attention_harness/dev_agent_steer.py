"""'You or the agent, anytime' (policy shared_help, owner 11-29): the person writes to Dev at any moment.

Owner: "让人能够像和coding agent一样 随时能打断 在发送hint这样子，相当于和 robo agent有对话 能一来一回".

Dev runs as `codex exec`, so a running turn cannot be typed into. A message is queued in the run's private folder and
reaches Dev at its next step: attached to the response of its next devtool call (the broker), or put in the next turn's
prompt (the loop). "Interrupt now" asks the loop to end the running turn so the next one starts with the message.
Dev answers with `devtool.py reply`; its answer acknowledges every message delivered before it.

Files (private/steer/), each written once; the first delivery claim wins (os.link), so a message is delivered once:
  mNNNNNN.json            the person's message (text, when, who, interrupt, compose seconds)
  mNNNNNN.delivered.json  where and when Dev got it (via request id, turn or interrupt)
  dNNNNNN.json            one Dev reply (text, follow-up question or not, which messages it acknowledges)
"""
import json
import os
import re
import tempfile
import time
from pathlib import Path

from .core.dev_store import DevConflict
from .dev_help import public_screen, withhold_words

POLICY = 'shared_help'
MAX_TEXT = 2000
MAX_REPLY = 600
FOLDER = 'steer'
_MESSAGE = re.compile(r'm(\d{6})\.json')
_REPLY = re.compile(r'd(\d{6})\.json')


def _root(private):
    root = Path(private)/FOLDER;root.mkdir(parents=True, exist_ok=True);return root


def _read(path):
    try:return json.loads(path.read_bytes())
    except (OSError, ValueError):return None


def _claim(path, value):
    """Write value at path only if nothing is there. True when this call wrote it."""
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False);name = stream.name
    try:
        os.link(name, path);return True
    except FileExistsError:
        return False
    finally:
        os.unlink(name)


def _next(root, prefix, value):
    """The next free number for prefix; numbers are never reused, even when two writers race."""
    numbers = [int(m[1]) for p in root.iterdir() for m in [re.fullmatch(prefix+r'(\d{6})\.json', p.name)] if m]
    n = max(numbers, default=0)+1
    while True:
        value = dict(value, id='%s%06d' % (prefix, n))
        if _claim(root/('%s%06d.json' % (prefix, n)), value):return value
        n += 1


def _messages(root):
    return sorted((p for p in root.iterdir() if _MESSAGE.fullmatch(p.name)), key=lambda p: p.name)


def send(private, content, *, interrupt=False, replied_by='operator', compose_seconds=None, clock=time.time):
    """One message from the person. Reserved words are replaced, never refused (standards/reserved-words.md)."""
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_TEXT:
        raise ValueError(f'A message is 1 to {MAX_TEXT} characters.')
    if type(interrupt) is not bool:raise ValueError('interrupt must be a boolean.')
    if not isinstance(replied_by, str) or not replied_by.strip():raise ValueError('Message sender is required.')
    if compose_seconds is not None and (type(compose_seconds) not in (int, float) or not 0 <= compose_seconds <= 86400):
        raise ValueError('compose_seconds must be 0 to 86400.')
    root = _root(private)
    if (root/'closed.json').exists():raise DevConflict('This run has ended; messages are closed.')
    text = withhold_words(content.strip());public_screen(text)
    row = _next(root, 'm', dict(text=text, at=clock(), by=replied_by, interrupt=interrupt, initiated_by='person',
                                **({'compose_seconds':round(float(compose_seconds), 1)} if compose_seconds is not None else {})))
    return dict(status='queued', id=row['id'], interrupt=interrupt)


def queued(private):
    """Messages not yet delivered, oldest first."""
    root = Path(private)/FOLDER
    if not root.is_dir():return []
    return [row for p in _messages(root) if not p.with_suffix('.delivered.json').exists() for row in [_read(p)] if row]


def interrupt_requested(private):
    return any(row.get('interrupt') for row in queued(private))


def take(private, via, *, clock=time.time):
    """Claim every queued message for one delivery point (a devtool response 'request:<id>', or 'turn:tNNNNNN').

    Returns what Dev should read now, in order. A message another delivery already claimed is skipped."""
    root = Path(private)/FOLDER
    if not root.is_dir():return []
    out = []
    for path in _messages(root):
        row = _read(path)
        if row and _claim(path.with_suffix('.delivered.json'), dict(at=clock(), via=via)):
            out.append(dict(id=row['id'], text=row['text'], at=row['at'], interrupt=bool(row.get('interrupt'))))
    return out


def for_dev(rows):
    """How delivered messages read to Dev, in a devtool response or a turn prompt."""
    if not rows:return ''
    lines = ['MESSAGE FROM THE PERSON WATCHING THIS RUN (policy: anytime). Read it before your next step, then answer '
             'briefly with: devtool.py reply --text "<what you understood and what you will change>" (add --ask if you '
             'need to ask them something back). Keep working after replying; do not wait for them.']
    lines += ['[%s] %s' % (row['id'], row['text']) for row in rows]
    return '\n'.join(lines)


def reply(private, text, *, ask=False, request_id=None, clock=time.time):
    """Dev's answer. It acknowledges every message delivered before it and not yet acknowledged."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_REPLY:
        raise ValueError(f'reply text is 1 to {MAX_REPLY} characters')
    if type(ask) is not bool:raise ValueError('ask must be a boolean')
    root = _root(private)
    done = {m for p in root.iterdir() if _REPLY.fullmatch(p.name) for m in (_read(p) or {}).get('acknowledges', [])}
    open_ids = [p.stem for p in _messages(root) if p.with_suffix('.delivered.json').exists() and p.stem not in done]
    row = _next(root, 'd', dict(text=text.strip(), ask=ask, at=clock(), acknowledges=open_ids,
                                **({'request_id':request_id} if request_id else {})))
    return dict(reply_id=row['id'], acknowledges=open_ids)


def close(private, *, clock=time.time):
    """The run ended: no new messages. Queued ones stay queued (shown as never delivered)."""
    _claim(_root(private)/'closed.json', dict(at=clock()))


def thread(private):
    """The whole conversation for the page, in time order: the person's messages with their state, and Dev's replies."""
    root = Path(private)/FOLDER
    if not root.is_dir():return None
    acks = {}
    replies = []
    for path in sorted(p for p in root.iterdir() if _REPLY.fullmatch(p.name)):
        row = _read(path)
        if not row:continue
        replies.append(dict(kind='dev', id=row['id'], text=row['text'], ask=bool(row.get('ask')), at=row['at'],
                            acknowledges=list(row.get('acknowledges', []))))
        for m in row.get('acknowledges', []):acks.setdefault(m, (row['id'], row['at']))
    messages = []
    for path in _messages(root):
        row = _read(path)
        if not row:continue
        got = _read(path.with_suffix('.delivered.json'))
        state = 'acknowledged' if row['id'] in acks else 'delivered' if got else 'queued'
        item = dict(kind='person', id=row['id'], text=row['text'], at=row['at'], interrupt=bool(row.get('interrupt')),
                    state=state, compose_seconds=row.get('compose_seconds'))
        if got:item.update(delivered_at=got['at'], delivered_via=('interrupt' if row.get('interrupt') and str(got.get('via','')).startswith('turn:') else
                                                                  'step' if str(got.get('via','')).startswith('request:') else 'turn'))
        if row['id'] in acks:item.update(acknowledged_by=acks[row['id']][0], acknowledged_at=acks[row['id']][1])
        messages.append(item)
    rows = sorted(messages+replies, key=lambda r: (r['at'], r['kind'] == 'dev'))
    return dict(rows=rows, open=not (root/'closed.json').exists(),
                count=len(messages), compose_seconds=round(sum(m.get('compose_seconds') or 0 for m in messages), 1))
