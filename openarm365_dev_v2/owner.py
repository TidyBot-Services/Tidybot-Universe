"""V2 owner start override; RPC/lifetime/cleanup remain inherited unchanged."""
import json,os,selectors,subprocess,time
from pathlib import Path
from openarm365_dev.owner import NativeOwner
class NativeOwnerV2(NativeOwner):
    worker_module = 'openarm365_dev_v2.worker'
    def __init__(self,*args,source_root=None,agent_mode=False,prespawn=False,**kwargs):
        super().__init__(*args,**kwargs);self.source_root=Path(source_root) if source_root is not None else None
        self.startup_response=None;self.agent_mode=agent_mode
        if prespawn and not agent_mode:raise ValueError('prespawn requires agent mode')
        self.prespawn=prespawn;self.prespawned=None
    def rpc(self,group,operation,args=(),kwargs=None,*,request_id=None):
        if group == 'sensors' and operation == 'find_objects':
            raise ValueError('find_objects removed; use yolo.segment_camera_3d')
        if group == 'yolo':
            from .policy_validation import OPERATIONS
            if operation not in OPERATIONS['yolo']: raise ValueError('Unauthorized public SDK operation')
            return super().rpc('owner', 'yolo_' + operation, args, kwargs, request_id=request_id)
        if group in ('left_gripper','right_gripper') and operation=='move_to' and self.config.is_file():
            from curobo_v2.fixture_interaction import config_enabled
            if config_enabled(json.loads(self.config.read_bytes())):
                from curobo_v2.fixture_gripper import wire_width
                return super().rpc('owner','gripper_move_to',(group.split('_')[0],*(wire_width(v) for v in args)),
                    {k:wire_width(v) for k,v in (kwargs or {}).items()},request_id=request_id)
        if group=='sensors' and operation=='find_fixtures' and self.config.is_file():
            from curobo_v2.fixture_interaction import config_enabled
            if config_enabled(json.loads(self.config.read_bytes())):
                return super().rpc('owner','find_fixtures',args,kwargs,request_id=request_id)
        return super().rpc(group,operation,args,kwargs,request_id=request_id)
    def stop(self,reason='normal_cleanup'):
        from .live_retention import prune_live
        try:return super().stop(reason)
        finally:
            pruning=prune_live(self.evidence)
            if self.cleanup is not None:self.cleanup['live_pruning']=pruning
    def start(self):
        env={k:v for k,v in os.environ.items() if not k.startswith(('PYTHON','CUROBO_'))
            and not k.startswith('ATTENTION_MEMORY_')
            and k not in {'LD_PRELOAD','LD_LIBRARY_PATH'}
            and not any(s in k.upper() for s in ('KEY','TOKEN','SECRET','PASSWORD','IMPORTER','OPERATOR','HUMAN','CAPABILITY'))}
        project=self.source_root or Path(__file__).resolve().parents[1]
        env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0',MUJOCO_GL='egl',
            PYTHONPATH=str(project),
            XDG_CACHE_HOME=str(self.evidence/'cache'),NUMBA_CACHE_DIR=str(self.evidence/'numba-cache'))
        self.log=(self.evidence/'native-service.log').open('ab')
        self.process=subprocess.Popen([self.python,'-B','-u','-m',self.worker_module,
            '--config',str(self.config),'--evidence',str(self.evidence),'--deadline',str(self.deadline),
            '--owner-pid',str(os.getpid()),*(['--agent-mode'] if self.agent_mode else []),
            *(['--prespawn'] if self.prespawn else [])],env=env,cwd=project,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=self.log,start_new_session=True)
        from benchmarks.attention_harness.dev_loop import process_identity
        launch={'argv':self.process.args,'cwd':str(project),'PYTHONPATH':env['PYTHONPATH'],
                'owner_identity':process_identity(self.process.pid)}
        (self.evidence/'worker-launch.json').write_text(json.dumps(launch,indent=2)+'\n')
        if self.process_observer:self.process_observer(self.process.pid)
        self.selector=selectors.DefaultSelector();self.selector.register(self.process.stdout,selectors.EVENT_READ)
        return self._await_ready(allow_prespawned=self.prespawn)
    def _await_ready(self,allow_prespawned=False):
        while True:
            message=self.read()
            self.startup_response=message
            if message.get('kind')=='ready':self.ready=message;return message
            if allow_prespawned and message.get('kind')=='prespawned':
                self.prespawned=dict(at=time.monotonic());return message
            if message.get('kind')=='fatal':raise RuntimeError('Native startup failed: '+message['error'])
            raise RuntimeError('Unexpected native startup message')
    def bind(self,deadline):
        """Hand a pre-started worker its execution deadline (shorten only); returns the normal ready message."""
        if not self.prespawned or self.ready is not None:raise RuntimeError('bind requires a pre-started, unbound worker')
        if self.process is None or self.process.poll() is not None:raise RuntimeError('pre-started worker is not running')
        if not deadline<=self.deadline:raise ValueError('bind deadline may not extend the launch deadline')
        self.deadline=deadline
        self.process.stdin.write((json.dumps(dict(kind='bind',deadline=deadline))+'\n').encode());self.process.stdin.flush()
        return self._await_ready()
