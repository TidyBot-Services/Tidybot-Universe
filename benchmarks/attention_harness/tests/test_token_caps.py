"""11-25 (owner): per-run token caps replace the 5-points-per-10-versions Codex rule, for every provider.

(A) 50M tokens since the last new accepted version -> tokens_without_version; (B) 200M tokens per run -> token_total_cap.
Counts come from the ledger's settled usage (Dev turns, one-shot calls) and each Dev session's rollout total; the mark
for (A) is kept in loop.json, so both survive pause/resume. A Dev thread's usage is cumulative (live ledgers on qifei:
each turn.completed reports the thread's total so far), so the fake rollout reports 26 tokens per turn so far.
Fake Codex, fake executor; no simulator, model or network.
"""
from benchmarks.attention_harness import dev_agent_token_caps as caps
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_session import CodexAgentSession
from benchmarks.attention_harness.dev_agent_token_caps import TokenCaps
from benchmarks.attention_harness.tests.test_dev_agent_d2 import fake_session, ws  # noqa: F401 (fixture)
from benchmarks.attention_harness.tests.test_reject_loop_stop import OBSERVE, drive_fake, loop_state, pause_after
from benchmarks.attention_harness.dev_agent_adapters import FakeProber
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor

TURN = 17 + 9  # tokens per fake turn


def cumulative(ws):
    """The fake thread's rollout total: every turn so far, like Codex's total_token_usage."""
    counter = ws.ws / 'work' / 'turn-counter'
    return lambda tid: TURN * int(counter.read_text()) if counter.exists() else None


def run(ws, scripts, token_caps, *, ledger=None, session=None, control=lambda:None):
    ledger = ledger or token_caps.ledger
    session = session or fake_session(ws, scripts)
    result = drive(ws, session, ledger, executor=Executor(), prober=FakeProber(), control=control, token_caps=token_caps)
    return result, session


def test_owner_numbers_and_page_text():
    assert caps.TOKENS_BEFORE_FIRST_VERSION == 100_000_000  # owner 11-25: 1 亿 before the first version
    assert caps.TOKENS_WITHOUT_VERSION == 50_000_000 and caps.TOKENS_PER_RUN == 200_000_000
    assert '100M tokens before the first version' in caps.BEFORE_FIRST_MESSAGE
    assert '50M tokens without a new version' in caps.WITHOUT_VERSION_MESSAGE
    assert '200M tokens used (run limit)' in caps.TOTAL_MESSAGE


def test_total_cap_stops_the_run_and_says_why(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    tc = TokenCaps(ledger, without_version=None, total=4 * TURN, rollout_reader=cumulative(ws))
    result, session = run(ws, [OBSERVE], tc)
    assert result['reason'] == 'token_total_cap' and result['state'] == 'failed' and session.turn == 4
    assert result['stop_detail'].startswith('Stopped automatically: ') and 'tokens used (run limit)' in result['stop_detail']


def test_before_the_first_version_the_larger_allowance_applies_and_is_named(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    tc = TokenCaps(ledger, before_first=6 * TURN, without_version=3 * TURN, total=None, rollout_reader=cumulative(ws))
    result, session = run(ws, [OBSERVE], tc)
    assert result['reason'] == 'tokens_before_first_version' and session.turn == 6  # not 3: no version yet
    assert result['stop_detail'].startswith('Stopped automatically: ') and 'tokens before the first version' in result['stop_detail']


def test_a_new_accepted_version_restarts_the_count(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    tc = TokenCaps(ledger, before_first=6 * TURN, without_version=3 * TURN, total=None, rollout_reader=cumulative(ws))
    result, session = run(ws, [OBSERVE, "tool('submit'); import time; time.sleep(3)", OBSERVE], tc)
    # The version lands in turn 2, so the count restarts there with the smaller allowance: stop after turn 5.
    assert result['reason'] == 'tokens_without_version' and session.turn == 5
    assert 'tokens without a new version' in result['stop_detail']
    assert loop_state(ws)['token_caps']['versions'] == 1


def test_a_long_turn_is_counted_from_the_session_file_before_it_settles(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    seen = []
    def rollout(tid):
        seen.append(tid);return 10**9
    tc = TokenCaps(ledger, rollout_reader=rollout)
    result, session = run(ws, [OBSERVE], tc)
    assert result['reason'] == 'token_total_cap' and session.turn == 1 and 'fake-thread-exact' in seen
    assert list(loop_state(ws)['token_caps']['threads']) == ['fake-thread-exact']


def test_counts_survive_pause_and_resume(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    session = fake_session(ws, [OBSERVE])
    tc = TokenCaps(ledger, without_version=None, total=5 * TURN, rollout_reader=cumulative(ws))
    result, _ = run(ws, None, tc, session=session, control=pause_after(ws, 3))
    assert result['reason'] == 'operator_paused' and loop_state(ws)['token_caps']['mark'] == 0
    resumed = CodexAgentSession(ws.ws, ws.private, command_factory=session.command_factory)
    tc = TokenCaps(ledger, without_version=None, total=5 * TURN, rollout_reader=cumulative(ws))  # a fresh controller
    result, _ = run(ws, None, tc, session=resumed)
    assert result['reason'] == 'token_total_cap' and resumed.turn == 5


def test_cumulative_turn_usage_is_not_summed_and_one_shot_calls_add_up(ws):
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    for n, total in enumerate((1000, 1500, 1800), 1):  # one thread's turn.completed totals, as on live ledgers
        ledger.reserve(f't{n}', 'model_turn', {'model_turns': 1}); ledger.claim(f't{n}'); ledger.settle(f't{n}', {}, usage=dict(input_tokens=total, output_tokens=0))
    for n in (1, 2):  # each Eval is its own one-shot call
        ledger.reserve(f'e{n}', 'eval', {}); ledger.claim(f'e{n}'); ledger.settle(f'e{n}', {}, usage=dict(input_tokens=70, output_tokens=30))
    tc = TokenCaps(ledger, without_version=None, total=None, rollout_reader=lambda tid: None)
    assert tc.used() == 1800 + 200  # a resumed pre-11-25 run: the ledger's last turn is the Dev total
    tc.event(dict(type='thread.started', thread_id='a')); tc.event(dict(type='turn.completed', usage=dict(input_tokens=500, output_tokens=0)))
    tc.event(dict(type='thread.started', thread_id='b')); tc.event(dict(type='turn.completed', usage=dict(input_tokens=1700, output_tokens=0)))
    assert tc.used() == 500 + 1700 + 200  # two threads add up; each counts its newest total once
    class Broker:histories = dict(versions=[dict(outcome=dict(status='invalid_submission'))])
    assert caps.accepted_versions(Broker) == 0
