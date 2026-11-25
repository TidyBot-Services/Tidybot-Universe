"""Per-run token caps (11-25, owner). They replace the 5-points-per-10-versions rule (RUN_CAP_POINTS).

(A) a run stops once it has used 50M tokens since its last new accepted version (or since it started, before v1);
(B) a run stops once it has used 200M tokens in total.
Both embodiments and every provider (lab Codex, PARCC, BYOK); the weekly Codex quota stop (QuotaMonitor) is separate.

Tokens are input (cached included) plus output, the way Codex reports them in total_token_usage:
- a Dev session's usage is cumulative for its thread (its turn.completed usage and its rollout `total_token_usage`
  both only grow; live ledgers on qifei confirm it), so each thread counts with its newest total: the larger of the
  last turn.completed usage seen on the stream and the rollout file (read during a long turn, which settles late).
  PARCC and BYOK Dev go through the same Codex CLI, so both readings exist for them too;
- one-shot calls (Eval, Advisor, quota probe) settle their own usage in the ledger; those are added up.
The per-thread totals and the mark for (A) live in loop.json; the ledger survives pause/resume by itself.
The mark for (A) (tokens at the last new accepted version) lives in loop.json next to the reject-loop counts.
A run created before 11-25 that resumes starts its (A) count at its use on resume (no retroactive stop).
"""
from .dev_agent_quota import _tokens, rollout_tokens

TOKENS_WITHOUT_VERSION = 50_000_000
TOKENS_PER_RUN = 200_000_000
WITHOUT_VERSION_MESSAGE = 'Stopped automatically: 50M tokens without a new version.'
TOTAL_MESSAGE = 'Stopped automatically: 200M tokens used (run limit).'


def millions(tokens):
    return '%dM' % (tokens // 1_000_000) if tokens >= 1_000_000 else str(tokens)


class TokenCaps:
    def __init__(self, ledger, *, without_version=TOKENS_WITHOUT_VERSION, total=TOKENS_PER_RUN, rollout_reader=rollout_tokens):
        self.ledger, self.without_version, self.total_cap = ledger, without_version, total
        self.rollout_reader = rollout_reader
        self.threads = {}   # Dev thread id -> newest cumulative usage seen on its stream; kept in loop.json
        self.current = None
        self.mark = None    # tokens used when the last new accepted version came in
        self.versions = None

    # ---- persistence (loop.json) ----
    def state(self):
        return dict(threads=dict(self.threads), mark=self.mark, versions=self.versions)

    def restore(self, saved):
        saved = saved or {}
        self.threads = dict(saved.get('threads') or {}); self.mark = saved.get('mark'); self.versions = saved.get('versions')

    def event(self, event):
        """One event of the Dev session stream."""
        if not isinstance(event, dict):return
        if event.get('type') == 'thread.started' and isinstance(event.get('thread_id'), str) and event['thread_id']:
            self.current = event['thread_id'];self.threads.setdefault(self.current, 0)
        elif event.get('type') == 'turn.completed' and self.current is not None:
            tokens = _tokens(event.get('usage'))
            if tokens:self.threads[self.current] = max(self.threads[self.current], tokens)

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

    def check(self, accepted_versions):
        """None, or the stop reason. `accepted_versions` counts versions whose source passed validation."""
        used = self.used()
        if self.mark is None or self.versions is None or accepted_versions > self.versions:
            self.mark, self.versions = used, accepted_versions
        since = used - self.mark
        if self.total_cap is not None and used >= self.total_cap:return 'token_total_cap'
        if self.without_version is not None and since >= self.without_version:return 'tokens_without_version'
        return None

    def detail(self, reason):
        used = self.used()
        if reason == 'token_total_cap':
            return TOTAL_MESSAGE.replace('200M', millions(self.total_cap)) + ' Used %s tokens.' % millions(used)
        return (WITHOUT_VERSION_MESSAGE.replace('50M', millions(self.without_version))
                + ' Used %s tokens in total.' % millions(used))


def accepted_versions(broker):
    """Versions whose source passed validation; an invalid submission uses a version but does not reset (A)."""
    if broker is None:return 0
    return sum(1 for row in broker.histories['versions']
               if ((row.get('outcome') or {}).get('status') != 'invalid_submission'))
