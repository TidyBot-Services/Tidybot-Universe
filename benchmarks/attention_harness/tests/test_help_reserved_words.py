"""11-27: a reserved word in Dev's own text must never make help unavailable.

MID15 coffee_setup_mug helpfail: Dev's policy printed "button hidden"; the 11-08 exemption (Dev's diff, code + run log,
question) sat only in HelperV2 while build_request_view and the Advisor proxy still screened the whole view, so every
required help was public_view_unavailable and the run ended agent_idle. The 11-08 test used a stub view builder and
never reached those inner checks. These tests go through the real view builder, HelperV2 and the Advisor proxy, with
every word the reserved-word patterns match, so a new pattern or a new inner screen is covered without editing them.
"""
import re
from types import SimpleNamespace

import pytest

from benchmarks.attention_harness import dev_help, dev_loop
from benchmarks.attention_harness.dev_advisor_proxy import ask as advisor_ask, default_config
from benchmarks.attention_harness.dev_help import DEV_AUTHORED_VIEW_FIELDS, RESERVED, screen_help_view
from benchmarks.attention_harness.dev_request_view import build_request_view
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import SOURCE, Rig
from benchmarks.attention_harness.dev_agent_workspace import atomic_write


def samples(pattern):
    """One plain word for every alternative of a reserved-word pattern ('[_ ]' gives both spellings)."""
    out = set()
    for alt in pattern.split('|'):
        for sep in ('_', ' '):
            word = alt.replace('[_ ]', sep)
            assert not re.search(r'[\\\[\](){}*+?^$]', word), f'pattern piece needs a sample: {alt}'
            out.add(word)
    return sorted(out)


WORDS = sorted(set(samples(dev_help.FORBIDDEN.pattern)) | set(samples(dev_loop.FORBIDDEN.pattern)))
TASK = dict(task_id='coffee_setup_mug', task_prompt='Place the mug under the dispenser.')
FRAME = dict(view='overview', sha256='0' * 64, filename='frames/overview-000000.jpg', data_url='data:image/jpeg;base64,AA==')


def test_every_pattern_word_is_actually_reserved():
    assert WORDS and all(dev_help.FORBIDDEN.search(w) or dev_loop.FORBIDDEN.search(w) for w in WORDS)


@pytest.mark.parametrize('word', WORDS)
@pytest.mark.parametrize('field', sorted(DEV_AUTHORED_VIEW_FIELDS))
def test_view_builds_and_passes_every_screen_with_the_word_in_a_dev_field(field, word):
    text = f"print('button {word}')"
    view = build_request_view(task=TASK, question=text if field == 'question' else 'How do I press it?',
                              reasoning=text if field == 'reasoning' else '', diff=text if field == 'diff' else '',
                              frames=[FRAME])
    assert view[field] == text  # Dev's words reach the Advisor unchanged
    screen_help_view(view)


@pytest.mark.parametrize('word', ['native_success', 'evaluator', 'hidden'])
def test_the_rest_of_the_view_and_every_key_keep_the_check(word):
    with pytest.raises(ValueError):
        build_request_view(task=dict(TASK, task_prompt='The ' + word + ' says'), question='q', frames=[FRAME])
    with pytest.raises(ValueError):
        screen_help_view({'question': 'q', 'eval_review': {'private_score': 1}})
    with pytest.raises(ValueError):
        screen_help_view({'question': 'q', word + '_note': 'x'})


class Client:
    def __init__(self, answer):self.answer, self.calls = answer, []
    def chat(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=self.answer, usage={}, model='fake')


@pytest.mark.parametrize('word', WORDS)
def test_advisor_proxy_takes_dev_words_and_its_own_reserved_word_is_replaced(word):
    view = build_request_view(task=TASK, question=f'Why is the button {word}?', reasoning=f"Code:\nprint('button {word}')",
                              diff=f"+print('{word}')", frames=[FRAME])
    client = Client(f'The button is {word}; move the mug left.')
    record = advisor_ask(view, default_config(), client)
    assert record['status'] == 'completed' and client.calls
    assert RESERVED in record['feedback'] and not dev_help.FORBIDDEN.search(record['feedback'])
    sent = str(client.calls[0]['messages'])
    assert f'button {word}' in sent  # the Advisor saw Dev's own words


def test_required_help_reaches_the_advisor_when_dev_code_and_log_say_hidden(tmp_path):
    """End to end through the real broker, HelperV2 and public_request_view (reactive_help = MID15 helpfail)."""
    r = Rig(tmp_path, 'reactive_help')
    seen = []
    def advisor(view, *a, **k):
        seen.append(view)
        return dict(feedback='The button is hidden behind the mug.', usage={}, cache_hit=False)
    r.helper.ask_provider = advisor
    original = r.executor.execute
    def execute(source, directory, *, deadline):
        out = original(source, directory, deadline=deadline)
        return dict(out, stdout="robot0_agentview_left mug (4.9, -5.0) button hidden\nevaluator? private_note\n")
    r.executor.execute = execute
    try:
        atomic_write(r.ws.ws, 'work/main.py', SOURCE + b"print('button', 'hidden')  # reward evaluator private_x hidden_y\n")
        r.clock.advance(1);r.call('submit')
        assert r.helper.pending_ask, 'reactive_help must owe a help after a failed version'
        result = r.call('ask_help', {'question': 'The button stays hidden; what next?'})['result']
        assert result['delivered'], result
        view = seen[-1]
        assert 'button hidden' in view['reasoning'] and 'stays hidden' in view['question']
        assert not r.helper.pending_ask
        assert RESERVED in r.helper.state['requests'][next(iter(r.helper.state['requests']))]['content']
    finally:r.close()


# 11-27 (owner): the same rule for Eval's input and answer, and for a person's reply.
def eval_dir(root, word):
    import json
    from PIL import Image
    from openarm365_dev_v2.tests.fakes import vision_observation
    root.mkdir(exist_ok=True)
    (root / 'trace.json').write_text(json.dumps({'status': 'failed', 'error': f'ValueError: button {word}',
        'sdk_events': [{'operation': 'move_delta', 'source': 'left_arm', 'status': 'failed', 'arguments': {'dz': .01}}]}))
    (root / 'policy.py').write_text(f"print('button', '{word}')\nmove_to(mug)\n")
    (root / 'policy-stderr.txt').write_text(f'ValueError: button {word}\n')
    for label in ('initial', 'final'):
        (root / (label + '_public_observation.json')).write_text(json.dumps(vision_observation()))
    (root / 'recording_frames').mkdir(exist_ok=True)
    Image.new('RGB', (64, 48), 'red').save(root / 'recording_frames' / '000.jpg')
    return root


EVAL_WORDS = sorted(set(WORDS) | {'native_result', 'safety'})


@pytest.mark.parametrize('word', EVAL_WORDS)
def test_eval_still_reads_dev_code_log_and_error_with_the_word_masked(tmp_path, word):
    from benchmarks.attention_harness import v2_evaluator as ev
    e = ev.build_eval_evidence(eval_dir(tmp_path / 'x', word), dict(task_id='coffee_setup_mug', task_prompt='Place the mug.'))
    assert not [o for o in e['omissions'] if 'rejected' in o], e['omissions']
    assert 'move_to(mug)' in e['policy_source'] and 'ValueError: button' in e['stderr'] and 'public_feedback' in e
    wire = ev.encoded(ev.evaluator_messages(e))
    assert not ev.FORBIDDEN.search(wire) and not dev_help.FORBIDDEN.search(ev.encoded({k: v for k, v in e.items() if k != 'frames'}))
    assert RESERVED in e['policy_source']


@pytest.mark.parametrize('word', ['hidden', 'evaluator', 'safety', 'native_success'])
def test_eval_answer_with_a_reserved_word_is_kept_with_the_word_replaced(tmp_path, word):
    import json
    from benchmarks.attention_harness import eval_agent, v2_evaluator as ev
    e = ev.build_eval_evidence(eval_dir(tmp_path / 'x', 'plain'), dict(task_id='t', task_prompt='Place the mug.'))
    answer = json.dumps({'passed': False, 'reason': f'Frame #1: the button is {word} behind the mug.'})
    record = eval_agent.ask(e, eval_agent.default_config(), Client(answer))
    assert record['status'] == 'completed' and RESERVED in record['reason']


@pytest.mark.parametrize('word', ['hidden', 'evaluator', 'native_success', 'private'])
def test_a_persons_reply_with_a_reserved_word_is_sent_with_the_word_replaced(tmp_path, word):
    import json, time
    from benchmarks.attention_harness import dev_agent_human_reply as reply
    folder = tmp_path / 'help' / 'e000001';folder.mkdir(parents=True)
    (folder / reply.WAIT).write_text(json.dumps(dict(execution_id='e000001', question='q', started_at=time.time(),
                                                     deadline_at=time.time() + 60, seconds=60)))
    assert reply.submit(tmp_path, 'e000001', content=f'The button is {word} behind the mug.')['status'] == 'received'
    sent = json.loads((folder / reply.OUTCOME).read_text())['content']
    assert sent == f'The button is {RESERVED} behind the mug.'


@pytest.mark.parametrize('word', WORDS)
@pytest.mark.parametrize('field', ['arguments', 'policy_line', 'policy_stack'])
def test_dev_text_inside_an_action_event_never_fails_the_try_or_the_help(tmp_path, field, word):
    """Dev's arguments / source line in the SDK trace: the try settles, help is delivered; SDK text still raises."""
    value = {'arguments': {'query': f'{word} button'}, 'policy_line': f"find('{word} button')",
             'policy_stack': [f"main.py:3 find('{word} button')"]}[field]
    r = Rig(tmp_path, 'agent_initiated_help')
    seen = []
    r.helper.ask_provider = lambda view, *a, **k: (seen.append(view), dict(feedback='Look left.', usage={}, cache_hit=False))[1]
    original = r.executor.execute
    def execute(source, directory, *, deadline):
        out = original(source, directory, deadline=deadline)
        out['trace'][0][field] = value
        return out
    r.executor.execute = execute
    try:
        response = r.call('run')
        assert response['status'] == 'completed', response
        assert r.call('ask_help', {'question': 'Where is it?'})['result']['delivered']
    finally:r.close()


def test_the_sdks_own_error_text_still_raises():
    from benchmarks.attention_harness import dev_agent_policies as p
    with pytest.raises(ValueError):
        p.summarize_execution('e000001', p.PublicExecution(status='failed', trace=(dict(status='failed', error={'note': 'evaluator said no'}),),
                                                           planner=(), stdout='', stderr='', artifacts=(), sequence=1, op='run'))
