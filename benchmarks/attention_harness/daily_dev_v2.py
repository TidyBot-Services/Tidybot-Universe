"""Daily UI bridge. Dedicated ledgers and immutable configurations, no formal admission."""
import argparse,hashlib,json,os,re,sqlite3,subprocess,sys,threading,time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from .frame_cleanup import was_cleaned, CleanedFrame, CLEANED
from .execution_profile import config_metadata
from .dev_ledger import DevV2Store,RESOURCES,encoded
from .core.dev_store import DevConflict,DevBudgetExhausted
from . import dev_experiment as experiments
from .dev_loop import immutable,sha,owner_alive,process_identity
from .dev_tasks import TASKS
from .dev_help import POLICY_IDS
from openarm365_dev_v2.dev_config import ROOT
from openarm365_dev_v2.diag_budget import DEV_TIER_BUDGET_SCALE,task_limits

# Five versions and five requests fit the visible defaults. The SDK and execution
# ceilings come from the same Dev tier task limits used by the worker.
DEFAULT_CELL=dict(dev_calls=5,advisor_calls=5,eval_calls=5,provider_tokens=1000000,input_tokens=850000,output_tokens=150000,executions=5,sdk_calls=5*task_limits()['sdk_calls'],control_steps=5*task_limits()['control_steps'],help_credits=5,help_count=5,help_wait_seconds=5*120+5*300,hint_human_seconds=7200,model_seconds=1800,execution_seconds=5*(task_limits()['attempt_seconds']+60*DEV_TIER_BUDGET_SCALE))

_COMPAT_JSON=OrderedDict()
_COMPAT_GUARD=threading.Lock()
_COMPAT_BYTES=0
_COMPAT_MAX_ENTRIES=2048
_COMPAT_MAX_BYTES=128*1024*1024


def _terminal_compat(store,cell,name,*,wire_json=False):
    """Disposable JSON responses at the terminal projection's existing trust level."""
    from .dev_agent_view import artifact,terminal_signature
    signature=terminal_signature(store,cell,'/api/dev-v2')
    key=(signature,name,wire_json)
    with _COMPAT_GUARD:
        hit=_COMPAT_JSON.get(key)
        if hit is not None:_COMPAT_JSON.move_to_end(key)
    if hit is not None:
        raw,kind,_=hit
        return (raw if wire_json else json.loads(raw)),kind
    # 11-28 (owner: "从根本解决"): a finished run's first-screen files are kept on disk too, under the same terminal
    # signature as its /view (run files + code digest), so a restart or a deploy (which warms them, perf_check
    # --prepare-cache) does not rebuild each file from 20-33 run files. Before, a 13-version run's first screen took
    # 3.0-4.4 s cold and blocked deploys again and again (11-26, 11-27 x3, 11-28).
    from .view_cache import load as disk_load,save as disk_save
    disk_key=['terminal-compat',signature,name,wire_json]  # wire bytes and the structured value are kept apart, as in memory
    saved=disk_load(store,disk_key,namespace=COMPAT_DISK)
    if isinstance(saved,dict) and isinstance(saved.get('raw'),str) and isinstance(saved.get('kind'),str):
        raw=saved['raw'].encode();kind=saved['kind']
        _remember(key,raw,kind)
        return (raw if wire_json else json.loads(raw)),kind
    # Exceptions propagate and never enter the cache. No artifact builder or
    # recording verification is skipped on a miss.
    value,kind=artifact(cell,name,wire_json=wire_json)
    raw=value if wire_json else json.dumps(value,ensure_ascii=False).encode()
    if terminal_signature(store,cell,'/api/dev-v2')==signature:
        _remember(key,raw,kind)
        disk_save(store,disk_key,dict(raw=raw.decode(),kind=kind),namespace=COMPAT_DISK,
                  max_entries=COMPAT_DISK_ENTRIES,max_bytes=COMPAT_DISK_BYTES)
    return value,kind


COMPAT_DISK='terminal-compat'
RUN_LIST_DISK='run-list-rows'
RUN_LIST_DISK_ENTRIES=20000
RUN_LIST_DISK_BYTES=512*1024**2
COMPAT_DISK_ENTRIES=30000
COMPAT_DISK_BYTES=3*1024**3  # ~5-10 MB per finished cell's first screen; qifei live had ~110 finished runs on 11-28


def _remember(key,raw,kind):
    global _COMPAT_BYTES
    size=len(raw)+len(json.dumps(key,ensure_ascii=False).encode())
    if size<=_COMPAT_MAX_BYTES:
        with _COMPAT_GUARD:
            previous=_COMPAT_JSON.pop(key,None)
            if previous is not None:_COMPAT_BYTES-=previous[2]
            _COMPAT_JSON[key]=(raw,kind,size);_COMPAT_BYTES+=size
            while len(_COMPAT_JSON)>_COMPAT_MAX_ENTRIES or _COMPAT_BYTES>_COMPAT_MAX_BYTES:
                _,old=_COMPAT_JSON.popitem(last=False);_COMPAT_BYTES-=old[2]


def bind_daily_advisor(selection,previous_selection):
    """Freeze visual Advisor for new daily runs; preserve old daily manifests."""
    if selection.get('mode','experiment')!='experiment':
        return selection
    if Path(previous_selection).is_file() and 'advisor_proxy' not in json.loads(Path(previous_selection).read_bytes()):
        return selection
    from .dev_advisor_proxy import default_config
    return {**selection,'advisor_proxy':selection.get('advisor_proxy',default_config(True,selection.get('model_source','parcc')))}

def bind_daily_codex(selection):
    """Translate the daily dialog's legacy budget envelope to a modern Dev run."""
    if selection.get('model_source')!='codex' or 'configuration' not in selection:return selection
    if selection.get('budget_tier')!='dev':raise ValueError('Codex model source requires dev tier')
    legacy=selection['configuration']
    from openarm365_dev_v2.scene_contract import registered_contract_ref
    converted={k:v for k,v in selection.items() if k not in ('configuration','human_wait_seconds')}
    converted.update(goal_key=legacy['goal_id'],goal_limits=legacy['experiment_budget'],
        wall_limit=legacy['wall_seconds'],cell_budget=legacy['cell_budget'],
        target_depth=legacy['max_iterations'],target_valid_executions=legacy['max_iterations'],
        max_versions=legacy['max_iterations'],coverage='budget_limited',
        **({} if selection.get('rules_profile')=='r5-fixture-20261031' or selection.get('embodiment')=='franka' else dict(reproducible_reset=True,scene_contract=registered_contract_ref())))
    return converted

def bind_daily_run_notes(selection, previous_selection):
    """New dev selections opt in; an existing selection keeps its frozen value."""
    if selection.get('embodiment')=='franka':return selection
    if Path(previous_selection).is_file():
        old=json.loads(Path(previous_selection).read_bytes())
        bound={k:v for k,v in selection.items() if k not in ('run_notes','memory_family')}
        if 'run_notes' in old:bound['run_notes']=old['run_notes']
        if 'memory_family' in old:bound['memory_family']=old['memory_family']
        return bound
    if selection.get('budget_tier','dev')=='dev':
        from .memory_layers import FAMILY_DEFAULT
        bound={k:v for k,v in selection.items() if k!='memory_family'}
        bound['run_notes']=selection.get('run_notes',True)
        if selection.get('memory_family',FAMILY_DEFAULT) is True:
            bound['memory_family']=True
        return bound
    return selection

def bind_daily_memory(selection, memory, previous_selection=None):
    """Bind the server's Memory authority for every policy (plan 0d, second revision).

    New runs get ``memory_authority``; Memory is no longer a planner
    feature, so approval/wait/background stay whatever the selection asked for.
    A selection that already exists keeps exactly the binding it was created with.
    """
    if selection.get('embodiment')=='franka':return selection
    from .dev_planner import configuration as planner_configuration
    if previous_selection is not None and Path(previous_selection).is_file():
        old=json.loads(Path(previous_selection).read_bytes())
        if old.get('planner_features',{}).get('memory'):
            return _bind_planner_memory(selection,memory)
        if 'memory_authority' not in old:
            return selection
    if (selection.get('planner_features',{}).get('memory') or selection.get('memory_authority')) and memory is None:
        raise ValueError('daily Memory authority is not configured')
    if memory is None:
        return selection
    features=selection.get('planner_features')
    if selection.get('memory_authority') not in (None,memory) or (features and features.get('memory') not in (None,memory)):
        raise ValueError('daily Memory authority differs from server configuration')
    bound={**selection,'memory_authority':memory}
    if features is not None:
        features={k:v for k,v in features.items() if k!='memory'}
        if features:bound['planner_features']=planner_configuration(features)
        else:bound.pop('planner_features')
    return _modern(bound)

def _bind_planner_memory(selection, memory):
    """Pre-split behaviour for daily selections created with planner Memory."""
    from .dev_planner import POLICY, configuration as planner_configuration
    if selection.get('planner_features',{}).get('memory') and memory is None:
        raise ValueError('daily Memory authority is not configured')
    if memory is None or selection.get('mode','experiment')!='experiment' or selection.get('policies')!=[POLICY]:
        return selection
    features=selection.get('planner_features')
    if features and features.get('memory') not in (None,memory):
        raise ValueError('daily Memory authority differs from server configuration')
    if features is None:
        features={'memory':memory}
    else:
        features={**features,'memory':memory}
    planner_configuration(features)
    return _modern({**selection,'planner_features':features})

def _modern(selection):
    legacy=selection.get('configuration')
    if legacy is None:
        return selection
    from openarm365_dev_v2.scene_contract import registered_contract_ref
    converted={k:v for k,v in selection.items() if k!='configuration'}
    # The daily UI's finite legacy limits stay byte-for-byte as supplied. Its
    # defaults are below v3 worst-case hint-human time, so v3's existing
    # budget_limited coverage enforces those limits without granting more.
    converted.update(goal_key=legacy['goal_id'],goal_limits=legacy['experiment_budget'],
        wall_limit=legacy['wall_seconds'],cell_budget=legacy['cell_budget'],
        target_depth=legacy['max_iterations'],target_valid_executions=legacy['max_iterations'],
        max_versions=legacy['max_iterations'],coverage='budget_limited',
        **({} if selection.get('rules_profile')=='r5-fixture-20261031' or selection.get('embodiment')=='franka' else dict(reproducible_reset=True,scene_contract=registered_contract_ref())))
    converted.pop('human_wait_seconds',None)
    return converted

def registered_scene_seeds():
    from openarm365_dev_v2.scene_contract import registered_contract_ref,load_contract
    contract=load_contract(registered_contract_ref())
    # Only advertise seeds covered for every selectable task. A future contract
    # with partial coverage therefore stays conservative in this shared list.
    covered=[{int(seed) for seed in entry['seeds']} for entry in contract['tasks'].values()]
    return sorted(set.intersection(*covered)) if covered else []

class DailyDevV2:
    def __init__(self,root,profiles,authorization=None,*,per_run_budget=False,memory=None,read_only=False,sim_lock=None,run_slots=None,sim_slots=None,sim_per_run=None):
        # Remote time-share (sim_lock set): up to run_slots Agent runs open at once, each execution waiting its turn for the
        # host's simulator slots (sim_timeshare). Without it, the local behaviour: one run at a time, with its time limit.
        if sim_lock is not None and (not per_run_budget or memory is not None or type(run_slots) is not int or run_slots<1):
            raise ValueError('time-share needs per-run budgets, no Memory and a positive run_slots')
        if sim_lock is None and (sim_slots is not None or sim_per_run is not None):raise ValueError('sim slots require sim-lock')
        self.sim_slots=5 if sim_slots is None else sim_slots;self.sim_per_run=2 if sim_per_run is None else sim_per_run
        if type(self.sim_slots) is not int or type(self.sim_per_run) is not int or not 1 <= self.sim_per_run <= self.sim_slots <= 16:raise ValueError('invalid_sim_slots')
        self.sim_lock=None if sim_lock is None else str(Path(sim_lock).resolve());self.run_slots=run_slots
        if memory is not None:
            from .dev_planner import configuration as planner_configuration
            planner_configuration({'memory':memory,'human_wait_seconds':0,'background_seconds':0,'approval_rule':'none'})
        self.root=Path(root).resolve()
        if not read_only:self.root.mkdir(parents=True,exist_ok=True)
        from .run_paths import register_runs_root;register_runs_root(self.root)
        self.profiles=profiles;self.authorization=authorization;self.per_run_budget=per_run_budget;self.memory=memory;self.mutex=threading.Lock();self.workers={}
        # read_only: another harness owns these runs (staging over the live site); its workers are not ours to recover.
        if not read_only:self.recover()
    def options(self):
        from .dev_agent_policies import policy_options
        from .dev_fixture_tasks import options as fixture_options
        fixtures=fixture_options()
        from .franka365.registry import options as franka_options
        return {'franka':franka_options(),'fixture_tasks':fixtures,'agent_policies':policy_options(),'enabled':True,'budget_tier':'dev','policies':list(POLICY_IDS),'tasks':[t.public() for t in TASKS.values()],
                'default_cell_budget':DEFAULT_CELL,'default_max_iterations':5,'registered_scene_seeds':registered_scene_seeds(),'formal_eligible':False,'continue_from_attempt':True,
                'authorization':{'mode':'per_run_budget','deadline_epoch':None} if self.per_run_budget else self.authorization,'matrix':self.matrix(),
                **({'memory':{k:self.memory[k] for k in ('store_id','namespace','url_sha256')}} if self.memory is not None else {}),
                'profiles':[dict(id='dev-v2-'+t.task_id,suite='robocasa365',task_id=t.task_id,seed=101,robot='OpenArm365',execution_arm='both',channel='dev_v2',enabled=True,execution_target='robocasa365_sim',attempt_wall_seconds=task_limits()['attempt_seconds'],sdk_call_limit=task_limits()['sdk_calls'],control_step_limit=task_limits()['control_steps'],startup_cleanup_seconds=60*DEV_TIER_BUDGET_SCALE,wall_seconds=21600,layout_id=11,style_id=34,base_mode='stationary') for t in TASKS.values()]+[dict(id='dev-v2-r5-'+t['task_id'],suite='robocasa365',task_id=t['task_id'],seed=t['seeds'][0],robot='OpenArm365',execution_arm='both',channel='dev_v2',enabled=True,execution_target='robocasa365_sim',attempt_wall_seconds=task_limits()['attempt_seconds'],sdk_call_limit=task_limits()['sdk_calls'],control_step_limit=task_limits()['control_steps'],startup_cleanup_seconds=60*DEV_TIER_BUDGET_SCALE,wall_seconds=21600,layout_id=11,style_id=34,base_mode='commanded_motion',**{k:t[k] for k in ('rules_profile','rules_label','family','family_label','held_out','seeds','seed_options')}) for t in fixtures]}
    def matrix(self):
        rows=[]
        for p in self.profiles:
            robot=p.get('robot',{});task=p['task'];suite=p['suite']
            rows.append(dict(entry=p['id'],suite=suite,task=task,robot=robot.get('model','not declared in catalog'),arm=robot.get('execution_arm','single'),dev_v2_supported=False,reason='Existing frozen entry is preserved. New Dev v2 requires the registered RoboCasa365 task, OpenArm365 and both arms; use its dedicated selection.'))
        for t in TASKS.values():rows.append(dict(entry='dev-v2-'+t.task_id,suite='robocasa365',task=t.task_id,robot=t.robot,arm=t.execution_arm,dev_v2_supported=True,reason='Registered public SDK contract and authenticated cuRobo V2 native owner.'))
        from .franka365.registry import options as franka_options
        rows.append(dict(entry='dev-v2-franka',suite='robocasa365',task='target50',robot='PandaOmron',arm='single',
                         dev_v2_supported=True,reason='Official pretrain scenes; three scenes per submission.',franka=franka_options()))
        return rows
    def paths(self,eid):
        if not re.fullmatch(r'devexp-[a-f0-9]{24}',eid):raise ValueError('invalid experiment ID')
        return self.root/eid,self.root/eid/'ledger.sqlite3',self.root/eid/'authorization.json'
    def store(self,eid,*,read_only=False):
        directory,path,budget=self.paths(eid)
        if not path.is_file() or not budget.is_file():raise FileNotFoundError('unknown daily experiment')
        return DevV2Store.open_readonly(path) if read_only else DevV2Store(path)
    def list(self):
        rows=[]
        for path in sorted(self.root.glob('devexp-*/ledger.sqlite3')):rows.extend(self._ledger_rows(path))
        return rows
    def _ledger_rows(self,path):
        """11-28 (owner: "从根本解决"): a finished run's rows are read from disk instead of re-reading its ledger, manifest and
        every turn's usage (2354 whole-file reads, 1.1 s cold for ~110 runs on 11-28, growing with every run). The key is the
        ledger and its WAL as they are on disk plus the code digest: any ledger write or code change rebuilds the rows."""
        from types import SimpleNamespace
        from .view_cache import code_digest,load as disk_load,save as disk_save
        from .dev_agent_view import TERMINAL
        def stamp(f):
            try:st=f.stat();return [st.st_size,st.st_mtime_ns]
            except FileNotFoundError:return None
        holder=SimpleNamespace(path=path)
        key=['run-list-rows',str(path.resolve()),stamp(path),stamp(Path(str(path)+'-wal')),code_digest()]
        saved=disk_load(holder,key,namespace=RUN_LIST_DISK)
        if isinstance(saved,dict) and isinstance(saved.get('rows'),list):return saved['rows']
        rows=[];final=True
        for e in experiments.list_experiments(DevV2Store.open_readonly(path)):
            snap=experiments.snapshot(DevV2Store.open_readonly(path),e['experiment_id'])
            final=final and bool(snap.get('cells')) and all(c.get('state') in TERMINAL for c in snap['cells'])
            rows.extend(self.sessions(snap))
        # Only finished runs: a running run's rows also carry its live wait and robot state, which change without a ledger write.
        if final and rows and key[2]==stamp(path) and key[3]==stamp(Path(str(path)+'-wal')):
            disk_save(holder,key,dict(rows=rows),namespace=RUN_LIST_DISK,max_entries=RUN_LIST_DISK_ENTRIES,max_bytes=RUN_LIST_DISK_BYTES)
        return rows
    def sessions(self,e):
        if e.get('validation_experiment'):return []
        config=json.loads(Path(e['manifest']['uri']).read_bytes())
        rows=[dict(c,**config_metadata(config['configs'][f"{c['task_id']}:{c['seed']}"]),channel='dev_v2',session_id='v2-'+c['key'],created_at=e['created_at'],locked={'config':dict(config['configs'][f"{c['task_id']}:{c['seed']}"],suite='robocasa365')},model=config['model']['model'],experiment_state=e['state'],manifest=e['manifest'],name_suffix=e['selection'].get('name_suffix','')) for c in e['cells']]
        if config.get('fork'):
            for row in rows:row['fork']={k:config['fork'][k] for k in ('experiment_id','cell','version','carry')}
        if config.get('dev_mode')=='agent':
            from .dev_agent_human_reply import pending
            from .dev_agent_view import clean
            versions_limit=(config.get('agent_budget') or {}).get('formal_versions')
            for row in rows:
                # The run's own version limit, known before its ledger starts (11-11: cards fell back to 10).
                if type(versions_limit) is int:row['agent_versions_limit']=versions_limit
                # The list is all the shared lobby reads, so it has to say when a run is waiting for a person.
                # 11-23: token use by kind (Dev session split; Eval/Advisor calls total) for the Analysis page.
                if row.get('artifact_dir'):
                    from .run_usage import token_usage
                    usage=token_usage(Path(row['artifact_dir'])/'agent/private')
                    if usage:
                        row['token_usage']=usage
                        # 11-29 (owner, paper III-B): Dev + Eval (C_DE) and the Advisor (C_adv) in dollars, apart.
                        from .run_usage import cost_split
                        row['cost_split']=cost_split(usage,(((row.get('locked') or {}).get('config') or {}).get('agent_provider') or {}).get('roles'),row.get('model'))
                wait=pending(Path(row['artifact_dir'])/'agent/private',cell=row['key']) if row.get('state')=='running' and row.get('artifact_dir') else None
                if wait:row['human_wait']=wait
                if getattr(self,'sim_lock',None) and row.get('state')=='running' and row.get('artifact_dir'):
                    # Remote time-share: whether this run is on the robot or waiting for it, for the lobby.
                    from .sim_timeshare import read_state
                    robot=read_state(Path(row['artifact_dir'])/'agent/private')
                    if robot:row['robot']=robot
            return clean(rows)
        return rows
    def create(self,body,*,keys=None):
        from .dev_disk import require_start
        require_start(self.root)
        if not isinstance(body,dict) or set(body)!={'selection','start'} or type(body['start']) is not bool:raise ValueError('explicit selection and start required')
        selection=body['selection']
        if not isinstance(selection,dict):raise ValueError('bounded explicit experiment selection required')
        if 'test_fixture' in selection or isinstance(selection.get('config'),dict) and 'test_fixture' in selection['config']:
            raise ValueError('product run creation rejects test_fixture')
        if not selection.get('planner_features'):
            selection={k:v for k,v in selection.items() if k!='human_wait_seconds'}
        experiments.validate_selection_fields(selection)
        from .franka365.selection import normalize as normalize_embodiment
        selection=normalize_embodiment(selection)
        franka=selection.get('embodiment')=='franka'
        from .dev_fixture_tasks import prepare_selection,PROFILE
        selection=selection if franka else prepare_selection(selection)
        fixture=selection.get('rules_profile')==PROFILE
        if selection.get('dev_mode')=='agent':
            from .dev_agent_config import normalize,eval_follows_dev
            selection=eval_follows_dev(selection)  # 11-29 (owner, paper III): a new run's Eval is Dev's model
            # Refuse legacy/formal/matrices before any conversion or writes. A new run with no version is v2 in
            # experiments.create; check it as that, or New run's default help ('You first, then AI') is refused as v1 (11-22).
            normalize(dict(selection,agent_policy_version=selection.get('agent_policy_version','agent-policy-v2')))
        if selection.get('mode')=='experiment' and not fixture and not franka:
            # Reject uncovered seeds before creating ledger files. New legacy
            # experiment manifests bind this reference to each config in create().
            from openarm365_dev_v2.scene_contract import registered_contract_ref,load_contract,seed_entry
            contract=load_contract(registered_contract_ref())
            for task in selection.get('tasks',[]):
                for seed in selection.get('seeds',[]):seed_entry(contract,task,seed)
        key=selection.get('request_key','')
        if not re.fullmatch(r'[A-Za-z0-9_.-]{8,100}',key):raise ValueError('stable request key required')
        eid='devexp-'+hashlib.sha256(key.encode()).hexdigest()[:24];directory,path,budget=self.paths(eid)
        if 'fork' in selection:
            # Continue from an attempt: refuse in plain words here, then freeze the source attempt for creation.
            from . import dev_fork
            request=dev_fork.request_fields(selection['fork'])
            if selection.get('mode')!='interactive':raise ValueError('A run that continues an attempt is interactive (excluded from comparison)')
            if request['experiment_id']==eid:raise ValueError('A run cannot continue itself')
            shown=dev_fork.preview(self.root,request['experiment_id'],request['cell'],request['version'],request['carry'])
            if franka != (shown.get('embodiment')=='franka'):raise ValueError('A continued run keeps the source embodiment')
            if shown['blocked']:raise ValueError(' '.join(r['title'] for r in shown['checks'] if r['level']=='block'))
            if selection.get('tasks')!=[shown['task_id']] or selection.get('seeds')!=[shown['seed']]:raise ValueError('A continued run keeps the source task and seed')
            selection={**selection,'fork':dev_fork.materialize(self.root,directory,request)}
            if franka:
                from .franka365.fork import selection as fork_selection
                selection=fork_selection(selection,dev_fork.load(selection['fork']))
        if selection.get('dev_mode')=='agent':
            from openarm365_dev_v2.scene_contract import registered_contract_ref
            selection={**selection,'model_source':'codex',
                       **({} if fixture or franka else dict(reproducible_reset=True,scene_contract=registered_contract_ref()))}
            selection=bind_daily_advisor(selection,directory/'selection.json')
            # D7: agent runs bind the server's Memory authority and run notes like one-call.
            selection=bind_daily_run_notes(selection,directory/'selection.json')
            selection=bind_daily_memory(selection,self.memory,directory/'selection.json')
        else:
            selection=bind_daily_run_notes(selection,directory/'selection.json')
            selection=bind_daily_advisor(selection,directory/'selection.json')
            selection=bind_daily_memory(selection,self.memory,directory/'selection.json')
            selection=bind_daily_codex(selection)
        experiments.validate_selection_fields(selection)
        configuration=selection.get('configuration')
        goal_key=configuration['goal_id'] if configuration is not None else selection.get('goal_key')
        if not goal_key:raise ValueError('daily experiment requires a bounded goal configuration')
        with self.mutex:
            # Same goal cannot silently reset consumption in another ledger.
            for old in self.root.glob('devexp-*/authorization.json'):
                row=json.loads(old.read_bytes())
                previous=row.get('configuration') or row.get('goal_key')
                previous_key=previous['goal_id'] if isinstance(previous,dict) else previous
                if old!=budget and previous_key==goal_key:raise DevConflict('goal ID already bound to another independent ledger')
            # A crash during materialization can leave a goal ledger without its
            # authorization file. It still binds the goal; never reset it elsewhere.
            for old in self.root.glob('devexp-*/ledger.sqlite3'):
                if old==path:continue
                with sqlite3.connect('file:'+str(old)+'?mode=ro',uri=True) as db:
                    goal_id=goal_key if configuration is not None else hashlib.sha256(('goal|'+goal_key).encode()).hexdigest()[:32]
                    if db.execute('SELECT 1 FROM v2_goals WHERE id=?',(goal_id,)).fetchone():raise DevConflict('goal ID already bound to another independent ledger')
            s=DevV2Store(path,configuration={'goal_id':configuration['goal_id'],'limits':configuration['experiment_budget'],'wall_seconds':configuration['wall_seconds']}) if configuration is not None else DevV2Store(path)
            # Source verification can traverse upstream packages. Keep it out of
            # the UI process, whose history readers otherwise contend for the GIL.
            request_file=directory/'selection.json'
            if request_file.exists():
                if json.loads(request_file.read_bytes())!=selection:raise DevConflict('request key reused with different conditions')
            else:immutable(request_file,selection)
            runtime=ROOT
            existing=experiments.list_experiments(s)
            if existing:
                old=next((row for row in existing if row['experiment_id']==eid),None)
                if old is None:raise DevConflict('ledger already has a different experiment')
                if sha(old['manifest']['uri'])!=old['manifest']['sha256']:raise DevConflict('manifest digest drift')
                old_manifest=json.loads(Path(old['manifest']['uri']).read_bytes());old_lock=old_manifest['identity_lock']
                if sha(old_lock['path'])!=old_lock['sha256']:raise DevConflict('identity lock digest drift')
                runtime=Path(json.loads(Path(old_lock['path']).read_bytes())['source_root'])
            with (directory/'creation.log').open('ab') as log:
                result=subprocess.run([sys.executable,'-B','-m','benchmarks.attention_harness.dev_experiment','create','--store',str(path),'--artifacts',str(directory/'artifacts'),'--selection',str(request_file),'--output',str(directory/'created.json')],cwd=runtime,env={**os.environ,'PYTHONPATH':str(runtime),'PYTHONDONTWRITEBYTECODE':'1'},stdout=log,stderr=log,timeout=1920 if franka else 150)
            if result.returncode:
                from .dev_agent_view import clean
                from .dev_agent_workspace import read_beneath
                detail=read_beneath(directory,'creation.log',32*1024*1024).decode('utf-8',errors='replace')
                raise DevConflict('Experiment materialization failed: '+clean(detail))
            e=experiments.snapshot(s,eid)
            with s.tx() as db:
                current=s.get(db,'experiments',eid);current['disk_root']=str(self.root);s.put(db,'experiments',eid,current)
            manifest=json.loads(Path(e['manifest']['uri']).read_bytes())
            if budget.exists():
                declaration=json.loads(budget.read_bytes())
                if declaration['ledger_path']!=str(path) or (declaration.get('configuration')!=configuration if configuration is not None else declaration.get('manifest_sha256')!=e['manifest']['sha256']):raise DevConflict('immutable authorization differs')
            elif configuration is None:
                declaration=dict(goal_key=goal_key,goal_id=manifest['goal_id'],experiment_id=eid,limits=manifest['goal_limits'],wall_limit=manifest['wall_limit'],manifest_sha256=e['manifest']['sha256'],ledger_path=str(path),
                    **({'authorization_mode':'per_run_budget','deadline_epoch':None} if self.per_run_budget else {'deadline_epoch':self.authorization['deadline_epoch'] if self.authorization else time.time()+manifest['wall_limit']}))
            elif self.per_run_budget:
                declaration=dict(configuration=configuration,ledger_path=str(path),authorization_mode='per_run_budget',deadline_epoch=None)
            else:
                declaration=dict(configuration=configuration,ledger_path=str(path),deadline_epoch=self.authorization['deadline_epoch'] if self.authorization else time.time()+configuration['wall_seconds'])
            if budget.exists():
                if json.loads(budget.read_bytes())!=declaration:raise DevConflict('immutable authorization differs')
            else:
                immutable(budget,declaration)
                with s.tx() as db:
                    gid=manifest.get('goal_id',s.goal_id);goal=s.get(db,'goals',gid);goal['authorized_until']=declaration['deadline_epoch'];s.put(db,'goals',gid,goal)
        if body['start']:self.start(eid,keys=keys)
        value=experiments.snapshot(s,eid)
        if selection.get('dev_mode')=='agent':
            from .dev_agent_view import clean
            return clean(value)
        return value
    def start(self,eid,*,keys=None):
        from .dev_disk import require_start
        require_start(self.root)
        s=self.store(eid);e=experiments.snapshot(s,eid);directory,path,budget=self.paths(eid)
        if not self.per_run_budget and (not self.authorization or time.time()>=self.authorization['deadline_epoch']):raise DevBudgetExhausted('No current authorization: create offline or supply a new explicit run budget')
        from .dev_agent_run_launch import prepare_run_keys
        from .dev_agent_key_vault import launch_run_with_keys
        ready=self._start_ready(eid,s)
        if isinstance(ready,dict):return ready
        if self.per_run_budget and 'agent_provider' in ready[1]:
            self.dispatch_budget(s,ready[0],directory,budget,validate_only=True)
        run_keys=prepare_run_keys(ready[1],keys)
        with self.mutex:
            ready=self._start_ready(eid,s)
            if isinstance(ready,dict):return ready
            e,manifest,runtime=ready
            if self.per_run_budget:budget=self.dispatch_budget(s,e,directory,budget)
            if e['state']=='paused':experiments.resume_paused(s,eid)
            else:experiments.withdraw_pause(s,eid)  # A worker lost while pausing leaves a stale request.
            with (directory/'scheduler.log').open('ab') as log:
                argv=[sys.executable,'-B','-u','-m',__name__,'--worker',eid,'--root',str(self.root),'--budget',str(budget),*(['--sim-lock',self.sim_lock,'--sim-slots',str(self.sim_slots),'--sim-per-run',str(self.sim_per_run)] if getattr(self,'sim_lock',None) else [])]
                launch=subprocess.Popen
                if run_keys is not None:
                    if keys and keys.allow_private_hosts:argv+=['--allow-private-provider-hosts',','.join(keys.allow_private_hosts)]
                    launch=lambda argv,**kwargs:launch_run_with_keys(argv,run_keys,**kwargs)
                p=launch(argv,cwd=runtime,env={**os.environ,'PYTHONPATH':str(runtime),'PYTHONDONTWRITEBYTECODE':'1'},stdout=log,stderr=log,start_new_session=True)
            self.workers[eid]=p;immutable(directory/f'scheduler-process-{p.pid}.json',process_identity(p.pid))
        return {'experiment_id':eid,'worker_started':True}
    def _start_ready(self,eid,s):
        e=experiments.snapshot(s,eid)
        if (eid in self.workers and self.workers[eid].poll() is None) or (e.get('owner') and owner_alive(e['owner'])):
            # Resume while the worker is still finishing its step means "keep running".
            if experiments.withdraw_pause(s,eid):return {'experiment_id':eid,'pause_withdrawn':True}
            return {'experiment_id':eid,'deduplicated':True}
        if e['state']=='completed':return {'experiment_id':eid,'deduplicated':True}
        if e['cancelled']:raise DevConflict('Cancelled experiment is read-only; create a new independent experiment')
        if getattr(self,'sim_lock',None):
            if e['selection'].get('dev_mode')!='agent':raise DevConflict('Only Agent runs share the robot')
            live=self.live_runs()-{eid}
            if len(live)>=self.run_slots:raise DevConflict(f'All {self.run_slots} run slots are in use; this run keeps its place')
        for row in ([] if getattr(self,'sim_lock',None) else self.list()):
            if row['experiment_id']!=eid and row.get('owner') and owner_alive(row['owner']):raise DevConflict('Another daily experiment has a live external worker')
        for receipt in self.root.glob('devexp-*/scheduler-process-*.json'):
            identity=json.loads(receipt.read_bytes())
            if owner_alive(identity):
                if receipt.parent.name==eid:return {'experiment_id':eid,'deduplicated':True}
                if not getattr(self,'sim_lock',None):raise DevConflict('Another daily scheduler process is active')
        if not getattr(self,'sim_lock',None) and any(p.poll() is None for p in self.workers.values()):raise DevConflict('Daily Dev v2 worker is serial; another experiment is active')
        if any(c['state']=='needs_review' for c in e['cells']):raise DevConflict('Unresolved work requires review; no automatic retry')
        if sha(e['manifest']['uri'])!=e['manifest']['sha256']:raise DevConflict('manifest digest drift')
        manifest=json.loads(Path(e['manifest']['uri']).read_bytes());lockref=manifest['identity_lock']
        if sha(lockref['path'])!=lockref['sha256']:raise DevConflict('identity lock digest drift')
        runtime=Path(json.loads(Path(lockref['path']).read_bytes())['source_root'])
        if not runtime.is_dir():raise DevConflict('frozen experiment runtime missing')
        return e,manifest,runtime
    def live_runs(self):
        """Experiments whose worker process is alive: the run slots in use."""
        live={eid for eid,p in self.workers.items() if p.poll() is None}
        for receipt in self.root.glob('devexp-*/scheduler-process-*.json'):
            try:identity=json.loads(receipt.read_bytes())
            except (OSError,ValueError):continue
            if isinstance(identity,dict) and owner_alive(identity):live.add(receipt.parent.name)
        return live
    def dispatch_budget(self,store,experiment,directory,creation_budget,*,validate_only=False):
        """Bind one finite deadline at first dispatch, never renew it on retry."""
        creation=json.loads(creation_budget.read_bytes())
        if creation.get('authorization_mode')!='per_run_budget':
            if creation.get('deadline_epoch',0)<=time.time():raise DevBudgetExhausted('This older record retains its expired authorization; create a new run')
            return creation_budget
        configuration=experiment['selection'].get('configuration')
        if (creation.get('configuration')!=configuration if configuration is not None else creation.get('manifest_sha256')!=experiment['manifest']['sha256']) or Path(creation['ledger_path']).resolve()!=store.path.resolve():raise DevConflict('run budget binding differs')
        dispatch=directory/'run-authorization.json'
        if dispatch.exists():
            declaration=json.loads(dispatch.read_bytes())
            if declaration['ledger_path']!=str(store.path) or (declaration.get('configuration')!=configuration if configuration is not None else declaration.get('manifest_sha256')!=experiment['manifest']['sha256']):raise DevConflict('run authorization differs')
        else:
            goal=store.goal(experiment.get('goal_id'))
            deadline=time.time()+(configuration['wall_seconds'] if configuration is not None else creation['wall_limit'])
            if goal.get('real_started_at') is not None:deadline=min(deadline,goal['real_started_at']+goal['wall_limit'])
            declaration={**creation,'deadline_epoch':deadline}
            if not validate_only:immutable(dispatch,declaration)
        # Remote time-share runs have no time limit, so their recorded deadline never ends them.
        if not getattr(self,'sim_lock',None) and declaration['deadline_epoch']+experiments.paused_seconds(store,experiment.get('goal_id'))<=time.time():raise DevBudgetExhausted('Run time budget exhausted; create a new run')
        if validate_only:
            goal=store.goal(experiment.get('goal_id'))
            if goal.get('authorized_until') not in (None,declaration['deadline_epoch']):raise DevConflict('existing run deadline cannot be extended')
            return dispatch
        with store.tx() as db:
            gid=experiment.get('goal_id',store.goal_id);goal=store.get(db,'goals',gid)
            if goal.get('authorized_until') not in (None,declaration['deadline_epoch']):raise DevConflict('existing run deadline cannot be extended')
            goal['authorized_until']=declaration['deadline_epoch'];store.put(db,'goals',gid,goal)
        return dispatch
    def recover(self):
        # Live external workers survive UI reload. Dead claims are quarantined.
        for path in self.root.glob('devexp-*/ledger.sqlite3'):
            s=DevV2Store(path)
            for e in experiments.list_experiments(s):
                if e.get('owner') and not owner_alive(e['owner']):
                    with s.tx() as db:
                        s.recover_evals(db)
                        unknown=db.execute("UPDATE v2_jobs SET state='needs_review' WHERE state='claimed'").rowcount
                        for key,payload in db.execute('SELECT id,payload FROM v2_cells').fetchall():
                            c=json.loads(payload)
                            if c.get('owner'):
                                c.update(owner=None,state='needs_review' if db.execute("SELECT 1 FROM v2_jobs WHERE cell=? AND state='needs_review'",(key,)).fetchone() else 'planned',reason='worker_lost_no_automatic_redispatch');s.put(db,'cells',key,c)
                        e.update(owner=None,state='needs_review' if unknown else 'planned');s.put(db,'experiments',e['experiment_id'],e)
    def get_wire(self,path):
        # The HTTP transport can forward already canonical virtual JSON bytes.
        # Python readers keep the original structured get()/artifact() contract.
        reader=self.get
        if getattr(reader,'__func__',None) is __class__.get and '/agent/files/compat/' in urlsplit(path).path:
            return reader(path,wire_json=True)
        return reader(path)

    def get(self,path,*,wire_json=False):
        parsed=urlsplit(path);path=parsed.path
        if path=='/api/dev-v2/options':return self.options(),'application/json'
        if path=='/api/dev-v2/experiments':return self.list(),'application/json'
        match=re.fullmatch(r'/api/dev-v2/experiments/(devexp-[a-f0-9]{24})(?:/(.*))?',path)
        if not match:raise FileNotFoundError('Unknown Dev v2 resource')
        eid,suffix=match.groups();s=self.store(eid,read_only=True)
        if not suffix:
            value=experiments.snapshot(s,eid)
            if value['selection'].get('dev_mode')=='agent':
                from .dev_agent_view import clean
                value=clean(value)
            return value,'application/json'
        if suffix=='fork-preview':
            from .dev_fork import preview
            q=parse_qs(parsed.query)
            def one(name,default=None):
                values=q.get(name)
                if not values and default is not None:return default
                if not values or len(values)!=1:raise ValueError(name+' required')
                return values[0]
            version=one('version')
            if not re.fullmatch(r'[1-9][0-9]{0,3}',version):raise ValueError('version must be a positive integer')
            return preview(self.root,eid,one('cell'),int(version),one('carry','feedback')),'application/json'
        if suffix in {'report','export.json','export.csv','ledger.json'}:
            exp=experiments.snapshot(s,eid)
            if exp['selection'].get('dev_mode')=='agent':
                from .dev_agent_view import projection
                if suffix=='export.csv':raise FileNotFoundError('Use the agent JSON report')
                return projection(s,exp['cells'][0]),'application/json'
            from .dev_report import report,report_csv
            if suffix=='ledger.json':return s.export_ledger(),'application/json'
            value=report(s,eid);return (report_csv(value),'text/csv; charset=utf-8') if suffix=='export.csv' else (value,'application/json')
        cm=re.fullmatch(r'cells/([a-f0-9]{64})/(view|agent/view|agent/files/(.+)|live|live/frame|files/(.+))',suffix)
        if not cm:raise FileNotFoundError('Unknown cell resource')
        key,kind,agent_name,name=cm.groups();c=s.cell(key)
        if c['experiment_id']!=eid:raise FileNotFoundError('Cell experiment mismatch')
        if c.get('dev_mode')=='agent':
            from .dev_agent_view import projection,artifact,TERMINAL
            if kind in ('view','agent/view'):return projection(s,c),'application/json'
            if agent_name:
                if c.get('state') in TERMINAL and agent_name.startswith('compat/') and agent_name.endswith('.json'):
                    return _terminal_compat(s,c,agent_name,wire_json=wire_json)
                return artifact(c,agent_name,wire_json=wire_json)
            if kind.startswith('live'):
                from .dev_live_monitor import agent_response
                return agent_response(c,image=kind.endswith('/frame'),query=parse_qs(parsed.query))
            raise FileNotFoundError('Agent evidence requires the public agent view')
        if kind.startswith('agent/'):raise FileNotFoundError('Not an agent run')
        if kind=='view':return self.view(s,c),'application/json'
        if kind.startswith('live'):
            from .dev_live_monitor import response
            return response(s,eid,key,image=kind.endswith('/frame'),query=parse_qs(parsed.query))
        directory=Path(c.get('artifact_dir','/missing')).resolve();file=(directory/name).resolve()
        if file.is_relative_to(directory) and was_cleaned(file):raise CleanedFrame(CLEANED)
        if not file.is_relative_to(directory) or any(p.startswith('.') for p in file.relative_to(directory).parts) or not file.is_file():raise FileNotFoundError('Cell evidence unavailable')
        allowed={'policy.py','diff.patch','version.json','public-feedback.json','decision.json','help.json','bundle.json','model-input.json','model-output.json','advisor-input.json','advisor-output.json','trace.json','native_result.json','recording.json','sandbox_receipt.json','advisor_replay.mp4','simulation.mp4','config.json','session-lock.json','evaluator-review.json'}
        if file.name not in allowed and file.name!='camera_views.json' and not re.fullmatch(r'advisor_replay_(side|top|left_wrist|right_wrist)\.mp4',file.name):raise FileNotFoundError('Not display evidence')
        return file,'video/mp4' if file.suffix=='.mp4' else 'application/json' if file.suffix=='.json' else 'text/plain; charset=utf-8'
    def view(self,s,c):
        # This projection is consumed only by UI, never the worker/model.
        if c.get('dev_mode')=='agent':
            from .dev_agent_view import projection
            return projection(s,c)
        from .codex_quota import run_quota_usage
        rows=[]
        def read(ref,text=False):
            if not ref:return None
            p=Path(ref['uri'])
            if sha(p)!=ref['sha256']:raise DevConflict('Display evidence digest mismatch')
            return p.read_text() if text else json.loads(p.read_bytes())
        for v in c['versions']:
            j=next((j for j in c['jobs'] if j['version']==v['version'] and j['kind']=='execute'),None);receipt=(j.get('receipt') or j.get('review_evidence') or {}) if j else {}
            bundle=read(receipt.get('bundle'))
            from .dev_request_view import display_eval_review,display_request_view,request_view_ref
            review_path=Path(v['source']['uri']).parent/'evaluator-review.json'
            review_content=display_eval_review(c,v['version'],legacy_path=review_path)
            help_content=read(v.get('help'))
            request_ref=request_view_ref(help_content,read)
            request_view=display_request_view(read(request_ref)) if request_ref else None
            rows.append(dict(v,evaluator_review=review_content,request_view=request_view,source_text=read(v['source'],True),diff_text=read(v['diff'],True),decision_content=read(v['decision']),help_content=help_content,public_feedback=read(receipt.get('public_feedback')),independent_result=read(bundle['artifacts']['native_result']) if bundle else None,recording=bundle.get('recording') if bundle else None,execution_state=j['state'] if j else 'not_dispatched'))
        from .dev_memory_view import projection as memory_projection
        with sqlite3.connect('file:'+str(s.path.resolve())+'?mode=ro',uri=True) as db:
            goal_id=s.get(db,'experiments',c['experiment_id']).get('goal_id')
        return dict(c,versions=rows,ledger=s.export_ledger(goal_id),planner_memory=memory_projection(s,c),quota_usage=run_quota_usage(c,read),run_controls=self.run_controls(s,c))
    STEP_NAMES={'model':'writing v{v}','execute':'running v{v} on the robot','eval':'reviewing v{v}','advisor':'asking the advisor about v{v}','human':'waiting for your reply about v{v}'}
    def run_controls(self,s,c):
        """Pause/Resume state for the operator UI, with every blocked state explained in plain words."""
        eid=c['experiment_id'];workers=getattr(self,'workers',{})
        with s.read() as db:e=s.get(db,'experiments',eid);cell_keys=[r[0] for r in db.execute('SELECT id FROM v2_cells WHERE exp=? ORDER BY rowid',(eid,))]
        cells=[s.cell(k) for k in cell_keys] or [c];jobs=[j for row in cells for j in row.get('jobs',[])]
        try:g=s.goal(experiments.experiment_goal(e))
        except (KeyError,TypeError,DevConflict):g=None  # Records without a goal row (old fixtures): no clock-based reasons.
        alive=bool(e.get('owner') and owner_alive(e['owner'])) or (eid in workers and workers[eid].poll() is None)
        claimed=next((j for j in reversed(jobs) if j['state']=='claimed'),None)
        step=self.STEP_NAMES.get(claimed['kind'],'the current step').format(v=claimed['version']) if claimed else None
        unknown=[j for j in jobs if j['state']=='needs_review']
        interrupted=None
        if e.get('cancelled') and unknown and any('provider interrupted' in str(row.get('reason') or '') for row in cells):
            j=unknown[-1];interrupted={'kind':j['kind'],'version':j['version'],'step':self.STEP_NAMES.get(j['kind'],'a step').format(v=j['version'])}
        pausing=alive and bool(e.get('pause_requested_at')) and e.get('state')!='paused'
        paused=e.get('state')=='paused' and not e.get('cancelled')
        state='pausing' if pausing else 'paused' if paused else 'running' if alive else 'ended' if e.get('cancelled') or e.get('state') in {'completed','needs_review','condition_invalid'} else 'idle'
        blocked=None
        if e.get('cancelled'):blocked='This run was ended with Stop run, so it cannot be resumed. Start a new run instead.'
        elif unknown or any(row.get('state')=='needs_review' for row in cells):blocked='A step stopped part-way and its result is unknown, so this run cannot continue by itself. Start a new run instead.'
        elif e.get('state')=='completed':blocked='This run has finished.'
        elif state=='running':blocked=None
        elif g is not None and g['wall_remaining']<=0 and not getattr(self,'sim_lock',None):blocked="This run's time budget is used up. Start a new run instead."
        elif paused and not getattr(self,'sim_lock',None) and any(row.get('owner') and owner_alive(row['owner']) for row in self.list() if row['experiment_id']!=eid):blocked='Another run is using the robot right now. Resume this one after it finishes.'
        resumable=paused or (state=='idle' and any(row.get('versions') for row in cells))  # e.g. worker lost while pausing
        if resumable and e.get('pause_reason')=='disk_low':
            from .dev_disk import require_start,experiment_root
            try:require_start(experiment_root(e))
            except DevConflict as exc:blocked=str(exc)
        return dict(state=state,can_pause=state=='running' and not e.get('cancelled'),can_resume=resumable and blocked is None,
            can_keep_running=pausing,resume_blocked_reason=None if state in {'running','pausing'} or (resumable and blocked is None) else blocked,
            current_step=step,paused_since=e.get('paused_at'),paused_seconds_total=g['paused_seconds_total'] if g else 0,interrupted_by_stop=interrupted,
            pause_reason=e.get('pause_reason'),pause_detail=e.get('pause_detail'))
    def post(self,path,body,*,human_authorized=False,keys=None,replied_by='operator'):
        # Same transport protocol as DevMainBridge. Daily legacy commands do
        # not mint approvals; shared-goal approval decisions stay on that bridge.
        if path=='/api/dev-v2/experiments':return self.create(body,keys=keys)
        m=re.fullmatch(r'/api/dev-v2/experiments/(devexp-[a-f0-9]{24})/(run|cancel|switch|pause|run-note-off|help-reply|message)',path)
        if not m:raise FileNotFoundError('Unknown Dev v2 command')
        eid,command=m.groups();s=self.store(eid)
        if command=='run-note-off':
            if set(body)!={'cell','note_id'}:raise ValueError('cell and note_id required')
            if s.cell(body['cell'])['experiment_id']!=eid:raise ValueError('cell outside experiment')
            from .memory_run_notes import turn_off
            return turn_off(s,body['cell'],body['note_id'])
        if command=='help-reply':
            if not {'cell','execution_id'}<=set(body)<={'cell','execution_id','content','skip','assisted','hint'}:raise ValueError('cell and execution_id required')
            cell=s.cell(body['cell'])
            if cell['experiment_id']!=eid or not cell.get('artifact_dir'):raise ValueError('cell outside experiment')
            from .dev_agent_human_reply import submit
            return submit(Path(cell['artifact_dir'])/'agent/private',body['execution_id'],content=body.get('content'),skip=body.get('skip',False),replied_by=replied_by,assisted=body.get('assisted',False),hint=body.get('hint'))
        if command=='message':
            # 11-29 (owner, "You or the agent, anytime"): the person writes to Dev at any moment; only shared_help runs.
            if not {'cell','content'}<=set(body)<={'cell','content','interrupt','compose_seconds'}:raise ValueError('cell and content required')
            cell=s.cell(body['cell'])
            if cell['experiment_id']!=eid or not cell.get('artifact_dir'):raise ValueError('cell outside experiment')
            if cell.get('policy_id')!='shared_help':raise DevConflict('This run does not take messages; the robot can only be answered when it asks.')
            if cell.get('state') in ('completed','failed','cancelled','needs_review','stopped','condition_invalid','budget_exhausted'):raise DevConflict('This run has ended; messages are closed.')
            from .dev_agent_steer import send
            return send(Path(cell['artifact_dir'])/'agent/private',body['content'],interrupt=body.get('interrupt',False),replied_by=replied_by,compose_seconds=body.get('compose_seconds'))
        if command=='pause':
            if body:raise ValueError('Command body must be empty')
            return experiments.request_pause(s,eid)
        if command=='switch':
            if set(body)!={'cell','policy'}:raise ValueError('cell and policy required')
            if s.cell(body['cell'])['experiment_id']!=eid:raise ValueError('cell outside experiment')
            return experiments.switch(s,body['cell'],body['policy'])
        if body:raise ValueError('Command body must be empty')
        return experiments.cancel(s,eid) if command=='cancel' else self.start(eid,keys=keys)

def main():
    p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--budget',type=Path,required=True);p.add_argument('--key-fd',type=int);p.add_argument('--allow-private-provider-hosts',default='')
    p.add_argument('--sim-lock',type=Path,help='Remote time-share: the host lock each execution takes in turn. The run then has no time limit.')
    p.add_argument('--sim-slots',type=int,default=None);p.add_argument('--sim-per-run',type=int,default=None);a=p.parse_args()
    if a.sim_lock is None and (a.sim_slots is not None or a.sim_per_run is not None):p.error('sim slots require --sim-lock')
    sim_slots=5 if a.sim_slots is None else a.sim_slots;sim_per_run=2 if a.sim_per_run is None else a.sim_per_run
    if not 1 <= sim_per_run <= sim_slots <= 16:p.error('invalid sim slots')
    if a.key_fd is not None:
        from .dev_agent_key_vault import harden_process,install_run_keys_from_fd
        harden_process();install_run_keys_from_fd(a.key_fd)
    declaration=json.loads(a.budget.read_bytes());s=DevV2Store(a.root/a.worker/'ledger.sqlite3');done=threading.Event()
    # Pauses only accrue while no worker runs, so this worker's shift is fixed at start.
    end=declaration['deadline_epoch']+experiments.snapshot(s,a.worker)['resources']['paused_seconds_total']
    def deadline():
        while not done.wait(.2):
            if time.time()>=end:
                experiments.cancel(s,a.worker);return
    if a.sim_lock is None:threading.Thread(target=deadline,daemon=True).start()
    try:experiments.run(s,a.worker,max_cells=len(experiments.snapshot(s,a.worker)['cells']),budget_file=a.budget,**({'allow_private_hosts':tuple(a.allow_private_provider_hosts.split(','))} if a.allow_private_provider_hosts else {}),
                        **({'sim_lock':str(a.sim_lock),'sim_slots':sim_slots,'sim_per_run':sim_per_run} if a.sim_lock is not None else {}))
    finally:
        done.set()
        # Opt-in (ATTENTION_MEMORY_AUTO_IMPORT_KEYS): detached importer for this
        # run's provisional proposals; the run never waits for or fails on it.
        from .memory_auto_import import launch_after_run
        launch_after_run(a.root/a.worker)
if __name__=='__main__':main()
