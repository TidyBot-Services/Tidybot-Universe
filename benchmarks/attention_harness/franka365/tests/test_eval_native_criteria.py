"""Source-only target50 audit and scene-specific reuse of the private Eval path."""
import ast
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from benchmarks.attention_harness import dev_native_criteria as frozen
from benchmarks.attention_harness.franka365 import native_criteria as nc
from benchmarks.attention_harness.franka365.registry import TASKS
from benchmarks.attention_harness.tests.test_dev_agent_d4 import seed_record, eval_factory, ws  # noqa: F401


@pytest.fixture(scope='module')
def upstream():
    spec = importlib.util.find_spec('robocasa')
    if spec is None:
        pytest.skip('official source audit needs installed RoboCasa sources, no simulator needed')
    return Path(spec.origin).parent


def scene(task, index=0):
    """Deliberately synthetic bindings, not claims about a real pretrain scene."""
    fixture_classes = dict(blender='Blender', fxtr='HingeCabinet', toaster_oven='ToasterOven',
        coffee_machine='CoffeeMachine', counter='Counter', cab='HingeCabinet', drawer='Drawer',
        stand_mixer='StandMixer', dishwasher='Dishwasher', stove='Stove', electric_kettle='ElectricKettle',
        microwave='Microwave', sink='Sink', toaster='Toaster', fridge='Fridge', cabinet='HingeCabinet',
        dining_table='Counter', dining_counter='Counter')
    attrs = {key: dict(_fixture=True, cls=cls, name=f'{key}_scene_{index}', size=[1., .6, 1.],
             door_joint_names=[key+'_door'], _BLENDER_LID_POS_THRESH=.05,
             blender_lid=dict(_fixture=True, cls='Fixture', name=f'lid_{index}'))
             for key, cls in fixture_classes.items()}
    # Collect literal object names from the source; tests additionally assert the
    # expected task-specific names and exact default thresholds below.
    names = ('obj obj1 obj2 container basket bread croissant jam cutting_board food_container peeler knife '
             'glass1 glass2 glass3 bowl plate lemon_wedge glass_cup ice_cube1 ice_cube2 meat pan vegetable '
             'vegetable_container strawberry pancake pancake_container bowl1 bowl2 receptacle '
             'chicken_drumstick meat_tupperware veg_tupperware vegetable1 vegetable2 waffle waffle_container '
             'digital_scale fruit0 fruit1 colander straw tupperware0 tupperware1 vegetable0 meat0 meat1 '
             'sponge baguette kebab hotdog_bun1 hotdog_bun2 sausage1 sausage2 bottle_plastic1 bottle_plastic2 bottle_plastic_middle '
             'bottle_glass1 bottle_glass2 bottle_glass_middle mystery_middle plate1 plate2 dish0 dish1 cab_obj1 cab_obj2').split()
    behavior = ('close' if task.env_name.startswith('Close') else 'turn_off' if task.env_name == 'TurnOffStove'
                else 'turn_on' if task.env_name.startswith('TurnOn') else 'counter_to_machine'
                if task.env_name == 'CoffeeSetupMug' else 'open')
    return dict(task_env_name=task.env_name, index=index, base_seed=7, robots='PandaOmron', split='pretrain',
        instruction=f'{task.env_name}: instruction for scene {index}', model_xml='<mujoco/>', initial_state=[0.,1.],
        ep_meta=dict(object_cfgs=[dict(name=k, info=dict(cat='stub_'+k, mjcf_path=f'/stub/{k}_{index}/model.xml'),
                         placement=dict(fixture='counter_scene_'+str(index))) for k in names],
                     fixture_refs={k: a['name'] for k, a in attrs.items()},
                     fixtures={a['name']: dict(cls=a['cls']) for a in attrs.values()}),
        criteria_scene=dict(config=dict(behavior=behavior, food='potato', choice='alcohol', knob='front_left',
                    should_pull=True, num_fruit=2, _CUTTING_MAP=dict(potato='peeler'),
                    target_pos=[0.,0.,0.], target_ori=[0.,0.,0.]), fixture_attrs=attrs,
                    objects={k: dict(name=k, horizontal_radius=.1) for k in names}))


def document(task_id, upstream, index=0):
    return nc.extract(scene(next(t for t in TASKS if t.id == task_id), index), root=upstream)


def atoms(doc):
    def flatten(item):
        if 'any_of' in item:
            for group in item['any_of']:
                for child in group:
                    yield from flatten(child)
        else:
            yield item
    return [a for group in doc['success_paths'] for item in group['items'] for a in flatten(item)]


def test_all_50_official_envs_have_source_and_nonempty_honest_criteria(upstream):
    assert len(TASKS) == 50
    index = nc.sources(str(upstream))
    incomplete = set()
    for task in TASKS:
        owner, fn, _ = index.method(task.env_name, '_check_success')
        doc = nc.extract(scene(task), root=upstream)
        assert doc['success_code_owner'] == owner, (task.id, doc['not_extractable'])
        assert doc.get('success_code_sha256') and doc.get('source_dependencies'), task.id
        assert doc['success_paths'] and all(g['items'] for g in doc['success_paths']), task.id
        assert any(a.get('source') for a in atoms(doc)), task.id
        assert doc['complete'] or nc.MARKER in doc['text'], task.id
        if not doc['complete']:
            incomplete.add(task.id)
        assert doc['rule'] == 'robocasa-native' and doc['extras_rule_v2'] == []
        assert 'initial' not in doc and 'native_success' not in doc
        assert doc['sha256'] == frozen.digest({k:v for k,v in doc.items() if k != 'sha256'})
    assert incomplete == {'navigate_kitchen','pick_place_sink_to_counter','get_toasted_bread',
                          'kettle_boiling','rinse_sink_basin','recycle_bottles_by_type'}


def test_ast_audit_imports_no_simulator(upstream):
    code = '''import sys
from benchmarks.attention_harness.franka365.native_criteria import extract
v=extract(dict(task_env_name='OpenCabinet',base_seed=7,index=0,instruction='stub',ep_meta={}),root=sys.argv[1])
assert v['success_code_owner']=='ManipulateDoor'
assert 'not extractable' in v['text']
assert not {'robocasa','robosuite','mujoco'} & set(sys.modules)
'''
    subprocess.run([sys.executable, '-c', code, str(upstream)], check=True)


def test_inherited_fixture_checks_and_native_single_gripper_defaults(upstream):
    doc = document('open_cabinet', upstream)
    assert doc['complete'], doc['not_extractable']
    assert doc['success_code_owner'] == 'ManipulateDoor'
    assert len(doc['success_paths']) == 1
    item = atoms(doc)[0]
    assert item['helper'] == 'Fixture.is_open' and item['args']['th'] == .9
    assert 'fxtr_scene_0' in item['text']
    assert doc['config_branches'] == [dict(test="self.behavior == 'open'", value=True)]
    doc = document('pick_place_counter_to_stove', upstream)
    assert doc['complete'], doc['not_extractable']
    by_helper = {a['helper']: a for a in atoms(doc)}
    assert by_helper['object_utils.check_obj_in_receptacle']['args']['th_value'] == .07
    assert by_helper['object_utils.gripper_obj_far']['args']['th'] == .25
    assert '两只手' not in doc['text'] and '物理左臂' not in doc['text'] and '规则 v2' not in doc['text']
    assert all(a['visibility'] == 'hidden' for a in by_helper.values())
    doc = document('open_drawer', upstream)
    assert doc['complete'], doc['not_extractable']
    bindings = [b for a in atoms(doc) for b in a.get('helper_bindings', [])]
    drawer = next(b for b in bindings if b['helper'] == 'Drawer.get_door_state')
    assert drawer['args']['self']['name'] == 'drawer_scene_0'
    assert drawer['args']['_depth'] == .6 and '0.95' in doc['text']


def test_composites_keep_nested_alternatives_and_each_condition(upstream):
    doc = document('stack_bowls_cabinet', upstream)
    assert doc['complete'], doc['not_extractable']
    assert len(atoms(doc)) == 6
    assert any('any_of' in item for item in doc['success_paths'][0]['items'])
    assert 'bowl1' in doc['text'] and 'bowl2' in doc['text']
    doc = document('make_ice_lemonade', upstream)
    assert doc['complete'], doc['not_extractable']
    checks = [a for a in atoms(doc) if a.get('helper') == 'object_utils.gripper_obj_far']
    assert {a['args']['obj_name']['key'] for a in checks} == {'lemon_wedge','ice_cube1','ice_cube2'}
    assert all(a['args']['th'] == .15 for a in checks)


def test_ternary_uses_this_scenes_configuration_and_both_branches_are_supported(upstream):
    task = next(t for t in TASKS if t.id == 'cutting_tool_selection')
    for food, expected_positive in [('potato', 'peeler'), ('tomato', 'knife')]:
        record = scene(task)
        record['criteria_scene']['config'].update(food=food, _CUTTING_MAP={'potato':'peeler','tomato':'knife'})
        doc = nc.extract(record, root=upstream)
        checks = [a for a in atoms(doc) if a.get('helper') == 'object_utils.check_obj_in_receptacle']
        assert doc['complete'], doc['not_extractable']
        assert {a['args']['obj_name']['key'] for a in checks if a['required']} == {expected_positive}
        assert {a['args']['obj_name']['key'] for a in checks if not a['required']} == ({'peeler','knife'} - {expected_positive})


def test_history_and_unsupported_local_helpers_never_become_reset_verdicts(upstream):
    for task, state, threshold in [('wash_lettuce', 'washed_time', '25'), ('stir_vegetables', 'success_time', '5')]:
        doc = document(task, upstream)
        assert state in doc['text'] and threshold in doc['text']
        assert all(a['visibility'] == 'hidden' for a in atoms(doc))
        assert any('_post_action' in key or 'update_state' in key for key in doc['source_dependencies'])
    for task in ('get_toasted_bread','rinse_sink_basin','recycle_bottles_by_type'):
        doc = document(task, upstream)
        assert not doc['complete'] and 'not extractable' in doc['text']
        assert 'def _check_success' in doc['text']
    doc = document('recycle_bottles_by_type', upstream)
    assert 'def cluster_okay' in doc['text'] and '0.3' in doc['text']


def test_counts_and_literal_comprehensions_are_lowered_without_dropping_subconditions(upstream):
    for task, names in [('pack_identical_lunches', ('tupperware0','tupperware1','vegetable0','meat1')),
                        ('portion_hot_dogs', ('plate1','plate2','hotdog_bun1','sausage2')),
                        ('wash_fruit_colander', ('fruit0','fruit1','colander'))]:
        doc = document(task, upstream)
        assert doc['complete'], (task, doc['not_extractable'])
        assert len(doc['success_paths']) == 1
        assert all(name in doc['text'] for name in names)


def test_scene_radius_missing_is_honest_and_default_is_resolved(upstream):
    task = next(t for t in TASKS if t.id == 'arrange_bread_basket')
    record = scene(task)
    doc = nc.extract(record, root=upstream)
    assert doc['complete'], doc['not_extractable']
    contact = next(a for a in atoms(doc) if a.get('helper') == 'object_utils.check_obj_in_receptacle')
    assert contact['args']['th_value'] == pytest.approx(.07)
    del record['criteria_scene']['objects']['basket']['horizontal_radius']
    doc = nc.extract(record, root=upstream)
    assert not doc['complete'] and 'not extractable' in doc['text'] and 'radius' in doc['text']


def frozen_scenes(tmp_path, upstream):
    from benchmarks.attention_harness.franka365.tests.test_dev_integration import ref
    task = next(t for t in TASKS if t.id == 'open_cabinet')
    configs = []
    for index in range(3):
        record = scene(task, index)
        record['native_criteria'] = nc.extract(record, root=upstream)
        pin = ref(tmp_path/f'scene-{index}.json', record)
        configs.append(dict(embodiment='franka',task_id=task.id,seed=7,base_seed=7,
                            scene_index=index,official_env=task.env_name,scene_ref=pin))
    return configs


def test_freeze_and_lookup_distinguish_three_scenes_with_same_seed(tmp_path, upstream):
    configs = frozen_scenes(tmp_path, upstream)
    values = frozen.for_manifest({'open_cabinet:7':configs[0]},dict(configs={'1':configs[1],'2':configs[2]}))
    assert set(values) == {f'open_cabinet:7:scene:{i}' for i in range(3)}
    manifest = dict(embodiment='franka',native_criteria=values)
    for i in range(3):
        doc = frozen.for_seed(manifest,'open_cabinet',7,scene_index=i)
        assert doc['instruction'].endswith(f'scene {i}') and f'fxtr_scene_{i}' in doc['text']
        assert doc['scene_ref'] == configs[i]['scene_ref']
    assert frozen.for_seed(manifest,'open_cabinet',7)['scene_index'] == 0
    assert frozen.for_seed(manifest,'open_cabinet',7,scene_index=3) is None
    assert frozen.for_seed(manifest,'open_cabinet',1,scene_index=1) is None


def test_frozen_criteria_digest_and_scene_identity_are_checked(tmp_path, upstream):
    from benchmarks.attention_harness.franka365.tests.test_dev_integration import ref
    config = frozen_scenes(tmp_path, upstream)[0]
    original = json.loads(Path(config['scene_ref']['uri']).read_bytes())
    for field, value in [('scene_index', 1),('instruction','Other scene'),('text','forged')]:
        record = deepcopy(original)
        record['native_criteria'][field] = value
        # Even a correctly rehashed document cannot bind the wrong scene.
        if field != 'text':
            doc = record['native_criteria']; doc['sha256'] = frozen.digest({k:v for k,v in doc.items() if k!='sha256'})
        pin = ref(tmp_path/(field+'.json'), record)
        with pytest.raises(ValueError,match='franka_native_criteria_mismatch'):
            frozen.for_manifest({'x':dict(config,scene_ref=pin)})


def test_missing_source_and_old_scenes_get_explicit_incomplete_advice(tmp_path, monkeypatch):
    monkeypatch.setattr(nc, 'source_root', lambda: (_ for _ in ()).throw(FileNotFoundError('source absent')))
    doc = nc.extract(dict(task_env_name='OpenCabinet',base_seed=7,index=0,instruction='stub',ep_meta={}))
    assert not doc['complete'] and 'source absent' in doc['text'] and 'not extractable' in doc['text']


def test_franka_criteria_reach_eval_and_never_dev(ws, tmp_path, upstream):
    from benchmarks.attention_harness.dev_agent_eval import Evaluator
    configs = frozen_scenes(tmp_path, upstream)
    values = frozen.for_manifest({'x':configs[0]},dict(configs={'1':configs[1],'2':configs[2]}))
    execution = seed_record(ws)
    seen = []
    fake = eval_factory(ws)
    def command(root, prompt):
        seen.append(prompt)
        return fake(root,prompt)
    doc = values['open_cabinet:7:scene:2']
    result = Evaluator(ws, native_criteria=doc, prompt='frozen Eval prompt'+frozen.EVAL_RULE,
                       command_factory=command).evaluate(execution,deadline=time.monotonic()+30)
    root = ws.private/'eval/v0001/ws'
    assert result['status'] == 'completed'
    assert (root/frozen.FILE_MD).read_text() == doc['text']
    assert json.loads((root/frozen.FILE_JSON).read_bytes())['scene_index'] == 2
    assert frozen.EVAL_RULE in seen[0]
    assert not list(ws.ws.rglob(frozen.FILE_MD)) and not list(ws.ws.rglob(frozen.FILE_JSON))
    assert all('fxtr_scene_2' not in p.read_text(errors='ignore') for p in ws.ws.rglob('*') if p.is_file())


def test_snapshot_never_evaluates_success_or_fixture_state():
    class Fixture:
        name='cabinet_A'; door_joint_names=['door']; size=[1.,1.,1.]
        def get_state(self): pytest.fail('snapshot evaluated fixture state')
    class Env:
        def __init__(self):
            self.fxtr=Fixture();self.behavior='open';self.washed_time=0
            self.objects={'obj':SimpleNamespace(name='obj',horizontal_radius=.12)}
        def _check_success(self): pytest.fail('snapshot evaluated native success')
    value = nc.snapshot(Env())
    assert value['config'] == {'behavior':'open'}
    assert value['fixture_attrs']['fxtr']['name'] == 'cabinet_A'
    assert 'washed_time' not in json.dumps(value)


def test_sampling_freezes_each_actual_reset_without_extra_resets(monkeypatch, upstream):
    import numpy as np
    from benchmarks.attention_harness.franka365 import scenes
    task = next(t for t in TASKS if t.id == 'open_cabinet')
    class Fixture:
        name='cabinet';door_joint_names=['door'];size=[1.,1.,1.]
    class HingeCabinet(Fixture):
        pass
    class Env:
        behavior='open';layout_id=3;style_id=4
        def __init__(self):
            self.fxtr=HingeCabinet();self.objects={};self.n=0;self.closed=False
            self.sim=SimpleNamespace(get_state=lambda:np.asarray([float(self.n),1.]))
        def reset(self):self.n+=1;self.fxtr.name=f'cabinet_draw_{self.n}'
        def get_ep_meta(self):
            return dict(lang=f'draw {self.n}',object_cfgs=[],fixture_refs=dict(fxtr=self.fxtr.name),
                        fixtures={self.fxtr.name:dict(cls='HingeCabinet')})
        def _check_success(self):pytest.fail('sampling called success')
        def close(self):self.closed=True
    env=Env()
    monkeypatch.setattr(scenes,'_create_env',lambda *a:env)
    monkeypatch.setattr(scenes,'_model_xml',lambda e:'<mujoco/>')
    monkeypatch.setattr(scenes,'resolve_instruction_from_ep_meta',lambda m:m['lang'])
    records=scenes._sample_scenes(task.env_name,3,7)
    assert env.n==3 and env.closed
    for i,record in enumerate(records):
        doc=record['native_criteria']
        assert doc['scene_index']==i and doc['instruction']==f'draw {i+1}'
        assert f'cabinet_draw_{i+1}' in doc['text']
        assert record['criteria_scene']['fixture_attrs']['fxtr']['name']==f'cabinet_draw_{i+1}'


def test_production_eval_factory_uses_each_franka_scenes_criteria(tmp_path, monkeypatch, upstream):
    from benchmarks.attention_harness import dev_agent_loop as loop, dev_agent_isolation as isolation
    from benchmarks.attention_harness import dev_agent_adapters as adapters
    from benchmarks.attention_harness.dev_agent_prompts import manifest_fields
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG, SOURCE
    from benchmarks.attention_harness import dev_advisor_proxy
    configs=frozen_scenes(tmp_path,upstream)
    config=dict(CONFIG,**configs[0],task_prompt='Open cabinet.',
                model_source='codex',advisor_proxy=dev_advisor_proxy.default_config(model_source='codex'))
    # Workspace construction is independent of production criteria selection;
    # keep that collaborator offline while exercising the actual cell wiring.
    class TestWorkspace:
        def __init__(self,root):
            from benchmarks.attention_harness.dev_agent_workspace import Workspace
            self._workspace=Workspace(root)
        def __getattr__(self,key):return getattr(self._workspace,key)
        def prepare(self,task,c,**kw):return self._workspace.prepare(task,CONFIG,**kw)
    monkeypatch.setattr(loop,'Workspace',TestWorkspace)
    criteria=frozen.for_manifest({'x':configs[0]},dict(configs={'1':configs[1],'2':configs[2]}))
    manifest=dict(embodiment='franka',configs={'open_cabinet:7':config},selection={'help_budget':1},
        dev_model='gpt-6-sol',eval_model='gpt-6-astra',dev_reasoning_effort='high',quota_stop_percent=90,
        memory={'entries':[]},initial_sources={'open_cabinet':{'source':SOURCE.decode()}},
        policies={'reactive_help':{}},demos={'open_cabinet':{'content':'example'}},
        native_criteria=criteria,eval_native_criteria_rule=frozen.EVAL_RULE,
        cross_seed=dict(extra=2,redraws=0,required=3,visibility='scenes-v3',candidates=[1,2],
                        configs={'1':configs[1],'2':configs[2]}),**manifest_fields())
    class Store:
        path=tmp_path/'ledger.sqlite'
        def cell(self,key):return dict(task_id='open_cabinet',seed=7,policy_id='reactive_help',
                                      artifact_dir=str(tmp_path/'run'/'cells'/key))
        def update_cell(self,*a,**kw):pass
        def version(self,*a):pass
    class Listener:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def bind(self,*a):pass
        def listen(self):pass
        def getsockname(self):return ('127.0.0.1',12345)
    monkeypatch.setattr(loop.socket,'socket',Listener)
    monkeypatch.setattr(isolation,'verify_runtime',lambda *a,**kw:None)
    monkeypatch.setattr(isolation,'codex_identity',lambda:dict(version='fixture'))
    monkeypatch.setattr(adapters,'Executor',lambda *a,**kw:object())
    monkeypatch.setattr(adapters,'Prober',lambda *a,**kw:object())
    seen=[]
    def checked_drive(workspace,session,ledger,**kw):
        evaluators=[kw['evaluator'],*(kw['scene_evaluator_factory'](i)[0] for i in (1,2))]
        for i,evaluator in enumerate(evaluators):
            assert evaluator.native_criteria['scene_index']==i
            assert f'fxtr_scene_{i}' in evaluator.native_criteria['text']
            assert evaluator.prompt==manifest['eval_agent_prompt']+frozen.EVAL_RULE
            seen.append(i)
        return dict(state='completed',reason='fixture',resources=ledger.snapshot())
    monkeypatch.setattr(loop,'drive',checked_drive)
    result=loop.run_agent_cell(Store(),dict(artifact_dir=str(tmp_path/'run')),manifest,'cell')
    assert result['reason']=='fixture',result
    assert seen==[0,1,2]
