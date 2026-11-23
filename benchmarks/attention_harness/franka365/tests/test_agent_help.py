"""Franka agent help with real projections/ledger and offline runner/providers.

No simulator, GPU, HTTP server or socket transport is started.
"""
import base64
import hashlib
import io
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from benchmarks.attention_harness import dev_advisor_proxy as advisor
from benchmarks.attention_harness import dev_agent_human_reply as human
from benchmarks.attention_harness import dev_experiment as experiments
from benchmarks.attention_harness.core.dev_store import DevConflict
from benchmarks.attention_harness.daily_dev_v2 import DailyDevV2
from benchmarks.attention_harness.dev_agent_adapters import Executor
from benchmarks.attention_harness.dev_agent_attention import Helper
from benchmarks.attention_harness.dev_agent_attention_v2 import public_request_view
from benchmarks.attention_harness.dev_agent_ledger import AgentLedger
from benchmarks.attention_harness.dev_agent_ui_projection import execution_help_intervals
from benchmarks.attention_harness.dev_agent_workspace import Workspace
from benchmarks.attention_harness.dev_ledger import DevV2Store
from benchmarks.attention_harness.dev_request_view import build_request_view, display_request_view
from benchmarks.attention_harness.franka365 import scene_files
from benchmarks.attention_harness.franka365.selection import normalize
from benchmarks.attention_harness.franka365.tests.test_dev_integration import config, identity, scenes
from openarm365_dev_v2.dev_config import validate_franka_config

SOURCE = b'from robot_sdk import arm\narm.move_delta(0, 0, .01)\n'
INSTRUCTION = 'Open the cabinet beside the sink.'
HINT = 'Raise the wrist and look toward the cabinet.'
EID = 'e000001'
EXP = 'devexp-'+'a'*24


@pytest.mark.parametrize('budget,policy,mode,available', [
    (1,'agent_initiated_help','ai',True),
    (1,'agent_initiated_help','human_first',True),
    (1,'agent_initiated_help','human_only',True),
    (0,'agent_initiated_help','ai',False),
    (1,'autonomous','ai',False),
])
def test_workspace_help_docs_match_run(tmp_path, config, budget, policy, mode, available):
    from benchmarks.attention_harness.dev_agent_workspace import TOOLS_V2
    from benchmarks.attention_harness.dev_agent_prompts import DEV_PROMPT
    cfg = dict(config,agent_policy_version='agent-policy-v2',agent_policy_id=policy,
               help_budget=budget,help_mode=mode,agent_policy_parameters={'min_new_executions':2})
    ws = Workspace(tmp_path/'agent').prepare(dict(task_id='open_cabinet',task_prompt=INSTRUCTION),cfg)
    text = (ws.ws/'docs/tools.md').read_text()
    assert f'Help policy: {policy}. help_budget: {budget}.' in text
    assert ('ask_help --question TEXT:' in text) == available
    assert ('Help is unavailable in this run.' in text) != available
    assert 'or ask for help' not in text
    assert 'Use --request-id ID to retry the exact request' in text
    assert 'history/versions.jsonl' in text
    if available:
        shared = TOOLS_V2[TOOLS_V2.index('ask_help --question TEXT:'):TOOLS_V2.index('status: current counts')]
        assert shared in text
        assert 'Use ask_help, then submit with a new request id.' in text
        assert 'history/help.jsonl' in text and 'executions/eNNNNNN/help.json' in text
        assert 'Overview camera plus the single Wrist camera' in text
        assert '"min_new_executions": 2' in text
        assert {'ai':'AI Advisor','human_first':'human first','human_only':'only by a human'}[mode] in text
    # The frozen prompt remains conditional; exact availability comes from tools.md.
    assert 'Help policy is supplied below.' in DEV_PROMPT
    assert 'with help remaining' in DEV_PROMPT


def test_franka_cli_accepts_help_question(tmp_path, monkeypatch):
    import sys
    from benchmarks.attention_harness import dev_agent_tools as cli
    root = tmp_path/'workspace'
    (root/'docs').mkdir(parents=True)
    (root/'rpc/requests').mkdir(parents=True)
    (root/'task.json').write_text(json.dumps(dict(embodiment='franka')))
    monkeypatch.setattr(cli,'__file__',str(root/'docs/devtool.py'))
    monkeypatch.setattr(cli,'wait',lambda *a: dict(status='completed'))
    monkeypatch.setattr(sys,'argv',['devtool.py','ask_help','--question','Where should I look?',
                                  '--request-id','help-one'])
    assert cli.main() == 0
    request = json.loads((root/'rpc/requests/help-one.json').read_text())
    assert request['op'] == 'ask_help' and request['payload'] == {'question':'Where should I look?'}


@pytest.mark.parametrize('budget',[0,1])
def test_production_workspace_receives_manifest_help_settings(tmp_path,config,monkeypatch,budget):
    from benchmarks.attention_harness import dev_agent_loop as loop, frame_cleanup
    from benchmarks.attention_harness import dev_agent_policy_freeze
    # Stop directly after preparing the real workspace, before any socket,
    # external identity lookup, model, simulator or planner can be started.
    class Prepared(Exception):pass
    class CaptureWorkspace(Workspace):
        def prepare(self,*a,**kw):
            super().prepare(*a,**kw)
            raise Prepared('workspace prepared')
    class Store:
        path=tmp_path/'ledger.db'
        def cell(self,key):
            return dict(task_id='open_cabinet',seed=7,policy_id='agent_initiated_help',
                        agent_policy_version='agent-policy-v2')
        def update_cell(self,*a,**kw):pass
    monkeypatch.setattr(loop,'Workspace',CaptureWorkspace)
    monkeypatch.setattr(loop.socket,'socket',lambda *a,**kw:pytest.fail('socket started'))
    monkeypatch.setattr(frame_cleanup,'schedule',lambda *a:None)
    monkeypatch.setattr(dev_agent_policy_freeze,'validate',lambda *a:None)
    cfg=dict(config,agent_policy_version='agent-policy-v2')
    manifest=dict(configs={'open_cabinet:7':cfg},agent_policy_version='agent-policy-v2',
        selection=dict(help_budget=budget,help_mode='human_only'),
        policies={'agent_initiated_help':{'min_new_executions':2}})
    result=loop.run_agent_cell(Store(),{'artifact_dir':str(tmp_path/'run')},manifest,'cell')
    assert result['error']=='workspace prepared'
    text=(tmp_path/'run/cells/cell/agent/ws/docs/tools.md').read_text()
    assert f'help_budget: {budget}.' in text
    if budget:
        assert 'only by a human' in text and '"min_new_executions": 2' in text
    else:
        assert 'ask_help --question TEXT:' not in text


class Client:
    def __init__(self):self.calls = []
    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return NS(content=HINT, usage={'prompt_tokens':5, 'completion_tokens':8, 'total_tokens':13})


def make_episode(root, *, perception=False):
    """Franka's two cameras; private scene/scoring files must never be read."""
    root.mkdir()
    trace = dict(instruction=INSTRUCTION, instruction_source='scene', sdk_events=[dict(
        event_id='motion', operation='arm.move_delta', status='rejected',
        timestamp=.2, timestamp_basis='relative', error={'message':'No path.'})])
    if perception:
        trace['sdk_events'].append(dict(operation='yolo.segment_camera_3d', status='completed',
            result=dict(source='vision',provider='yolo',detections=[])))
    (root/'trace.json').write_text(json.dumps(trace))
    (root/'policy-stdout.txt').write_text('Looking for the cabinet.\n')
    (root/'policy-stderr.txt').write_text('')
    (root/'sandbox_receipt.json').write_text(json.dumps(dict(sdk_call_budget={'dispatched':1}, control_steps=4, elapsed_seconds=.2)))
    for name in ('initial_public_observation.json', 'final_public_observation.json'):
        value = dict(robot0_joint_pos=[0.]*7)
        if perception:value['perception'] = dict(source='vision', provider='yolo', detections=[])
        (root/name).write_text(json.dumps(value))
    (root/'scene.xml').write_text('PRIVATE SCENE MUST NOT APPEAR')
    (root/'scene-qpos.jsonl').write_text('PRIVATE QPOS MUST NOT APPEAR')
    (root/'native_result.json').write_text('PRIVATE SCORE MUST NOT APPEAR')
    camera_views = {'views':{'external':dict(label='Overview', name='robot0_agentview_center'),
                             'left_wrist':dict(label='Wrist', name='robot0_eye_in_hand')}}
    (root/'camera_views.json').write_text(json.dumps(camera_views))
    for view, size in [('overview',(1920,1080)), ('left_wrist',(960,540))]:
        folder = root/('recording_frames' if view=='overview' else 'recording_views/'+view)
        folder.mkdir(parents=True)
        rows = []
        for i in range(6):
            path = folder/('%06d.jpg'%i)
            Image.new('RGB',size,(i*20,30,60)).save(path)
            rows.append(dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                             physical_sequence=i*4, trace_seconds=i*.2))
        (folder/'frames.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
        # Export uses the journal's JPEGs; no ffmpeg or video process is needed.
        (root/('advisor_replay.mp4' if view=='overview' else 'advisor_replay_left_wrist.mp4')).touch()


@pytest.fixture
def rig(tmp_path, config, request):
    directory = tmp_path/'cell';directory.mkdir()
    config = dict(config, agent_policy_version='agent-policy-v2', advisor_proxy=advisor.default_config())
    ws = Workspace(directory/'agent').prepare(dict(task_id='open_cabinet', task_prompt='Open a cabinet.'), config)
    ledger = AgentLedger(directory/'ledger.db', 'cell', help_limit=1)
    client = Client()

    def runner_factory(**kwargs):
        def execute(request):
            episode = request.artifact_root/'franka365-dev-fake'
            make_episode(episode, perception=getattr(request,'param',False))
            kwargs['episode_observer'](episode)
            return dict(status='completed', recording={})
        return NS(execute=execute)

    executor = Executor(config, sim_python='/unused', runner_factory=runner_factory)
    (ws.private/'executions'/EID).mkdir(parents=True)
    result = executor.execute(SOURCE, ws.private/'executions'/EID, deadline=time.monotonic()+30)
    helper = Helper(ws, ledger, policy='agent_initiated_help', config=config, client=client,
                    agent_policy_version='agent-policy-v2')
    artifacts = {}
    base = 'executions/'+EID+'/'
    for name, value in [('policy.py',SOURCE), ('trace.json',result['trace']),
                        ('stdout.txt',result['stdout'].encode()), ('stderr.txt',result['stderr'].encode()),
                        ('result.json',dict(status=result['status'],instruction=result['instruction']))]:
        artifacts[name] = ws.publish(base+name,value)
    frames = []
    for row in result['frames']:
        frame = {k:v for k,v in row.items() if k!='data'}
        frame['sha256'] = hashlib.sha256(row['data']).hexdigest()
        ws.publish(base+frame['filename'],row['data']);frames.append(frame)
    artifacts['frames.json'] = ws.publish(base+'frames.json',frames)
    metadata = dict(execution_id=EID, request_id='run-one', generation_id='v0001', sequence=1,
                    op='run', execution_dispatched=True, artifacts=artifacts)
    ws.publish(base+'execution.json',metadata)
    helper.register_execution(metadata)
    return NS(ws=ws, helper=helper, ledger=ledger, client=client, frames=frames, metadata=metadata,
              cell=dict(key='cell', experiment_id=EXP, dev_mode='agent', artifact_dir=str(directory),policy_id='agent_initiated_help'))


def saved_view(rig):
    return json.loads((rig.ws.private/'help'/EID/'request-view.json').read_text())


@pytest.mark.parametrize('rig',[False,True],indirect=True,ids=['no-perception','yolo-record'])
def test_advisor_delivered_from_franka_episode_and_charged_once(rig):
    answer = rig.helper.ask({'question':'Where should I look?'}, deadline=time.monotonic()+20)
    assert answer['delivered'] and answer['provider']=='advisor' and answer['content']==HINT
    assert answer['help_count']==1 and rig.ledger.snapshot()['remaining']['help']==0
    job, = rig.ledger.jobs()
    assert job['state']=='settled' and job['resources']=={'help':1}
    view = saved_view(rig)
    assert view['task']==dict(task_id='open_cabinet', task_prompt=INSTRUCTION,
                             embodiment='franka',robot='PandaOmron',execution_arm='single')
    assert len(view['frames'])==10 and {f['view'] for f in view['frames']}=={'overview','left_wrist'}
    for name in ('overview','left_wrist'):
        chosen = [f['filename'] for f in view['frames'] if f['view']==name]
        assert any('000000' in f for f in chosen) and any('000005' in f for f in chosen)
    for frame in view['frames']:
        with Image.open(io.BytesIO(base64.b64decode(frame['data_url'].split(',')[1]))) as picture:
            assert picture.size==(768,432)
    assert view['shown_video_seconds']==1.
    request, = rig.client.calls
    text = json.dumps(request)
    assert '(Wrist)' in text and 'Scene overview unavailable' in text
    assert 'If overview is unavailable' in request['messages'][0]['content']
    assert 'PRIVATE ' not in text and 'scene_overview' not in view
    assert not list(rig.ws.canonical.rglob('scene-overview.json'))
    assert rig.helper.ask({'question':'Again?'}, deadline=time.monotonic()+20)['status']=='not_eligible'
    assert len(rig.client.calls)==1
    history = (rig.ws.canonical/'history/help.jsonl').read_text()
    assert HINT in history
    projected, = execution_help_intervals(rig.cell, {'timeline':[dict(kind='no_eval_execution',execution_id=EID)]},rig.ledger.jobs())
    assert projected['help_content']['charged'] and projected['help_content']['actual_help_count']==1
    assert projected['help_content']['ask_kind']=='agent_initiated'
    labels = [item['label'] for item in projected['request_view']['items']]
    assert {'Wrist frames','Side frames','Top-down frames'} <= set(labels)
    assert not {'Left wrist frames','Right wrist frames'} & set(labels)


@pytest.mark.parametrize('mode,skip,provider',[('human_first',False,'human'),('human_first',True,'advisor'),('human_only',False,'human'),('human_only',True,None)])
def test_human_request_and_exact_page_reply_route(rig,monkeypatch,mode,skip,provider):
    rig.helper.config = dict(rig.helper.config, human_reply_seconds=120, help_mode=mode)
    original = human.answer
    observed = []
    bridge = object.__new__(DailyDevV2)
    bridge.store = lambda eid: NS(cell=lambda key: rig.cell)
    def reply(_):
        wait = human.pending(rig.ws.private, cell='cell')
        assert wait['execution_id']==EID and wait['question']=='What should I try?'
        assert saved_view(rig)['task']['task_prompt']==INSTRUCTION
        assert rig.helper.state['active_help']['phase']=='claimed'
        observed.append(wait)
        response = bridge.post('/api/dev-v2/experiments/'+EXP+'/help-reply',dict(
            cell='cell',execution_id=EID,content=HINT,skip=skip,assisted=False),replied_by='operator')
        assert response==dict(status='received',kind='skip' if skip else 'reply')
    monkeypatch.setattr(human,'answer',lambda *a,**kw: original(*a,**kw,sleep=reply))
    answer = rig.helper.ask({'question':'What should I try?'}, deadline=time.monotonic()+20)
    assert len(observed)==1 and human.pending(rig.ws.private) is None
    assert answer.get('provider')==provider and answer['delivered']==(provider is not None)
    assert bool(rig.client.calls)==(provider=='advisor')
    assert rig.ledger.snapshot()['remaining']['help']==0
    if provider=='human':assert answer['content']==HINT and answer['replied_by']=='operator'
    with pytest.raises(DevConflict):human.submit(rig.ws.private,EID,content='Late reply.')


@pytest.mark.parametrize('policy,budget,mode',[
    ('autonomous',1,'ai'),('agent_initiated_help',1,'ai'),('agent_initiated_help',3,'human_first'),
    ('reactive_help',10,'human_only'),('agent_initiated_help',0,'ai')])
def test_create_accepts_help_budget_and_valid_franka_config(tmp_path,identity,monkeypatch,policy,budget,mode):
    _, planner = identity
    monkeypatch.setattr(scene_files,'generate',lambda directory,task,seed,root:dict(
        scenes=scenes(Path(directory)/'scenes',task,seed),planner=planner))
    selection = dict(request_key='franka-help-create',embodiment='franka',tasks=['open_cabinet'],seeds=[7],
        policies=[policy],dev_mode='agent',agent_policy_version='agent-policy-v2',mode='interactive',
        help_budget=budget,help_mode=mode)
    assert normalize(selection)['help_budget']==budget
    result = experiments.create(DevV2Store(tmp_path/'store.db'),tmp_path/'runs',selection)
    manifest = experiments.verify_manifest(result)
    assert manifest['selection']['help_budget']==budget
    for name in ('help_count','help_credits'):assert manifest['cell_budget'][name]==budget
    assert manifest['cell_budget']['help_wait_seconds']>=budget*120
    for config in manifest['configs'].values():assert validate_franka_config(config)==config
    assert manifest.get('human_reply_seconds')==({'human_first':120,'human_only':600}.get(mode))


def test_autonomous_does_not_grant_voluntary_help(rig):
    directory = rig.ws.private.parent.parent/'autonomous'
    ws = Workspace(directory/'agent').prepare(dict(task_id='open_cabinet',task_prompt=INSTRUCTION),rig.helper.config)
    helper = Helper(ws,AgentLedger(directory/'ledger.db','auto',help_limit=1),policy='autonomous',
                    config=rig.helper.config,client=rig.client,agent_policy_version='agent-policy-v2')
    assert helper.ask({'question':'Help?'},deadline=time.monotonic()+20)['status']=='not_eligible'
    assert helper.ledger.snapshot()['remaining']['help']==1 and not rig.client.calls


@pytest.mark.parametrize('mode,provider',[('human_first','advisor'),('human_only',None)])
def test_human_silence_falls_back_according_to_mode(rig,monkeypatch,mode,provider):
    rig.helper.config = dict(rig.helper.config, human_reply_seconds=120, help_mode=mode)
    original = human.answer
    clock = [time.time()]
    def advance(seconds):clock[0]+=seconds
    monkeypatch.setattr(human,'answer',lambda *a,**kw: original(*a,**kw,
        clock=lambda:clock[0],sleep=advance,poll=120))
    answer = rig.helper.ask({'question':'Where?'},deadline=time.monotonic()+20)
    assert answer.get('provider')==provider and answer['delivered']==(provider is not None)
    assert bool(rig.client.calls)==(provider=='advisor')
    assert json.loads((rig.ws.private/'help'/EID/human.OUTCOME).read_text())['kind']=='timed_out'


@pytest.mark.parametrize('wrist,limit',[(False,10),(True,1),(True,2)])
def test_missing_wrist_and_small_frame_budgets_remain_usable(rig,wrist,limit):
    rows = [row for row in rig.frames if wrist or row['view']=='overview']
    rig.metadata['artifacts']['frames.json'] = rig.ws.publish('executions/'+EID+'/frames.json',rows)
    rig.ws.publish('executions/'+EID+'/execution.json',rig.metadata)
    rig.helper.state['executions'][EID]['context_ref'] = rig.helper._ref('executions/'+EID+'/execution.json')
    rig.helper.config['advisor_proxy']['max_selected_frames']=limit
    answer = rig.helper.ask({'question':'Where?'},deadline=time.monotonic()+20)
    assert answer['delivered']
    view = saved_view(rig)
    assert 1<=len(view['frames'])<=limit
    assert {f['view'] for f in view['frames']}==({'overview','left_wrist'} if wrist and limit>1 else {'overview'})


def test_openarm_keeps_overview_selection_and_initial_task_instruction(rig):
    rig.helper.config = {k:v for k,v in rig.helper.config.items() if k!='embodiment'}
    rig.ws.publish('task.json',dict(task_id='open_cabinet',task_prompt='Original instruction.'))
    answer = rig.helper.ask({'question':'How?'},deadline=time.monotonic()+20)
    assert answer['delivered']
    view = saved_view(rig)
    assert view['task']==dict(task_id='open_cabinet',task_prompt='Original instruction.')
    assert len(view['frames'])==6 and {f['view'] for f in view['frames']}=={'overview'}
    assert 'camera_labels' not in view
    assert '(overview)' in json.dumps(rig.client.calls) and '(Wrist)' not in json.dumps(rig.client.calls)


def test_franka_targeted_wrist_requires_matching_physical_sample(rig):
    rows = rig.frames
    for row in rows:row['timestamp_basis']='relative'
    rig.metadata['artifacts']['frames.json'] = rig.ws.publish('executions/'+EID+'/frames.json',rows)
    rig.ws.publish('executions/'+EID+'/execution.json',rig.metadata)
    rig.helper.state['executions'][EID]['context_ref'] = rig.helper._ref('executions/'+EID+'/execution.json')
    view = public_request_view(rig.helper,EID,{'reason':'agent_initiated_help'},question='Where?')
    assert view['request_kind']=='targeted'
    assert {f['view'] for f in view['frames']}=={'overview','left_wrist'}
    # No independent wrist index may be mistaken for the selected instant.
    for row in rows:
        if row['view']=='left_wrist':row['physical_sequence']+=1
    rig.metadata['artifacts']['frames.json'] = rig.ws.publish('executions/'+EID+'/frames.json',rows)
    rig.ws.publish('executions/'+EID+'/execution.json',rig.metadata)
    rig.helper.state['executions'][EID]['context_ref'] = rig.helper._ref('executions/'+EID+'/execution.json')
    view = public_request_view(rig.helper,EID,{'reason':'agent_initiated_help'},question='Where?')
    assert {f['view'] for f in view['frames']}=={'overview'}


@pytest.mark.parametrize('targeted', [False, True])
def test_franka_request_shows_all_four_views_within_budget(rig, targeted):
    from benchmarks.attention_harness.dev_agent_workspace import read_beneath
    for name in ('side','top'):
        for row in list(rig.frames):
            if row['view'] != 'left_wrist': continue
            filename = row['filename'].replace('left_wrist-', name+'-')
            raw = read_beneath(rig.ws.canonical, 'executions/'+EID+'/'+row['filename'], shared=True)
            rig.ws.publish('executions/'+EID+'/'+filename, raw)
            rig.frames.append(dict(row, filename=filename, view=name))
    if targeted:
        for row in rig.frames: row['timestamp_basis'] = 'relative'
    rig.metadata['artifacts']['frames.json'] = rig.ws.publish('executions/'+EID+'/frames.json',rig.frames)
    rig.ws.publish('executions/'+EID+'/execution.json',rig.metadata)
    rig.helper.state['executions'][EID]['context_ref'] = rig.helper._ref('executions/'+EID+'/execution.json')
    view = public_request_view(rig.helper,EID,{'reason':'agent_initiated_help'},question='Where?')
    assert {f['view'] for f in view['frames']} == {'overview','side','top','left_wrist'}
    assert len(view['frames']) <= 10
    assert view['camera_labels'] == {'overview':'Overview','side':'Side','top':'Top-down','left_wrist':'Wrist'}
    assert {'Overview frames','Side frames','Top-down frames','Wrist frames'} <= {
        item['label'] for item in display_request_view(view)['items']}
    if targeted:
        physical = {r['filename']:r['physical_sequence'] for r in rig.frames}
        sequences = {physical[f['filename']] for f in view['frames'] if f['view']=='overview'}
        assert all(physical[f['filename']] in sequences for f in view['frames'])


def test_franka_executor_exports_all_angles_to_broker_and_eval(rig, tmp_path):
    import shutil
    import threading
    from benchmarks.attention_harness.dev_agent_broker import Broker
    from benchmarks.attention_harness.dev_agent_eval import build_workspace
    root = tmp_path/'four-view-episode'
    make_episode(root)
    for view in ('side','top'):
        shutil.copytree(root/'recording_views/left_wrist', root/'recording_views'/view)
    def factory(**kwargs):
        def execute(*args, **unused):
            kwargs['episode_observer'](root)
            return dict(status='completed', recording={})
        return NS(execute=execute)
    executor = Executor(rig.helper.config, sim_python='/unused', runner_factory=factory)
    (rig.ws.private/'executions/e000002').mkdir()
    result = executor.execute(SOURCE, rig.ws.private/'executions/e000002', deadline=time.monotonic()+30)
    result['frames'] = list(result['frames'])
    for phase in ('initial','final'):
        result[phase+'_observation'] = dict(embodiment='franka', robot=dict(robot0_joint_pos=[0.]*7))
    assert {f['view'] for f in result['frames']} == {'overview','side','top','left_wrist'}
    broker = Broker.__new__(Broker)
    broker.workspace = rig.ws;broker.budget = NS(deadline=time.monotonic()+30)
    broker.closing = threading.Event();broker.agent_policy_version = 'agent-policy-v2'
    broker._execution('e000002', SOURCE, result, history=False)
    rows = json.loads((rig.ws.canonical/'executions/e000002/frames.json').read_bytes())
    assert {f['view'] for f in rows} == {'overview','side','top','left_wrist'}
    rig.ws.publish('versions/v0001/bundle.py', SOURCE)
    eval_ws = build_workspace(rig.ws, dict(version_id='v0001', execution_id='e000002'))
    assert all((eval_ws/f['filename']).is_file() for f in rows)


def test_openarm_projection_keeps_existing_fields_and_camera_rows():
    view = build_request_view(task=dict(task_id='open_cabinet',task_prompt='Open it.'),question='How?',frames=[])
    assert view['task']==dict(task_id='open_cabinet',task_prompt='Open it.') and 'camera_labels' not in view
    assert [item['label'] for item in display_request_view(view)['items'] if item['label'].endswith(' frames')]==[
        'Overview frames','Side frames','Top-down frames','Left wrist frames','Right wrist frames']


def test_reply_http_handler_requires_attention_token_without_opening_socket(rig,monkeypatch):
    from benchmarks.attention_harness import ui_server
    bridge = object.__new__(DailyDevV2)
    bridge.store = lambda eid: NS(cell=lambda key:rig.cell)
    monkeypatch.setattr(ui_server,'ThreadingHTTPServer',lambda address,handler:NS(handler=handler))
    monkeypatch.setattr(ui_server.secrets,'token_urlsafe',lambda n:'test-control-token')
    server = ui_server.create_server(dev_v2_bridge=bridge,port=0)
    folder = rig.ws.private/'help'/EID;folder.mkdir(parents=True)
    (folder/human.WAIT).write_text(json.dumps(dict(execution_id=EID,question='Where?',
        started_at=time.time(),deadline_at=time.time()+120,seconds=120)))
    body = json.dumps(dict(cell='cell',execution_id=EID,content=HINT,assisted=False)).encode()
    handler = object.__new__(server.handler)
    handler.server = server
    handler.path = '/api/dev-v2/experiments/'+EXP+'/help-reply'
    handler._lobby = lambda:False
    responses = []
    handler._json = lambda value,status=200:responses.append((value,status))
    handler.headers = {'Content-Type':'application/json','Content-Length':str(len(body))}
    handler.rfile = io.BytesIO(body)
    handler.do_POST()
    assert responses[-1][1]==403 and not (folder/human.OUTCOME).exists()
    handler.headers['X-Attention-Token']='test-control-token'
    handler.do_POST()
    assert responses[-1]==(dict(status='received',kind='reply'),200)
    assert json.loads((folder/human.OUTCOME).read_text())['content']==HINT
