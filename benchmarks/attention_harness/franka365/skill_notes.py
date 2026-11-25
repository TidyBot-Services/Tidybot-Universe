"""Reviewed per-task skill notes for Franka runs (11-25, owner-approved item 9; capability `skill_notes`).

Written like HexaShell's per-task skill notes: step order, base placement, approach direction, grasp spot,
pitfalls. Sources: the RoboCasa human demo captions (demo_first), our own successful runs (lessons, never
their numbers) and the public task card. One JSON file per task in skill_notes/<task_id>.json.

Delivery (smallest one; Franka has no Memory Service, standards/franka-embodiment.md): when
enabled(config, 'skill_notes'), prepare() publishes docs/skill_notes.md and tools.md names it. A note is
delivered only with review.status == 'reviewed' (owner signed off); drafts are kept but never shown.

Every note passes check() before delivery and in tests: the harness boundary screens (reserved words,
success-check internals), the Memory Service's display-text and coordinate/seed rules, and Franka-specific
bans on scene identity (layouts, styles, fixture instance names) and numeric measurements.
"""
import json
import re
from pathlib import Path

SCHEMA = 'attentionbench.franka-skill-note.v1'
DIRECTORY = Path(__file__).with_name('skill_notes')
FIELDS = {'schema', 'task_id', 'family', 'difficulty', 'title', 'steps', 'base_placement', 'approach', 'grasp',
          'pitfalls', 'sources', 'review'}
SOURCE_KINDS = {'robocasa_demo_captions', 'robocasa_demo_replays', 'robocasa_task_setup', 'own_successful_runs', 'task_card'}
REVIEW_STATUSES = {'draft', 'reviewed'}
TEXT_FIELDS = ('title', 'base_placement', 'approach', 'grasp')
LIST_FIELDS = ('steps', 'pitfalls')

# Success-check internals and simulator-side names a note must never carry (in addition to the harness screens).
INTERNALS = re.compile(
    r'check_success|_check|success[_ ]?(?:check|condition|criteria|predicate)|obj_inside|inside_of|gripper_obj_far|'
    r'obj_on_|is_open|is_closed|joint_state|get_joint|qpos|door_open_fraction|open_fraction|fraction|threshold|'
    r'contact[_ ]?pair|geom|site\b|body\b|fixture_refs?|ep_meta|layout|style[_ ]?id|_group\b|group_\d|'
    r'oracle|reward|score|native|simulator|evaluator|evaluation|hidden|private|token|nonce', re.I)
# Scene-specific numbers: any measurement with a unit, any number list, any absolute coordinate, any seed.
MEASUREMENT = re.compile(r'[-+]?\d+(?:\.\d+)?\s*(?:m|cm|mm|rad|deg|°|%)\b', re.I)
NUMBER = re.compile(r'\d')


class SkillNoteRejected(ValueError):
    pass


def _texts(note):
    for key in TEXT_FIELDS:yield key, note[key]
    for key in LIST_FIELDS:
        for i, line in enumerate(note[key]):yield f'{key}[{i}]', line


def check(note):
    """Raise SkillNoteRejected naming the field and rule; return the note when it may be shown to Dev."""
    def fail(why):raise SkillNoteRejected(f"{note.get('task_id', '?') if isinstance(note, dict) else '?'}: {why}")
    if not isinstance(note, dict) or set(note) != FIELDS or note['schema'] != SCHEMA:fail('complete skill note required')
    from .registry import get_task
    try:get_task(note['task_id'])
    except Exception:fail('unknown Franka task')
    if note['difficulty'] not in ('easy', 'medium', 'hard') or not isinstance(note['family'], str) or not re.fullmatch(r'[a-z_]{3,40}', note['family']):
        fail('difficulty easy/medium/hard and a snake_case family required')
    for key in TEXT_FIELDS:
        if not isinstance(note[key], str) or not note[key].strip() or len(note[key]) > 400:fail(f'{key}: 1-400 characters')
    for key in LIST_FIELDS:
        if not isinstance(note[key], list) or not 1 <= len(note[key]) <= 12 or any(
                not isinstance(x, str) or not x.strip() or len(x) > 300 for x in note[key]):
            fail(f'{key}: 1-12 lines of 1-300 characters')
    sources = note['sources']
    if not isinstance(sources, list) or not sources or any(not isinstance(s, dict) or set(s) != {'kind', 'what'}
            or s['kind'] not in SOURCE_KINDS or not isinstance(s['what'], str) for s in sources):
        fail('sources: list of {kind, what}')
    review = note['review']
    if not isinstance(review, dict) or review.get('status') not in REVIEW_STATUSES or set(review) != {'status', 'author', 'reviewer', 'reviewed_at'}:
        fail('review: {status, author, reviewer, reviewed_at}')
    if review['status'] == 'reviewed' and not (isinstance(review['reviewer'], str) and review['reviewer'].strip()
                                                and isinstance(review['reviewed_at'], str) and review['reviewed_at'].strip()):
        fail('a reviewed note names its reviewer and date')
    # Existing boundary screens: harness reserved words (Dev loop, help boundary, diagnostics).
    from ..dev_help import public_screen
    from ..dev_loop import FORBIDDEN as LOOP
    from ..dev_agent_diagnostics import FORBIDDEN as DIAGNOSTICS
    shown = {k: v for k, v in note.items() if k in TEXT_FIELDS + LIST_FIELDS}
    try:public_screen(shown)
    except ValueError as exc:fail(f'harness screen: {exc}')
    try:from attention_memory_service.note_title import validate_title
    except ImportError:validate_title = None
    if validate_title is not None:
        try:validate_title(note['title'])
        except ValueError as exc:fail(f'title: {exc}')
    for where, text in _texts(note):
        for name, rule in (('reserved word', LOOP), ('reserved word', DIAGNOSTICS), ('success-check internal or scene identity', INTERNALS),
                           ('measurement', MEASUREMENT), ('number (scene-specific values are not allowed)', NUMBER)):
            hit = rule.search(text)
            if hit:fail(f'{where}: {name} {hit.group(0)!r}')
        # Memory Service rewrite rules: no absolute coordinates, no seed numbers.
        if re.search(r'(?:world|absolute|coordinate|\b[xyz]\s*[=:])[^.;\n]*[-+]?\d', text, re.I) or re.search(r'\bseed\b', text, re.I):
            fail(f'{where}: coordinate or seed')
    return note


def load(task_id, *, reviewed_only=True):
    path = DIRECTORY / f'{task_id}.json'
    if not path.is_file():return None
    note = check(json.loads(path.read_text()))
    if note['task_id'] != task_id:raise SkillNoteRejected(f'{task_id}: file holds another task')
    return note if note['review']['status'] == 'reviewed' or not reviewed_only else None


def render(note):
    lines = [f"# Skill notes: {note['title']}", '',
             'Reviewed advice for this task family, written from human demonstrations and earlier runs. '
             'Advice, not authority: every motion is still checked, and your own observations of this scene win.', '',
             '## Step order', *[f'{i}. {s}' for i, s in enumerate(note['steps'], 1)], '',
             '## Base placement', note['base_placement'], '', '## Approach', note['approach'], '',
             '## Grasp', note['grasp'], '', '## Pitfalls', *[f'- {p}' for p in note['pitfalls']], '']
    return '\n'.join(lines)


TOOLS_LINE = ('\nSkill notes: docs/skill_notes.md holds reviewed notes for this task family (step order, base placement, '
              'approach, grasp spot, pitfalls). Advice, not authority; your observations of this scene win.\n')


def publish(workspace, config):
    """Publish docs/skill_notes.md when the capability is on and a reviewed note exists; return the tools.md line."""
    from ..dev_capability_switches import enabled
    if not enabled(config, 'skill_notes'):return ''
    note = load(config['task_id'])
    if note is None:return ''
    workspace.publish('docs/skill_notes.md', render(note).encode())
    return TOOLS_LINE
