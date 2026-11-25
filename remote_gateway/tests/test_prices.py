"""11-25 (user): every run is priced at OpenRouter's list price, whatever served it (remote_gateway/prices.py)."""
import json

from remote_gateway import prices

LIST = json.dumps({'data': [
    {'id': 'z-ai/glm-5.3', 'pricing': {'prompt': '0.00000007', 'completion': '0.0000014', 'input_cache_read': '0.0000000689'}},
    {'id': 'openai/gpt-6.2-sol', 'pricing': {'prompt': '0.000002', 'completion': '0.00001', 'input_cache_read': '0.0000001'}},
    {'id': 'nvidia/nemotron-3.5-super-vl:free', 'pricing': {'prompt': '0', 'completion': '0'}},
    {'id': 'openrouter/auto', 'pricing': {'prompt': '-1', 'completion': '-1'}},
    {'id': 'broken', 'pricing': {}}]}).encode()


def test_ids_and_parse():
    assert prices.openrouter_id('parcc/GLM') == 'z-ai/glm-5.3'
    assert prices.openrouter_id('gpt-6.2-sol') == 'openai/gpt-6.2-sol'
    assert prices.openrouter_id('nvidia/nemotron-3.5-super-vl:free') == 'nvidia/nemotron-3.5-super-vl:free'
    assert prices.openrouter_id('parcc/Unknown') is None and prices.openrouter_id(None) is None
    table = prices.parse(LIST)
    assert table['z-ai/glm-5.3'] == [0.07, 0.0689, 1.4] and table['openai/gpt-6.2-sol'] == [2.0, 0.1, 10.0]
    assert table['nvidia/nemotron-3.5-super-vl:free'] == [0.0, 0.0, 0.0], 'a free model costs nothing; no cache price means the input price'
    assert 'openrouter/auto' not in table and 'broken' not in table


def test_read_once_a_day_kept_on_disk_and_retried_later(tmp_path, monkeypatch):
    monkeypatch.delenv(prices.OFFLINE_ENV, raising=False)
    now = [1000.0];calls = []
    def fetch():
        calls.append(now[0])
        if len(calls) == 2:raise OSError('offline')
        return prices.parse(LIST)
    p = prices.OpenRouterPrices(tmp_path / 'p.json', lambda: now[0], fetch=fetch, start_thread=False)
    assert p.for_models({'parcc/GLM', 'gpt-6.2-sol', 'parcc/Qwen'}) == {'parcc/GLM': [0.07, 0.0689, 1.4], 'gpt-6.2-sol': [2.0, 0.1, 10.0]}
    now[0] += 3600;p.for_models({'parcc/GLM'});assert len(calls) == 1, 'fresh for a day'
    now[0] += 24 * 3600;assert p.for_models({'parcc/GLM'}) == {'parcc/GLM': [0.07, 0.0689, 1.4]}, 'a failed read keeps the last prices'
    now[0] += 60;p.for_models({'parcc/GLM'});assert len(calls) == 2, 'no retry for 10 minutes'
    now[0] += 600;p.for_models({'parcc/GLM'});assert len(calls) == 3
    again = prices.OpenRouterPrices(tmp_path / 'p.json', lambda: now[0], fetch=lambda: 1 / 0, start_thread=False)
    assert again.for_models({'gpt-6.2-sol'}) == {'gpt-6.2-sol': [2.0, 0.1, 10.0]}, 'kept on disk across restarts'


def test_offline_switch_never_reads(tmp_path, monkeypatch):
    monkeypatch.setenv(prices.OFFLINE_ENV, '1')
    p = prices.OpenRouterPrices(tmp_path / 'p.json', lambda: 0.0, fetch=lambda: 1 / 0, start_thread=False)
    assert p.for_models({'parcc/GLM'}) == {}


def test_run_models_takes_every_role():
    row = {'model': 'gpt-6.2-sol', 'locked': {'config': {'agent_provider': {'roles': {'dev': {'model': 'gpt-6.2-sol'}, 'eval': {'model': 'parcc/GLM'}}}}}}
    assert prices.run_models(row) == {'gpt-6.2-sol', 'parcc/GLM'}
