"""Offline negative controls for every V2 Dev/Eval boundary.

Native owner is fake; rendering uses only test_oracle_perception.TinySim.
No sim token, service endpoint, kitchen environment or existing run is opened.
"""
import ast
from contextlib import ExitStack
import copy
import dataclasses
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from openarm365_dev_v2.tests.test_oracle_perception import tiny_env
from openarm365_dev_v2.oracle_perception import OraclePerception
from openarm365_dev_v2 import worker
from openarm365_dev_v2.agent_probe import probe, validate, state_fingerprint
from openarm365_dev_v2.agent_sdk import build_sdk
from openarm365_dev_v2.agent_policy import validate_source
from openarm365_dev_v2.agent_sandbox import execute_agent_policy
from openarm365_dev_v2.policy_validation import OPERATIONS, operations
from openarm365_dev_v2.perception_boundary import (public_observation, public_probe_reply,
    public_sdk_events, public_success_condition, vision_record)
from tidybot_sdk.perception import ModeBoundPerceptionBackend

ROBOT = {'robot0_left_eef_pos': [.1, .2, .3], 'robot0_left_eef_quat': [0., 0., 0., 1.],
         'robot0_left_joint_pos': [0.] * 7, 'robot0_left_gripper_qpos': [.04, .04]}
CONFIG = dict(budget_tier='dev', runner_boundary='dev_loop', sdk_call_limit=320, horizon=9600,
              attempt_wall_seconds=1920, perception_mode='vision', perception_provider='oracle')
SOURCE = '''from robot_sdk import sensors, yolo
print(sensors.get_observation())
result = yolo.segment_camera_3d('apple, sink', camera_id='overview')
print(result.source, result.provider, result.class_names)
detection = result.get_closest('apple')
print(detection.class_name, detection.bbox, detection.position_3d)
print(yolo.to_world(detection, camera_id='overview'))
print(len(result.get_by_class('apple')))
print(result.image_shape, result.intrinsics, result.total_masks)
print(detection.pixel_center, detection.area, detection.has_mask, detection.mask.dtype, detection.mask.shape)
print(len(result.get_masks()), result.get_mask_for('apple').shape, result.get_combined_mask().dtype)
two = yolo.segment_camera('apple', mask_format='raw')
print(two.detections[0].bbox, two.detections[0].mask_shape, two.classes, two.total_masks)
print(two.get_mask_for('apple').dtype, two.get_combined_mask().shape)
'''


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def assert_no_truth(test, value):
    if isinstance(value, dict):
        for key, child in value.items():
            test.assertFalse((key.endswith('_pos') or key.endswith('_quat')) and not key.startswith('robot0_'), key)
            test.assertNotIn(key, {'door_open_fraction', 'joint_open_fraction', 'knob_angles_rad',
                'fixture_state', 'interaction_parts', 'part_axes', 'axes', 'held_trace', 'object_body_id',
                'body_xpos', 'geom_xpos', 'task_reference', 'obj', 'distr_counter', 'container'})
            assert_no_truth(test, child)
    elif isinstance(value, list):
        for child in value: assert_no_truth(test, child)


class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.env = tiny_env()
    @classmethod
    def tearDownClass(cls): cls.env.sim.close()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='oracle-boundaries-')
        self.root = Path(self.temporary.name)
        self.executor = NS(sequence=0, physics_steps=0, held=None, execution_settings=None)
        self.provider = OraclePerception(self.env, self.executor, self.root)
        self.backend = ModeBoundPerceptionBackend(self.executor, mode='vision', target='robocasa_sim', provider=self.provider)
        self.executor.perception = self.backend
        self.robot_patch = patch.object(worker, 'robot_observation', return_value=copy.deepcopy(ROBOT))
        self.robot_patch.start()
    def tearDown(self): self.robot_patch.stop(); self.temporary.cleanup()

    def snapshot(self): return worker.public_snapshot(self.env, self.executor, 'fake-episode', self.backend)
    def observation(self): return worker.observe(self.env, self.executor, 'fake-episode')

    def test_entry1_observe_contains_only_robot(self):
        with patch.object(self.env, 'get_obj_lang', side_effect=AssertionError('observe read object state')):
            result = self.observation()
        self.assertEqual(result['robot'], ROBOT)
        self.assertEqual(result['perception']['values'], {})
        self.assertNotIn('fixtures', result)
        assert_no_truth(self, result)

    def test_entry2_probe_is_yolo_and_old_find_objects_rejected(self):
        before = state_fingerprint(self.env, self.executor)
        with self.assertRaisesRegex(ValueError, 'unsupported_probe'): validate('find_objects', {})
        for payload in ({}, {'text_prompt': 3}, {'text_prompt': 'apple', 'names': ['obj']},
                        {'text_prompt': 'apple', 'camera_id': 'side'}):
            with self.assertRaises(ValueError): validate('segment_camera_3d', payload)
        result = probe(self.env, self.executor, None, self.observation,
                       {'op': 'segment_camera_3d', 'payload': {'text_prompt': 'apple', 'camera_id': 'overview'}})
        reply = public_probe_reply('segment_camera_3d', result)
        self.assertEqual(reply['perception']['result']['detections'][0]['class_name'], 'apple')
        self.assertEqual(state_fingerprint(self.env, self.executor), before)
        self.assertEqual(public_probe_reply('observe', probe(self.env, self.executor, None, self.observation,
            {'op': 'observe', 'payload': {}}))['observation'], ROBOT)
        assert_no_truth(self, reply)

    def test_entry3_sandbox_sdk_helpers_and_world_vector_survive_rpc(self):
        calls = []
        class Owner:
            def rpc(inner, group, op, args, kwargs):
                calls.append((group, op))
                if group == 'sensors': return self.observation()['robot']
                return worker.perception_call(self.backend, op, args, kwargs)
        events = []
        result = execute_agent_policy(code=SOURCE, sdk=build_sdk(Owner(), events.append), context={},
            deadline=time.monotonic() + 10, stderr_path=self.root/'policy-stderr.txt',
            unsafe_test_transport=True)
        self.assertEqual((result.status, result.call_count), ('completed', 4), (result, (self.root/'policy-stderr.txt').read_text()))
        self.assertEqual(calls, [('sensors', 'get_observation'), ('yolo', 'segment_camera_3d'),
                                ('yolo', 'to_world'), ('yolo', 'segment_camera')])
        self.assertIn('vision oracle', (self.root/'policy-stdout.txt').read_text())
        self.assertIn('float32 (480, 640)', (self.root/'policy-stdout.txt').read_text())
        self.assertIn('uint8', (self.root/'policy-stdout.txt').read_text())
        self.assertEqual(len(events[2]['result']), 3)
        assert_no_truth(self, public_sdk_events(events))
        for code in ('from robot_sdk import sensors\nsensors.find_objects()',
                     'from robot_sdk import yolo\nyolo.backend()',
                     'from robot_sdk import yolo\nyolo.__dict__'):
            with self.assertRaises(Exception): validate_source(code)
        self.assertNotIn('find_objects', OPERATIONS['sensors'])

    def test_sandbox_action_receipts_do_not_expose_fixture_contact_geometry(self):
        class Owner:
            def rpc(inner,*args,**kwargs):
                return dict(status='completed',measured_finger_positions_m=[.01,.01],
                    fixture_pilot={'maximum_force_contact':{'contact_point_world':[99,98,97],'obj_pos':[99,98,97]}},
                    interaction_parts=[{'door_open_fraction':.8}])
        events=[]
        code='from robot_sdk import left_gripper\nprint(left_gripper.move_to(.01))'
        config=dict(CONFIG,execution_settings={'profile':'r5-fixture-20261031'})
        result=execute_agent_policy(code=code,sdk=build_sdk(Owner(),events.append,config=config),context={},
            source_config=config,deadline=time.monotonic()+10,stderr_path=self.root/'action-stderr.txt',unsafe_test_transport=True)
        self.assertEqual(result.status,'completed')
        text=(self.root/'policy-stdout.txt').read_text()
        for word in ('obj_pos','contact_point_world','door_open_fraction','fixture_pilot'):self.assertNotIn(word,text)
        self.assertIn('measured_finger_positions_m',text)
        assert_no_truth(self,events)

    def test_entry4_fixture_compatibility_is_visible_vision_only(self):
        self.executor.execution_settings = NS(profile='r5-fixture-20261031')
        response = probe(self.env, self.executor, None, self.observation, {'op':'find_fixtures', 'payload':{}})
        record = response['perception']
        self.assertEqual({d['class_name'] for d in record['result']['detections']}, {'sink', 'sink handle'})
        assert_no_truth(self, public_probe_reply('find_fixtures', response))
        self.assertIn('find_fixtures', operations({'execution_settings': {'profile': 'r5-fixture-20261031'}})['sensors'])

    def test_entry5_public_snapshots_show_only_visible_overview_detections(self):
        for label in ('initial', 'final'):
            value = self.snapshot()
            path = self.root / (label + '_public_observation.json')
            path.write_text(json.dumps(value))
            self.assertNotIn('values', value['perception'])
            self.assertEqual(value['perception']['camera_id'], 'overview')
            self.assertEqual({d['class_name'] for d in value['perception']['result']['detections']},
                             {'apple', 'sink', 'sink handle'})
            self.assertNotIn('text_prompt', value['perception'])
            assert_no_truth(self, public_observation(json.loads(path.read_text())))

    def test_entry6_eval_rejects_legacy_ground_truth_without_fallback(self):
        from benchmarks.attention_harness.v2_evaluator import build_eval_evidence
        (self.root/'trace.json').write_text(json.dumps({'status':'completed','sdk_events':[
            {'source':'sensors','operation':'find_objects','result':[{'name':'obj','position':[99,98,97]}]}]}))
        (self.root/'initial_public_observation.json').write_text(json.dumps({'robot':ROBOT,
            'perception':{'source':'official_public_sim_gt','values':{'obj_pos':[99,98,97]}}}))
        (self.root/'final_public_observation.json').write_text(json.dumps(self.snapshot()))
        evidence = build_eval_evidence(self.root, dict(task_id='fake',task_prompt='Place the apple.'))
        self.assertNotIn('initial_observation', evidence)
        self.assertIn('final_observation', evidence)
        self.assertTrue(any('initial_public_observation' in v and 'rejected' in v for v in evidence['omissions']))
        self.assertNotIn('[99, 98, 97]', json.dumps(evidence))
        assert_no_truth(self, evidence)

    def test_eval_trace_preserves_perception_action_order_and_rejection_evidence(self):
        from openarm365_dev_v2.perception_boundary import public_feedback
        record=worker.perception_call(self.backend,'segment_camera_3d',('apple',))
        events=[
            dict(source='sensors',operation='get_observation',status='completed',result=ROBOT),
            dict(source='yolo',operation='segment_camera_3d',status='completed',result=record),
            dict(source='left_arm',operation='move_delta',status='rejected',
                 arguments={'args':[.01,0,0],'kwargs':{}},
                 result={'ok':False,'rejected':True,'reason':'base_path_rejected','diagnostics':{'minimum_clearance_m':.001}}),
            dict(source='yolo',operation='to_world',status='completed',result=[.5,.1,.4])]
        for i,event in enumerate(events):event.update(timestamp=i,timestamp_basis='relative')
        result=public_feedback({'status':'completed','sdk_events':events})
        rows=result['action_trace']
        self.assertEqual([e['operation'] for e in rows],[e['operation'] for e in events])
        self.assertEqual([e['timestamp'] for e in rows],list(range(4)))
        self.assertEqual(rows[2]['status'],'rejected')
        self.assertEqual(rows[2]['result']['diagnostics']['minimum_clearance_m'],.001)
        self.assertEqual(rows[2]['arguments']['args'],[.01,0,0])
        assert_no_truth(self,result)

    def test_entry7_docs_teach_camera_optical_to_world_and_recovery(self):
        from benchmarks.attention_harness.dev_agent_workspace import Workspace
        from benchmarks.attention_harness.dev_agent_prompts import DEV_PROMPT
        from benchmarks.attention_harness.dev_tasks import dev_sdk_seal
        ws = Workspace(self.root/'docs-test').prepare({'task_id':'fake','task_prompt':'Place the apple.'},
            dict(CONFIG, **dev_sdk_seal(CONFIG)), success_condition={'task_id':'fake', 'task_rule':'Place the apple in the sink.',
                'region': {'interior_sites_world_m':[[99,98,97]]}})
        tools = (ws.ws/'docs/tools.md').read_text()
        sdk = (ws.ws/'docs/sdk.md').read_text()
        self.assertNotIn('find_objects', tools + sdk + DEV_PROMPT)
        for text in ('segment_camera_3d', 'to_world', 'another camera', 'ask for help'):
            self.assertIn(text, sdk); self.assertIn(text, tools)
        self.assertIn('OPTICAL', tools)
        self.assertNotIn('99', (ws.ws/'docs/success_condition.json').read_text())
        assert_no_truth(self, json.loads((ws.ws/'docs/success_condition.json').read_text()))

    def test_negative_control_fake_execution_through_workspace_and_eval_exports(self):
        from benchmarks.attention_harness.dev_agent_workspace import Workspace
        from benchmarks.attention_harness.dev_agent_broker import Broker
        from benchmarks.attention_harness.dev_agent_eval import build_workspace
        from benchmarks.attention_harness.dev_agent_recording import recording_frames
        from benchmarks.attention_harness.v2_evaluator import build_eval_evidence
        episode = self.root/'fake-execution'; episode.mkdir()
        initial = self.snapshot(); final = self.snapshot()
        for label, obs in [('initial', initial), ('final', final)]:
            (episode/(label+'_public_observation.json')).write_text(json.dumps(obs))
        call = worker.perception_call(self.backend, 'segment_camera_3d', ('apple',))
        trace = {'status':'completed', 'sdk_events':[
            {'source':'sensors','operation':'get_observation','status':'completed','result':ROBOT},
            {'source':'yolo','operation':'segment_camera_3d','status':'completed','result':call}]}
        (episode/'trace.json').write_text(json.dumps(trace))
        (episode/'policy.py').write_text(SOURCE)
        (episode/'policy-stderr.txt').write_text('')
        # Include every UI view in the fake recording. Dev exports must drop side/top.
        from PIL import Image
        raw = io.BytesIO(); Image.new('RGB',(16,16),'red').save(raw,'JPEG'); raw = raw.getvalue()
        for view in ('overview','left_wrist','right_wrist','side','top'):
            folder = episode/('recording_frames' if view=='overview' else 'recording_views/'+view)
            folder.mkdir(parents=True)
            (folder/'000000.jpg').write_bytes(raw)
            (folder/'frames.jsonl').write_text(json.dumps(dict(file='000000.jpg',physical_sequence=0,sha256=hashlib.sha256(raw).hexdigest()))+'\n')
        frames = list(recording_frames(episode, 20))
        self.assertEqual({r['view'] for r in frames}, {'overview','left_wrist','right_wrist'})
        ws = Workspace(self.root/'workspace').prepare({'task_id':'fake','task_prompt':'Place the apple.'}, CONFIG)
        replies = []
        for op in ('observe', 'segment_camera_3d'):
            payload = {} if op == 'observe' else {'text_prompt':'apple'}
            reply = public_probe_reply(op, probe(self.env,self.executor,None,self.observation,{'op':op,'payload':payload}))
            replies.append(reply); ws.publish('probes/'+op+'.json', reply)
        ws.publish('versions/v0001/bundle.py', SOURCE.encode())
        result = dict(status='completed',error=None,stdout='camera call completed',stderr='',trace=trace['sdk_events'],
            initial_observation=initial,final_observation=final,frames=frames,diagnostics=[],
            state_log=[dict(physics_step=1,qpos=[0.]*14,held_trace=[{'obj_pos':[99,98,97]}],
                fixture_state={'door_open_fraction':1.},fixture_contacts=[{'geom_xpos':[99,98,97]}])])
        broker = NS(workspace=ws, budget=NS(deadline=time.monotonic()+10), closing=threading.Event(),
                    agent_policy_version='agent-policy-v2', _history=lambda *args:None)
        Broker._execution(broker, 'e000001', SOURCE.encode(), result)
        eval_ws = build_workspace(ws, {'version_id':'v0001','execution_id':'e000001'},
            {'task_id':'fake','task_rule':'Place the apple in the sink.','region':{'interior_sites_world_m':[[99,98,97]]}})
        evidence = build_eval_evidence(episode, dict(task_id='fake', task_prompt='Place the apple.'))
        assert_no_truth(self, evidence)
        self.assertTrue(any(f['view']=='side' for f in evidence['frames']))  # UI/Eval recording retained.
        self.assertTrue((episode/'recording_views/top/000000.jpg').is_file())
        for directory in (ws.ws, eval_ws):
            for file in directory.rglob('*'):
                if not file.is_file() or file.suffix in ('.jpg','.png'): continue
                text = file.read_text()
                self.assertNotIn('door_open_fraction', text, file)
                self.assertNotIn('obj_pos', text, file)
                self.assertNotIn('geom_xpos', text, file)
                if file.suffix == '.json': assert_no_truth(self, json.loads(text))
        for reply in replies: assert_no_truth(self, reply)

    def test_fake_runner_publishes_live_overview_snapshots_and_keeps_scoring_private(self):
        from openarm365_dev_v2 import runner as module, formal_sandbox
        from benchmarks.attention_harness.v2_evaluator import build_eval_evidence
        snapshots = []; contexts = []
        c = dict(CONFIG, task_id='fake',task_prompt='Place the apple.',seed=101,controller='BASIC',safety_limits={})
        class Owner:
            def __init__(inner, **kwargs):
                inner.ledger=[];inner.sent={};inner.unresolved=set()
                inner.backend=ModeBoundPerceptionBackend(self.executor,mode='vision',target='robocasa_sim',
                    provider=OraclePerception(self.env,self.executor,kwargs['evidence']))
            def start(inner):
                value=worker.public_snapshot(self.env,self.executor,'fake',inner.backend);snapshots.append(value)
                return dict(initial_observation=value,capabilities={},
                            instruction='Place the apple.',instruction_source='scene')
            def rpc(inner, group, op, args=(), kwargs=None, **extra):
                if group=='yolo':return worker.perception_call(inner.backend,op,args,kwargs)
                if group=='sensors':return ROBOT
                if op=='observe':
                    value=worker.public_snapshot(self.env,self.executor,'fake',inner.backend);snapshots.append(value)
                    return value
                if op=='evaluate':return dict(evaluated=True,native_success=False)
                raise AssertionError((group,op))
            def stop(inner,*args):return dict(leader_reaped=True,process_group_gone=True,planner_process_groups_gone=True)
        real_execute=execute_agent_policy
        def contained(**kwargs):
            contexts.append(kwargs['context'])
            return real_execute(**kwargs,unsafe_test_transport=True)
        (self.root/'source.py').write_text(SOURCE)
        (self.root/'config.json').write_text(json.dumps(c))
        request=NS(task_id='fake',seed=101,entry_lock=None,sdk_call_limit=40,
            effective_attempt_deadline_seconds=10,artifact_root=self.root/'fake-runner-output',
            policy_code_path=self.root/'source.py',config_path=self.root/'config.json',
            policy_sha256=digest(self.root/'source.py'),config_sha256=digest(self.root/'config.json'),
            run_id='fake',attempt_id='attempt:fake:0')
        runner=module.OpenArm365DevRunnerV2(service_source_root='unused',sim_python='/usr/bin/python3',
            sim_source_root='unused',task_source_root='unused',asset_manifest='unused')
        with patch.object(runner,'load_config',return_value=c),patch.object(module,'NativeOwner',Owner), \
                patch.object(module,'probe_sandbox',return_value={'fake':True}), \
                patch.object(module,'finalize_recording',return_value={}), \
                patch('openarm365_dev_v2.extra_views.finalize_extra_views'), \
                patch.object(formal_sandbox,'execute_agent_policy',side_effect=contained):
            result=runner.execute(request)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertFalse(result['native_success'])
        self.assertEqual(contexts[0]['perception_mode'],'vision')
        self.assertEqual(contexts[0]['perception_provider'],'oracle')
        episode=Path(result['artifact_dir'])
        self.assertEqual(len(snapshots),2)
        for label, snapshot in zip(('initial','final'), snapshots):
            path=episode/(label+'_public_observation.json')
            self.assertEqual(json.loads(path.read_text()),snapshot)
            assert_no_truth(self,json.loads(path.read_text()))
        trace=json.loads((episode/'trace.json').read_text())
        self.assertEqual((trace['perception_mode'],trace['perception_provider']),('vision','oracle'))
        self.assertEqual(len(trace['sdk_events']),4)
        self.assertTrue(all((episode/e['result']['annotated_frame']['file']).is_file()
            for e in trace['sdk_events'] if e['operation'].startswith('segment_camera')))
        evidence=build_eval_evidence(episode,c)
        assert_no_truth(self,evidence)
        self.assertNotIn('native_success',json.dumps(evidence))

    def test_real_bubblewrap_sandbox_with_fake_service_only(self):
        # Namespace verification is covered separately by existing sandbox tests.
        # Here exercise the actual read-only worker mount and result transport.
        class Owner:
            def rpc(inner, group, op, args, kwargs):
                if group == 'sensors': return ROBOT
                return worker.perception_call(self.backend, op, args, kwargs)
        result = execute_agent_policy(code=SOURCE, sdk=build_sdk(Owner(),lambda _:None), context={},
            deadline=time.monotonic()+10,stderr_path=self.root/'bwrap-stderr.txt')
        message = (self.root/'bwrap-stderr.txt').read_text()
        if result.call_count == 0 and 'NETLINK_ROUTE socket: Operation not permitted' in message:
            self.skipTest('Host sandbox denies bubblewrap NETLINK_ROUTE; no policy or SDK call dispatched')
        self.assertEqual(result.status, 'completed', (result, message))


if __name__ == '__main__': unittest.main()
