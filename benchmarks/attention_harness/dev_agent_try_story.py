"""An Agent run told in plain words: every try the robot made, what stopped it, and a short review for people."""
import hashlib
import json
import re
from pathlib import Path

from .dev_agent_workspace import read_beneath

LIMIT = 4_000_000
# First match wins. A message nothing here knows stays readable as it was, under "other".
ERRORS = (
    (r'bilateral grasp contact lost', 'hold', 'The object slipped out of the gripper while moving'),
    (r'Close did not confirm bilateral', 'hold', 'The gripper closed but did not hold the object'),
    (r'lateral descent rejected: official_ik', 'reach', 'The arm could not reach sideways into the grasp'),
    (r'descent rejected: official_ik', 'reach', 'The arm could not reach down to the grasp point'),
    (r'Pregrasp approach failed', 'reach', 'The arm could not get to the starting point of the grasp'),
    (r'action_delta_limit', 'reach', 'The requested move was too large for one step'),
    (r'ik_joint_margin', 'reach', "That pose was too close to the arm's limits"),
    (r'joint tracking exceeds', 'reach', 'The arm could not hold its target closely enough'),
    (r'exceeds original URDF limit', 'hold', 'The gripper moved past its safe limit'),
    (r'collaborator_timeout', 'other', 'The try ran out of time'),
    # 11-27 (user: a stove practice's step said simple_ik_not_converged, the list said "failed without a recorded reason")
    (r'simple_ik_not_converged|ik_not_converged|no_ik_solution', 'reach', 'The arm could not find a way to reach that pose'),
    (r'endpoint_not_reached', 'reach', 'The arm stopped short of its target'),
    (r'joint_limit', 'reach', "The move would pass the arm's joint limits"),
    (r'held_object_lost', 'hold', 'The object slipped out of the gripper while moving'),
    (r'arm_contact', 'reach', 'The arm touched something and stopped'),
)
HELP_REASONS = {
    'stuck_within_version': 'The same failure kept repeating',
    'same_failure_after_code_change': 'The same failure came back after a code change',
    'unchanged_repeated_failure': 'The code did not change and the failure repeated',
    'cause_unresolved': 'The cause was still unclear after several versions',
    'request_after_each_failure': 'The attempt failed its review',
    'retry_threshold_reached': 'It failed too many times in a row',
    'agent_initiated_help': 'The Dev agent asked for help',
}
_cache = {}


def plain_error(message):
    """(category, sentence) for one failure."""
    for pattern, kind, text in ERRORS:
        if re.search(pattern, message or ''):return kind, text
    return 'other', re.sub(r'^\w*(Error|Rejected):\s*', '', (message or 'The try failed').strip())[:160]


def readable_review(review):
    """Eval's own sentence for a run without a rewrite, minus file citations and coordinates."""
    if review.get('status') != 'completed' or not isinstance(review.get('reason'), str):return None
    text = re.sub(r'\s*\([^()]*(\.json|\.py|\.txt|trace)[^()]*\)', '', review['reason'])
    text = re.sub(r'\s*(at\s+)?\(-?\d+\.\d+,\s*-?\d+\.\d+,\s*-?\d+\.\d+\)\s*m?', ' ', text)
    return re.sub(r'\s+', ' ', text).replace(' .', '.').strip()


def _json(root, name):
    try:return json.loads(read_beneath(root, name, LIMIT, shared=True))
    except (OSError, ValueError):return None


def unfinished_move(events):
    """11-27 (user: practices drawn as 'ran through' had stopped): a move can end early without an error (it returns
    ok: false, e.g. arm_contact or held_object_lost) and the robot's code then quits on its own, so the program 'completes'.
    The reason of the last such step, unless a later step of the same part (arm, base, gripper) succeeded; else None."""
    # A refused move (rejected: true) is not counted here: the run decides on those itself (completed_with_rejections).
    rows = [r for r in events if isinstance(r, dict) and isinstance(r.get('result'), dict) and 'ok' in r['result'] and r['result'].get('rejected') is not True]
    for i in range(len(rows) - 1, -1, -1):
        result = rows[i]['result']
        if result.get('ok') is False:
            later = [r for r in rows[i + 1:] if r.get('source') == rows[i].get('source') and r['result'].get('ok') is True]
            return None if later else str(result.get('reason') or result.get('status') or 'move stopped')
    return None


def _failure(public, eid):
    trace = _json(public, f'executions/{eid}/trace.json') or []
    bad = [row for row in trace if isinstance(row, dict) and row.get('status') in ('failed', 'rejected', 'blocked')]
    error = bad[-1].get('error') if bad else None
    message = error.get('message') if isinstance(error, dict) else error
    if message:return str(message)
    # A refused SDK call keeps its reason in the result, not in error (11-27: simple_ik_not_converged was not shown).
    result = bad[-1].get('result') if bad else None
    if isinstance(result, dict) and isinstance(result.get('reason'), str) and result['reason']:return result['reason']
    try:lines = read_beneath(public, f'executions/{eid}/stderr.txt', LIMIT, shared=True).decode(errors='replace').strip().splitlines()
    except (OSError, ValueError):return ''
    return lines[-1] if lines else ''


def _did_not_move(private, eid):
    """The recorder refuses a try with no control step: there is nothing to play."""
    for path in sorted((private/'executions'/eid).glob('*/camera_recording.json')):
        try:error = json.loads(path.read_text()).get('error')
        except (OSError, ValueError, AttributeError):continue
        if 'Fewer than two real control-step frames' in str(error):return True
    return False


def _recording(private, eid):
    """The execution's finished overview recording, or None."""
    return next(iter(sorted((Path(private)/'executions'/eid).glob('*/advisor_replay.mp4'))), None)


def _one(private, public, eid, attempt):
    run = _json(public, f'executions/{eid}/execution.json') or {}
    result = _json(public, f'executions/{eid}/result.json') or {}
    done = result.get('status') == 'completed'
    unfinished = unfinished_move(_json(public, f'executions/{eid}/trace.json') or []) if done else None
    if unfinished:done = False
    kind, why = ('done', 'The code ran without errors') if done else plain_error(unfinished or _failure(public, eid))
    row = dict(execution_id=eid, number=int(eid[1:]), submitted=run.get('op') == 'submit', ok=done, kind=kind, why=why)
    if type(run.get('scene')) is int and run['scene'] > 0:row['scene'] = run['scene']   # which scene it ran (11-27: shown on a one-scene practice)
    if row['submitted']:
        vid = 'v%04d' % attempt
        review = _json(public, f'versions/{vid}/eval.json') or {}
        plain = _json(private, f'eval/{vid}/plain.json') or {}
        row.update(attempt=attempt, passed=review.get('passed') if type(review.get('passed')) is bool else None,
                   wrong=plain.get('wrong'), next=plain.get('next'), review=readable_review(review), review_error=review.get('error'))
    video = _recording(private, eid)
    if video:row['video'] = f'replays/{eid}/{hashlib.sha256(video.read_bytes()).hexdigest()}/advisor_replay.mp4'
    elif done and _did_not_move(private, eid):row['why'] = 'The code ran, but the robot did not move, so there is no video'
    if not video:
        # Said on the chip and on click: why this try has nothing to play (11-24).
        row['no_video'] = ('No replay: the code stopped before the robot moved' if (Path(private)/'executions'/eid/'controller-error.json').exists() or not done and not _json(public, f'executions/{eid}/trace.json')
                           else 'No replay: the robot did not move' if done and _did_not_move(private, eid)
                           else 'No replay was saved for this try')
    help_row = _json(public, f'executions/{eid}/help.json')
    if help_row and help_row.get('delivered') is True:
        reason = (help_row.get('decision') or {}).get('reason')
        row['help'] = dict(content=help_row.get('content'), provider=help_row.get('provider', 'advisor'), why=HELP_REASONS.get(reason, 'The robot asked for help'))
    return row


def active_execution(private):
    """The try the robot is doing now: it has started but its public record is not out yet."""
    private = Path(private)
    started = sorted(p.name for p in (private/'executions').glob('e*') if p.is_dir() and re.fullmatch(r'e\d+', p.name))
    return started[-1] if started and not (private/'public/executions'/started[-1]/'result.json').exists() else None


def tries(private):
    """Every try in order. A settled try never changes, so each is read once."""
    private = Path(private);public = private/'public';rows = [];attempt = 0
    for folder in sorted((public/'executions').glob('e*')):
        eid = folder.name
        if not re.fullmatch(r'e\d+', eid) or not (folder/'result.json').exists():continue
        op = (_json(public, f'executions/{eid}/execution.json') or {}).get('op')
        attempt += op == 'submit'
        vid = 'v%04d' % attempt
        key = (str(folder), attempt if op == 'submit' else 0, (folder/'help.json').exists(),
               op == 'submit' and (private/'eval'/vid/'plain.json').exists(), op == 'submit' and (public/'versions'/vid/'eval.json').exists())
        # 11-24: a try's recording can be finished after its result is public, so a row cached without a video is looked at again
        # (one glob) until the video exists; otherwise that try would never get its replay (devexp-8414 Try 9 said "no replay").
        if key in _cache and 'video' not in _cache[key] and _recording(private, eid):del _cache[key]
        if key not in _cache:
            if len(_cache) > 4000:_cache.clear()
            _cache[key] = _one(private, public, eid, attempt)
        rows.append(_cache[key])
    return rows


SYSTEM = ('You rewrite a robot task review for someone who has never seen this project. Answer with exactly two lines. '
          'Line 1 starts with "Wrong: " and says what went wrong. Line 2 starts with "Next: " and says what the robot should try next. '
          'At most 25 words each, everyday words. No numbers, coordinates, units, file names, code or line references. '
          'Talk only about what the robot did, never about logs or reports.')
UNREADABLE = re.compile(r'\d|\.json|\.py\b|\.txt\b|`|trace|stdout|stderr')


def parse_review(text):
    """The two lines, or None if the answer is not what a person should be shown."""
    found = re.fullmatch(r'\s*Wrong:\s*(.+?)\s*\n+\s*Next:\s*(.+?)\s*', text or '', re.S)
    if not found:return None
    wrong, after = found.groups()
    if UNREADABLE.search(wrong+after) or len(wrong) > 300 or len(after) > 300:return None
    return dict(wrong=wrong, next=after)


def review_prompt(review):
    """The whole instruction for one turn: this rewrite is not a task, and the workspace has nothing to do with it."""
    return f"{SYSTEM} Do not run any command or read any file.\n\nReview: {review.get('reason', '')}\nAdvice: {review.get('advice', '')}"
