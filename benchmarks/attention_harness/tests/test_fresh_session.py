"""Item 10 (owner 11-25): with fresh_session_per_version a new Dev thread starts after each accepted version, seeded
with the brief, work/notes.md and a harness summary of that version; counters carry over; pause/resume continues the
current thread. Fake Codex (thread id per new thread), fake executor; no simulator, model or network."""
import json

import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.dev_agent_fresh_session import fresh_prompt, version_summary
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.dev_agent_token_caps import TokenCaps
from benchmarks.attention_harness.dev_agent_workspace import atomic_write
from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor, fake_session, ws  # noqa: F401 (fixture)

RAW = '''
if 'resume' in args:tid=args[args.index('resume')+1]
else:tid='thread-%d'%turn
Path('work/prompt-%d.txt'%turn).write_text(prompt)
Path('work/thread-%d.txt'%turn).write_text(tid)
emit({'type':'thread.started','thread_id':tid})
exec(scripts[min(turn-1,len(scripts)-1)])
emit({'type':'turn.completed','usage':{'input_tokens':1000*turn,'output_tokens':10}})
'''
SUBMIT = "Path('work/notes.md').write_text('My notes: approach from the front.'); tool('submit')"
OBSERVE = "tool('observe')"
RUN = "tool('run','--no-eval')"


def run(ws, scripts, *, fresh=True, control=lambda:None, ledger=None, caps_=None):
    ledger = ledger or AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    session = fake_session(ws, scripts, raw=RAW)
    caps_ = caps_ or TokenCaps(ledger, rollout_reader=lambda tid:None)
    result = drive(ws, session, ledger, executor=Executor(), prober=FakeProber(), control=control,
                   token_caps=caps_, fresh_session=fresh)
    return result, session, ledger, caps_


def prompt(ws, turn):return (ws.ws / f'work/prompt-{turn}.txt').read_text()
def thread(ws, turn):return (ws.ws / f'work/thread-{turn}.txt').read_text()


def test_capability_is_registered_for_both_embodiments_and_off_without_the_block():
    assert caps.default('franka')['fresh_session_per_version'] and caps.default('openarm')['fresh_session_per_version']
    assert not caps.enabled({}, 'fresh_session_per_version')


def test_a_new_thread_starts_after_each_accepted_version_and_counters_carry_over(ws):
    scripts = [SUBMIT, OBSERVE, RUN, SUBMIT, OBSERVE]
    result, session, ledger, token_caps = run(ws, scripts)
    turns = session.turn
    assert turns >= 5
    # Before v1 nothing changes: turn 1 is the bootstrap of thread-1.
    assert thread(ws, 1) == 'thread-1' and 'NEW session' not in prompt(ws, 1)
    # Turn 2 is a NEW thread with the brief, the summary and notes.md, not a resume.
    assert thread(ws, 2) == 'thread-2'
    p2 = prompt(ws, 2)
    assert 'This is a NEW session: 1 formal version(s)' in p2 and 'Previous version v0001' in p2
    assert 'versions/v0001/bundle.py' in p2 and 'My notes: approach from the front.' in p2
    assert 'Help policy:' in p2 and 'Budgets left:' in p2
    # Turn 3 resumes thread-2; after v2 (turn 4) turn 5 is thread-3.
    assert thread(ws, 3) == 'thread-2' and thread(ws, 4) == 'thread-2' and thread(ws, 5) == 'thread-5'
    assert 'Previous version v0002' in prompt(ws, 5)
    state = json.loads((ws.private / 'session.json').read_bytes())
    assert state['previous_threads'] == ['thread-1', 'thread-2'] and state['turn'] == turns
    used = ledger.snapshot()['used']
    assert used['formal_versions'] == 2 and used['moving_executions'] >= 3
    loop = json.loads((ws.private / 'loop.json').read_bytes())
    assert loop['thread_versions'] == 2
    # Token caps sum over every thread (each thread's newest cumulative usage).
    assert set(loop['token_caps']['threads']) == {'thread-1', 'thread-2', 'thread-5'}
    assert token_caps.used() >= sum(loop['token_caps']['threads'].values())


def test_off_means_one_thread(tmp_path):
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG, SOURCE
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    w = Workspace(tmp_path / 'agent').prepare({'task_prompt': 'Move safely.'}, CONFIG)
    atomic_write(w.ws, 'work/main.py', SOURCE)
    result, session, _, _ = run(w, [SUBMIT, OBSERVE, SUBMIT, OBSERVE], fresh=False)
    assert {thread(w, t) for t in range(1, session.turn + 1)} == {'thread-1'}
    assert 'previous_threads' not in json.loads((w.private / 'session.json').read_bytes())
    assert 'thread_versions' not in json.loads((w.private / 'loop.json').read_bytes())


def test_pause_mid_version_resumes_the_same_thread_and_pause_at_the_boundary_starts_the_new_one(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    turns = lambda:int((ws.ws / 'work/turn-counter').read_text()) if (ws.ws / 'work/turn-counter').exists() else 0
    # Pause as soon as v1 is recorded (before the boundary): the boundary is reached on resume, before any further turn.
    v1 = ws.canonical / 'versions/v0001/help.json'
    result, *_ = run(ws, [SUBMIT, OBSERVE, OBSERVE, OBSERVE], ledger=ledger, control=lambda:'pause' if v1.exists() else None)
    assert result['reason'] == 'operator_paused' and turns() == 1
    paused_at = turns()
    result, session, *_ = run(ws, [SUBMIT, OBSERVE, OBSERVE, OBSERVE], ledger=ledger,
                              control=lambda:'pause' if turns() >= paused_at + 2 else None)
    assert thread(ws, paused_at + 1) == 'thread-%d' % (paused_at + 1) and 'NEW session' in prompt(ws, paused_at + 1)
    # Pause inside version 2: the next resume continues thread-2 with a plain continuation.
    assert result['reason'] == 'operator_paused'
    here = turns()
    run(ws, [SUBMIT, OBSERVE, OBSERVE, OBSERVE], ledger=ledger, control=lambda:'pause' if turns() >= here + 1 else None)
    assert thread(ws, here + 1) == thread(ws, here) and 'NEW session' not in prompt(ws, here + 1)


def test_summary_is_screened_and_names_outcome_failure_eval_and_bundle(ws):
    vid = 'v0001'
    ws.publish(f'versions/{vid}/submission.json', dict(version_id=vid, execution_id='e000001', summary='Grab the reward handle'))
    ws.publish('executions/e000001/summary.json', dict(first_failure=dict(i=3, call='arm.move_delta', status='failed',
                                                                          error='IK failed at /home/qifei/secret/path')))
    row = dict(version_id=vid, execution_id='e000001', outcome=dict(status='completed', native_success=False),
               eval=dict(passed=False, reason='Door still shut.', advice='Approach the handle from the front.'),
               scenes=[dict(scene=2, execution_id='e000002', outcome=dict(status='completed', native_success=False))])
    text = version_summary(ws, row)
    assert 'Previous version v0001' in text and 'scene 2 (execution e000002)' in text
    assert 'first failing call' in text and 'arm.move_delta' in text
    assert 'Eval advice: Approach the handle from the front.' in text and 'versions/v0001/bundle.py' in text
    assert '/home/qifei' not in text and 'reward' not in text  # redact_text and withhold_words
    full = fresh_prompt('BRIEF', ws, row, 1)
    assert full.startswith('BRIEF') and '(empty)' in full or 'notes.md' in full


# Staging devexp-181758ccc33de15e5cf2a239 (11-25): Dev submitted v1, v2 and v3 inside ONE model turn, so the
# between-turns boundary never ran and the run kept one thread. The turn now ends once an accepted submit is handled.
# `time.sleep` stands in for the model's thinking between tool calls; the harness ends the turn during it.
ONE_LONG_TURN = SUBMIT + "; time.sleep(5); Path('work/second-submit-started').write_text('1'); tool('submit')"


def test_versions_submitted_inside_one_turn_still_start_a_new_thread_each(ws):
    result, session, ledger, _ = run(ws, [ONE_LONG_TURN, ONE_LONG_TURN, OBSERVE])
    assert thread(ws, 1) == 'thread-1' and thread(ws, 2) == 'thread-2' and thread(ws, 3) == 'thread-3'
    assert 'Previous version v0001' in prompt(ws, 2) and 'Previous version v0002' in prompt(ws, 3)
    assert not (ws.ws / 'work/second-submit-started').exists()  # turns 1 and 2 ended right after their first submit
    used = ledger.snapshot()['used']
    assert used['formal_versions'] == 2 and used['moving_executions'] == 2  # nothing double-counted
    assert json.loads((ws.private / 'session.json').read_bytes())['previous_threads'] == ['thread-1', 'thread-2']
    assert json.loads((ws.private / 'loop.json').read_bytes())['thread_versions'] == 2
    assert result['reason'] != 'fatal_error'  # a harness-ended turn is not a session failure


def test_without_the_switch_one_long_turn_stays_one_turn(tmp_path):
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG, SOURCE
    from benchmarks.attention_harness.dev_agent_workspace import Workspace
    w = Workspace(tmp_path / 'agent').prepare({'task_prompt': 'Move safely.'}, CONFIG)
    atomic_write(w.ws, 'work/main.py', SOURCE)
    run(w, [SUBMIT + "; tool('submit')", OBSERVE], fresh=False)
    assert thread(w, 1) == 'thread-1' and thread(w, 2) == 'thread-1'
