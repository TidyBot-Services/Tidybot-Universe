"""Fresh Dev session per accepted version (item 10, owner 11-25: "每提交一个版本就换一个新会话，只带笔记和上一版的总结").

Switch: dev_capabilities.fresh_session_per_version (experimental; default ON for new runs, absent = off).
Before the first accepted version nothing changes. After each new accepted formal version the controller ends the
Codex thread; the next turn starts a new thread whose first prompt holds only:
  1. the normal task brief (bootstrap: task, docs, help policy, budgets; skill notes / demo files stay in docs/),
  2. Dev's own work/notes.md,
  3. a harness-written summary of the previous version (this module), from the version history and the
     execution summaries the broker already published: what the version did, per-scene outcomes, the main
     failure with its first failing call, the Eval advice, and the path to its bundle.py.
History files stay in the workspace for on-demand reads. Every counter lives outside the thread (ledger, loop.json,
quota-own.json keyed by thread, TokenCaps.threads summed over threads), so it carries over.
The summary is public text: it passes redact_text (paths) and withhold_words (reserved words).
"""
import json

NOTES_CHARS = 12000
FIELD_CHARS = 600


def _read(workspace, relative):
    path = workspace.canonical / relative
    try:return json.loads(path.read_bytes()) if path.is_file() else None
    except (OSError, ValueError):return None


def _short(value, limit=FIELD_CHARS):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _outcome(outcome):
    if not isinstance(outcome, dict):return _short(outcome, 200)
    keep = {k: outcome[k] for k in ('status', 'native_success', 'error', 'stop_reason', 'reason') if k in outcome}
    return _short(keep or outcome, 300)


def _first_failure(workspace, execution_id):
    summary = _read(workspace, f'executions/{execution_id}/summary.json') if execution_id else None
    if not isinstance(summary, dict):return None
    failure = summary.get('first_failure')
    if not failure:return None
    if isinstance(failure, dict):
        failure = {k: failure[k] for k in ('i', 'call', 'status', 'args', 'error', 'rejected') if k in failure} or failure
    return _short(failure, 500)


def screen(text):
    from .dev_agent_diagnostics import redact_text
    from .dev_help import withhold_words
    return withhold_words(redact_text(text))


def version_summary(workspace, row):
    """Plain-text summary of one version-history row (broker.histories['versions'][-1])."""
    vid = row.get('version_id')
    eid = row.get('execution_id')
    submission = _read(workspace, f'versions/{vid}/submission.json') or {}
    lines = [f'Previous version {vid} (execution {eid}).']
    if submission.get('summary'):lines.append('What it did (your own submit summary): ' + _short(submission['summary'], 200))
    lines.append('Outcome: ' + _outcome(row.get('outcome')))
    scenes = row.get('scenes') or []
    for scene in scenes:
        text = _outcome(scene.get('outcome')) if 'outcome' in scene else 'error ' + _short(scene.get('error'), 200)
        lines.append(f"  scene {scene.get('scene')} (execution {scene.get('execution_id')}): {text}")
    failures = [(None, eid)] + [(s.get('scene'), s.get('execution_id')) for s in scenes if s.get('execution_id') != eid]
    for scene, execution in failures:
        failure = _first_failure(workspace, execution)
        if failure:
            lines.append('Main failure' + (f' (scene {scene})' if scene else '') + ', first failing call: ' + failure)
            break
    verdict = row.get('eval') or {}
    if isinstance(verdict, dict) and verdict:
        lines.append('Eval: passed=' + str(verdict.get('passed')) + ('; reason: ' + _short(verdict['reason'], 400) if verdict.get('reason') else ''))
        if verdict.get('advice'):lines.append('Eval advice: ' + _short(verdict['advice']))
    help_row = row.get('help') or {}
    if isinstance(help_row, dict) and help_row.get('status') not in (None, 'not_requested', 'policy_denied'):
        lines.append('Help: ' + _short({k: help_row[k] for k in ('status', 'message', 'advice') if k in help_row}, 400))
    # The paths are built by the harness from ids (not from run text), so they are added after screening.
    where = (f'Its code: versions/{vid}/bundle.py (sources in versions/{vid}/sources/); Eval file versions/{vid}/eval.json; '
             f'execution files executions/{eid}/ (summary.json first).')
    return screen('\n'.join(lines)) + '\n' + where


def notes(workspace):
    path = workspace.ws / 'work/notes.md'  # Dev's own working copy
    try:text = path.read_text(errors='replace') if path.is_file() else ''
    except OSError:text = ''
    if len(text) > NOTES_CHARS:text = '[earlier part of notes.md not shown; read the file]\n' + text[-NOTES_CHARS:]
    return text


def materials(workspace):
    """Task materials already in the workspace that the new thread should know about (none are re-delivered)."""
    from .demo_first import PUBLIC_DIR
    found = []
    if (workspace.canonical / 'docs/skill_notes.md').is_file():found.append('docs/skill_notes.md (reviewed skill notes)')
    if (workspace.canonical / PUBLIC_DIR).is_dir():found.append(PUBLIC_DIR + '/ (the human demo; see its README.md)')
    if (workspace.canonical / 'events/demo.json').is_file():found.append('events/demo.json (the pre-task demo)')
    return found


def fresh_prompt(brief, workspace, row, accepted):
    """First prompt of the new thread for the version after `row`. `brief` is the run's normal bootstrap prompt."""
    note_text = notes(workspace)
    return (brief
            + f'\n\nThis is a NEW session: {accepted} formal version(s) are already accepted and their history is in '
              'history/ and versions/ (read on demand). Your earlier conversation is not carried over; the budgets, '
              'counters and limits are the run\'s and continue. Start with the summary below and work/notes.md, then '
              'write the next version.'
            + (('\nStill in the workspace from earlier: ' + '; '.join(materials(workspace)) + '.') if materials(workspace) else '')
            + '\n\n## Summary of the previous version (written by the harness)\n' + version_summary(workspace, row)
            + '\n\n## work/notes.md (your notes, verbatim)\n' + (note_text or '(empty)'))
