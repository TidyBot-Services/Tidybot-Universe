"""11-26: every robot call carries the work/main.py lines on its stack, so a replay step can point at the code."""
import time
import tempfile
import unittest
from pathlib import Path

from openarm365_dev_v2.agent_sandbox import execute_agent_policy, current_policy_lines
from openarm365_dev_v2.perception_boundary import public_sdk_events

SOURCE = '''from robot_sdk import sensors, left_gripper, left_arm

def approach(height):
    for step in range(2):
        left_arm.move_delta(dz=height)

sensors.get_observation()
left_gripper.open()
approach(0.01)
'''


class _Group:
    def __init__(self, name, seen):
        self.name, self.seen = name, seen

    def __getattr__(self, op):
        def call(*args, **kwargs):
            self.seen.append((self.name, op, current_policy_lines()))
            return {'robot': {}} if self.name == 'sensors' else None
        return call


class _Sdk:
    def __init__(self, seen):
        for name in ('sensors', 'left_gripper', 'left_arm'):
            setattr(self, name, _Group(name, seen))


class PolicyLinesTest(unittest.TestCase):
    def test_each_call_knows_its_line_and_callers(self):
        seen = []
        with tempfile.TemporaryDirectory() as root:
            result = execute_agent_policy(code=SOURCE, sdk=_Sdk(seen), context={}, deadline=time.monotonic() + 20,
                                          stderr_path=Path(root) / 'stderr.txt', unsafe_test_transport=True)
            self.assertEqual(result.status, 'completed', (Path(root) / 'stderr.txt').read_text())
        self.assertEqual([(g, op, lines) for g, op, lines in seen], [
            ('sensors', 'get_observation', (7,)),
            ('left_gripper', 'open', (8,)),
            ('left_arm', 'move_delta', (5, 9)),   # innermost first: the call inside approach(), then its caller
            ('left_arm', 'move_delta', (5, 9)),
        ])
        self.assertEqual(current_policy_lines(), ())  # cleared once the call returns

    def test_public_trace_keeps_the_lines(self):
        row = dict(source='left_arm', operation='move_delta', status='completed', timestamp=1.0,
                   timestamp_basis='relative', policy_line=5, policy_stack=[5, 9])
        self.assertEqual(public_sdk_events([row])[0]['policy_stack'], [5, 9])


if __name__ == '__main__':
    unittest.main()
