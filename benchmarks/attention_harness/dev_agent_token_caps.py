"""Per-run token caps (11-25, owner). They replace the 5-points-per-10-versions rule (RUN_CAP_POINTS).

(A) before its first accepted version a run may use 100M tokens (tokens_before_first_version); after each later
    accepted version, 50M tokens until the next one (tokens_without_version) (owner 11-25: "第一个版本之前放宽到 1 亿、
    之后按 5000 万算，先这么做");
(B) a run stops once it has used 200M tokens in total (token_total_cap).
Both embodiments and every provider (lab Codex, PARCC, BYOK); the weekly Codex quota stop (QuotaMonitor) is separate.

Tokens are input (cached included) plus output, the way Codex reports them in total_token_usage:
- a Dev session's usage is cumulative for its thread (its turn.completed usage and its rollout `total_token_usage`
  both only grow; live ledgers on qifei confirm it), so each thread counts with its newest total: the larger of the
  last turn.completed usage seen on the stream and the rollout file (read during a long turn, which settles late).
  PARCC and BYOK Dev go through the same Codex CLI, so both readings exist for them too;
- one-shot calls (Eval, Advisor, quota probe) settle their own usage in the ledger; those are added up.
The per-thread totals and the mark for (A) (tokens at the last new accepted version) live in loop.json next to the
reject-loop counts; the ledger survives pause/resume by itself.
A run created before 11-25 that resumes starts its (A) count at its use on resume (no retroactive stop).

(C) 11-26 (user: "set a upper limit on dollar usage", each run, $35, stop cleanly): a run whose selection carries
    dollar_cap_usd (the gateway adds it to runs made from 11-26; older runs have none, so a resumed one is not stopped)
    stops once its Dev and Eval tokens cost it (user 11-26: "cost should be dev + eval excluding advisor"; help can
    be a person whose wage is not set when the run is): each Dev session's newest input / cached input / output at
    the Dev model's price, plus every Eval call's own split (run_usage.eval_usage) at the Eval model's price. Prices are the page's fallback table (OpenRouter list prices); the harness cannot
    read the gateway's daily copy. A model with no price here has no dollar cap (the token caps still apply).
"""
import json
import os
from pathlib import Path

from .dev_agent_quota import ROLLOUT_TAIL_BYTES, _tokens, rollout_tokens

TOKENS_BEFORE_FIRST_VERSION = 100_000_000
TOKENS_WITHOUT_VERSION = 50_000_000
TOKENS_PER_RUN = 200_000_000
BEFORE_FIRST_MESSAGE = 'Stopped automatically: 100M tokens before the first version.'
WITHOUT_VERSION_MESSAGE = 'Stopped automatically: 50M tokens without a new version.'
TOTAL_MESSAGE = 'Stopped automatically: 200M tokens used (run limit).'
# $ per 1M tokens: [new input, cached input, output]; the same as ui/lite_model.js PRICES (OpenRouter list, 11-25).
PRICES = {
    'gpt-6.1-sol': (2, 0.10, 10),
    'gpt-6.2-sol': (2, 0.10, 10),
    'gpt-6.2-astra': (8, 0.40, 40),
    # 11-29: OpenRouter openai/<model> list prices, read 2026-11-29.
    'gpt-6.1-terra': (1, 0.05, 5),
    'gpt-6-astra': (10, 1.0, 50),
    'gpt-6-sol': (2, 0.2, 10),
    'gpt-6-luna': (0.1, 0.01, 0.5),
    'gpt-5.6-sol': (4, 0.4, 20),
    'gpt-5.6-terra': (2, 0.2, 12),
    'gpt-5.6-luna': (0.2, 0.02, 1.2),
    'parcc/GLM': (0.07, 0.0689, 1.40),
    'parcc/Qwen': (0.05, 0.025, 0.70),
    'openai/gpt-oss-120b': (0.05, 0.05, 0.25),
}


def price(model):
    if not isinstance(model, str):return None
    return PRICES.get(model) or PRICES.get(model.split('/', 1)[1] if model.startswith('openai/') else None)


def rollout_usage(thread_id, home=None):
    """The newest total_token_usage of a Codex session ({input_tokens, cached_input_tokens, output_tokens, ...}), or None."""
    root = Path(home).expanduser() / '.codex' if home is not None else Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    best = None
    for path in root.joinpath('sessions').rglob('rollout-*%s.jsonl' % thread_id):
        try:
            size = path.stat().st_size
            for span in (ROLLOUT_TAIL_BYTES, size):
                with path.open('rb') as stream:
                    stream.seek(max(0, size - span));lines = stream.read().split(b'\n')
                found = None
                for line in reversed(lines):
                    if b'"total_token_usage"' not in line:continue
                    try:found = ((json.loads(line).get('payload') or {}).get('info') or {}).get('total_token_usage')
                    except ValueError:continue
                    if isinstance(found, dict):break
                    found = None
                if found is not None or span >= size:break
        except OSError:
            continue
        if found and (best is None or (_tokens(found) or 0) > (_tokens(best) or 0)):best = found
    return best


def dollars_text(value):
    return '$%.2f' % value


def millions(tokens):
    return '%dM' % (tokens // 1_000_000) if tokens >= 1_000_000 else str(tokens)


class TokenCaps:
    def __init__(self, ledger, *, before_first=TOKENS_BEFORE_FIRST_VERSION, without_version=TOKENS_WITHOUT_VERSION,
                 total=TOKENS_PER_RUN, rollout_reader=rollout_tokens, dollar_cap=None, dev_model=None,
                 eval_model=None, private=None, usage_reader=rollout_usage):
        self.ledger, self.before_first, self.without_version, self.total_cap = ledger, before_first, without_version, total
        self.rollout_reader = rollout_reader
        self.dev_price, self.eval_price, self.private = price(dev_model), price(eval_model or dev_model), private
        # No price for the Dev or Eval model: no dollar cap (the token caps still stop the run).
        self.dollar_cap = dollar_cap if dollar_cap is not None and self.dev_price and self.eval_price else None
        self.usage_reader = usage_reader
        self.split = {}     # Dev thread id -> newest {input_tokens, cached_input_tokens, output_tokens} seen on its stream
        self.threads = {}   # Dev thread id -> newest cumulative usage seen on its stream; kept in loop.json
        self.current = None
        self.mark = None    # tokens used when the last new accepted version came in
        self.versions = None

    # ---- persistence (loop.json) ----
    def state(self):
        return dict(threads=dict(self.threads), mark=self.mark, versions=self.versions, split=dict(self.split))

    def restore(self, saved):
        saved = saved or {}
        self.threads = dict(saved.get('threads') or {}); self.mark = saved.get('mark'); self.versions = saved.get('versions')
        self.split = dict(saved.get('split') or {})

    def event(self, event):
        """One event of the Dev session stream."""
        if not isinstance(event, dict):return
        if event.get('type') == 'thread.started' and isinstance(event.get('thread_id'), str) and event['thread_id']:
            self.current = event['thread_id'];self.threads.setdefault(self.current, 0)
        elif event.get('type') == 'turn.completed' and self.current is not None:
            tokens = _tokens(event.get('usage'))
            if tokens:
                self.threads[self.current] = max(self.threads[self.current], tokens)
                if tokens >= (_tokens(self.split.get(self.current)) or 0):self.split[self.current] = dict(event['usage'])

    # ---- counting ----
    def used(self):
        calls = last_turn = 0
        for row in self.ledger.jobs():
            tokens = _tokens(row.get('usage')) if row.get('state') in ('settled', 'unknown') else None
            if not tokens:continue
            if row.get('kind') == 'model_turn':last_turn = max(last_turn, tokens)  # cumulative, never summed
            else:calls += tokens
        sessions = 0
        for tid, seen in self.threads.items():
            try:now = self.rollout_reader(tid) or 0
            except Exception:now = 0
            sessions += max(seen, now)
        # A run that resumes from before 11-25 has no thread totals yet: its ledger's last turn is a lower bound.
        return calls + max(sessions, last_turn)

    def dollars(self):
        """The run's Dev + Eval token cost in dollars (not the Advisor), or None without a price."""
        if not self.dev_price or not self.eval_price:return None
        cost = 0
        if self.private is not None:
            from .run_usage import eval_usage
            e = eval_usage(self.private)
            cost += (max(0, e['input'] - e['cached_input']) * self.eval_price[0] + e['cached_input'] * self.eval_price[1]
                     + e['output'] * self.eval_price[2])
        for tid in set(self.threads) | set(self.split):
            try:usage = self.usage_reader(tid)
            except Exception:usage = None
            seen = self.split.get(tid)
            if not isinstance(usage, dict) or (_tokens(seen) or 0) > (_tokens(usage) or 0):usage = seen
            if isinstance(usage, dict) and type(usage.get('input_tokens')) is int:
                cached = int(usage.get('cached_input_tokens') or 0)
                cost += (max(0, usage['input_tokens'] - cached) * self.dev_price[0] + cached * self.dev_price[1]
                         + int(usage.get('output_tokens') or 0) * self.dev_price[2])
            else:  # only a total is known: priced as new input (the page counts it the same way)
                cost += max(self.threads.get(tid) or 0, 0) * self.dev_price[0]
        return cost / 1e6

    def check(self, accepted_versions):
        """None, or the stop reason. `accepted_versions` counts versions whose source passed validation."""
        if self.dollar_cap is not None:
            spent = self.dollars()
            if spent is not None and spent >= self.dollar_cap:return 'dollar_cap'
        used = self.used()
        if self.mark is None or self.versions is None or accepted_versions > self.versions:
            self.mark, self.versions = used, accepted_versions
        since = used - self.mark
        if self.total_cap is not None and used >= self.total_cap:return 'token_total_cap'
        if self.versions == 0:
            if self.before_first is not None and since >= self.before_first:return 'tokens_before_first_version'
        elif self.without_version is not None and since >= self.without_version:return 'tokens_without_version'
        return None

    def detail(self, reason):
        if reason == 'dollar_cap':
            return ('Stopped automatically: %s run limit reached (Dev and Eval tokens at OpenRouter list prices). Used %s.'
                    % (dollars_text(self.dollar_cap), dollars_text(self.dollars() or 0)))
        used = self.used()
        if reason == 'token_total_cap':
            return TOTAL_MESSAGE.replace('200M', millions(self.total_cap)) + ' Used %s tokens.' % millions(used)
        if reason == 'tokens_before_first_version':
            return (BEFORE_FIRST_MESSAGE.replace('100M', millions(self.before_first))
                    + ' Used %s tokens in total.' % millions(used))
        return (WITHOUT_VERSION_MESSAGE.replace('50M', millions(self.without_version))
                + ' Used %s tokens in total.' % millions(used))


def accepted_versions(broker):
    """Versions whose source passed validation; an invalid submission uses a version but does not reset (A)."""
    if broker is None:return 0
    return sum(1 for row in broker.histories['versions']
               if ((row.get('outcome') or {}).get('status') != 'invalid_submission'))
