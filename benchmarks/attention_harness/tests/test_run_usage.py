"""11-23: per-run token use for the Analysis page (run_usage.py)."""
import json

from benchmarks.attention_harness import run_usage


def write_rollout(sessions, thread, usage, filler=0):
    folder = sessions / '2026' / '11' / '23';folder.mkdir(parents=True, exist_ok=True)
    rows = [json.dumps(dict(type='event_msg', payload=dict(type='token_count', info=dict(total_token_usage=u)))) for u in usage]
    (folder / f'rollout-2026-11-23T01-00-00-{thread}.jsonl').write_text('x' * filler + '\n' + '\n'.join(rows) + '\n')


def test_dev_sessions_are_split_and_calls_are_a_total(tmp_path):
    home, private = tmp_path / 'codex', tmp_path / 'run' / 'agent' / 'private'
    private.mkdir(parents=True)
    a, b, gone = '01a1ffa5-b8f5-7f02-beee-666f32208aba', '01a1ffa5-b8f5-7f02-beee-666f32208abb', '01a1ffa5-b8f5-7f02-beee-666f32208abc'
    write_rollout(home / 'sessions', a, [dict(input_tokens=10, cached_input_tokens=5, output_tokens=1, total_tokens=11),
                                         dict(input_tokens=100, cached_input_tokens=60, output_tokens=7, total_tokens=107)])
    write_rollout(home / 'sessions', b, [dict(input_tokens=50, cached_input_tokens=0, output_tokens=3, total_tokens=53)], filler=run_usage.ROLLOUT_TAIL_BYTES + 10)
    (private / 'quota-own.json').write_text(json.dumps(dict(call_tokens=900, threads={a: dict(tokens=107), b: dict(tokens=53), gone: dict(tokens=40)})))
    got = run_usage.token_usage(private, home)
    assert {k: got[k] for k in ('dev', 'calls')} == dict(dev=dict(input=150, cached_input=60, output=10, unsplit=40), calls=900)
    assert run_usage.token_usage(tmp_path / 'nothing', home) is None


def advisor_answer(private, execution, **row):
    folder = private / 'help' / execution;folder.mkdir(parents=True, exist_ok=True)
    (folder / 'advisor.json').write_text(json.dumps(row))


def test_the_advisor_tokens_are_split_per_model_and_an_answer_without_a_split_is_counted_as_such(tmp_path):
    """11-29 (owner, paper III-B): C_adv, apart from Dev + Eval; never guessed when a record has only a total."""
    private = tmp_path / 'agent' / 'private';private.mkdir(parents=True)
    (private / 'quota-own.json').write_text(json.dumps(dict(call_tokens=0, threads={})))
    advisor_answer(private, 'e1', model='gpt-6.2-astra', usage=dict(prompt_tokens=900, completion_tokens=50, total_tokens=950,
                                                                    codex_usage=dict(input_tokens=1000, cached_input_tokens=400, output_tokens=50)))
    advisor_answer(private, 'e2', model='parcc/GLM', usage=dict(prompt_tokens=300, completion_tokens=20, prompt_tokens_details=dict(cached_tokens=100)))
    advisor_answer(private, 'e3', model='parcc/GLM', cache_hit=True, usage={})
    usage = run_usage.token_usage(private)
    assert usage['advisor'] == dict(input=1300, cached_input=500, output=70, answers=2, cached=1, unsplit=0,
                                    models={'gpt-6.2-astra': dict(input=1000, cached_input=400, output=50), 'parcc/GLM': dict(input=300, cached_input=100, output=20)})
    # a new answer is seen at once (the cache key follows the help folders), and one with only a total is "unsplit"
    advisor_answer(private, 'e4', model='parcc/GLM', usage=dict(total_tokens=500))
    assert run_usage.token_usage(private)['advisor']['unsplit'] == 1


def test_cost_split_prices_dev_eval_and_the_advisor_apart(tmp_path):
    roles = dict(dev=dict(model='gpt-6.2-sol'), eval=dict(model='gpt-6.2-sol'), advisor=dict(model='gpt-6.2-astra'))
    usage = dict(dev=dict(input=11_000_000, cached_input=10_000_000, output=500_000, unsplit=0), calls=16_000_000,
                 eval=dict(input=7_000_000, cached_input=5_000_000, output=150_000),
                 advisor=dict(input=2_000_000, cached_input=1_000_000, output=100_000, answers=2, cached=0, unsplit=0,
                              models={'gpt-6.2-astra': dict(input=2_000_000, cached_input=1_000_000, output=100_000)}))
    got = run_usage.cost_split(usage, roles)
    assert abs(got['c_de'] - 14) < 1e-9 and abs(got['c_adv'] - 12.4) < 1e-9 and got['c_adv_status'] == 'ok'
    # an older run with no Advisor record is "unsplit": no number is made up
    old = {k: v for k, v in usage.items() if k != 'advisor'}
    assert run_usage.cost_split(old, roles) == dict(c_de=got['c_de'], c_adv=None, c_adv_status='unsplit')
    assert run_usage.cost_split(dict(usage, advisor=dict(usage['advisor'], answers=0, models={})), roles)['c_adv_status'] == 'none'
    assert run_usage.cost_split(usage, dict(roles, advisor=dict(model='nobody/model')))['c_adv_status'] == 'ok', 'priced by the answer\'s own model'
    assert run_usage.cost_split(dict(usage, advisor=dict(usage['advisor'], models={'nobody/x': dict(input=1, cached_input=0, output=0)})), dict(roles, advisor=dict(model='nobody/model')))['c_adv_status'] == 'unpriced'
    assert run_usage.cost_split(None, roles) is None


def test_help_events_carry_times_latency_and_reply_type():
    """11-29 (owner, paper V-d): one row per help request; the gateway adds the active time per class."""
    from benchmarks.attention_harness.dev_agent_ledger import attention_summary, reply_type
    def job(i, **receipt):return dict(id=f'help:{i}', kind='help', state='settled', reserved_at=100.0 + i, settled_at=200.0 + i, receipt=receipt)
    jobs = [job(1, provider='human', delivered=True, actual_human_seconds=95.5, content='open it'),
            job(2, provider='human', delivered=True, actual_human_seconds=40, hint=dict(marks=[dict(n=1)]), typed=''),
            job(3, provider='human', delivered=True, actual_human_seconds=40, hint=dict(marks=[dict(n=1)]), typed='push here'),
            job(4, provider='advisor', delivered=True, reply_type='ai'), job(5, status='unavailable')]
    helps = attention_summary(jobs)['helps']
    assert [h['reply_type'] for h in helps] == ['text', 'sketch', 'both', 'ai', None]
    assert helps[0] == dict(id='help:1', requested_at=101.0, answered_at=201.0, provider='human', delivered=True, reply_seconds=95.5, reply_type='text')
    assert helps[3]['reply_seconds'] is None and reply_type(dict(provider='human', delivered=True, hint=dict(marks=[]), typed='x')) == 'text'
