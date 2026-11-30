"""Franka calls that ran and stopped are failures in summary.json and diagnose.json.

Trace shape copied from a real live run (EASY15-terra, stove task, execution e000009):
the SDK records these calls as status 'completed'; only the result says
ok=False with status 'stopped' (arm_contact) or 'dropped' (held_object_lost).
Before this fix both files reported no failure for such executions.
"""
import json

import pytest

from benchmarks.attention_harness import dev_agent_diagnose as diag
from benchmarks.attention_harness.dev_agent_exec_summary import build as summary, call_failed

QUAT = [0.70710678, 0.0, 0.70710678, 0.0]


def row(source, operation, args, result=None, kwargs=None, line=1):
    out = dict(arguments=dict(args=args, kwargs=kwargs or {}), embodiment='franka', operation=operation,
               policy_line=line, source=source, status='completed', timestamp=float(line), timestamp_basis='relative')
    if result is not None:
        out['result'] = result
    return out


def reached():
    return {'ok': True, 'reason': None, 'rejected': False, 'status': 'reached'}


def real_trace(last):
    return [
        row('yolo', 'to_world', [{'class_name': 'stove knob'}, 'robot0_agentview_left'], [5.07, -3.25, .81], line=10),
        row('sensors', 'get_base_pose', [], {}, line=16),
        row('base', 'placements', [[5.05, -3.25, .81], QUAT], kwargs={'top': 8}, line=38),
        row('base', 'move_delta', [-.38, .57, 0.], {'ok': True, 'rejected': False}, line=45),
        row('gripper', 'open', [], {'ok': True, 'rejected': False}, line=49),
        row('arm', 'move_to', [[4.90, -3.25, 1.06], QUAT], reached(), kwargs={'speed': .3}, line=52),
        last,
        row('arm', 'move_to', [[4.95, -3.25, .81], QUAT], reached(), kwargs={'speed': .3}, line=70),
    ]


STOPPED = row('arm', 'move_to', [[5.08, -3.25, .81], QUAT],
              {'ok': False, 'reason': 'arm_contact', 'rejected': False, 'status': 'stopped'}, kwargs={'speed': .15}, line=63)
DROPPED = row('arm', 'move_to', [[5.08, -3.25, .81], QUAT],
              {'ok': False, 'reason': 'held_object_lost', 'rejected': False, 'status': 'dropped'}, line=63)
NOT_REACHED = row('arm', 'move_delta', [0, 0, .05],
                  {'ok': False, 'reason': 'endpoint_not_reached', 'rejected': False, 'status': 'stopped'}, line=63)
MISSED = row('gripper', 'grasp', [], {'ok': False, 'reason': None, 'rejected': False, 'status': 'missed'}, line=63)


def write(root, name, value):
    path = root/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def workspace(tmp_path, trace):
    root = tmp_path/'ws'
    folder = root/'executions/e000009'
    write(folder, 'result.json', {'status': 'completed', 'error': None})
    write(folder, 'trace.json', trace)
    write(folder, 'state_log.json', [dict(request_id=f'r{i//10}', physics_step=i, qpos=[0]*7,
                                          base_qpos=[0]*3, gripper_qpos=[.02, -.02]) for i in range(50)])
    (folder/'stdout.txt').write_text("Approach result: {'ok': False, 'status': 'stopped'}\n")
    (folder/'stderr.txt').write_text('')
    return root


def summarize(trace):
    return summary('e000009', outcome={'status': 'completed'}, trace=trace, stdout='', stderr='',
                   initial_observation={}, final_observation={}, files={})


@pytest.mark.parametrize('last', [STOPPED, DROPPED, NOT_REACHED, MISSED], ids=['arm_contact', 'dropped', 'endpoint', 'missed'])
def test_summary_counts_calls_that_ran_and_stopped(last):
    s = summarize(real_trace(last))
    assert s['failed_call_count'] == 1
    assert s['first_failure'] == last
    shown = s['sdk_calls'][6]
    assert shown['call'] == f"{last['source']}.{last['operation']}" and 'failed' in shown
    assert last['result']['status'] in shown['failed']


@pytest.mark.parametrize('last', [STOPPED, DROPPED, NOT_REACHED, MISSED], ids=['arm_contact', 'dropped', 'endpoint', 'missed'])
def test_diagnose_points_first_failure_at_the_stopped_call(tmp_path, last):
    root = workspace(tmp_path, real_trace(last))
    value = diag.build(root, '9')
    first = value['first_failure']
    assert first['index'] == 6 and first['call'] == f"{last['source']}.{last['operation']}"
    assert first['status'] == 'completed'
    expected = {k: last['result'][k] for k in ('ok', 'status', 'reason', 'rejected')}
    assert {k: first['result'][k] for k in expected} == expected
    assert first['result']['full'] == 'executions/e000009/trace.json[6]'
    assert first['arguments'] == last['arguments']
    assert not any(n.startswith('first_failure: no ') for n in value.get('notes', []))


def test_successful_calls_stay_unfailed(tmp_path):
    trace = real_trace(row('arm', 'move_to', [[5.0, -3.2, .8], QUAT], reached(), line=63))
    s = summarize(trace)
    assert s['failed_call_count'] == 0 and s['first_failure'] is None
    assert not any('failed' in c for c in s['sdk_calls'])
    value = diag.build(workspace(tmp_path, trace), '9')
    assert 'first_failure' not in value
    assert 'first_failure: no failed, rejected, stopped or dropped SDK call found' in value['notes']


def test_rejected_and_stopped_both_counted_first_one_wins():
    rejected = row('arm', 'move_to', [[9, 9, 9], QUAT],
                   {'ok': False, 'reason': 'simple_ik_not_converged', 'rejected': True}, line=60)
    rejected['status'] = 'rejected'
    trace = real_trace(STOPPED)
    trace.insert(6, rejected)
    s = summary('e000009', outcome={}, trace=trace, stdout='', stderr='', initial_observation={},
                final_observation={}, files={}, full_failure=True)
    assert s['failed_call_count'] == 2 and s['first_failure'] == rejected
    assert 'rejected' in s['sdk_calls'][6] and 'failed' in s['sdk_calls'][7]


@pytest.mark.parametrize('result, expected', [
    ({'ok': False, 'status': 'stopped', 'reason': 'arm_contact', 'rejected': False}, True),
    ({'ok': False, 'status': 'dropped', 'reason': 'held_object_lost', 'rejected': False}, True),
    ({'status': 'stopped'}, True),
    ({'ok': True, 'status': 'reached'}, False),
    ({'ok': True, 'rejected': False}, False),
    ({}, False), (None, False), ([5.0, -3.2, .8], False), ('text', False),
])
def test_call_failed(result, expected):
    assert call_failed(result) is expected
