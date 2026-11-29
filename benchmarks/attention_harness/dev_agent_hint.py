"""A drawn ("DIY") hint from a person: a moment of the run, numbered marks on the scene, a picture and words.

Owner 11-28 ("DIY hint"): the person can point at the exact moment on the run's timeline, draw on the scene (3D view by
default, or on a camera picture) or just type. What Dev receives is the picture plus a numbered list that names objects,
sides and directions in words. Default (an open owner decision): no raw coordinates reach Dev; the coordinates are kept in
the run's private record (help/<execution>/hint.json) for the record.

The browser sends named, enumerated fields only; the sentences Dev reads are written here, never taken from the browser."""
import base64
import hashlib
import math
import re

MAX_MARKS = 12
MAX_POINTS = 64
MAX_IMAGE = 900_000          # bytes of the decoded picture (a 960-wide JPEG is about 100-200 KB)
MAX_NAME = 80
KINDS = {'pick', 'path3d', 'box3d', 'draw3d', 'marker', 'arrow', 'circle', 'cross'}
SPACE = {'pick': '3d', 'path3d': '3d', 'box3d': '3d', 'draw3d': '3d', 'marker': 'image', 'arrow': 'image', 'circle': 'image', 'cross': 'image'}
SIDES = {'top': 'its top', 'bottom': 'its underside', 'front': 'the side facing the robot', 'back': 'the side away from the robot',
         'left': 'its left side (as the robot faces it)', 'right': 'its right side (as the robot faces it)'}
DIRECTIONS = ('up', 'down', 'forward', 'back', 'left', 'right', 'toward the robot', 'away from the robot')
COLOURS = {'#f5b800', '#2f6fd6', '#d33'}
VIEWS = re.compile(r'[a-z][a-z_]{0,31}')
EXECUTION = re.compile(r'e\d{6}')
NAME = re.compile(r'(?:Practice|Submission) [1-9]\d{0,4}')
IMAGE_TYPES = {'data:image/jpeg;base64': ('jpg', b'\xff\xd8\xff'), 'data:image/png;base64': ('png', b'\x89PNG\r\n\x1a\n')}


def _name(value, field):
    if value is None:return None
    if not isinstance(value, str):raise ValueError(f'{field} must be text.')
    text = re.sub(r'\s+', ' ', value).strip()
    if len(text) > MAX_NAME:raise ValueError(f'{field} is at most {MAX_NAME} characters.')
    return text or None


def _number(value, field, low=-1e4, high=1e4):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:raise ValueError(f'{field} must be a finite number.')
    return float(value)


def _points(value, dims, field):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_POINTS:raise ValueError(f'{field} needs 1 to {MAX_POINTS} points.')
    out = []
    for point in value:
        if not isinstance(point, list) or len(point) != dims:raise ValueError(f'{field} points have {dims} numbers each.')
        # Picture points are fractions of the picture (0..1); 3D points are scene metres.
        out.append([_number(v, field, 0, 1) if dims == 2 else _number(v, field) for v in point])
    return out


def _mark(value, n):
    if not isinstance(value, dict):raise ValueError('Each mark is an object.')
    allowed = {'n', 'kind', 'object', 'label', 'side', 'from_object', 'to_object', 'over_object', 'direction', 'points', 'view', 'colour'}
    extra = set(value) - allowed
    if extra:raise ValueError('Unknown mark field: ' + ', '.join(sorted(extra)))
    kind = value.get('kind')
    if kind not in KINDS:raise ValueError('Unknown mark kind.')
    if value.get('n') != n:raise ValueError('Marks are numbered 1, 2, 3 in order.')
    mark = dict(n=n, kind=kind, space=SPACE[kind])
    for field in ('object', 'label', 'from_object', 'to_object', 'over_object'):
        text = _name(value.get(field), field)
        if text:mark[field] = text
    side = value.get('side')
    if side is not None:
        if side not in SIDES:raise ValueError('Unknown side.')
        mark['side'] = side
    direction = value.get('direction')
    if direction is not None:
        if not isinstance(direction, list) or len(direction) > 3 or any(d not in DIRECTIONS for d in direction):raise ValueError('Unknown direction.')
        if direction:mark['direction'] = list(dict.fromkeys(direction))
    mark['points'] = _points(value.get('points'), 3 if mark['space'] == '3d' else 2, 'mark %d' % n)
    colour = value.get('colour')
    if colour is not None:
        # Only so the page can draw the mark list in the picture's colours; never part of what Dev reads.
        if colour not in COLOURS:raise ValueError('Unknown mark colour.')
        mark['colour'] = colour
    view = value.get('view')
    if view is not None:
        if not isinstance(view, str) or not VIEWS.fullmatch(view):raise ValueError('Unknown camera view.')
        mark['view'] = view
    return mark


def _anchor(value):
    if not isinstance(value, dict) or set(value) - {'practice', 'name', 'execution_id', 'start', 'end', 'mode'}:raise ValueError('The hint needs a moment of the run.')
    practice = value.get('practice')
    if type(practice) is not int or not 1 <= practice <= 100000:raise ValueError('The moment names a practice.')
    execution = value.get('execution_id')
    if not isinstance(execution, str) or not EXECUTION.fullmatch(execution):raise ValueError('The moment names a practice.')
    start, end = _number(value.get('start'), 'start', 0, 86400), _number(value.get('end'), 'end', 0, 86400)
    if end < start:raise ValueError('The moment ends before it starts.')
    mode = value.get('mode', '3d')
    if mode not in ('3d', 'camera'):raise ValueError('Unknown picture mode.')
    # 'Practice 3' or 'Submission 1': a help asked right after a submission points at that submission's run.
    name = value.get('name', f'Practice {practice}')
    if not isinstance(name, str) or not NAME.fullmatch(name):raise ValueError('Unknown moment name.')
    return dict(practice=practice, name=name, execution_id=execution, start=round(start, 2), end=round(end, 2), mode=mode)


def _image(value):
    if value is None:return None, None
    if not isinstance(value, str) or ',' not in value:raise ValueError('The picture must be a PNG or JPEG data URL.')
    header, data = value.split(',', 1)
    if header not in IMAGE_TYPES:raise ValueError('The picture must be a PNG or JPEG data URL.')
    if len(data) > MAX_IMAGE * 4 // 3 + 8:raise ValueError('The picture is too large.')
    try:raw = base64.b64decode(data, validate=True)
    except ValueError:raise ValueError('The picture could not be read.') from None
    ext, magic = IMAGE_TYPES[header]
    if not raw.startswith(magic) or len(raw) > MAX_IMAGE:raise ValueError('The picture could not be read.')
    return raw, ext


def parse(hint):
    """(record, picture bytes or None, picture extension or None). Raises ValueError with a sentence for the person."""
    if not isinstance(hint, dict):raise ValueError('The drawn hint must be an object.')
    extra = set(hint) - {'anchor', 'marks', 'image'}
    if extra:raise ValueError('Unknown hint field: ' + ', '.join(sorted(extra)))
    marks = hint.get('marks', [])
    if not isinstance(marks, list) or len(marks) > MAX_MARKS:raise ValueError(f'A hint has at most {MAX_MARKS} marks.')
    record = dict(anchor=_anchor(hint.get('anchor')), marks=[_mark(m, i + 1) for i, m in enumerate(marks)])
    raw, ext = _image(hint.get('image'))
    if marks and raw is None:raise ValueError('Marks need their picture.')
    if raw is not None:record['image_sha256'] = hashlib.sha256(raw).hexdigest()
    return record, raw, ext


def _picture_directions(points):
    """An arrow drawn on the picture, as words: 'up and to the right in the picture'. Picture y grows downwards."""
    (x0, y0), (x1, y1) = points[0], points[-1]
    dx, dy = x1 - x0, y1 - y0
    if math.hypot(dx, dy) < 0.02:return ''
    words = []
    if abs(dy) > 0.4 * abs(dx):words.append('up' if dy < 0 else 'down')
    if abs(dx) > 0.4 * abs(dy):words.append(('to the right' if dx > 0 else 'to the left') if words else ('right' if dx > 0 else 'left'))
    return ' and '.join(words) + ' in the picture'


def sentence(mark):
    """One numbered line for Dev: names and words only, never the stored coordinates."""
    n, kind = mark['n'], mark['kind']
    what = mark.get('label') or mark.get('object')
    named = f'{mark["label"]} ({mark["object"]})' if mark.get('label') and mark.get('object') and mark['label'] != mark['object'] else what
    if kind == 'pick':
        line = f'Object: {named or "the object marked"}'
        if mark.get('side'):line += ', at ' + SIDES[mark['side']]
        line += ' (picked on the 3D scene)'
    elif kind == 'path3d':
        line = 'A path through the scene'
        if mark.get('from_object'):line += f' from {mark["from_object"]}'
        if mark.get('over_object'):line += f' over {mark["over_object"]}'
        if mark.get('to_object'):line += f' to {mark["to_object"]}'
        if mark.get('direction'):line += ', going ' + ' and '.join(mark['direction'])
        line += '; the dashed line under it on the picture is its shadow, the gap shows its height'
    elif kind == 'draw3d':
        # 11-29: a freehand stroke on the 3D view; its points lie on the scene surfaces it was drawn over.
        line = 'Drawn by hand on the 3D scene'
        if mark.get('from_object'):line += f' from {mark["from_object"]}'
        if mark.get('to_object'):line += f' to {mark["to_object"]}'
        if what and not (mark.get('from_object') or mark.get('to_object')):line += f', over {named}'
        line += '; the line lies on the surfaces it crosses'
    elif kind == 'box3d':
        line = 'Keep the arm and what it holds out of this box' + (f' around {named}' if named else '')
    elif kind == 'arrow':
        line = 'Arrow on the picture'
        if mark.get('from_object'):line += f' from {mark["from_object"]}'
        if mark.get('to_object'):line += f' to {mark["to_object"]}'
        words = _picture_directions(mark['points'])
        if words:line += ', pointing ' + words
        if what and not (mark.get('from_object') or mark.get('to_object')):line += f': {named}'
    elif kind == 'circle':
        line = 'Circled on the picture' + (f': {named}' if named else '')
    elif kind == 'cross':
        line = 'Keep clear (crossed out on the picture)' + (f': {named}' if named else '')
    else:
        line = 'Highlighted on the picture' + (f': {named}' if named else '')
    if mark['space'] == 'image' and mark.get('view'):line += f', {mark["view"].replace("_", " ")} camera'
    return f'{n}. {line}.'


def describe(record, text, picture):
    """The words Dev reads: the person's text, then where the hint points in time, the picture and the numbered marks."""
    anchor = record['anchor']
    start, end = anchor['start'], anchor['end']
    moment = f'{start:g} s' if end - start < 0.5 else f'{start:g}–{end:g} s'
    parts = [text.strip()] if text and text.strip() else []
    lead = f'This hint is about {anchor.get("name") or "Practice %d" % anchor["practice"]} (execution {anchor["execution_id"]}), at {moment} into its replay.'
    if picture:lead += f' The person marked a picture of that moment: {picture} (open it to see the numbered marks).'
    parts.append(lead)
    if record['marks']:parts.append('Marks:\n' + '\n'.join(sentence(m) for m in record['marks']))
    return '\n\n'.join(parts)


def summary(record, picture):
    """What the reply row carries for the run page: the moment, the picture and each mark's number, kind and names.
    The row is also published into Dev's workspace (executions/<e>/help.json), so it never carries the points; they stay in
    the private record (help/<e>/hint-<token>.json). The page shows the marks through the marked-up picture."""
    return dict(anchor=record['anchor'], picture=picture,
                marks=[{k: v for k, v in m.items() if k != 'points'} for m in record['marks']])
