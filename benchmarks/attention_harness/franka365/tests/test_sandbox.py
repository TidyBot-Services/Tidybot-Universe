"""Exercise the actual policy subprocess with offline SDK fakes."""
import time

import pytest

from benchmarks.attention_harness.franka365.agent_sdk import build_sdk
from benchmarks.attention_harness.franka365.runtime import execute_policy
from openarm365_dev_v2.agent_sandbox import execute_agent_policy


class Owner:
    def __init__(self): self.calls=[]
    def rpc(self,group,op,args,kwargs):
        self.calls.append((group,op,args,kwargs))
        if group=='sensors': return {'robot0_joint_pos':[0.]*7}
        return dict(ok=True,rejected=False,private_contact_geometry={'object_pos':[99.]*3})


def test_franka_imports_groups_meters_calls_and_projects_actions(tmp_path):
    owner=Owner(); events=[]
    code='''from robot_sdk import arm, gripper, base, sensors
print(sensors.get_observation())
print(arm.move_delta(dz=0.01))
gripper.open()
base.move_delta(0, 0, 0)
'''
    result=execute_policy(code=code,sdk=build_sdk(owner,events.append),context={},
        deadline=time.monotonic()+10,stderr_path=tmp_path/'stderr',unsafe_test_transport=True)
    assert (result.status,result.call_count)==('completed',4), (result,(tmp_path/'stderr').read_text())
    assert [g for g,op,args,kw in owner.calls]==['sensors','arm','gripper','base']
    text=(tmp_path/'policy-stdout.txt').read_text()
    assert 'robot0_joint_pos' in text and 'private_contact_geometry' not in text and 'object_pos' not in text
    assert len(events)==4 and all(e['status']=='completed' for e in events)
    assert events[1]['result']==dict(ok=True,rejected=False)


def test_openarm_default_groups_unchanged_and_franka_not_available(tmp_path):
    from openarm365_dev_v2.agent_sdk import build_sdk as openarm_sdk
    owner=Owner()
    code='''from robot_sdk import sensors, yolo, left_arm, right_arm, left_gripper, right_gripper, bimanual, base
print(hasattr(left_gripper, 'move_to'))
left_arm.move_delta(dz=0.01)
right_gripper.open()
'''
    result=execute_agent_policy(code=code,sdk=openarm_sdk(owner,lambda _:None),context={},
        deadline=time.monotonic()+10,stderr_path=tmp_path/'stderr',unsafe_test_transport=True)
    assert (result.status,result.call_count)==('completed',2), (result,(tmp_path/'stderr').read_text())
    assert (tmp_path/'policy-stdout.txt').read_text().strip()=='False'
    with pytest.raises(Exception):
        execute_agent_policy(code='from robot_sdk import arm\narm.move_delta()\n',sdk=None,context={},
            deadline=time.monotonic()+10,stderr_path=tmp_path/'bad',unsafe_test_transport=True)


def test_franka_validation_blocks_openarm_and_raw_access(tmp_path):
    for code in ['from robot_sdk import left_arm', 'from robot_sdk import arm\narm.raw_action()', 'import os']:
        with pytest.raises(Exception):
            execute_policy(code=code,sdk=None,context={},deadline=time.monotonic()+10,
                stderr_path=tmp_path/'stderr',unsafe_test_transport=True)


def test_parent_rpc_allowlist_and_call_limit_still_enforced(tmp_path):
    owner=Owner()
    # A deliberately permissive test validator cannot expand the parent RPC table.
    # Simulate an AST escape inside the child. The parent must still reject it.
    code='''from robot_sdk import arm
arm.move_delta.__globals__['send']({'kind':'call','group':'arm','operation':'raw_action','args':[],'kwargs':{}})
'''
    result=execute_agent_policy(code=code,
        sdk=build_sdk(owner,lambda _:None),context={},groups={'arm':['move_delta']},validator=lambda *a,**k:None,
        deadline=time.monotonic()+10,stderr_path=tmp_path/'stderr',unsafe_test_transport=True)
    assert result.status=='failed' and result.error=='unauthorized_rpc' and owner.calls==[]
    result=execute_policy(code='from robot_sdk import gripper\ngripper.open()\ngripper.close()\n',
        sdk=build_sdk(owner,lambda _:None),context={},max_sdk_calls=1,
        deadline=time.monotonic()+10,stderr_path=tmp_path/'limit',unsafe_test_transport=True)
    assert result.status=='failed' and len(owner.calls)==1
