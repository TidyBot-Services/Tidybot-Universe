"""11-25 (user: "no matter where the price are coming from they should use openrouter price"): token prices for the run
list's money score and the Analysis page come from OpenRouter's public model list, whatever served the run (the lab's
PARCC models, the lab's Codex, or a person's own key).

The list is read at most once a day in a background thread and kept in <state_dir>/openrouter-prices.json, so
/api/runs never waits on the network; until the first read the page uses its own copy (ui/lite_model.js PRICES).
A model that runs elsewhere is priced as its OpenRouter twin (ALIASES); OpenAI models without a vendor prefix get
"openai/". Prices are dollars per 1M tokens: [new input, cached input, output].
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import urllib.request

URL = 'https://openrouter.ai/api/v1/models'
LIMIT = 8 << 20          # the list is about 0.9 MB (11-24)
FRESH_SECONDS = 24 * 3600
RETRY_SECONDS = 600      # after a failed read
OFFLINE_ENV = 'ATTENTIONBENCH_PRICES_OFFLINE'
# The lab's models and the OpenRouter model each one is.
ALIASES = {'parcc/GLM': 'z-ai/glm-5.3', 'parcc/Qwen': 'qwen/qwen3.6-35b-a3b'}


def openrouter_id(model):
    """The OpenRouter id a run's model is priced as, or None."""
    if not isinstance(model, str) or not 0 < len(model) <= 128:return None
    if model in ALIASES:return ALIASES[model]
    if model.startswith('parcc/'):return None
    return model if '/' in model else 'openai/' + model


def parse(raw):
    """{openrouter id: [new input, cached input, output]} in dollars per 1M tokens, from the /models JSON."""
    rows = json.loads(raw).get('data')
    if not isinstance(rows, list):raise ValueError('models_list_invalid')
    out = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str):continue
        p = row.get('pricing') or {}
        try:
            fresh, out_ = float(p['prompt']), float(p['completion'])
            cached = float(p.get('input_cache_read') or p['prompt'])
        except (KeyError, TypeError, ValueError):continue
        if min(fresh, cached, out_) < 0:continue  # OpenRouter marks variable-price routers with -1
        out[row['id']] = [round(fresh * 1e6, 6), round(cached * 1e6, 6), round(out_ * 1e6, 6)]
    if not out:raise ValueError('models_list_empty')
    return out


def fetch():
    request = urllib.request.Request(URL, headers={'User-Agent': 'hail-bench-prices'})
    with urllib.request.urlopen(request, timeout=20) as response:return parse(response.read(LIMIT))


class OpenRouterPrices:
    def __init__(self, path, clock, *, fetch=fetch, start_thread=True):
        self.path, self.clock, self.fetch, self.start_thread = Path(path), clock, fetch, start_thread
        self.lock = threading.Lock();self.reading = False;self.failed_at = None
        try:
            saved = json.loads(self.path.read_text())
            self.prices, self.read_at = dict(saved['prices']), float(saved['read_at'])
        except (OSError, ValueError, KeyError, TypeError):
            self.prices, self.read_at = {}, None

    def refresh(self):
        """Read the list now (the background thread's work; tests call it directly)."""
        try:prices = self.fetch()
        except Exception:
            with self.lock:self.reading = False;self.failed_at = self.clock()
            return False
        now = self.clock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix='.prices-')
        with os.fdopen(fd, 'w') as handle:json.dump(dict(read_at=now, source=URL, prices=prices), handle)
        os.replace(tmp, self.path)
        with self.lock:self.prices, self.read_at, self.reading, self.failed_at = prices, now, False, None
        return True

    def _maybe_refresh(self):
        if os.environ.get(OFFLINE_ENV) == '1':return  # tests never read the internet
        now = self.clock()
        with self.lock:
            stale = self.read_at is None or now - self.read_at >= FRESH_SECONDS
            if not stale or self.reading or (self.failed_at is not None and now - self.failed_at < RETRY_SECONDS):return
            self.reading = True
        if self.start_thread:threading.Thread(target=self.refresh, name='openrouter-prices', daemon=True).start()
        else:self.refresh()

    def for_models(self, models):
        """{run model id: [new input, cached input, output]} for the models given, from the last read (never waits)."""
        self._maybe_refresh()
        with self.lock:prices = self.prices
        out = {}
        for model in models:
            price = prices.get(openrouter_id(model))
            if price:out[model] = price
        return out

    def read_at_time(self):
        return self.read_at


def run_models(row):
    """Every model a run used: the run's own and each role's (dev, advisor, eval)."""
    found = {row.get('model')}
    roles = ((((row.get('locked') or {}).get('config') or {}).get('agent_provider') or {}).get('roles') or {})
    if isinstance(roles, dict):found |= {(r or {}).get('model') for r in roles.values() if isinstance(r, dict)}
    return {m for m in found if isinstance(m, str) and m}
