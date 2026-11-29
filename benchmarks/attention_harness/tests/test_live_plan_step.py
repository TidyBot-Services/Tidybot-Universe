"""11-29 (owner: "在没有收到下一个步的消息的时候 默认他在进行中"): the runner publishes the robot call that finished last next to
the live frames, and the live answer carries it (plain fields only), so the Run page can tick plan steps while a practice runs."""
import json

from openarm365_dev_v2.runner import live_step
from benchmarks.attention_harness import dev_live_monitor as monitor


def test_runner_publishes_the_last_finished_call(tmp_path):
    live_step(tmp_path, {'source': 'arm', 'operation': 'move_to_pose', 'status': 'completed', 'timestamp': 12.34567,
                         'policy_line': 41, 'policy_stack': [41, 12], 'arguments': {'args': [1, 2, 3]}, 'result': {'ok': True}}, 7)
    step = json.loads((tmp_path / 'live' / 'step.json').read_text())
    assert step == {'seq': 7, 't': 12.346, 'status': 'completed', 'source': 'arm', 'operation': 'move_to_pose', 'refused': False,
                    'policy_line': 41, 'policy_stack': [41, 12]}, 'no arguments or results leave the practice'
    live_step(tmp_path, {'source': 'base', 'operation': 'move_delta', 'status': 'rejected', 'result': {'rejected': True}}, 8)
    step = json.loads((tmp_path / 'live' / 'step.json').read_text())
    assert step['seq'] == 8 and step['refused'] is True and 'policy_line' not in step


def test_a_failed_write_never_touches_the_practice(tmp_path):
    blocker = tmp_path / 'live'
    blocker.write_text('not a folder')
    live_step(tmp_path, {'status': 'completed'}, 1)   # must not raise


def test_the_live_answer_reads_it_back_in_plain_fields(tmp_path):
    (tmp_path / 'live').mkdir()
    (tmp_path / 'live' / 'step.json').write_text(json.dumps({'seq': 3, 'status': 'failed', 'operation': 'grasp', 'source': 'gripper',
        'refused': False, 'policy_line': 9, 'policy_stack': [9, 'x', 4], 'secret': '/home/someone'}))
    assert monitor._live_step(tmp_path) == {'seq': 3, 'status': 'failed', 'operation': 'grasp', 'source': 'gripper', 'refused': False,
                                            'policy_line': 9, 'policy_stack': [9, 4]}
    (tmp_path / 'live' / 'step.json').write_text('{bad json')
    assert monitor._live_step(tmp_path) is None
    assert monitor._live_step(tmp_path / 'missing') is None
