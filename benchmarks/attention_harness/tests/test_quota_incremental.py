"""11-27: the quota read is incremental and is no longer charged to the 5 s validation clock.

EASY15 (11-26): every broker request re-read every Codex rollout of the last 3 days (3.15 GB shared on qifei) and the
validation clock started before that read: 107 validation_timeout rejections, 6 runs stopped. Offline, temp files only.
"""
import json
import time

from benchmarks.attention_harness import dev_agent_broker, dev_agent_quota
from benchmarks.attention_harness.dev_agent_quota import QuotaMonitor, read_weekly_quota
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.tests.test_reject_loop_stop import drive_fake
from benchmarks.attention_harness.tests.test_dev_agent_d2 import ws  # noqa: F401 (fixture)


def row(ts, used, reset):
    return json.dumps(dict(timestamp=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)),
                           payload=dict(rate_limits=dict(secondary=dict(used_percent=used, window_minutes=10080, resets_at=reset)))))


def test_appended_lines_are_read_and_old_bytes_are_not_parsed_again(tmp_path, monkeypatch):
    now = time.time();day = tmp_path / '.codex/sessions/2026/11/27';day.mkdir(parents=True)
    log = day / 'rollout-x.jsonl'
    log.write_text(row(now - 60, 40, now + 5000) + '\n' + '{"noise": 1}\n' * 2000)
    assert read_weekly_quota(tmp_path, now=now)['used_percent'] == 40
    parsed = []
    real = dev_agent_quota.json.loads
    monkeypatch.setattr(dev_agent_quota.json, 'loads', lambda s, *a, **k: (parsed.append(s), real(s, *a, **k))[1])
    with log.open('a') as f:f.write(row(now - 30, 55, now + 5000) + '\n' + row(now - 20, 99, now + 5000)[:40])  # last line unfinished
    assert read_weekly_quota(tmp_path, now=now)['used_percent'] == 55
    assert len(parsed) == 1  # only the one new complete line was parsed
    with log.open('a') as f:f.write(row(now - 20, 99, now + 5000)[40:] + '\n')
    assert read_weekly_quota(tmp_path, now=now)['used_percent'] == 99  # the finished line is read whole


def test_a_replaced_or_truncated_file_is_read_from_the_start(tmp_path):
    now = time.time();day = tmp_path / '.codex/sessions/2026/11/27';day.mkdir(parents=True)
    log = day / 'rollout-y.jsonl'
    log.write_text(row(now - 60, 70, now + 5000) + '\n')
    assert read_weekly_quota(tmp_path, now=now)['used_percent'] == 70
    log.write_text(row(now - 10, 12, now + 6000) + '\n')  # rewritten shorter
    assert read_weekly_quota(tmp_path, now=now) == dict(used_percent=12, window_minutes=10080, resets_at=now + 6000, observed_at=int(now - 10))


def test_a_slow_quota_read_does_not_time_out_validation(ws, monkeypatch):
    monkeypatch.setitem(dev_agent_broker.TIMEOUTS, 'validation', 0.2)
    reading = dict(used_percent=10, window_minutes=10080, resets_at=time.time() + 86400, observed_at=time.time())
    ledger = AgentLedger(ws.private / 'experiment.sqlite', 'cell')
    quota = QuotaMonitor(ws.private, ledger, reader=lambda:(time.sleep(0.3), dict(reading, observed_at=time.time()))[1])
    from benchmarks.attention_harness.dev_agent_loop import drive
    from benchmarks.attention_harness.dev_agent_adapters import FakeProber
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import Executor, fake_session
    executor = Executor()
    drive(ws, fake_session(ws, ["tool('run','--no-eval')", "tool('observe')"]), ledger, executor=executor, prober=FakeProber(), quota=quota)
    assert executor.calls == 1  # the practice ran; before 11-27 the 0.3 s read alone timed it out
