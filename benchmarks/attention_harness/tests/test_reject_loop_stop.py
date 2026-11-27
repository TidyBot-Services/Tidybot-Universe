"""11-25 (owner): a run stuck on rejected requests stops itself.

devexp-8414588d spun 350 model turns (00:47-02:51 EST 11-24) while every practice was rejected before dispatch; nothing
was charged, so no budget fell and the harness kept sending "Continue the task". Two guards, both per run and kept in
loop.json across pause/resume:
- 5 identical rejections in a row -> repeated_rejection;
- 10 model turns in a row with no execution dispatched and no new version -> no_progress_turns (a probe alone is not progress).
Fake Codex, fake executor; no simulator, model or network.
"""
import json

from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.dev_agent_broker import REPEATED_REJECTION_LIMIT
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_loop import QUIET_TURN_LIMIT, drive
from benchmarks.attention_harness.dev_agent_session import CodexAgentSession
from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor, fake_session, ws  # noqa: F401 (fixture)

OBSERVE = "tool('observe')"
REJECTED = "tool('observe'); tool('run','--entry','bad','--no-eval')"  # rejected before dispatch, like the incident
# The incident's messages were not all identical: alternate two pre-dispatch rejections so the same-reason guard never fires.
ALTERNATING = ("tool('observe'); tool('run','--entry',('bad' if int(note.read_text())%2 else 'work/missing.py'),'--no-eval')")


def drive_fake(ws, scripts, *, ledger=None, session=None, control=lambda:None, executor=None):
    ledger = ledger or AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    session = session or fake_session(ws, scripts)
    executor = executor or Executor()
    result = drive(ws, session, ledger, executor=executor, prober=FakeProber(), control=control)
    return result, session, ledger, executor


def loop_state(ws):
    return json.loads((ws.private / 'loop.json').read_bytes())


def pause_after(ws, turns):
    """The owner presses Pause once `turns` quiet turns are on record (checked between turns, so no turn is cut)."""
    return lambda:'pause' if (ws.private / 'loop.json').exists() and loop_state(ws).get('quiet_turns', 0) >= turns else None


def test_limits_are_the_owner_numbers():
    assert REPEATED_REJECTION_LIMIT == 5 and QUIET_TURN_LIMIT == 10


def test_same_rejection_five_times_stops_the_run_and_says_why(ws):
    result, session, ledger, executor = drive_fake(ws, [REJECTED])
    assert result['reason'] == 'repeated_rejection' and result['state'] == 'failed'
    assert session.turn == REPEATED_REJECTION_LIMIT and executor.calls == 0
    # Completed probes between the rejections do not reset the streak.
    assert ledger.snapshot()['used']['read_only_probes'] == REPEATED_REJECTION_LIMIT
    assert result['stop_detail'] == 'Stopped automatically: the same rejection came back on 5 consecutive requests (invalid_entry).'
    assert 'fatal_cause' not in result


def test_incident_replay_ten_quiet_turns_stop_the_run_long_before_350(ws):
    result, session, ledger, executor = drive_fake(ws, [ALTERNATING])
    assert result['reason'] == 'no_progress_turns' and result['state'] == 'failed'
    assert session.turn == QUIET_TURN_LIMIT and executor.calls == 0
    snap = ledger.snapshot()
    assert snap['used']['moving_executions'] == 0 and snap['used']['formal_versions'] == 0
    assert result['stop_detail'].startswith('Stopped automatically: 10 model turns in a row with no execution and no new version. Last rejection: ')
    assert '/' not in result['stop_detail'].split('Last rejection: ')[1]  # paths are replaced before the page shows it


def test_probes_alone_are_not_progress(ws):
    result, session, _, _ = drive_fake(ws, [OBSERVE])
    assert result['reason'] == 'no_progress_turns' and session.turn == QUIET_TURN_LIMIT
    assert result['stop_detail'] == 'Stopped automatically: 10 model turns in a row with no execution and no new version.'


def test_a_dispatched_practice_resets_both_counts(ws):
    # 9 quiet turns, then a practice that runs, then quiet again: the stop comes 10 turns after the practice.
    # 4 identical rejections before the practice and 4 after never reach 5 in a row.
    scripts = [REJECTED] * 4 + [OBSERVE] * 5 + ["tool('run','--no-eval')"] + [REJECTED] * 4 + [OBSERVE]
    result, session, ledger, executor = drive_fake(ws, scripts)
    assert executor.calls == 1 and ledger.snapshot()['used']['moving_executions'] == 1
    assert result['reason'] == 'no_progress_turns' and session.turn == 10 + QUIET_TURN_LIMIT


def test_counts_survive_pause_and_resume_and_a_paused_run_counts_nothing(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    session = fake_session(ws, [REJECTED])
    result, *_ = drive_fake(ws, None, ledger=ledger, session=session, control=pause_after(ws, 3))
    assert result['reason'] == 'operator_paused'
    state = loop_state(ws)
    assert state['quiet_turns'] == 3 and state['rejection_streak']['count'] == 3
    # A second "pause" pass while still paused runs no turn and changes no count.
    resumed = CodexAgentSession(ws.ws, ws.private, command_factory=session.command_factory)
    result, *_ = drive_fake(ws, None, ledger=ledger, session=resumed, control=lambda:'pause')
    assert result['reason'] == 'operator_paused' and resumed.turn == 3 and loop_state(ws)['quiet_turns'] == 3
    resumed = CodexAgentSession(ws.ws, ws.private, command_factory=session.command_factory)
    result, *_ = drive_fake(ws, None, ledger=ledger, session=resumed)
    assert result['reason'] == 'repeated_rejection' and resumed.turn == REPEATED_REJECTION_LIMIT


def test_quiet_count_survives_resume(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    session = fake_session(ws, [OBSERVE])
    result, *_ = drive_fake(ws, None, ledger=ledger, session=session, control=pause_after(ws, 6))
    assert result['reason'] == 'operator_paused' and loop_state(ws)['quiet_turns'] == 6
    resumed = CodexAgentSession(ws.ws, ws.private, command_factory=session.command_factory)
    result, *_ = drive_fake(ws, None, ledger=ledger, session=resumed)
    assert result['reason'] == 'no_progress_turns' and resumed.turn == QUIET_TURN_LIMIT


def test_a_normal_run_that_practices_and_submits_is_not_stopped(ws):
    scripts = ["tool('observe'); tool('run','--no-eval')", OBSERVE, OBSERVE, "tool('submit'); import time; time.sleep(20)"]
    result, session, *_ = drive_fake(ws, scripts, executor=Executor((2,)))
    assert result['reason'] == 'native_success' and session.turn == 4


def test_validation_timeouts_do_not_count_as_repeated_rejection(ws, monkeypatch):
    # 11-26 EASY15: 6 live runs stopped on 5 validation_timeout rejections from a slow host. Every practice here
    # times out; the run is no longer stopped as repeated_rejection at 5, only by the quiet-turn guard at 10.
    from benchmarks.attention_harness import dev_agent_broker
    monkeypatch.setitem(dev_agent_broker.TIMEOUTS, 'validation', -1.)
    result, session, ledger, executor = drive_fake(ws, ["tool('run','--no-eval')"])
    assert result['reason'] == 'no_progress_turns' and session.turn == QUIET_TURN_LIMIT
    assert executor.calls == 0 and 'validation_timeout' in result['stop_detail']
    assert loop_state(ws).get('rejection_streak') is None
