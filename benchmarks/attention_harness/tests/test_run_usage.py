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
    assert run_usage.token_usage(private, home) == dict(dev=dict(input=150, cached_input=60, output=10, unsplit=40), calls=900)
    assert run_usage.token_usage(tmp_path / 'nothing', home) is None
