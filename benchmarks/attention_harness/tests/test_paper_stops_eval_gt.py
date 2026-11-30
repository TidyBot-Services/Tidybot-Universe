"""11-30 (owner): Eval gets each scene's simulator pass/fail (paper Sec. III-A); only the paper's stops end a run."""
from pathlib import Path

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness import dev_agent_loop as loop
from benchmarks.attention_harness.dev_agent_token_caps import TokenCaps

SRC = Path(loop.__file__).read_text()


def test_new_franka_runs_get_both_and_old_configs_do_not():
    block = caps.default('franka')
    assert block['eval_simulator_result'] and block['paper_stops']
    assert not caps.enabled({}, 'paper_stops') and not caps.enabled({'dev_capabilities': {}}, 'eval_simulator_result')
    assert {'eval_simulator_result', 'paper_stops'} <= caps.ADDED_LATER


def test_eval_rule_sets_passed_to_the_simulator_result_and_is_appended_last():
    assert 'simulator_result.json' in loop.SIMULATOR_RESULT_RULE and 'exactly that value' in loop.SIMULATOR_RESULT_RULE
    assert "public_rule_text+=SIMULATOR_RESULT_RULE" in SRC
    assert "simulator_passed={'pass':True,'fail':False}.get(run.get('outcome')) if eval_gt else None" in SRC
    assert "evaluator.simulator_result=lambda execution:successful.get(execution.get('version_id'))" in SRC


def test_build_workspace_writes_the_simulator_result(tmp_path, monkeypatch):
    import json
    from benchmarks.attention_harness import dev_agent_eval as ev
    src = Path(ev.__file__).read_text()
    assert "atomic_write(ws,'simulator_result.json'" in src and 'scene_passed=bool(simulator_passed)' in src


def test_only_paper_stops_remain_when_switched_on():
    for gated in ("elif not paper and disagreement_streak(", "if paper:return False",
                  "if idle>=3 and not paper:", "if quiet_turns>=QUIET_TURN_LIMIT and not paper:",
                  "dict(before_first=None,without_version=None,total=None) if capability_on(config,'paper_stops')"):
        assert gated in SRC
    broker = Path(loop.__file__).with_name('dev_agent_broker.py').read_text()
    assert "REPEATED_REJECTION_LIMIT and not getattr(self,'paper_stops',False)" in broker
    assert "=='stop' and not getattr(self,'paper_stops',False):self.stop_reason='help_policy_stop'" in broker


class Ledger:
    def snapshot(self): return {}


def test_token_caps_without_token_limits_never_stop_on_tokens():
    caps_ = TokenCaps(Ledger(), before_first=None, without_version=None, total=None, rollout_reader=lambda *a: 10**12,
                      usage_reader=lambda *a: None)
    caps_.used = lambda: 10**12
    assert caps_.check(0) is None and caps_.check(5) is None
