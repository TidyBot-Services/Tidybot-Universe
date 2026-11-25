"""New development conditions and immutable resource lock, separate from v1 freeze."""
from benchmarks.attention_harness.workspace_paths import lazy
import copy,hashlib,json,math
from pathlib import Path
from benchmarks.attention_harness.dev_tasks import get_task,validate_selection
from benchmarks.attention_harness.robocasa365.config import EXPECTED
from openarm365_dev.config import LOCK,LOCK_SHA
from .diag_budget import task_limits,formal_task_limits,case_wall_seconds,check_tier
from curobo_v2.execution_settings import R3_20261025,R4_20261027,R5_FIXTURE_20261031,from_config
from curobo_v2.ik_path_jump import MAX_DIAGNOSTIC_JOINT_JUMP
DEFAULT_CONTACT_EXEMPT_OBJECTS='movable_objects'
DEFAULT_PLANNER_MODE='ik_path'
DEFAULT_IK_CANDIDATES=8
DEFAULT_IK_MAX_JOINT_JUMP=1.0
PLANNER_CONFIG_KEYS=('planner_mode','ik_candidates','ik_max_joint_jump')
SCHEMA='attentionbench.openarm365-dual-dev-config.v2'
ROOT=Path(__file__).resolve().parents[1]
SIM_PYTHON=lazy('sim.python')
ROBocasa=lazy('sim.robocasa_root')
ROBOSUITE=lazy('sim.robosuite_root')
ASSETS=lazy('sim.assets_manifest')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def model_sources(identity_path=None,runtime_root=None,*,allow_legacy_absolute=False):
    identity_path=Path(identity_path or ROOT/'openarm365/model/identity.json')
    runtime_root=Path(runtime_root or ROOT).resolve()
    identity=json.loads(identity_path.read_bytes());files={}
    for original,expected in identity['sources'].items():
        source=Path(original)
        if ('..' in source.parts or (source.is_absolute() and
                (not allow_legacy_absolute or not source.is_relative_to(runtime_root)))):
            raise ValueError('native robot model identity requires repository-relative paths')
        path=source if source.is_absolute() else runtime_root/source
        if not path.resolve().is_relative_to(runtime_root):
            raise ValueError('native robot model identity escapes the source root')
        if not path.is_file() or sha(path)!=expected:raise ValueError('native robot model identity drift: '+str(path))
        files[str(path.absolute())]=expected
    if not files:raise ValueError('complete native robot identity required')
    return files
def verify_lock(ref,*,expected_source_root=None):
    path=Path(ref['path'])
    if sha(path)!=ref['sha256']:raise ValueError('Dev identity lock changed')
    lock=json.loads(path.read_bytes())
    expected_root=Path(expected_source_root) if expected_source_root is not None else ROOT
    if lock.get('perception_mode') != 'vision' or lock.get('perception_provider') != 'oracle':
        raise ValueError('Dev lock requires vision/oracle perception')
    if lock['source_root']!=str(expected_root):raise ValueError('source root mismatch')
    if lock.get('schema')!='attentionbench.dev-identity-lock.v2':raise ValueError('invalid Dev lock schema')
    if str(expected_root/'tidybot_sdk') not in lock.get('source_sets', {}):
        raise ValueError('YOLO SDK source set missing from identity lock')
    if str(expected_root/'openarm365_dev_v2/perception_synonyms.json') not in lock.get('files', {}):
        raise ValueError('perception synonyms missing from identity lock')
    for folder,expected in lock.get('source_sets',{}).items():
        actual=sorted(str(p.absolute()) for p in Path(folder).rglob('*.py') if '__pycache__' not in p.parts)
        if actual!=expected:raise ValueError('source file set drift: '+folder)
    models=model_sources(identity_path=expected_root/'openarm365/model/identity.json',runtime_root=expected_root,
                         allow_legacy_absolute=expected_root.resolve()!=ROOT.resolve())
    if lock.get('model_sources')!=models or any(lock['files'].get(k)!=v for k,v in models.items()):raise ValueError('transitive robot model lock incomplete/drifted')
    for name,digest in lock['files'].items():
        if sha(name)!=digest:raise ValueError('resource source drift: '+name)
    planner=lock['planner_lock']
    if lock.get('embodiment')=='franka':
        folder=expected_root/'benchmarks/attention_harness/franka365'
        if str(folder) not in lock.get('source_sets',{}):raise ValueError('Franka source set missing')
        for required in (folder/'tasks.json',expected_root/'curobo_v2/service/curobo_service/assets/franka_omron.yml'):
            if str(required) not in lock['files']:raise ValueError('Franka resource missing from identity lock')
        _verify_franka_planner(lock['planner'],planner)
    elif lock.get('planner_deployment_kind')=='dev-local':
        from curobo_v2.identity import load_lock
        from curobo_v2.dev_local import is_dev_local
        runtime,actual=load_lock(planner['path'],tier='dev',boundary='dev_loop')
        if not is_dev_local(runtime) or actual!=planner['sha256']:raise ValueError('dev-local planner lock drift')
    elif planner!={'path':str(LOCK),'sha256':LOCK_SHA}:
        pin=R3_20261025.to_dict()['planner_deployment']
        if planner!={'path':pin['lock_path'],'sha256':pin['sha256']}:raise ValueError('official V2 lock drift')
    if sha(planner['path'])!=planner['sha256']:raise ValueError('official V2 lock drift')
    return lock
def _planner_source(value, tier='dev', boundary='dev_loop'):
    if boundary!='dev_loop' or tier!='dev':raise ValueError('planner_source dev-local requires dev_loop boundary and dev tier')
    if not isinstance(value,dict) or set(value)!={'kind','source_root'} or value['kind']!='dev-local':raise ValueError('invalid planner_source')
    root=value['source_root']
    if not isinstance(root,str) or not Path(root).is_absolute() or not Path(root).is_dir():raise ValueError('planner_source source_root must be an absolute directory')
    return value


def _source_settings(source,profile=R4_20261027):
    from dataclasses import replace
    from curobo_v2.dev_local import materialize
    snapshot=materialize(_planner_source(source)['source_root'])
    return from_config(replace(profile,planner_deployment={k:snapshot[k] for k in ('lock_path','sha256')}).to_dict())


def make_lock(path, *, execution_settings=None, planner_source=None, embodiment='openarm', planner=None):
    if embodiment not in ('openarm','franka'):raise ValueError('unknown embodiment')
    if embodiment=='openarm' and planner is not None:raise ValueError('planner is a Franka-only lock option')
    if embodiment=='franka' and (execution_settings is not None or planner_source is not None):
        raise ValueError('Franka lock takes its own planner deployment')
    path=Path(path)
    if planner_source is not None:
        _planner_source(planner_source)
        if execution_settings is None:execution_settings=_source_settings(planner_source)
    pin=None if execution_settings is None else from_config(execution_settings.to_dict()).planner_deployment
    planner_path=LOCK if pin is None else Path(pin['lock_path'])
    planner_sha=LOCK_SHA if pin is None else pin['sha256']
    if embodiment=='franka':
        if planner is None:
            from benchmarks.attention_harness.franka365.planner import deployment
            planner=deployment(ROOT)
        planner_path=Path(planner['lock_path']);planner_sha=sha(planner_path)
        _verify_franka_planner(planner,dict(path=str(planner_path),sha256=planner_sha))
    # Explicit files; never hash runtime artifacts or the generated lock itself.
    files=[]
    for folder in ['openarm365_dev_v2','openarm365_dev','openarm365','curobo_v2','tidybot_sdk']:
        files.extend(p for p in (ROOT/folder).rglob('*.py') if '__pycache__' not in p.parts)
    files.extend(p for p in (ROOT/'benchmarks/attention_harness').glob('dev*.py'))
    files.append(ROOT/'benchmarks/attention_harness/memory_agent_validation.py')
    # Cabinet resources belong only to the opt-in dev-local identity.
    from curobo_v2.execution_settings import receipt_fields
    if execution_settings is not None and receipt_fields(execution_settings).get('deployment_kind')=='dev-local':
        files.append(ROOT/'openarm365_dev_v2/prompts/pick_place_counter_to_cabinet.json')
        files.append(ROOT/'benchmarks/attention_harness/robocasa365/tasks.py')
        from curobo_v2.fixture_interaction import enabled,PILOT_TASKS
        if enabled(execution_settings):
            from .fixture_contract import resource_paths
            files.extend(resource_paths())
            files.extend(ROOT/'openarm365_dev_v2/prompts'/(tid+'.json') for tid in PILOT_TASKS if tid not in ('open_cabinet','pick_place_counter_to_cabinet'))
    files.append(ROOT/'openarm365_dev_v2/perception_synonyms.json')
    files.append(ROOT/'benchmarks/attention_harness/v2_evaluator.py')
    files.append(ROOT/'benchmarks/attention_harness/daily_dev_v2.py')
    for name in ['core/policies.py','core/assessment.py','core/models.py','core/trace.py','core/dev_store.py','formal_runner_boundary.py','policy_input.py','parcc_client.py','dev_attention.py','ui_server.py','ui/live.js','ui/index.html','ui_history.py','ui_observability.py','ui_media.py','robocasa_native/policy_sandbox.py','robocasa365/recording.py','robocasa365/human_camera.py']:
        files.append(ROOT/'benchmarks/attention_harness'/name)
    files.extend(p for p in (ROOT/'benchmarks/attention_harness/dev_ui').glob('*') if p.is_file())
    files.append(ROOT/'benchmarks/attention_harness/dev_failure_rules.json')
    files.extend([planner_path,Path(SIM_PYTHON),Path(ASSETS),ASSETS.with_name('assets-installation-lock.json'),ASSETS.with_name('assets-installed-manifest.json'),ROOT/'openarm365/configs/robot_parameters_v1.json',ROOT/'openarm365/model/identity.json'])
    for folder in [ROBocasa/'robocasa',ROBOSUITE/'robosuite']:
        files.extend(p for p in folder.rglob('*.py') if '__pycache__' not in p.parts)
    models=model_sources();files.extend(Path(p) for p in models)
    value={'model_sources':models,'schema':'attentionbench.dev-identity-lock.v2','source_root':str(ROOT),'source_sets':{str(ROOT/f):sorted(str(p.absolute()) for p in (ROOT/f).rglob('*.py') if '__pycache__' not in p.parts) for f in ['openarm365_dev_v2','openarm365_dev','openarm365','curobo_v2','tidybot_sdk']},'files':{str(p.absolute()):sha(p) for p in sorted(set(files))},'planner_lock':{'path':str(planner_path),'sha256':planner_sha},'sim_python':str(SIM_PYTHON),'sim_source_root':str(ROBocasa),'task_source_root':str(ROBOSUITE),'asset_manifest':str(ASSETS),'formal_eligible':False,'perception_mode':'vision','perception_provider':'oracle'}
    if embodiment=='franka':
        folder=ROOT/'benchmarks/attention_harness/franka365'
        sources=sorted(str(p.absolute()) for p in folder.rglob('*.py') if '__pycache__' not in p.parts)
        value['source_sets'][str(folder)]=sources
        extra=[Path(p) for p in sources]+[folder/'tasks.json',ROOT/'curobo_v2/service/curobo_service/assets/franka_omron.yml']
        value['files'].update({str(p.absolute()):sha(p) for p in extra})
        value.update(embodiment='franka',planner=copy.deepcopy(planner))
    if execution_settings is not None:
        from curobo_v2.execution_settings import receipt_fields
        labels = receipt_fields(execution_settings)
        if labels.get('deployment_kind')=='dev-local':value['planner_deployment_kind']='dev-local'
        if labels.get('trust_source') == 'local-dev-registry':
            value['trust_source'] = 'local-dev-registry'
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as f:json.dump(value,f,sort_keys=True,indent=2)
    path.chmod(0o444)
    return {'path':str(path.absolute()),'sha256':sha(path)}
def new_execution_settings(*,budget_tier='dev',budget_boundary='dev_loop',planner_source=None,rules_profile=None,fixture_telemetry_hz=None):
    """Select matching settings for a new run's identity lock and config.

    Frozen configs must retain their own settings, including legacy absence.
    """
    if fixture_telemetry_hz is not None and (rules_profile!=R5_FIXTURE_20261031.profile or type(fixture_telemetry_hz) is not int or fixture_telemetry_hz!=20):raise ValueError('R5 product fixture telemetry requires 20 Hz')
    if planner_source is not None:_planner_source(planner_source,budget_tier,budget_boundary)
    if rules_profile is not None:
        if rules_profile!=R5_FIXTURE_20261031.profile or budget_tier!='dev' or budget_boundary!='dev_loop':raise ValueError('fixture profile requires dev tier and dev_loop boundary')
        from curobo_v2.execution_settings import R5_PRODUCT_20261031
        return _source_settings(planner_source or dict(kind='dev-local',source_root=str(ROOT)),R5_FIXTURE_20261031 if fixture_telemetry_hz is None else R5_PRODUCT_20261031)
    return _source_settings(planner_source or dict(kind='dev-local',source_root=str(ROOT))) if budget_boundary=='dev_loop' and budget_tier=='dev' else None


def validate_test_fixture(spec):
    if not isinstance(spec,dict) or spec.get('test_fixture') is not True or set(spec)-{'test_fixture','label','base_delta','base_qpos','object_poses','held_reference','handoff_receiver_fingers'}:
        raise ValueError('test_fixture requires true and only fixture initial-state fields')
    if 'handoff_receiver_fingers' in spec and spec['handoff_receiver_fingers'] is not True:
        raise ValueError('test_fixture handoff_receiver_fingers must be true')
    if 'held_reference' in spec and spec['held_reference'] not in ('per_motion','contact_only'):
        raise ValueError('test_fixture held_reference must be per_motion or contact_only')
    if 'label' in spec and (not isinstance(spec['label'],str) or not spec['label'].strip()):raise ValueError('test_fixture label must be nonempty text')
    delta=spec.get('base_delta',{})
    if not isinstance(delta,dict) or set(delta)-{'forward','side'}:raise ValueError('test_fixture base_delta axes must be forward and side')
    for value in delta.values():
        if type(value) not in (int,float) or not math.isfinite(value) or abs(value)>1.:raise ValueError('test_fixture base_delta exceeds 1.0 m')
    if 'base_qpos' in spec:  # absolute base joint position: the reset base is randomised when no scene reset seed is allowed
        absolute=spec['base_qpos']
        if 'base_delta' in spec:raise ValueError('test_fixture takes base_delta or base_qpos, not both')
        if not isinstance(absolute,dict) or set(absolute)!={'forward','side'} or any(type(v) not in (int,float) or not math.isfinite(v) for v in absolute.values()):
            raise ValueError('test_fixture base_qpos needs finite forward and side')
    poses=spec.get('object_poses',{})
    if not isinstance(poses,dict) or len(poses)>4:raise ValueError('test_fixture object_poses allows at most 4 objects')
    for name,pose in poses.items():
        if not isinstance(name,str) or not name or not isinstance(pose,list) or len(pose)!=7 or any(type(v) not in (int,float) or not math.isfinite(v) for v in pose):
            raise ValueError('test_fixture object pose must be seven finite numbers')
        if abs(math.sqrt(sum(v*v for v in pose[3:]))-1.)>1e-6:raise ValueError('test_fixture quaternion must be normalised')
    return spec

def make_dev_config(task_id,seed,lock,layout_id=11,style_id=34,*,expected_source_root=None,budget_boundary='dev_loop',budget_tier='dev',planner_source=None,execution_settings=None,bimanual_collaboration='none',test_fixture=None,arm_motion='short'):
    if test_fixture is not None:
        if budget_boundary!='dev_loop' or budget_tier!='dev':raise ValueError('test_fixture requires dev_loop boundary and dev tier')
        validate_test_fixture(test_fixture)
    if task_id=='pick_place_counter_to_cabinet' and (budget_tier!='dev' or budget_boundary!='dev_loop'):
        raise ValueError('cabinet pick/place requires dev tier and dev_loop boundary')
    if planner_source is None and budget_tier=='dev' and budget_boundary=='dev_loop':
        planner_source=dict(kind='dev-local',source_root=str(ROOT))
    if planner_source is not None:_planner_source(planner_source,budget_tier,budget_boundary)
    settings=execution_settings
    if settings is None:
        settings=new_execution_settings(budget_tier=budget_tier,budget_boundary=budget_boundary,planner_source=planner_source)
    else:
        settings=from_config(settings.to_dict())
        if budget_tier!='dev' or budget_boundary!='dev_loop':raise ValueError('execution_settings requires dev_loop boundary and dev tier')
    # The frozen constructor seals r4 only; legacy/r3 retain their exact bytes.
    c=_make_dev_config(task_id,seed,lock,layout_id,style_id,expected_source_root=expected_source_root,
        budget_boundary=budget_boundary,budget_tier=budget_tier,execution_settings=settings,planner_source=planner_source,bimanual_collaboration=bimanual_collaboration,arm_motion=arm_motion)
    if test_fixture is not None:c['test_fixture']=copy.deepcopy(test_fixture)
    return c


def _make_dev_config(task_id,seed,lock,layout_id=11,style_id=34,*,expected_source_root=None,budget_boundary='dev_loop',budget_tier='dev',execution_settings=None,planner_source=None,bimanual_collaboration='none',arm_motion='short'):
    if bimanual_collaboration not in ('none','c1','handoff'):raise ValueError('bimanual_collaboration must be none, c1 or handoff')
    if arm_motion not in ('short','long'):raise ValueError('arm_motion must be short or long')
    if arm_motion=='long' and (budget_tier!='dev' or budget_boundary!='dev_loop'):raise ValueError('arm_motion long requires dev tier and dev_loop boundary')
    from curobo_v2.fixture_interaction import enabled,PILOT_TASKS
    fixture=enabled(execution_settings)
    if fixture and (task_id not in PILOT_TASKS or budget_tier!='dev' or budget_boundary!='dev_loop' or planner_source is None):
        raise ValueError('fixture profile requires a pilot task and dev-local dev_loop settings')
    if task_id in PILOT_TASKS and task_id not in ('open_cabinet','pick_place_counter_to_cabinet') and not fixture:
        raise ValueError('fixture pilot task requires r5-fixture-20261031')
    if task_id=='pick_place_counter_to_cabinet' and (budget_tier!='dev' or budget_boundary!='dev_loop'):
        raise ValueError('cabinet pick/place requires dev tier and dev_loop boundary')
    if task_id=='pick_place_counter_to_cabinet' and (execution_settings is None or execution_settings.profile not in ('r4-20261027','r5-fixture-20261031') or planner_source is None):
        raise ValueError('cabinet pick/place requires r4 dev-local execution settings')
    if planner_source is not None:
        _planner_source(planner_source,budget_tier,budget_boundary)
        from curobo_v2.identity import load_lock
        from curobo_v2.dev_local import is_dev_local
        if execution_settings is None:raise ValueError('planner_source requires dev-local execution_settings')
        runtime,actual=load_lock(execution_settings.planner_deployment['lock_path'],tier='dev',boundary='dev_loop')
        if not is_dev_local(runtime) or actual!=execution_settings.planner_deployment['sha256']:raise ValueError('planner_source requires dev-local planner pin')
    if budget_boundary not in ('dev_loop','formal'):raise ValueError('unknown budget boundary')
    check_tier(budget_tier)
    if budget_boundary=='formal' and budget_tier!='legacy':raise ValueError('formal boundary refuses dev budget tier')
    limits=formal_task_limits() if budget_boundary=='formal' else task_limits(budget_tier)
    t=validate_selection(task_id,seed,layout_id,style_id,fixture=fixture)
    if fixture and hasattr(execution_settings,'fixture_telemetry_hz'):
        from benchmarks.attention_harness.dev_fixture_tasks import validate
        validate(task_id,seed)
    identity=verify_lock(lock,expected_source_root=expected_source_root)
    if identity is not None and identity.get('planner_deployment_kind')=='dev-local':
        if planner_source is None:raise ValueError('dev-local lock requires planner_source')
        if execution_settings is None:raise ValueError('dev-local lock requires execution_settings')
    pin={'path':str(LOCK),'sha256':LOCK_SHA} if execution_settings is None else dict(
        path=execution_settings.planner_deployment['lock_path'],sha256=execution_settings.planner_deployment['sha256'])
    if identity is not None and identity['planner_lock']!=pin:raise ValueError('Dev identity planner lock differs from execution settings')
    c=copy.deepcopy(EXPECTED)
    c.update(schema_version=SCHEMA,task_id=t.task_id,official_env=t.official_env,task_prompt=t.task_prompt,
       seed=seed,robot=t.robot,execution_arm=t.execution_arm,controller='BASIC',
       perception_mode='vision',perception_provider='oracle',
       camera_names=['robot0_agentview_left','gripper0_right_eye_in_hand','gripper0_left_eye_in_hand'],
       camera_width=640,camera_height=480,horizon=limits['control_steps'],
       sdk_call_limit=limits['sdk_calls'],attempt_wall_seconds=limits['attempt_seconds'],whole_case_wall_seconds=1800 if budget_boundary in ('formal',) or budget_tier=='legacy' else case_wall_seconds(),
       asset_manifest_sha256=sha(ASSETS),object_set_id='robocasa365:pretrain:'+sha(ASSETS),
       base_mode='commanded_motion',runner_boundary='dev_loop',execution_controller_input='absolute',
       reset_controller_input='delta',global_random_seed=seed,gripper_command_endpoints_m=[.001,.043],
       dev_lock=lock,contact_exempt_objects=DEFAULT_CONTACT_EXEMPT_OBJECTS,held_reference_mode='fixed',
       planner_mode=DEFAULT_PLANNER_MODE,ik_candidates=DEFAULT_IK_CANDIDATES,
       ik_max_joint_jump=DEFAULT_IK_MAX_JOINT_JUMP)
    from .environment import initial_joints
    c['initial_joint_targets']=initial_joints(task_id,fixture=True) if fixture else initial_joints(task_id)
    if budget_tier=='dev':c['budget_tier']='dev'
    if execution_settings is not None:c['execution_settings']=execution_settings.to_dict()
    if bimanual_collaboration in ('c1','handoff'):c['bimanual_collaboration']=bimanual_collaboration
    if arm_motion=='long':c['arm_motion']='long'  # absent = short: every earlier config keeps its exact bytes
    if planner_source is not None:c['planner_source']=dict(planner_source)
    if fixture:
        from .fixture_contract import contract_ref,success_ref
        c.update(scene_reset_seed=seed,fixture_scene_contract=contract_ref(task_id),fixture_success_condition=success_ref(task_id))
        if hasattr(execution_settings,'fixture_telemetry_hz'):c['scene_verification']='fixture_contract_only'
    from benchmarks.attention_harness.dev_tasks import base_description_enabled,dev_sdk_seal
    if base_description_enabled(c) or bimanual_collaboration in ('c1','handoff') or arm_motion=='long':c.update(dev_sdk_seal(c))
    return c
def validate_dev_config(c,*,expected_source_root=None,budget_boundary='dev_loop'):
    if not isinstance(c,dict):raise ValueError('Dev config required')
    if c.get('embodiment')=='franka':
        if budget_boundary!='dev_loop':raise ValueError('Franka requires dev_loop boundary')
        return validate_franka_config(c,expected_source_root=expected_source_root)
    tier=c.get('budget_tier','legacy')
    if 'test_fixture' in c:
        # R5's fixture profile seals its own scene-reset seed; that is not the
        # product's reproducible-reset selection or an experiment scene contract.
        r5=c.get('execution_settings',{}).get('profile')==R5_FIXTURE_20261031.profile
        if budget_boundary!='dev_loop' or c.get('runner_boundary')!='dev_loop' or tier!='dev' or c.get('mode')=='experiment' or ('scene_reset_seed' in c and not r5) or 'scene_contract' in c or c.get('reproducible_reset'):
            raise ValueError('test_fixture requires dev_loop/dev without experiment or reproducible reset')
        validate_test_fixture(c['test_fixture'])
    source=c.get('model_source','parcc')
    if source not in ('parcc','codex') or (source=='codex' and (tier!='dev' or budget_boundary=='formal')):raise ValueError('Codex model source requires dev tier')
    if 'planner_source' in c:_planner_source(c['planner_source'],tier,budget_boundary)
    if c.get('planner_source') is not None and c.get('runner_boundary')!='dev_loop':raise ValueError('planner_source dev-local requires dev_loop boundary and dev tier')
    settings=None
    if 'execution_settings' in c:
        if budget_boundary!='dev_loop' or c.get('runner_boundary')!='dev_loop' or tier!='dev':raise ValueError('execution_settings requires dev_loop boundary and dev tier')
        if c['execution_settings'] is None:raise ValueError('execution_settings: complete execution profile block required')
        settings=from_config(c['execution_settings'])
    collaboration=c.get('bimanual_collaboration','none')
    if collaboration not in ('none','c1','handoff'):raise ValueError('bimanual_collaboration must be none, c1 or handoff')
    expected=_make_dev_config(c.get('task_id'),c.get('seed'),c.get('dev_lock'),c.get('layout_id'),c.get('style_id'),expected_source_root=expected_source_root,budget_boundary=budget_boundary,budget_tier=tier,execution_settings=settings,planner_source=c.get('planner_source'),bimanual_collaboration=collaboration,
        arm_motion='long' if c.get('arm_motion')=='long' else 'short')
    if 'arm_motion' in c and c['arm_motion']!='long':raise ValueError('arm_motion: only long is recorded')
    if 'test_fixture' in c:expected['test_fixture']=copy.deepcopy(c['test_fixture'])
    if 'bimanual_collaboration' in c:expected['bimanual_collaboration']=collaboration
    if source=='codex':expected['model_source']='codex'
    if 'dev_mode' in c:
        if c['dev_mode']!='agent' or tier!='dev' or budget_boundary!='dev_loop' or c.get('runner_boundary')!='dev_loop':
            raise ValueError('agent requires dev tier and dev_loop boundary')
        expected['dev_mode']='agent'
    if 'agent_policy_version' in c:
        if c.get('dev_mode')!='agent' or c['agent_policy_version'] not in ('agent-policy-v1','agent-policy-v2'):
            raise ValueError('agent policy version requires agent dev config')
        expected['agent_policy_version']=c['agent_policy_version']
    if 'dev_context_profile' in c:
        if c.get('dev_mode')!='agent' or c.get('agent_policy_version')!='agent-policy-v2':
            raise ValueError('context profile requires agent policy v2 dev config')
        from benchmarks.attention_harness.dev_agent_config import context_profile
        expected['dev_context_profile']=context_profile(c)
    if 'dev_version_history' in c:
        if type(c['dev_version_history']) is not bool or tier!='dev' or budget_boundary!='dev_loop':
            raise ValueError('version history requires dev tier and dev_loop boundary')
        expected['dev_version_history']=c['dev_version_history']
    if c.get('contact_exempt_objects') not in ('none','movable_objects'):
        raise ValueError('contact_exempt_objects must be none or movable_objects')
    expected['contact_exempt_objects']=c['contact_exempt_objects']
    present=[key in c for key in PLANNER_CONFIG_KEYS]
    if any(present) and not all(present):
        raise ValueError('planner_mode, ik_candidates and ik_max_joint_jump must be present together')
    if all(present):
        if c['planner_mode'] not in ('plan','ik_path'):
            raise ValueError('planner_mode must be plan or ik_path')
        if type(c['ik_candidates']) is not int or not 1<=c['ik_candidates']<=32:
            raise ValueError('ik_candidates must be an integer in 1..32')
        jump=c['ik_max_joint_jump']
        if type(jump) not in (int,float) or not 0<jump<=MAX_DIAGNOSTIC_JOINT_JUMP or not math.isfinite(jump):
            raise ValueError('ik_max_joint_jump must be finite and in (0, 2.0]')
        expected.update({key:c[key] for key in PLANNER_CONFIG_KEYS})
    else:
        for key in PLANNER_CONFIG_KEYS:expected.pop(key)
    if c.get('held_reference_mode') not in ('fixed','settled'):
        raise ValueError('held_reference_mode must be fixed or settled')
    expected['held_reference_mode']=c['held_reference_mode']
    seconds=c.get('attempt_wall_seconds')
    limits=formal_task_limits() if budget_boundary=='formal' else task_limits(tier)
    if type(seconds) is not int or not 1<=seconds<=limits['attempt_seconds']:raise ValueError('SDK attempt wall exceeded')
    expected['attempt_wall_seconds']=seconds
    if 'scene_reset_seed' in c:
        if type(c['scene_reset_seed']) is not int or c['scene_reset_seed']!=c['seed']:raise ValueError('scene reset seed mismatch')
        expected['scene_reset_seed']=c['scene_reset_seed']
    if 'scene_contract' in c:
        from .scene_contract import validate
        from .scene_contract import load_contract,seed_entry,SCHEMA_V2
        ref=c['scene_contract'];contract=load_contract(ref)
        if contract['schema']==SCHEMA_V2:seed_entry(contract,c['task_id'],c['seed'])
        else:validate(ref,c['task_id'],contract['tasks'][c['task_id']]['state'])
        if 'scene_reset_seed' not in c:raise ValueError('scene contract requires reproducible reset')
        expected['scene_contract']=ref
    provider_roles={}
    if 'agent_provider' in c:
        if c.get('dev_mode')!='agent':raise ValueError('agent_options_require_agent_mode')
        from benchmarks.attention_harness.dev_agent_config import provider_roles as normalize_roles
        expected['agent_provider']=normalize_roles(c['agent_provider'])
        provider_roles=expected['agent_provider']['roles']
    if 'eval_agent' in c:
        review=c['eval_agent']
        from benchmarks.attention_harness.eval_agent import normalize as normalize_eval
        expected['eval_agent']=dict(review) if source=='parcc' and isinstance(review,dict) and set(review)=={'enabled','model'} and type(review['enabled']) is bool and review['model']=='parcc/Qwen' else normalize_eval(review,source,agent=c.get('dev_mode')=='agent',provider_role=provider_roles.get('eval'))
    if 'human_proxy' in c:
        from benchmarks.attention_harness.human_proxy import normalize
        expected['human_proxy']=normalize(c['human_proxy'])
    if 'advisor_proxy' in c:
        from benchmarks.attention_harness.dev_advisor_proxy import normalize
        expected['advisor_proxy']=normalize(c['advisor_proxy'],source,agent=c.get('dev_mode')=='agent',provider_role=provider_roles.get('advisor'))
    if 'eval_agent' in expected and 'advisor_proxy' in expected:
        from benchmarks.attention_harness.dev_configuration import independent_eval_advisor
        independent_eval_advisor(expected['eval_agent'],expected['advisor_proxy'])
    if 'origin_dev_lock' in c:
        from openarm365_dev_v2.source_policy import drift_record,dev_tier
        if not dev_tier(c) or budget_boundary!='dev_loop':raise ValueError('origin lock requires dev tier')
        original=c['origin_dev_lock']
        if sha(original['path'])!=original['sha256']:raise ValueError('origin identity lock changed')
        drift_record(c,json.loads(Path(original['path']).read_bytes()),json.loads(Path(c['dev_lock']['path']).read_bytes()),original['sha256'],c['dev_lock']['sha256'])
        expected['origin_dev_lock']=original
    if 'sdk_docs_revision' in c:
        from benchmarks.attention_harness.dev_tasks import sdk_docs_revised
        if c.get('dev_mode')!='agent' or type(c['sdk_docs_revision']) is not str or not sdk_docs_revised(c):
            raise ValueError('sdk_docs_revision requires an agent dev config')
        expected['sdk_docs_revision']=c['sdk_docs_revision']
    if 'dev_capabilities' in c:
        from benchmarks.attention_harness.dev_capability_switches import validate as capabilities
        if 'sdk_docs_revision' not in c:raise ValueError('dev_capabilities requires sdk_docs_revision')
        expected['dev_capabilities']=capabilities(c['dev_capabilities'],'openarm')
    from benchmarks.attention_harness.dev_tasks import SDK_SEAL_KEYS,verify_dev_sdk_seal,dev_sdk_seal
    verify_dev_sdk_seal(c)
    if any(k in c for k in SDK_SEAL_KEYS):expected.update(dev_sdk_seal(c))
    if c!=expected or any(type(c[k]) is not type(v) for k,v in expected.items()):raise ValueError('Dev configuration mismatch')
    return c


FRANKA_SCHEMA='attentionbench.franka365-dev-config.v1'

def _verify_franka_planner(planner,pin):
    from curobo_v2.identity import load_lock,verify_files
    from curobo_v2.robot_assets import FRANKA_CONFIG
    if not isinstance(planner,dict) or set(planner)!={'lock_path','robot_config'}:
        raise ValueError('Franka planner requires lock_path and robot_config')
    if pin!={'path':planner['lock_path'],'sha256':sha(planner['lock_path'])}:
        raise ValueError('Franka planner pin mismatch')
    runtime,digest=load_lock(planner['lock_path'],tier='dev',boundary='dev_loop')
    verify_files(runtime)
    if digest!=pin['sha256'] or Path(planner['robot_config'])!=Path(runtime['project_root'])/FRANKA_CONFIG:
        raise ValueError('Franka planner asset identity mismatch')
    # Planner admission verifies the full robot asset closure, including URDF and meshes.
    return planner


def make_franka_config(task_id,seed,lock,*,scene_ref,scene_index=0,base_seed=None,planner=None,
                       expected_source_root=None,attempt_wall_seconds=None,arm_motion='long'):
    from benchmarks.attention_harness.franka365.registry import get_task as registry_task
    from benchmarks.attention_harness.franka365.scene_files import read_scene
    from benchmarks.attention_harness.dev_tasks import dev_sdk_seal
    if arm_motion not in ('short','long'):raise ValueError('arm_motion must be short or long')
    task=registry_task(task_id)
    validate_selection(task_id,seed,embodiment='franka')
    if base_seed is None:base_seed=seed
    if type(base_seed) is not int or seed!=base_seed:raise ValueError('Franka seed must equal scene base seed')
    if type(scene_index) is not int or scene_index not in (0,1,2):raise ValueError('Franka scene index must be 0, 1 or 2')
    identity=verify_lock(lock,expected_source_root=expected_source_root)
    if identity.get('embodiment')!='franka':raise ValueError('Franka identity lock required')
    planner=copy.deepcopy(identity['planner'] if planner is None else planner)
    if planner!=identity['planner']:raise ValueError('Franka planner differs from identity lock')
    scene=read_scene(scene_ref,task_env=task.env_name,base_seed=base_seed,scene_index=scene_index)
    limits=task_limits('dev')
    seconds=limits['attempt_seconds'] if attempt_wall_seconds is None else attempt_wall_seconds
    if type(seconds) is not int or not 1<=seconds<=limits['attempt_seconds']:raise ValueError('SDK attempt wall exceeded')
    c=dict(schema_version=FRANKA_SCHEMA,suite='robocasa365',embodiment='franka',task_id=task.id,
           official_env=task.env_name,task_prompt=scene['instruction'],seed=seed,base_seed=base_seed,
           scene_index=scene_index,scene_ref=copy.deepcopy(scene_ref),robot='PandaOmron',execution_arm='single',
           budget_tier='dev',runner_boundary='dev_loop',dev_mode='agent',horizon=task.horizon,
           sdk_call_limit=limits['sdk_calls'],attempt_wall_seconds=seconds,control_freq=20,
           controller='cuRobo',arm_motion=arm_motion,dev_lock=copy.deepcopy(lock),planner=planner,
           planner_lock_sha256=identity['planner_lock']['sha256'])
    c.update(dev_sdk_seal(c))
    return c


def validate_franka_config(c,*,expected_source_root=None):
    if not isinstance(c,dict) or c.get('embodiment')!='franka':raise ValueError('Franka config required')
    expected=make_franka_config(c.get('task_id'),c.get('seed'),c.get('dev_lock'),
        scene_ref=c.get('scene_ref'),scene_index=c.get('scene_index'),base_seed=c.get('base_seed'),
        planner=c.get('planner'),expected_source_root=expected_source_root,
        attempt_wall_seconds=c.get('attempt_wall_seconds'),arm_motion=c.get('arm_motion','short'))
    if 'arm_motion' not in c:expected.pop('arm_motion')  # Frozen pre-long runs keep their exact schema.
    if 'model_source' in c:
        if c['model_source']!='codex':raise ValueError('Franka agent requires Codex model source')
        expected['model_source']='codex'
    if 'agent_policy_version' in c:
        if c['agent_policy_version']!='agent-policy-v2':raise ValueError('Franka requires agent policy v2')
        expected['agent_policy_version']='agent-policy-v2'
    if 'dev_context_profile' in c:
        from benchmarks.attention_harness.dev_agent_config import context_profile
        expected['dev_context_profile']=context_profile(c)
    if 'dev_version_history' in c:
        if type(c['dev_version_history']) is not bool:raise ValueError('invalid version history gate')
        expected['dev_version_history']=c['dev_version_history']
    roles={}
    if 'agent_provider' in c:
        from benchmarks.attention_harness.dev_agent_config import provider_roles
        expected['agent_provider']=provider_roles(c['agent_provider']);roles=expected['agent_provider']['roles']
    if 'eval_agent' in c:
        from benchmarks.attention_harness.eval_agent import normalize
        expected['eval_agent']=normalize(c['eval_agent'],'codex',agent=True,provider_role=roles.get('eval'))
    if 'advisor_proxy' in c:
        from benchmarks.attention_harness.dev_advisor_proxy import normalize
        expected['advisor_proxy']=normalize(c['advisor_proxy'],'codex',agent=True,provider_role=roles.get('advisor'))
    if 'eval_agent' in expected and 'advisor_proxy' in expected:
        from benchmarks.attention_harness.dev_configuration import independent_eval_advisor
        independent_eval_advisor(expected['eval_agent'],expected['advisor_proxy'])
    if 'dev_capabilities' in c:
        # 11-25 (owner): switchable Group B capabilities; they change sdk.md, so the seal is recomputed below.
        from benchmarks.attention_harness.dev_capability_switches import validate as capabilities
        if 'sdk_docs_revision' not in c:raise ValueError('dev_capabilities requires sdk_docs_revision')
        expected['dev_capabilities']=capabilities(c['dev_capabilities'],'franka')
    if 'sdk_docs_revision' in c:
        # 11-25: new runs carry the revised sdk.md text; the seal covers it (dev_sdk_prompt reads the key).
        from benchmarks.attention_harness.dev_tasks import sdk_docs_revised,dev_sdk_seal as reseal
        if type(c['sdk_docs_revision']) is not str or not sdk_docs_revised(c):raise ValueError('unknown sdk_docs_revision')
        expected['sdk_docs_revision']=c['sdk_docs_revision'];expected.update(reseal(expected))
    if c!=expected or any(type(c[k]) is not type(v) for k,v in expected.items()):
        raise ValueError('Franka configuration mismatch')
    return c
