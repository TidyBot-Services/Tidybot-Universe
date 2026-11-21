"""Config/identity/Memory and fake-runner acceptance; no native process or locks."""
from contextlib import ExitStack
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from openarm365_dev_v2 import dev_config as cfg, formal_config
from openarm365_dev_v2.policy_validation import validate_generated_policy
from benchmarks.attention_harness.dev_tasks import dev_sdk, dev_sdk_prompt


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


REAL_VERIFY_LOCK, REAL_SHA = cfg.verify_lock, cfg.sha


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='oracle-identity-'); self.root = Path(self.tmp.name)
        self.stack = ExitStack(); self.addCleanup(self.stack.close); self.addCleanup(self.tmp.cleanup)
        task = NS(task_id='pick_place_counter_to_sink',official_env='PickPlaceCounterToSink',
            task_prompt='Pick the object from the counter and place it in the sink.',robot='OpenArm365',execution_arm='both')
        for name, value in [('validate_selection',lambda *a,**k:task), ('verify_lock',lambda *a,**k:None),
                            ('sha',lambda *a:'a'*64), ('LOCK', self.root/'planner.json')]:
            self.stack.enter_context(patch.object(cfg,name,value))
        self.stack.enter_context(patch('openarm365_dev_v2.environment.initial_joints',return_value={'left':[0.]*7,'right':[0.]*7}))

    def config(self): return cfg.make_dev_config('pick_place_counter_to_sink',101,{},budget_tier='legacy')

    def test_entry8_dev_and_formal_config_require_vision_oracle(self):
        c = self.config()
        self.assertEqual((c['perception_mode'],c['perception_provider']),('vision','oracle'))
        self.assertEqual(len(c['camera_names']),3)
        self.assertEqual((c['camera_width'],c['camera_height']),(640,480))
        self.assertIs(cfg.validate_dev_config(c),c)
        for field, value in [('perception_mode','sim_gt'),('perception_provider','other')]:
            with self.assertRaises(ValueError): cfg.validate_dev_config(dict(c,**{field:value}))
        formal = formal_config.make_formal_config('pick_place_counter_to_sink',101,{},
            attempt_wall_seconds=120,whole_case_wall_seconds=300,sdk_call_limit=40)
        self.assertEqual(formal['perception_provider'],'oracle')
        self.assertIs(formal_config.validate_formal_config(formal),formal)
        for key in ('perception_mode','perception_provider'):
            bad=dict(formal);bad.pop(key)
            with self.assertRaises(ValueError): formal_config.validate_formal_config(bad)

    def test_entry8_memory_scope_separates_old_gt_and_other_vision_providers(self):
        from benchmarks.attention_harness import dev_planner_memory as memory
        from benchmarks.attention_harness.robocasa365.config import memory_context
        c = dict(self.config(),scene_contract={'path':'approved.json','sha256':'a'*64})
        identity=dict(contract=dev_sdk(c),prompt=dev_sdk_prompt(c),implementation={},planner_lock='a'*64,robot_model_identity={})
        with patch.object(memory,'sdk_identity',return_value=identity), patch(
                'openarm365_dev_v2.scene_contract.registered_contract_ref',return_value=c['scene_contract']):
            context = memory.context(c,'oracle-test')
        self.assertEqual(context['perception_mode'],'vision')
        self.assertEqual(context['perception_provider'],'oracle')
        self.assertEqual(memory_context(c)['perception_provider'],'oracle')
        self.assertTrue(memory.reuse_scope_matches(dict(context),context))
        for change in ({'perception_mode':'sim_gt'},{'perception_provider':'real-yolo'}):
            self.assertFalse(memory.reuse_scope_matches(dict(context,**change),context))
        legacy=dict(context);legacy.pop('perception_provider')
        self.assertFalse(memory.reuse_scope_matches(legacy,context))
        self.assertIn('perception_provider',memory.TASK_SCOPE)

    def test_identity_pins_sdk_and_synonym_resource_and_rejects_changes(self):
        # A complete local miniature identity; all referenced resources are test-owned.
        root = self.root/'mini-source'; (root/'tidybot_sdk').mkdir(parents=True)
        (root/'openarm365_dev_v2').mkdir()
        sdk = root/'tidybot_sdk/yolo.py'; sdk.write_text('# test sdk\n')
        synonyms=root/'openarm365_dev_v2/perception_synonyms.json';synonyms.write_text('[["cup","mug"]]')
        planner=self.root/'planner.json';planner.write_text('{}')
        value=dict(schema='attentionbench.dev-identity-lock.v2',source_root=str(root),
            perception_mode='vision',perception_provider='oracle',model_sources={},
            source_sets={str(root/'tidybot_sdk'):[str(sdk)]},
            files={str(sdk):digest(sdk),str(synonyms):digest(synonyms)},
            planner_lock={'path':str(planner),'sha256':digest(planner)})
        lock=self.root/'lock.json';lock.write_text(json.dumps(value))
        ref={'path':str(lock),'sha256':digest(lock)}
        with patch.object(cfg,'verify_lock',REAL_VERIFY_LOCK),patch.object(cfg,'sha',REAL_SHA), \
                patch.object(cfg,'model_sources',return_value={}),patch.object(cfg,'LOCK',planner), \
                patch.object(cfg,'LOCK_SHA',digest(planner)):
            self.assertEqual(cfg.verify_lock(ref,expected_source_root=root),value)
            synonyms.write_text('[["cup","mug","fruit"]]')
            with self.assertRaisesRegex(ValueError,'resource source drift'):cfg.verify_lock(ref,expected_source_root=root)
            synonyms.write_text('[["cup","mug"]]')
            sdk.write_text('# modified sdk\n')
            with self.assertRaisesRegex(ValueError,'resource source drift'):cfg.verify_lock(ref,expected_source_root=root)
            sdk.write_text('# test sdk\n')
            for key in ('perception_mode','perception_provider'):
                bad=dict(value);bad.pop(key);lock.write_text(json.dumps(bad));ref['sha256']=digest(lock)
                with self.assertRaisesRegex(ValueError,'vision/oracle'):cfg.verify_lock(ref,expected_source_root=root)

    def test_frozen_safety_source_limits_and_private_attribute_guards(self):
        with self.assertRaises(Exception): validate_generated_policy('from robot_sdk import yolo\n'+('#'*17000),config={'runner_boundary':'formal'})
        for code in ('from robot_sdk import yolo\nyolo._provider',
                     'from robot_sdk import yolo\ngetattr(yolo, "backend")',
                     'import os', 'from robot_sdk import sensors\nsensors.find_objects()'):
            with self.assertRaises(Exception): validate_generated_policy(code)
        validate_generated_policy('from robot_sdk import yolo\nr=yolo.segment_camera_3d("apple")\nd=r.get_closest("apple")\nyolo.to_world(d,"overview")')

    def test_bootstrap_validator_gates_exact_vision_surface(self):
        from openarm365_dev.policy_validation import validate_generated_policy as bootstrap
        source = ('from robot_sdk import yolo\n'
                  'r=yolo.segment_camera_3d("apple")\n'
                  'r.get_masks()\nr.get_mask_for("apple")\nr.get_combined_mask()\n')
        config = dict(perception_mode='vision', perception_provider='oracle')
        bootstrap(source, config=config)
        for other in (None, {}, dict(perception_mode='sim_gt', perception_provider='oracle'),
                      dict(perception_mode='vision', perception_provider='other')):
            with self.assertRaises(Exception): bootstrap(source, config=other)
        for forbidden in ('segment_image', 'health_check', 'find_objects', '_camera'):
            with self.assertRaises(Exception):
                bootstrap('from robot_sdk import yolo\nyolo.' + forbidden + '()', config=config)
        for forbidden_source in ('from robot_sdk import sensors\nsensors.find_objects()',
                                 'from robot_sdk import camera',
                                 'from robot_sdk.yolo import Detection',
                                 'from robot_sdk import yolo as detector'):
            with self.assertRaises(Exception): bootstrap(forbidden_source, config=config)

    def test_v2_owner_authorizes_exact_yolo_operations_and_rejects_find_objects(self):
        from openarm365_dev_v2.owner import NativeOwnerV2
        from openarm365_dev.owner import NativeOwner
        owner=NativeOwnerV2(python='/usr/bin/python3',config=self.root/'config.json',evidence=self.root,
            deadline=time.monotonic()+10,cancel_check=lambda:False)
        with patch.object(NativeOwner,'rpc',return_value={'checked':True}) as rpc:
            self.assertEqual(owner.rpc('yolo','segment_camera_3d',('apple',),request_id='perception'),{'checked':True})
            rpc.assert_called_once_with('owner','yolo_segment_camera_3d',('apple',),None,request_id='perception')
            with self.assertRaises(ValueError):owner.rpc('sensors','find_objects')
            with self.assertRaises(ValueError):owner.rpc('yolo','find_objects')
            self.assertEqual(rpc.call_count,1)


if __name__=='__main__': unittest.main()
