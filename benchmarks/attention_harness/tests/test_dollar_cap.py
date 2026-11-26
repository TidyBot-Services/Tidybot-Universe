"""11-26 (user): each run stops cleanly once its Dev + Eval tokens cost $35 (the gateway adds dollar_cap_usd).

The cost is a Dev session's newest input / cached input / output at the Dev model's price plus every Eval call's own
split at the Eval model's; the Advisor is not counted ("cost should be dev + eval excluding advisor").
No simulator, model or network.
"""
import json

import pytest

from benchmarks.attention_harness import dev_agent_token_caps as caps
from benchmarks.attention_harness.dev_agent_token_caps import TokenCaps


class Ledger:
    def __init__(self, rows=()):self.rows = list(rows)
    def jobs(self):return self.rows


def usage(new, cached, out):
    return dict(input_tokens=new + cached, cached_input_tokens=cached, output_tokens=out, total_tokens=new + cached + out)


def write_eval(private):
    """Two Eval calls (a version and an extra scene), a plain summary, a help answer and a Dev turn."""
    for rel, row in (('eval/v0001/usage.json', dict(error=None, usage=usage(1_000_000, 4_000_000, 100_000))),
                     ('eval/v0001/scene-2/usage.json', dict(error=None, usage=usage(500_000, 1_000_000, 50_000))),
                     ('eval/v0001/plain-usage.json', usage(500_000, 0, 0)),
                     ('help/e000001/advisor.json', dict(usage=dict(codex_usage=dict(total_tokens=9_000_000)))),
                     ('turns/t0001/usage.json', usage(9_000_000, 0, 0))):
        (private / rel).parent.mkdir(parents=True, exist_ok=True);(private / rel).write_text(json.dumps(row))


def test_cost_is_dev_plus_eval_not_the_advisor(tmp_path):
    # Dev: 1M new $2 + 10M cached $1 + 0.5M output $5 = $8.
    # Eval: 2M new $4 + 5M cached $0.50 + 0.15M output $1.50 = $6. The Advisor and Dev turn files are not Eval.
    write_eval(tmp_path)
    t = TokenCaps(Ledger([dict(kind='help', state='settled', usage=dict(total_tokens=9_000_000))]),
                  dollar_cap=35, dev_model='gpt-6.2-sol', eval_model='gpt-6.2-sol', private=tmp_path,
                  usage_reader=lambda tid: usage(1_000_000, 10_000_000, 500_000))
    t.event({'type': 'thread.started', 'thread_id': 'a'})
    assert t.dollars() == pytest.approx(14.0)
    assert t.check(0) is None


def test_stops_at_the_cap_with_a_clear_reason():
    t = TokenCaps(Ledger(), dollar_cap=35, dev_model='gpt-6.2-sol', usage_reader=lambda tid: usage(10_000_000, 100_000_000, 1_000_000))
    t.event({'type': 'thread.started', 'thread_id': 'a'})
    assert t.dollars() == pytest.approx(20 + 10 + 10)
    assert t.check(3) == 'dollar_cap'
    assert t.detail('dollar_cap') == 'Stopped automatically: $35.00 run limit reached (Dev and Eval tokens at OpenRouter list prices). Used $40.00.'


def test_stream_usage_counts_when_the_session_file_is_missing_and_survives_resume():
    t = TokenCaps(Ledger(), dollar_cap=35, dev_model='gpt-6.2-sol', usage_reader=lambda tid: None)
    t.event({'type': 'thread.started', 'thread_id': 'a'})
    t.event({'type': 'turn.completed', 'usage': usage(20_000_000, 0, 0)})
    assert t.check(0) == 'dollar_cap'
    again = TokenCaps(Ledger(), dollar_cap=35, dev_model='gpt-6.2-sol', usage_reader=lambda tid: None)
    again.restore(json.loads(json.dumps(t.state())))
    assert again.dollars() == pytest.approx(40.0)


def test_no_cap_without_the_field_or_without_a_price():
    big = lambda tid: usage(100_000_000, 0, 0)
    for t in (TokenCaps(Ledger(), dev_model='gpt-6.2-sol', usage_reader=big, total=None, before_first=None),
              TokenCaps(Ledger(), dollar_cap=35, dev_model='some/unpriced-model', usage_reader=big, total=None, before_first=None)):
        t.event({'type': 'thread.started', 'thread_id': 'a'})
        assert t.check(0) is None


def test_prices_match_the_page():
    import re
    from pathlib import Path
    page = (Path(caps.__file__).parent / 'ui/lite_model.js').read_text()
    for model, p in caps.PRICES.items():
        m = re.search(r"'%s': \{label: '[^']*', p: \[([^\]]*)\]\}" % re.escape(model), page)
        assert m and tuple(float(x) for x in m.group(1).split(',')) == tuple(float(x) for x in p), model


def test_selection_field_is_checked_and_kept():
    from benchmarks.attention_harness.dev_agent_config import normalize
    base = dict(dev_mode='agent', budget_tier='dev', tasks=['t'], seeds=[0], policies=['autonomous'], mode='experiment')
    try:
        assert normalize(dict(base, dollar_cap_usd=35))['dollar_cap_usd'] == 35
    except ValueError as exc:  # the minimal selection may be refused for another reason; the cap check must not be it
        assert 'dollar' not in str(exc)
    for bad in (0, -1, 'x', float('nan'), 10001, True):
        with pytest.raises(ValueError):
            normalize(dict(base, dollar_cap_usd=bad))


def test_run_list_sends_the_eval_split(tmp_path):
    from benchmarks.attention_harness.run_usage import token_usage
    write_eval(tmp_path)
    (tmp_path / 'quota-own.json').write_text(json.dumps(dict(threads={}, call_tokens=17_150_000)))
    got = token_usage(tmp_path, home=tmp_path)
    assert got['eval'] == dict(input=7_000_000, cached_input=5_000_000, output=150_000) and got['calls'] == 17_150_000
