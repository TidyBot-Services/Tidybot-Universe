"""PandaOmron FK replay from tiny MJCF and synthetic real-state logs; no renderer."""
import json

import numpy as np
import pytest

mujoco = pytest.importorskip('mujoco')
from scripts.attentionbench import free_view_export as exporter
from benchmarks.attention_harness.franka365.names import ARM_JOINTS, BASE_JOINTS


@pytest.fixture
def episode(tmp_path):
    arm = ''.join(f'<body name="robot0_link{i}" pos="0 0 .1"><joint name="{n}" axis="0 1 0"/><geom size=".02"/>'
                  for i, n in enumerate(ARM_JOINTS, 1))
    xml = '''<mujoco><option timestep=".002"/><default><geom group="1"/></default><worldbody>
    <body name="mobilebase0_base"><joint name="mobilebase0_joint_mobile_forward" type="slide" axis="1 0 0"/>
    <joint name="mobilebase0_joint_mobile_side" type="slide" axis="0 1 0"/>
    <joint name="mobilebase0_joint_mobile_yaw" axis="0 0 1"/><geom size=".02"/>''' + arm + '''
    <body name="finger1"><joint name="gripper0_right_finger_joint1" type="slide" axis="0 1 0"/><geom size=".01"/></body>
    <body name="finger2"><joint name="gripper0_right_finger_joint2" type="slide" axis="0 1 0"/><geom size=".01"/></body>
    ''' + '</body>'*8 + '''
    <body name="drawer"><joint name="drawer_slide" type="slide" axis="1 0 0"/><geom size=".05"/></body>
    <body name="object" pos="1 2 3"><freejoint name="object_joint0"/><geom size=".05"/></body>
    </worldbody></mujoco>'''
    (tmp_path/'scene.xml').write_text(xml)
    m = mujoco.MjModel.from_xml_string(xml)
    def adr(name):
        return int(m.joint(name).qposadr[0])
    def write_log(name, rows):
        (tmp_path/name).write_text(''.join(json.dumps(row)+'\n' for row in rows))
    (tmp_path/'reset_receipt.json').write_text(json.dumps(dict(capabilities=dict(robot='PandaOmron'))))
    (tmp_path/'scene-condition.json').write_text('{"state":null,"validation":null}')
    # A close receipt, find_objects, and an invalid planner snapshot must not trigger reconstruction.
    write_log('rpc-receipts.jsonl', [dict(request=dict(group='gripper', operation='close'), response=dict(sequence=4)),
                                    dict(request=dict(group='sensors', operation='find_objects'),
                                         response=dict(sequence=4, value=[dict(name='object', frame='world', position=[99,99,99])]))])
    (tmp_path/'planner').mkdir()
    (tmp_path/'planner/world-0001.json').write_text('not a planner world')
    records = [dict(sequence=s, physics_steps=25*s, qpos=[s*.05*i for i in range(1,8)],
                    base_qpos=[s*.1, s*-.1, s*.02], gripper_qpos=[s*.005, -s*.005]) for s in range(1,5)]
    write_log('native-physics.jsonl', records)
    reset = m.qpos0.copy()
    reset[adr('drawer_slide')] = .12
    obj = adr('object_joint0')
    reset[obj:obj+7] = [2,3,4,.8,0,0,.6]
    moved = reset.copy()
    moved[adr('drawer_slide')] = .34
    moved[obj:obj+7] = [4,5,6,.6,0,.8,0]
    # Deliberately wrong robot joints in scene rows: native telemetry must overwrite them.
    moved[[adr(n) for n in ARM_JOINTS]] = -1
    write_log('scene-qpos.jsonl', [dict(sequence=0, qpos=reset.tolist()), dict(sequence=3, qpos=moved.tolist())])
    return m, tmp_path, records, reset, moved, adr


@pytest.mark.parametrize('live', [False, True])
def test_franka_uses_native_robot_and_latest_full_scene_at_or_before_frame(episode, live):
    m, path, records, reset, moved, adr = episode
    physics = (path/'native-physics.jsonl').read_text().splitlines() if live else None
    if live:
        # Half-written state rows are ignored while the worker appends its next frame.
        with (path/'scene-qpos.jsonl').open('a') as stream:
            stream.write('{"sequence":4,"qpos":[')
    xpos, xquat, info = exporter.load_motion(m, path, live=live, physics=physics)
    assert info['frames'] == 5 and info['physics_steps_per_frame'] == 25
    assert info['seconds_per_frame'] == pytest.approx(.05)
    assert info['holds'] == [] and info['fixture_world_snapshots'] == []
    assert info['scene_state_rows'] == 2
    for seq in range(5):
        expected = mujoco.MjData(m)
        expected.qpos[:] = reset if seq < 3 else moved
        if seq:
            row = records[seq-1]
            expected.qpos[[adr(n) for n in ARM_JOINTS]] = row['qpos']
            expected.qpos[[adr(n) for n in BASE_JOINTS]] = row['base_qpos']
            expected.qpos[[adr('gripper0_right_finger_joint1'), adr('gripper0_right_finger_joint2')]] = row['gripper_qpos']
        mujoco.mj_kinematics(m, expected)
        np.testing.assert_allclose(xpos[seq], expected.xpos, atol=1e-6)
        np.testing.assert_allclose(xquat[seq], expected.xquat, atol=1e-6)


def test_franka_uses_model_defaults_before_first_state_and_latest_duplicate(episode):
    m, path, records, reset, moved, adr = episode
    (path/'scene-qpos.jsonl').write_text(''.join(json.dumps(dict(sequence=s, qpos=q.tolist()))+'\n'
                                               for s,q in [(2,reset),(2,moved)]))
    xpos, _, _ = exporter.load_motion(m, path)
    b = m.body('object').id
    np.testing.assert_allclose(xpos[0,b], [1,2,3])
    np.testing.assert_allclose(xpos[1,b], [1,2,3])
    np.testing.assert_allclose(xpos[2:,b], [[4,5,6]]*3)


def test_franka_exports_geometry_and_truthful_scene_notes(episode, tmp_path):
    m, path, *_ = episode
    out = tmp_path/'bundle'
    exporter.export(path, out)
    scene = json.loads((out/'scene.json').read_text())
    assert scene['motion']['frames'] == 5
    assert scene['vertices'] > 0 and (out/'poses.bin').stat().st_size > 0
    assert 'scene-qpos.jsonl' in scene['notes']['objects']
    assert 'no hold/carry or planner-world reconstruction' in scene['notes']['objects']
    assert 'scene-qpos.jsonl' in scene['notes']['fixtures']
    assert 'drawer' in scene['moving_bodies'] and 'object' in scene['moving_bodies']


def test_franka_live_follower_uses_same_motion_branch(episode, tmp_path):
    m, path, *_ = episode
    out = tmp_path/'live'
    now = [0.]
    def sleep(tick):
        scene = json.loads((out/'scene.json').read_text())
        status = json.loads((out/'status.json').read_text())
        assert scene['live'] and scene['motion']['robot'] == 'PandaOmron'
        assert status['frames'] == 5
        assert 'scene-qpos.jsonl' in scene['notes']['objects']
        now[0] += 30
    (path/'native_result.json').write_text('{}')
    assert exporter.follow(path, out, clock=lambda: now[0], sleep=sleep) == 'ended'
    assert not out.exists()


def test_franka_follower_reads_growing_worker_logs_without_partial_rows(episode, tmp_path):
    m, path, records, reset, moved, adr = episode
    out = tmp_path/'growing-live'
    clock = [0.]
    ticks = [0]
    def sleep(tick):
        ticks[0] += 1
        status = json.loads((out/'status.json').read_text())
        if ticks[0] == 1:
            assert status['frames'] == 5 and not status['ended']
            state = moved.copy();state[adr('object_joint0'):adr('object_joint0')+3] = [7,8,9]
            with (path/'scene-qpos.jsonl').open('a') as stream:
                stream.write(json.dumps(dict(sequence=5,qpos=state.tolist()))+'\n')
            with (path/'native-physics.jsonl').open('a') as stream:
                stream.write(json.dumps(dict(records[-1],sequence=5,physics_steps=125)))
        elif ticks[0] == 2:
            assert status['frames'] == 5  # a concurrent incomplete append is invisible
            with (path/'native-physics.jsonl').open('a') as stream: stream.write('\n')
        elif ticks[0] == 3:
            assert status['frames'] == 6 and not status['ended']
            moving = json.loads((out/'scene.json').read_text())['moving_bodies']
            poses = np.frombuffer((out/'poses.bin').read_bytes(),dtype='<f4').reshape(6,len(moving),7)
            np.testing.assert_allclose(poses[-1,moving.index('object'),:3], [7,8,9])
            (path/'native_result.json').write_text('{}')
        clock[0] += 10
    assert exporter.follow(path,out,clock=lambda:clock[0],sleep=sleep) == 'ended'
    assert ticks[0] >= 3 and not out.exists()
