"""11-27 (owner: find harness faults from first principles): what an SDK call returns must reach the program.

EASY15 (11-26): base.placements is a documented read that returns a list of base poses, and the worker recorded that
list, but the policy transport passed only sensors/yolo values and dicts, so the program got None and crashed on
`for option in base.placements(...)` (6 practices). Any JSON value a trusted SDK wrapper returns now reaches it.
Fake SDK through the real transport (unsafe_test_transport); no simulator.
"""
import time
from pathlib import Path

from benchmarks.attention_harness.franka365.agent_sandbox import execute_agent_policy

SOURCE = '''from robot_sdk import sensors, arm, gripper, base, yolo
options = base.placements([1.0, 2.0, 0.9], top=2)
assert len(options) == 1 and options[0]["delta"]["dx"] == 0.25
assert base.move_delta(0.1, 0.0, 0.0)["ok"] is True
assert sensors.get_eef_pose()["position"] == [1, 2, 3]
assert arm.move_to([1, 2, 3]) is None
'''


class Group:
    def __init__(self, name, seen):
        self.name, self.seen = name, seen

    def __getattr__(self, op):
        def call(*args, **kwargs):
            self.seen.append((self.name, op))
            if (self.name, op) == ('base', 'placements'):
                return [dict(base_pose=dict(x=1, y=2, yaw=0), delta=dict(dx=.25, dy=0, dyaw=0))]
            if (self.name, op) == ('base', 'move_delta'):
                return dict(ok=True, status='reached')
            if (self.name, op) == ('sensors', 'get_eef_pose'):
                return dict(position=[1, 2, 3], quaternion_xyzw=[0, 0, 0, 1])
            return None
        return call


class Sdk:
    def __init__(self, seen):
        for name in ('sensors', 'arm', 'gripper', 'base', 'yolo'):
            setattr(self, name, Group(name, seen))


def test_a_list_returned_by_a_read_reaches_the_program(tmp_path):
    seen = []
    config = dict(embodiment='franka', dev_capabilities=dict(base_placement=True, motion_primitives=True))
    result = execute_agent_policy(code=SOURCE, sdk=Sdk(seen), context={}, deadline=time.monotonic() + 30, source_config=config,
                                  stderr_path=tmp_path / 'stderr.txt', unsafe_test_transport=True)
    assert result.status == 'completed', (tmp_path / 'stderr.txt').read_text()
    assert ('base', 'placements') in seen
