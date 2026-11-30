"""Drift pin: localctl copies parts of abctl's release checks (abctl hardcodes qifei paths and may not be edited for
the local mode). If any of these abctl functions change, this test fails: review the matching copy in localctl.py
(test_tree, perf_tree, old_run_tree, release_checks, cleanup_workers adapters), then update the hash here."""
import hashlib
import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'deploy'))
import abctl  # noqa: E402

COPIED_FROM = {
    'test_tree': 'c302bcd4fa86df841cb741fa7b94dce46de803351ec118c4015345257def2e08',
    'perf_tree': '842f119330d5762f2cd2bf9d1b583490ae06d06a40f0f8063a2d48921e8f4bd8',
    'old_run_tree': '2da48196739cbfe03e0b62a2e5aa3595a6b15ee7c8d829826e3439883c0b7215',
    'release_checks': 'fa11763b3f020637297b13c34bb5056e291afe8573c3c5352375b3f86ac317ba',
    'cleanup_workers': 'de45bea5eba68b8fd85ed983fa8d57d4c18b8c34af1a2fd91a13a8931f897eb1',
    'ui_failures': '5eb4b3e4bb72d424051fea9789f5feaad653e96e9344baf81cdf73f19b94c222',
    'baseline': '0a3f6b645512d354a336ab5f3db63f9fc7fd6ea7622d80a5610537545bba384a',
    'declared_alias': 'bedd7eafc8df4c594a0a90db8449a74cba9dcd881cdb3802084625dd9d9cc2a8',
}


def test_abctl_functions_localctl_copied_from_have_not_changed():
    changed = [name for name, digest in COPIED_FROM.items()
               if hashlib.sha256(inspect.getsource(getattr(abctl, name)).encode()).hexdigest() != digest]
    assert not changed, f'abctl changed {changed}: review the copies in remote_gateway/deploy/localctl.py, then update COPIED_FROM'
