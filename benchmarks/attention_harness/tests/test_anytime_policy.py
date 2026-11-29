"""'You or the agent, anytime' (shared_help, owner 11-29): offline proof with the real broker, ledger, helper and
controller loop and a fake Dev turn (no Codex, no simulator; the no-new-runs flag is on)."""
import json
import subprocess
import sys
import threading
import time

import pytest

from benchmarks.attention_harness import dev_agent_steer as steer
from benchmarks.attention_harness import dev_agent_policies as policies
from benchmarks.attention_harness.core.dev_store import DevConflict
from benchmarks.attention_harness.dev_agent_loop import drive
from benchmarks.attention_harness.dev_agent_workspace import atomic_write, encode
from benchmarks.attention_harness.dev_help import RESERVED
from benchmarks.attention_harness.tests.test_dev_agent_d1 import request
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import Rig, SOURCE, V2


# --- the message store -------------------------------------------------------------------------------------------

def test_queue_deliver_once_acknowledge(tmp_path):
    a = steer.send(tmp_path, 'Try the left handle.', compose_seconds=12.34)
    b = steer.send(tmp_path, 'And go slower.', interrupt=True)
    assert (a['id'], b['id'], a['status']) == ('m000001', 'm000002', 'queued')
    assert steer.interrupt_requested(tmp_path)
    assert [r['state'] for r in steer.thread(tmp_path)['rows']] == ['queued', 'queued']
    got = steer.take(tmp_path, 'request:r1')
    assert [r['id'] for r in got] == ['m000001', 'm000002'] and steer.take(tmp_path, 'turn:t000002') == []
    assert not steer.interrupt_requested(tmp_path) and steer.queued(tmp_path) == []
    assert steer.reply(tmp_path, 'Will grasp the left handle and slow down.', ask=True)['acknowledges'] == ['m000001', 'm000002']
    c = steer.send(tmp_path, 'Good.')
    assert steer.reply(tmp_path, 'Thanks.')['acknowledges'] == []  # c is not delivered yet
    rows = steer.thread(tmp_path)['rows']
    assert [(r['kind'], r.get('state')) for r in rows] == [('person', 'acknowledged'), ('person', 'acknowledged'),
                                                           ('dev', None), ('person', 'queued'), ('dev', None)]
    assert rows[0]['delivered_via'] == 'step' and rows[2]['ask'] is True and rows[3]['id'] == c['id']
    assert steer.thread(tmp_path)['count'] == 3 and steer.thread(tmp_path)['compose_seconds'] == 12.3


def test_reserved_word_replaced_never_refused(tmp_path):
    steer.send(tmp_path, 'The evaluator says the button is hidden behind the door.')
    text = steer.queued(tmp_path)[0]['text']
    assert 'evaluator' not in text and 'hidden' not in text and RESERVED in text


@pytest.mark.parametrize('content', ['', '   ', 'x' * 2001, None])
def test_bad_message_refused(tmp_path, content):
    with pytest.raises(ValueError):steer.send(tmp_path, content)


def test_closed_run_takes_no_messages(tmp_path):
    steer.send(tmp_path, 'Hi.');steer.close(tmp_path)
    with pytest.raises(DevConflict):steer.send(tmp_path, 'Too late.')
    assert steer.thread(tmp_path)['open'] is False and steer.thread(tmp_path)['rows'][0]['state'] == 'queued'


def test_two_writers_never_share_a_number(tmp_path):
    ids = [];lock = threading.Lock()
    def write(i):
        value = steer.send(tmp_path, f'message {i}')
        with lock:ids.append(value['id'])
    threads = [threading.Thread(target=write, args=(i,)) for i in range(12)]
    [t.start() for t in threads];[t.join() for t in threads]
    assert len(set(ids)) == 12


def test_policy_is_agent_asks_with_its_own_id():
    assert policies.AGENT_POLICY_IDS[-1] == 'shared_help' and policies.AGENT_POLICY_IDS[4] == 'budget_matched_random_escalation'
    assert policies.normalize_parameters('shared_help') == {'min_new_executions': 1}
    assert 'shared_help' in [p['policy_id'] for p in policies.policy_options()['policies']]


# --- the broker: the next devtool response carries the message -----------------------------------------------------

@pytest.fixture
def anytime(tmp_path):
    r = Rig(tmp_path, 'shared_help')
    yield r
    r.close()


def test_next_response_carries_message_once(anytime):
    r = anytime
    assert 'person_messages' not in r.call('observe')
    steer.send(r.ws.private, 'Look behind the sink.')
    first = r.call('observe', rid='look')
    assert [m['text'] for m in first['person_messages']] == ['Look behind the sink.']
    assert first['person_message_text'].startswith('MESSAGE FROM THE PERSON WATCHING') and 'devtool.py reply' in first['person_message_text']
    assert 'person_messages' not in r.call('observe')
    again = r.broker.accept(request('look', 'observe', {}))  # a replayed request id returns the same receipt
    assert [m['id'] for m in again['person_messages']] == ['m000001']
    steer.send(r.ws.private, 'Second one.')
    replay = r.broker.accept(request('look', 'observe', {}))  # a replay is never given new messages
    assert [m['id'] for m in replay['person_messages']] == ['m000001'] and [m['id'] for m in steer.queued(r.ws.private)] == ['m000002']
    assert steer.thread(r.ws.private)['rows'][0]['delivered_via'] == 'step'


def test_practice_result_carries_message_and_help_still_works(anytime):
    r = anytime
    steer.send(r.ws.private, 'Grip lower on the mug.', interrupt=True)
    done = r.call('run')
    assert done['status'] == 'completed' and done['person_messages'][0]['interrupt'] is True
    assert r.call('ask_help', {'question': 'Where is the handle?'})['result']['requested']  # Dev still asks on its own


def test_reply_acknowledges_and_is_free(anytime):
    r = anytime
    steer.send(r.ws.private, 'Use the right arm.');r.call('observe')
    before = r.ledger.snapshot()['used']
    answer = r.call('reply', {'text': 'Switching to the right arm next practice. Should I keep the base still?', 'ask': True})
    assert answer['status'] == 'completed' and answer['result']['acknowledges'] == ['m000001']
    assert r.ledger.snapshot()['used'] == before
    rows = steer.thread(r.ws.private)['rows']
    assert rows[0]['state'] == 'acknowledged' and rows[1] == dict(rows[1], kind='dev', ask=True)
    bad = r.call('reply', {'text': ''})
    assert (bad['status'], bad['error']) == ('rejected', 'invalid_reply')
    assert r.call('reply', {'text': 'x', 'extra': 1})['error'] == 'invalid_payload'


def test_reply_refused_outside_anytime(tmp_path):
    r = Rig(tmp_path, 'agent_initiated_help')
    try:
        steer.send(r.ws.private, 'Not delivered here.')
        assert r.call('reply', {'text': 'Hello.'})['error'] == 'policy_denied'
        assert 'person_messages' not in r.call('observe')
    finally:r.close()


def test_devtool_prints_the_message_first(anytime):
    r = anytime
    steer.send(r.ws.private, 'Open the left door first.');r.call('observe', rid='seen')
    task = json.loads((r.ws.ws/'task.json').read_bytes())
    out = subprocess.run([sys.executable, str(r.ws.ws/'docs/devtool.py'), 'wait', 'seen', '--timeout', '5'],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.startswith('MESSAGE FROM THE PERSON WATCHING') and '[m000001] Open the left door first.' in out.stdout
    body = json.loads(out.stdout.split('\n\n', 1)[1])
    assert 'person_messages' not in body and body['status'] == 'completed'
    assert task.get('policy_id') is None  # this rig's workspace was prepared without a policy id


# --- the controller loop with a fake Dev turn -------------------------------------------------------------------------

class Session:
    """A fake Codex turn. 'think' keeps the turn busy without tool calls (Dev reasoning or writing code) until cancelled;
    a callable runs inside the turn (the person acting at that moment)."""
    def __init__(self, ws, scripts):
        self.ws = ws;self.scripts = scripts;self.turn = 0;self.thread_id = None;self.usage = {};self.prompts = [];self.cancels = []
        self.cancelled = None
    def quiesce(self):
        from contextlib import nullcontext
        return nullcontext()
    def checkpoint(self):return dict(turn=self.turn, thread_id=self.thread_id)
    def cancel(self, reason):
        self.cancels.append(reason);self.cancelled = reason
    def start(self, prompt):return self.resume(None, prompt)
    def resume(self, thread, prompt):
        self.turn += 1;self.thread_id = 'fake';self.prompts.append(prompt);self.cancelled = None
        yield {'type': 'turn.started'}
        for index, op in enumerate(self.scripts[min(self.turn - 1, len(self.scripts) - 1)]):
            if callable(op):op();continue
            if op == 'think':
                until = time.monotonic() + 20
                while self.cancelled is None and time.monotonic() < until:
                    yield {'type': 'reasoning'};time.sleep(.01)
                if self.cancelled:return  # the process was killed: the stream just ends
                continue
            rid = 's%02d-%02d-%s' % (self.turn, index, op)
            if op == 'submit':atomic_write(self.ws.ws, 'work/main.py', SOURCE + f'# turn {self.turn}\n'.encode())
            atomic_write(self.ws.ws, 'rpc/requests/' + rid + '.json', encode(request(rid, op)))
            until = time.monotonic() + 120
            while time.monotonic() < until:
                path = self.ws.canonical/'rpc/responses'/(rid + '.json')
                if path.exists() and json.loads(path.read_bytes())['status'] in ('completed', 'rejected', 'needs_review'):break
                yield {'type': 'tool.wait'};time.sleep(.002)
            else:raise AssertionError('session tool timeout')
        yield {'type': 'turn.completed'}


def run_loop(r, scripts, **kwargs):
    r.broker.close();session = Session(r.ws, scripts)
    result = drive(r.ws, session, r.ledger, executor=r.executor, prober=r.prober, helper=r.helper,
                   agent_policy_version=V2, policy=r.helper.policy, completion_reader=lambda *a: False, **kwargs)
    return result, session


def test_message_between_turns_opens_the_next_prompt(tmp_path):
    r = Rig(tmp_path, 'shared_help')
    steer.send(r.ws.private, 'Start with the drawer, not the door.')
    result, session = run_loop(r, [['observe'], [], [], []])
    assert session.prompts[0].startswith('MESSAGE FROM THE PERSON WATCHING') and 'Start with the drawer' in session.prompts[0]
    assert not any('MESSAGE FROM' in p for p in session.prompts[1:])
    assert steer.thread(r.ws.private)['rows'][0]['delivered_via'] == 'turn'
    assert steer.thread(r.ws.private)['open'] is False and result['reason'] == 'agent_idle'


def test_interrupt_now_ends_a_thinking_turn_and_is_not_a_failure(tmp_path):
    r = Rig(tmp_path, 'shared_help')
    say = lambda: steer.send(r.ws.private, 'Stop, the mug is on the other counter.', interrupt=True)
    result, session = run_loop(r, [['observe', say, 'think'], [], [], [], []])
    assert session.cancels[0] == 'person_interrupt'
    second = session.prompts[1]
    assert second.startswith('MESSAGE FROM THE PERSON WATCHING') and 'interrupted your previous turn' in second
    assert 'ended with an error' not in second
    # The interrupted turn is neither a session failure nor an idle turn: three empty turns after it end the run.
    assert result['reason'] == 'agent_idle' and len(session.prompts) == 4
    row = steer.thread(r.ws.private)['rows'][0]
    assert row['state'] == 'delivered' and row['delivered_via'] == 'interrupt'


def test_interrupt_never_kills_a_running_practice(tmp_path):
    r = Rig(tmp_path, 'shared_help')
    started, release = threading.Event(), threading.Event()
    execute = r.executor.execute
    def slow(*args, **kwargs):
        started.set();assert release.wait(30);return execute(*args, **kwargs)
    r.executor.execute = slow
    def person():
        assert started.wait(30)
        steer.send(r.ws.private, 'Wrong object!', interrupt=True)
        time.sleep(.6);release.set()  # the loop checked for interrupts while the practice ran and left it alone
    threading.Thread(target=person, daemon=True).start()
    result, session = run_loop(r, [['run'], [], [], []])
    assert 'person_interrupt' not in session.cancels and r.executor.calls == 1
    receipt = json.loads((r.ws.canonical/'rpc/responses/s01-00-run.json').read_bytes())
    assert receipt['status'] == 'completed' and receipt['person_messages'][0]['text'] == 'Wrong object!'


# --- the page's command ----------------------------------------------------------------------------------------------

def test_page_command_queues_only_for_open_anytime_runs(tmp_path):
    from types import SimpleNamespace
    from benchmarks.attention_harness.daily_dev_v2 import DailyDevV2
    eid = 'devexp-' + 'a' * 24;cell = dict(experiment_id=eid, artifact_dir=str(tmp_path), policy_id='shared_help', state='running')
    bridge = DailyDevV2.__new__(DailyDevV2);bridge.store = lambda e: SimpleNamespace(cell=lambda key: cell)
    path = f'/api/dev-v2/experiments/{eid}/message'
    got = bridge.post(path, dict(cell='k', content='Lower the arm.', interrupt=True, compose_seconds=3), replied_by='u-1')
    assert got == dict(status='queued', id='m000001', interrupt=True)
    assert steer.queued(tmp_path/'agent/private')[0]['by'] == 'u-1'
    with pytest.raises(ValueError):bridge.post(path, dict(cell='k', content='x', replied_by='spoofed'))
    cell['state'] = 'completed'
    with pytest.raises(DevConflict, match='ended'):bridge.post(path, dict(cell='k', content='x'))
    cell.update(state='running', policy_id='agent_initiated_help')
    with pytest.raises(DevConflict, match='does not take messages'):bridge.post(path, dict(cell='k', content='x'))
