"""Offline selection/config/workspace contracts. No environment, renderer or planner is started."""
import copy
from dataclasses import asdict
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import types

import pytest

from benchmarks.attention_harness.franka365 import registry
from benchmarks.attention_harness.franka365.selection import FrankaUnsupported, normalize
from benchmarks.attention_harness.franka365.scene_files import read_scene
from benchmarks.attention_harness import dev_experiment as exp
from benchmarks.attention_harness.dev_tasks import get_task, validate_selection, dev_sdk_prompt, dev_sdk_seal
from openarm365_dev_v2 import dev_config as dc
from benchmarks.attention_harness.tests.c21_fixtures import base, r4_deployment, offline_dev_identity

SELECTION = dict(request_key='franka-offline-001', embodiment='franka', tasks=['open_cabinet'],
                 policies=['autonomous'], dev_mode='agent', mode='experiment')


def ref(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + '\n')
    return dict(uri=str(path.resolve()), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def scenes(directory, task='OpenCabinet', base_seed=7):
    return [ref(directory / ('scene-%s.json' % i), dict(index=i, task_env_name=task,
            robots='PandaOmron', split='pretrain', base_seed=base_seed,
            instruction='Open the cabinet door in scene %s.' % (i + 1), ep_meta={},
            model_xml='<mujoco/>', initial_state=[0., 1.])) for i in range(3)]


@pytest.fixture
def identity(tmp_path, monkeypatch):
    planner = dict(lock_path=str(tmp_path/'planner-lock.json'), robot_config=str(tmp_path/'franka_omron.yml'))
    value = dict(embodiment='franka', source_root=str(dc.ROOT), planner=planner,
                 planner_lock=dict(path=planner['lock_path'], sha256='a'*64))
    def verify(pin, **kwargs):
        path=Path(pin['path'])
        if hashlib.sha256(path.read_bytes()).hexdigest()!=pin['sha256']:
            raise ValueError('fake lock digest drift')
        return json.loads(path.read_bytes())
    def make(path, **kwargs):
        assert kwargs.get('embodiment')=='franka'
        assert kwargs.get('planner')==planner
        r=ref(Path(path), value)
        return dict(path=r['uri'], sha256=r['sha256'])
    monkeypatch.setattr(dc, 'verify_lock', verify)
    monkeypatch.setattr(exp, 'verify_lock', verify)
    monkeypatch.setattr(exp, 'make_lock', make)
    pin=make(tmp_path/'identity-lock.json',embodiment='franka',planner=planner)
    return pin, planner


@pytest.fixture
def config(tmp_path, identity):
    pin, planner=identity
    return dc.make_franka_config('open_cabinet',7,pin,scene_ref=scenes(tmp_path/'scenes')[0],planner=planner)


def test_registry_is_importable_without_simulator():
    code='from benchmarks.attention_harness.franka365.registry import TASKS; import sys; assert len(TASKS)==50; assert "robocasa" not in sys.modules'
    subprocess.run([sys.executable,'-c',code],cwd=dc.ROOT,check=True)
    assert {g:len(registry.TASKS_BY_GROUP[g]) for g in registry.GROUP_COUNTS}==registry.GROUP_COUNTS
    assert registry.TASKS_BY_ID['open_cabinet'].env_name=='OpenCabinet'


def test_snapshot_matches_upstream_when_importable():
    if importlib.util.find_spec('robocasa') is None:
        pytest.skip('RoboCasa not installed')
    from benchmarks.attention_harness.franka365.tasks import TASKS
    assert [asdict(t) for t in registry.TASKS]==[asdict(t) for t in TASKS]
    import inspect
    import robocasa
    from benchmarks.attention_harness.franka365.native_criteria import sources,source_root
    index=sources(str(source_root()))
    for task in TASKS:
        cls=getattr(robocasa,task.env_name)
        owner=next(c for c in cls.__mro__ if '_check_success' in vars(c))
        source_owner,_,path=index.method(task.env_name,'_check_success')
        assert source_owner==owner.__name__ and path.resolve()==Path(inspect.getsourcefile(owner)).resolve()


def test_selection_default_and_official_task_identity():
    selection=normalize(SELECTION)
    assert selection['seeds']==[7] and 'seeds' not in SELECTION
    exp.validate_selection_fields(selection)
    for seed in (7, 101, 1001, 4294967295):
        assert validate_selection('open_drawer',seed,embodiment='franka').robot=='PandaOmron'
    task=get_task('open_cabinet',embodiment='franka')
    assert task.execution_arm=='single'
    assert task.public()['sdk']['groups']==['sensors','arm','gripper','base','yolo']
    assert 'left_arm' not in task.system_prompt()
    for task in registry.TASKS:
        exp.validate_selection_fields(dict(SELECTION,tasks=[task.id]))
    for seed in (True,-1,2**32,7.):
        with pytest.raises(ValueError):validate_selection('open_cabinet',seed,embodiment='franka')
    with pytest.raises(ValueError):validate_selection('open_cabinet',7)
    with pytest.raises(ValueError):normalize(dict(SELECTION,tasks=['not_official']))
    with pytest.raises(ValueError):normalize(dict(SELECTION,embodiment='other'))


@pytest.mark.parametrize('change',[
    dict(dev_mode='one_call'),dict(mode='diagnostic'),dict(rules_profile=None),
    dict(fixture=False),dict(bimanual_collaboration='none'),
    dict(test_fixture=True),dict(memory_authority={}),dict(memory_family=True),
    dict(run_notes=True),dict(planner_features={}),dict(agent_validation={}),
    dict(validation_experiment=True),dict(positive_control=True),
    dict(scene_contract={}),dict(reproducible_reset=True),dict(budget_tier='legacy'),
    dict(cross_seed=None),dict(agent_policy_version='agent-policy-v1')])
def test_franka_rejects_openarm_features(change):
    with pytest.raises(FrankaUnsupported):exp.validate_selection_fields(dict(SELECTION,**change))


def test_config_roundtrip_and_digest_binding(config):
    assert dc.validate_franka_config(config)==config
    assert dc.validate_dev_config(config)==config
    assert config['horizon']==registry.TASKS_BY_ID['open_cabinet'].horizon
    assert config['task_prompt']=='Open the cabinet door in scene 1.'
    assert config['robot']=='PandaOmron' and config['controller']=='cuRobo'
    assert config['arm_motion']=='long'
    assert not {'scene','model_xml','initial_state','scene_contract','layout_id'} & config.keys()
    for change in (dict(unknown=True),dict(robot='OpenArm365'),dict(execution_arm='both'),
                   dict(horizon=9600),dict(scene_index=True),dict(base_seed=8),dict(sdk_call_limit=321),
                   dict(controller='OSC'),dict(scene_ref={**config['scene_ref'],'sha256':'f'*64}),
                   dict(dev_sdk_prompt_sha256='0'*64)):
        with pytest.raises(ValueError):dc.validate_franka_config(dict(config,**change))
    with pytest.raises(ValueError):dc.validate_dev_config(config,budget_boundary='formal')
    Path(config['scene_ref']['uri']).write_text('{}')
    with pytest.raises(ValueError,match='digest'):dc.validate_franka_config(config)


def test_cross_seed_uses_exact_three_scene_files(config):
    from benchmarks.attention_harness.dev_agent_cross_seed import build_franka_block,strip_seed
    refs=[{**config['scene_ref'],'uri':str(Path(config['scene_ref']['uri']).with_name('scene-%s.json'%i))} for i in range(3)]
    for r in refs:r['sha256']=hashlib.sha256(Path(r['uri']).read_bytes()).hexdigest()
    block=build_franka_block({'open_cabinet:7':config},'open_cabinet',7,refs)
    assert block['candidates']==[1,2] and block['redraws']==0 and block['required']==3
    assert set(block['configs'])=={'1','2'}
    for i in (1,2):
        c=block['configs'][str(i)]
        assert c['scene_ref']==refs[i] and c['scene_index']==i and c['base_seed']==7 and c['seed']==7
        assert dc.validate_franka_config(c)==c
        assert c['task_prompt'].endswith('%s.'%(i+1))
    assert config['scene_index']==0
    assert strip_seed({'seed':7,'v':[dict(scene_index=1,base_seed=7,ok=True)]})=={'v':[{'ok':True}]}


def test_workspace_docs_and_initial_policy(config,tmp_path):
    from benchmarks.attention_harness.dev_agent_workspace import Workspace,read_beneath
    from benchmarks.attention_harness.franka365.sdk import SDK_PROMPT
    from openarm365_dev_v2.policy_validation import validate_generated_policy
    c=dict(config,agent_policy_version='agent-policy-v2')
    ws=Workspace(tmp_path/'workspace').prepare({'task_id':'open_cabinet'},c,
        scenes='See docs/scenes/scene-K/',budget=dict(versions=2,wall_seconds=2400))
    sdk=read_beneath(ws.canonical,'docs/sdk.md').decode()
    tools=read_beneath(ws.canonical,'docs/tools.md').decode()
    assert SDK_PROMPT in sdk and 'At most 320 TOTAL SDK calls' in sdk
    assert 'return None on completion' in sdk and '{ok:true,rejected:false}' not in sdk
    assert 'panda_joint1' in tools and 'arm' in sdk and 'left_arm' not in sdk+tools
    assert 'observe [--scene K]' in tools and 'submit --entry' in tools and 'run --no-eval' in tools
    assert 'segment_camera_3d' in tools and 'yolo.to_world' in tools
    assert 'plan_dry_run' not in tools and 'ik_check' not in tools
    assert 'Limits: 2 formal versions' in tools
    safety=json.loads(read_beneath(ws.canonical,'docs/safety.json'))
    assert safety['control_steps']==config['horizon']
    assert safety['translation_coordinate_m']==.30 and safety['base_translation_m']==.60 and safety['base_yaw_rad']==.60
    assert 'unlimited executions, unlimited probes' in tools
    assert f"{config['sdk_call_limit']} SDK calls per execution" in tools
    assert f"{config['attempt_wall_seconds']} seconds per execution" in tools
    assert safety['gripper_width_range_m']==[0.,.08]
    assert json.loads(read_beneath(ws.canonical,'docs/sdk.json'))['groups']==['sensors','arm','gripper','base','yolo']
    source=Path(get_task('open_cabinet',embodiment='franka').initial_policy).read_text()
    validate_generated_policy(source,config=c)
    from benchmarks.attention_harness.robocasa_native.policy_sandbox import GeneratedPolicyError
    with pytest.raises(GeneratedPolicyError):validate_generated_policy('from robot_sdk import left_arm\nleft_arm.move_delta(0,0,.01)',config=c)
    with pytest.raises(GeneratedPolicyError):validate_generated_policy('from robot_sdk import arm\narm.get_by_class("handle")',config=c)


def test_options_and_matrix_preserve_openarm_payload():
    from benchmarks.attention_harness.daily_dev_v2 import DailyDevV2
    from benchmarks.attention_harness.dev_tasks import TASKS
    bridge=object.__new__(DailyDevV2)
    bridge.memory=None;bridge.profiles=[];bridge.per_run_budget=True
    options=bridge.options()
    assert options['franka']==registry.options()==exp.options()['franka']
    assert options['franka']['seed']==7 and options['franka']['scene_count']==3
    assert [t['task_id'] for t in options['tasks']]==list(TASKS)
    assert all(p['robot']=='OpenArm365' and 'embodiment' not in p for p in options['profiles'])
    rows=bridge.matrix()
    assert rows[-1]['franka']==registry.options()
    assert [r['task'] for r in rows[:-1]]==list(TASKS)


@pytest.mark.parametrize('base_seed', [7, 19])
def test_create_verify_and_simulation_approval_boundary(tmp_path,identity,monkeypatch,base_seed):
    from benchmarks.attention_harness.dev_ledger import DevV2Store,frozen_simulation_target
    from benchmarks.attention_harness.franka365 import scene_files
    pin,planner=identity
    selection=dict(SELECTION,seeds=[base_seed])
    drawn=[]
    def generate(directory,task,seed,root):
        drawn.append(seed)
        return dict(scenes=scenes(Path(directory)/'scenes',task,seed),planner=planner)
    monkeypatch.setattr(scene_files,'generate',generate)
    monkeypatch.setattr(exp,'make_dev_config',lambda *a,**k:pytest.fail('OpenArm config constructor invoked'))
    store=DevV2Store(tmp_path/'ledger.db')
    result=exp.create(store,tmp_path/'runs',selection)
    m=exp.verify_manifest(result)
    assert m['embodiment']=='franka' and m['robot']=='PandaOmron' and m['execution_arm']=='single'
    assert m['selection']['seeds']==[base_seed] and 'scene_contract' not in m
    c=m['configs'][f'open_cabinet:{base_seed}']
    assert drawn==[base_seed] and c['seed']==c['base_seed']==base_seed
    assert all(extra['seed']==extra['base_seed']==base_seed for extra in m['cross_seed']['configs'].values())
    assert len(m['cross_seed']['configs'])==2
    from benchmarks.attention_harness.dev_native_criteria import EVAL_RULE,for_seed
    assert set(m['native_criteria'])=={f'open_cabinet:{base_seed}:scene:{i}' for i in range(3)}
    assert m['eval_native_criteria_rule']==EVAL_RULE
    assert 'success_condition_dev_visible' not in m and 'success_conditions' not in m
    for i in range(3):
        criteria=for_seed(m,'open_cabinet',base_seed,scene_index=i)
        assert criteria['instruction']==f'Open the cabinet door in scene {i+1}.'
        assert criteria['scene_index']==i and 'initial' not in criteria
    assert frozen_simulation_target(result['cells'][0],result,c)
    assert not frozen_simulation_target(result['cells'][0],result,dict(c,robot='OpenArm365'))
    before=Path(result['manifest']['uri']).read_bytes()
    assert exp.create(store,tmp_path/'runs',selection)['manifest']==result['manifest']
    assert Path(result['manifest']['uri']).read_bytes()==before
    # A fixture-named official task must never enter prepare_selection's OpenArm/R5 path.
    other=exp.create(store,tmp_path/'runs',dict(selection,request_key='franka-drawer-002',tasks=['open_drawer']))
    assert exp.verify_manifest(other)['configs'][f'open_drawer:{base_seed}']['embodiment']=='franka'


def test_runtime_adapters_are_lazy_and_custom_runner_is_not_prespawned(config,tmp_path,monkeypatch):
    from benchmarks.attention_harness.dev_agent_adapters import Executor,Prober
    runner=object();owner=object()
    monkeypatch.setitem(sys.modules,'benchmarks.attention_harness.franka365.runtime',types.SimpleNamespace(
        runner_class=lambda:runner,owner_class=lambda:owner))
    executor=Executor(config,sim_python='/fake/python')
    assert executor.runner_factory is runner and executor.prespawn(tmp_path/'next') is False
    prober=Prober(config,sim_python='/fake/python',private_dir=tmp_path)
    try:
        assert prober.owner_factory is owner
        prober.validate('observe',{})
        for op,payload in [('plan_dry_run',{}),('observe',{'extra':True})]:
            with pytest.raises(ValueError):prober.validate(op,payload)
    finally:prober.spawner.shutdown()


def test_task_only_legacy_and_memory_entrypoints_reject(config):
    from benchmarks.attention_harness.dev_help import HelpProvider
    from benchmarks.attention_harness.dev_planner_memory import context
    with pytest.raises(FrankaUnsupported):HelpProvider().packet('open_cabinet','',{},config=config)
    with pytest.raises(FrankaUnsupported):context(config,'test')
    with pytest.raises(FrankaUnsupported):get_task('navigate_kitchen')


@pytest.mark.parametrize('base_seed', [7, 19, 4294967295])
def test_scene_generation_uses_registered_sim_python(tmp_path,monkeypatch,base_seed):
    from benchmarks.attention_harness.franka365 import scene_files
    from benchmarks.attention_harness import workspace_paths
    monkeypatch.setattr(workspace_paths,'get',lambda key:Path('/fake/sim-python'))
    def run(command,**kwargs):
        assert command[:4]==['/fake/sim-python','-B','-m','benchmarks.attention_harness.franka365.scene_files']
        assert command[5:7]==['OpenCabinet',str(base_seed)]
        assert kwargs['check'] is True
        folder=Path(command[4]);refs=scenes(folder,base_seed=base_seed)
        (folder/'sampling.json').write_text(json.dumps(dict(scenes=refs,planner={})))
    monkeypatch.setattr(scene_files.subprocess,'run',run)
    assert len(scene_files.generate(tmp_path,'OpenCabinet',base_seed,dc.ROOT)['scenes'])==3


@pytest.mark.parametrize('base_seed', [7, 19])
def test_daily_forwards_franka_without_openarm_contract_or_memory(tmp_path,identity,monkeypatch,base_seed):
    from benchmarks.attention_harness import daily_dev_v2 as daily
    from benchmarks.attention_harness.franka365 import scene_files
    from benchmarks.attention_harness.dev_ledger import DevV2Store
    import openarm365_dev_v2.scene_contract as contract
    _,planner=identity
    bridge=daily.DailyDevV2(tmp_path/'daily',[],per_run_budget=True,memory=dict(base_url='http://127.0.0.1:8878',store_id='offline-test',namespace='franka-offline'))
    monkeypatch.setattr(contract,'registered_contract_ref',lambda:pytest.fail('OpenArm scene contract was forced'))
    monkeypatch.setattr(scene_files,'generate',lambda directory,task,seed,root:dict(
        scenes=scenes(Path(directory)/'scenes',task,seed),planner=planner))
    seen=[]
    def create_subprocess(command,**kwargs):
        assert command[:4]==[sys.executable,'-B','-m','benchmarks.attention_harness.dev_experiment']
        assert kwargs['timeout']==1920
        arg=lambda name:command[command.index(name)+1]
        selection=json.loads(Path(arg('--selection')).read_bytes());seen.append(selection)
        exp.create(DevV2Store(arg('--store')),arg('--artifacts'),selection)
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(daily.subprocess,'run',create_subprocess)
    result=bridge.create(dict(selection=dict(SELECTION,seeds=[base_seed],goal_key='franka-daily-goal'),start=False))
    selection=seen[0]
    assert selection['embodiment']=='franka' and selection['seeds']==[base_seed]
    assert not {'scene_contract','reproducible_reset','memory_authority','run_notes','memory_family'} & selection.keys()
    assert result['selection']['embodiment']=='franka'
    # Repeat the same request through the persisted daily selection boundary.
    assert bridge.create(dict(selection=dict(SELECTION,seeds=[base_seed],goal_key='franka-daily-goal'),start=False))['experiment_id']==result['experiment_id']
    launched=[]
    def launch(command,**kwargs):
        launched.append((command,kwargs))
        return types.SimpleNamespace(pid=777777,poll=lambda:None)
    monkeypatch.setattr(daily.subprocess,'Popen',launch)
    monkeypatch.setattr(daily,'process_identity',lambda pid:dict(pid=pid,starttime='offline'))
    assert bridge.start(result['experiment_id'])['worker_started'] is True
    assert launched[0][0][:5]==[sys.executable,'-B','-u','-m','benchmarks.attention_harness.daily_dev_v2']
    assert launched[0][1]['cwd']==dc.ROOT


def test_franka_lock_inventory_is_bound(tmp_path,offline_dev_identity,monkeypatch):
    planner_file=tmp_path/'planner.json';planner_file.write_text('{}')
    planner=dict(lock_path=str(planner_file),robot_config=str(tmp_path/'franka_omron.yml'))
    monkeypatch.setattr(dc,'_verify_franka_planner',lambda p,pin:p)
    pin=dc.make_lock(tmp_path/'franka-lock.json',embodiment='franka',planner=planner)
    lock=dc.verify_lock(pin)
    folder=dc.ROOT/'benchmarks/attention_harness/franka365'
    assert str(folder) in lock['source_sets']
    assert str(folder/'tasks.json') in lock['files']
    assert str(dc.ROOT/'curobo_v2/service/curobo_service/assets/franka_omron.yml') in lock['files']
    assert lock['planner_lock']['sha256']==dc.sha(planner_file)
    assert lock['planner']==planner


def test_single_arm_diagnostics_preserve_panda_joint_margins():
    from benchmarks.attention_harness.dev_agent_diagnostics import project
    from benchmarks.attention_harness.dev_agent_diagnose import MOVING,robot_at
    margins={'panda_joint%s'%i:.1 for i in range(1,8)}
    assert project(dict(joint_margins_rad={**margins,'other_joint':9}))['joint_margins_rad']==margins
    assert {'arm','gripper'}<=MOVING
    notes=[]
    robot=robot_at(dict(robot=dict(robot0_joint_pos=[0.]*7,robot0_eef_pos=[0.,0.,1.],robot0_gripper_qpos=[.04,.04])),None,[],0,{},notes)
    assert set(robot)=={'arm'} and not notes


def test_bundle_accepts_franka_sdk_only_with_franka_config(tmp_path):
    # Regression (usability smoke): the broker must hand the Franka config to source validation.
    from benchmarks.attention_harness.dev_agent_bundle import bundle
    (tmp_path / 'work').mkdir()
    (tmp_path / 'work' / 'main.py').write_text('from robot_sdk import sensors, arm, gripper, base\nsensors.get_observation()\n')
    assert bundle(tmp_path, 'work/main.py', config={'embodiment': 'franka'}).script
    with pytest.raises(ValueError, match='invalid_policy'):
        bundle(tmp_path, 'work/main.py')


def test_explicit_short_config_is_sealed_and_described(config):
    short=dc.make_franka_config(config['task_id'],config['seed'],config['dev_lock'],
        scene_ref=config['scene_ref'],planner=config['planner'],arm_motion='short')
    assert short['arm_motion']=='short' and dc.validate_franka_config(short)==short
    prompt=dev_sdk_prompt(short)
    assert 'each component at most 0.05 m' in prompt
    assert 'maximum translation 0.20 m and yaw 0.30 rad' in prompt
    with pytest.raises(ValueError):
        dc.validate_franka_config(dict(short,arm_motion='long'))
