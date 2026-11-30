"""The allow-list on its own: no sockets, no harness."""
import pytest

from remote_gateway import policy
from remote_gateway.config import Config, Limits

CELL = 'cells/' + 'a' * 64
LIMITS = Limits()
OPTIONS = dict(dev_v2=dict(profiles=[dict(task_id='open_cabinet', enabled=True), dict(task_id='turn_on_microwave', rules_profile='r5', enabled=True), dict(task_id='hidden', enabled=False)],
                           agent_policies=dict(policies=[dict(policy_id='autonomous'), dict(policy_id='reactive_help')]), authorization=dict(secret='x'), memory=dict(store='y'),
                           tasks=[dict(task_id='open_cabinet', uri='/home/someone/x')]), profiles=[dict(id='formal')], dev_loop=dict(model='m'))
MINE = [dict(credential_id='mine', provider='deepseek', base_url_host='api.deepseek.com')]
PARCC = lambda model='parcc/GLM': dict(credential='lab', provider='parcc', model=model)


def body(**changes):
    selection = dict(request_key='client-key-1', tasks=['open_cabinet'], seeds=[102], policies=['reactive_help'], mode='interactive', help_budget=2,
                     agent_limits=dict(versions=2, wall_seconds=3600), agent_provider=dict(roles=dict(dev=PARCC(), eval=PARCC(), advisor=PARCC('parcc/Qwen'))))
    selection.update(changes)
    return dict(selection=selection, start=True)


def rebuilt(value=None, user='u-1'):
    return policy.rebuild(value or body(), user=user, options=OPTIONS, limits=LIMITS, credentials=MINE)


@pytest.mark.parametrize('path', ['/a/../b', '/a/%2e%2e/b', '/a/%2E%2E/b', '/a/%252e%252e/b', '/a//b', '/a/%2f/b', '/a\\b', '/a/%5cb', '/a%00b', '/a\nb'])
def test_traversal_in_any_encoding_is_refused(path):
    assert not policy.safe_target(path)


def test_ordinary_paths_pass():
    assert policy.safe_target('/api/dev-v2/experiments/devexp-' + 'a' * 24 + '/cells/' + 'b' * 64 + '/view')


@pytest.mark.parametrize('suffix', [None, 'report', 'export.json', CELL + '/view', CELL + '/agent/view', CELL + '/live', CELL + '/live/frame',
                                    CELL + '/agent/files/replays/e1/abc/trim/overview.mp4', CELL + '/agent/files/compat/v1/trace.json'])
def test_what_an_owner_may_read(suffix):
    assert policy.readable(suffix)


@pytest.mark.parametrize('suffix', ['ledger.json', 'export.csv', 'fork-preview', 'approvals/x/decision', 'switch', CELL, CELL + '/files/policy.py', CELL + '/private/x',
                                    'cells/short/view', CELL + '/agent/files/.hidden/x', CELL + '/agent/files/a/.git/x', CELL + '/agent/filesx'])
def test_everything_else_is_not_readable(suffix):
    assert not policy.readable(suffix)


def test_a_selection_is_rebuilt_not_copied():
    extra = dict(goal_id='mine', goal_key='someone-elses', execution_target='real_robot', quota_stop_percent=1, wall_seconds=999999, wall_limit=999999, fork=dict(experiment_id='x'),
                 configuration=dict(cell_budget={}), planner_features=dict(memory=True), memory_authority='z', trace_visible=False, dev_reasoning_effort='high', agent_policy_version='agent-policy-v1')
    result = rebuilt(body(**extra))
    assert not set(extra) - {'goal_key', 'quota_stop_percent', 'wall_limit', 'agent_policy_version'} & set(result)
    assert result['agent_policy_version'] == 'agent-policy-v2'
    assert result['goal_key'].startswith('gw-u-1-') and result['quota_stop_percent'] == 90 and result['wall_limit'] == 21600
    assert result['model_source'] == 'codex' and result['dev_mode'] == 'agent' and result['budget_tier'] == 'dev'
    assert (result['dev_model'], result['eval_model'], result['advisor_model']) == ('parcc/GLM', 'parcc/GLM', 'parcc/Qwen')


def test_two_people_never_share_a_request_key():
    assert rebuilt(user='u-1')['request_key'] != rebuilt(user='u-2')['request_key']
    assert rebuilt()['request_key'] == rebuilt()['request_key']


def test_limits_default_to_the_default_and_cannot_pass_the_maximum():
    # No time limit on Remote: the wall field is the nominal value whatever is asked, and asking for more is not refused.
    assert rebuilt(body(agent_limits=None))['agent_limits'] == dict(versions=3, wall_seconds=21600)
    assert rebuilt(body(agent_limits=dict(versions=2, wall_seconds=7200)))['agent_limits'] == dict(versions=2, wall_seconds=21600)
    assert rebuilt(body(agent_limits=dict(versions=4, wall_seconds=3600)))['agent_limits'] == dict(versions=4, wall_seconds=21600)   # above the default, up to the maximum
    for change, code in ((dict(agent_limits=dict(versions=21, wall_seconds=3600)), 'invalid_versions'),
                         (dict(agent_limits=dict(versions=True, wall_seconds=3600)), 'invalid_versions'), (dict(seeds=['1']), 'invalid_seed')):
        with pytest.raises(policy.Refused) as refused:rebuilt(body(**change))
        assert refused.value.code == code


@pytest.mark.parametrize('caps',[{},dict(moving_executions=1,read_only_probes=2),dict(moving_executions=60000,read_only_probes=450000),dict(moving_executions=None,read_only_probes=None)])
def test_execution_and_probe_caps_are_optional_and_ignored(caps):
    result=rebuilt(body(agent_limits=dict(versions=15,wall_seconds=21600,**caps)))
    assert result['agent_limits']==dict(versions=15,wall_seconds=21600)


def test_old_gateway_config_caps_are_ignored(tmp_path):
    import json
    from remote_gateway.config import load
    path=tmp_path/'gateway.json'
    path.write_text(json.dumps(dict(state_dir=str(tmp_path),upstream='http://127.0.0.1:8870',ui_dir='ui',
        limits=dict(versions=15,moving_executions=60,read_only_probes=450))))
    config=load(path)
    assert config.limits.versions==15 and config.limits.help_requests==5
    assert not {'moving_executions','read_only_probes'} & config.limits.public().keys()


@pytest.mark.parametrize('roles,code', [
    (dict(dev=PARCC(), eval=PARCC()), 'roles_required'),                                                       # A missing role would fall back to lab Codex.
    (dict(dev=PARCC(), eval=PARCC(), advisor=dict(credential='lab', provider='openai', model='gpt-6.1-sol')), 'lab_source_not_offered'),
    (dict(dev=PARCC(), eval=PARCC(), advisor=dict(credential='theirs', provider='deepseek', model='x')), 'key_not_found'),
    (dict(dev=dict(credential='mine', provider='openai', model='x'), eval=PARCC(), advisor=PARCC()), 'key_not_found'),
    (dict(dev=PARCC(), eval=PARCC(), advisor=dict(credential='lab', provider='parcc', model=' ')), 'invalid_role')])
def test_no_role_can_reach_codex_or_someone_elses_key(roles, code):
    with pytest.raises(policy.Refused) as refused:rebuilt(body(agent_provider=dict(roles=roles)))
    assert refused.value.code == code


def test_a_saved_key_is_routed_with_its_own_provider():
    roles = dict(dev=dict(credential='mine', provider='deepseek', model=' m '), eval=PARCC(), advisor=PARCC())
    assert rebuilt(body(agent_provider=dict(roles=roles)))['agent_provider']['roles']['dev'] == dict(credential='mine', provider='deepseek', model='m')


def test_a_saved_key_that_reads_text_only_stays_declared():
    mine = lambda **more: dict(credential='mine', provider='deepseek', model='m', **more)
    roles = rebuilt(body(agent_provider=dict(roles=dict(dev=PARCC(), eval=PARCC(), advisor=mine(vision=False)))))['agent_provider']['roles']
    assert roles['advisor'] == mine(vision=False)
    roles = rebuilt(body(agent_provider=dict(roles=dict(dev=PARCC(), eval=PARCC(), advisor=mine(vision=True)))))['agent_provider']['roles']
    assert roles['advisor'] == mine()


def test_eval_always_takes_devs_source_and_model_the_advisor_is_its_own():
    """11-29 (owner, paper III): Eval is Dev's vision model in a separate context. A different Eval choice is not refused,
    it is replaced by Dev's (credential, provider, model); even someone else's key sent for Eval reaches nothing."""
    mine = dict(credential='mine', provider='deepseek', model='m')
    for sent in (PARCC(), dict(credential='theirs', provider='deepseek', model='x'), dict(credential='lab', provider='openai', model='gpt-6.1-sol')):
        roles = rebuilt(body(agent_provider=dict(roles=dict(dev=mine, eval=sent, advisor=PARCC()))))['agent_provider']['roles']
        assert roles['eval'] == roles['dev'] == mine and roles['advisor'] == PARCC()
    roles = rebuilt(body(agent_provider=dict(roles=dict(dev=PARCC(), eval=mine, advisor=mine))))['agent_provider']['roles']
    assert roles['eval'] == PARCC() and roles['advisor'] == mine


@pytest.mark.parametrize('change,code', [(dict(tasks=['hidden']), 'task_not_offered'), (dict(tasks=['nope']), 'task_not_offered'), (dict(tasks=['a', 'b']), 'single_run_required'),
                                         (dict(policies=['all']), 'policy_not_offered'), (dict(mode='diagnostic'), 'invalid_mode'), (dict(tasks=['turn_on_microwave']), 'task_not_offered')])
def test_only_what_is_offered_can_be_chosen(change, code):
    with pytest.raises(policy.Refused) as refused:rebuilt(body(**change))
    assert refused.value.code == code


def test_a_fixture_task_keeps_its_rules():
    assert rebuilt(body(tasks=['turn_on_microwave'], rules_profile='r5'))['rules_profile'] == 'r5'


def test_answers_lose_host_details_but_keep_the_pages_own_links():
    value = policy.scrub(dict(artifact_dir='/home/a/b', owner='x', runtime=dict(a=1), cells=[dict(key='k', uri='/tmp/x', error='failed at /home/someone/run/x.py: bad'), dict(uri='/api/dev-v2/y')]))
    assert value == dict(cells=[dict(key='k', error='failed at [host path]: bad'), dict(uri='/api/dev-v2/y')])
    # The agent view names its evidence relative to itself, and the page needs those names to show results and video.
    view = dict(artifact_dir='agent-view', versions=[dict(eval=dict(uri='agent-view/compat/v0001/eval.json'), trace=dict(uri='agent-view/compat/v0001/trace.json'))])
    assert policy.scrub(view) == view


def test_options_offer_only_agent_runs():
    value = policy.filter_options(OPTIONS, LIMITS)
    assert set(value) == {'dev_v2', 'hosted'} and 'authorization' not in value['dev_v2'] and 'memory' not in value['dev_v2']
    assert value['hosted']['limits']['versions'] == 20 and value['hosted']['limits']['defaultVersions'] == 3 and value['dev_v2']['goal_key'] == 'set-by-host'
    assert 'uri' not in value['dev_v2']['tasks'][0]


def test_lists_keep_only_ones_own_runs():
    listing = dict(runs=[dict(run_id='r')], launches=[1], dev_sessions=[dict(experiment_id='a', artifact_dir='/x'), dict(experiment_id='b')])
    assert policy.filter_runs(listing, {'a'}) == dict(runs=[], launches=[], dev_sessions=[dict(experiment_id='a')])


@pytest.mark.parametrize('state,active', [('running', 1), ('paused', 1), ('pausing', 1), ('planned', 0), ('completed', 0), ('failed', 0), ('needs_review', 0)])
def test_what_counts_as_a_run_in_progress(state, active):
    assert policy.active_runs(dict(dev_sessions=[dict(experiment_id='a', experiment_state=state), dict(experiment_id='b', experiment_state='running')]), {'a'}) == active


def test_the_log_shows_no_identifiers():
    path = '/api/dev-v2/experiments/devexp-' + 'a' * 24 + '/cells/' + 'b' * 64 + '/agent/files/replays/e1/x.mp4'
    assert policy.audit_route(path) == '/api/dev-v2/experiments/{experiment}/cells/{cell}/agent/files/{file}'
    assert policy.audit_route('/api/provider/credentials/my-key/test') == '/api/provider/credentials/{key}/test'


def test_settings_refuse_what_could_never_be_honoured(tmp_path):
    for bad in (dict(versions=21), dict(wall_seconds=1199), dict(wall_seconds=3601), dict(help_requests=0)):
        with pytest.raises(ValueError):Limits(**bad)
    with pytest.raises(ValueError, match='loopback'):Config(state_dir=tmp_path, upstream='http://127.0.0.1:1', ui_dir=tmp_path, listen_host='0.0.0.0')


def test_a_help_reply_is_rebuilt_from_named_fields():
    cell = 'a' * 64
    assert policy.help_reply(dict(cell=cell, execution_id='e000010', content='Lower it.', extra=1)) == dict(cell=cell, execution_id='e000010', content='Lower it.')
    assert policy.help_reply(dict(cell=cell, execution_id='e000010', content='Lower it.', assisted=True, replied_by='spoofed')) == dict(cell=cell, execution_id='e000010', content='Lower it.', assisted=True)
    with pytest.raises(policy.Refused):policy.help_reply(dict(cell=cell, execution_id='e000010', content='Lower it.', assisted='false'))
    assert policy.help_reply(dict(cell=cell, execution_id='e000010', skip=True, content='x')) == dict(cell=cell, execution_id='e000010', skip=True)
    for bad in (dict(cell='x', execution_id='e000010', content='a'), dict(cell=cell, execution_id='../x', content='a'), dict(cell=cell, execution_id='e000010', content=' '),
                dict(cell=cell, execution_id='e000010', content='a' * 2001), dict(cell=cell, execution_id='e000010'), []):
        with pytest.raises(policy.Refused):policy.help_reply(bad)


def test_only_an_interactive_run_waits_for_its_owner():
    made = lambda mode: policy.rebuild(body(mode=mode), user='u-1', options=OPTIONS, limits=LIMITS, credentials=MINE, manager=True)
    assert made('interactive')['human_reply_seconds'] == LIMITS.human_reply_seconds
    assert 'human_reply_seconds' not in made('experiment')


def test_who_answers_help_is_a_choice():
    # 11-20 (user): AI only, you first (then AI after the wait), or only you.
    made = lambda mode, **extra: policy.rebuild(body(mode=mode, **extra), user='u-1', options=OPTIONS, limits=LIMITS, credentials=MINE, manager=True)
    first = made('interactive')
    assert first['help_mode'] == 'human_first' and first['human_reply_seconds'] == LIMITS.human_reply_seconds
    ai = made('interactive', help_mode='ai')
    assert ai['help_mode'] == 'ai' and 'human_reply_seconds' not in ai
    only = made('interactive', help_mode='human_only')
    assert only['help_mode'] == 'human_only' and 'human_reply_seconds' not in only  # the harness gives it the longest wait
    assert 'help_mode' not in made('experiment') and 'help_mode' not in made('experiment', help_mode='ai')
    for bad in (dict(mode='experiment', help_mode='human_only'), dict(mode='experiment', help_mode='human_first'), dict(mode='interactive', help_mode='nobody')):
        with pytest.raises(policy.Refused):made(**bad)


def test_new_run_says_there_is_no_time_limit_whatever_an_old_config_says():
    limits = Limits(wall_seconds=1200, run_slots=3).public()
    assert limits['noTimeLimit'] is True and limits['wall'] == 21600 and limits['wallRange'].startswith('No time limit')
    # 11-09 (user): no 05 note; the 2-hour stop is in the wall field and 07 Queue explains the shared robot.
    assert limits['note'] == '' and '2 hours' in limits['wallRange']
    assert policy.rebuild(body(agent_limits=dict(versions=2, wall_seconds=1200)), user='u-1', options=OPTIONS, limits=Limits(wall_seconds=1200), credentials=MINE)['agent_limits']['wall_seconds'] == 21600


@pytest.mark.parametrize('slots', [0, 33, True])
def test_run_slots_are_a_small_positive_number(slots):
    with pytest.raises(ValueError):Limits(run_slots=slots)


def test_the_cover_leaves_out_this_machine():
    value = policy.filter_home(dict(running=[], readiness=dict(codex=dict(state='ready'), disk=dict(value='160G'), glm=dict(state='ready'), qwen=dict(state='down')),
                                    recent=[dict(experiment_id='e', planner_lock_sha256='a', deployment_kind='b', execution_profile='c', why='ok')]))
    assert set(value['readiness']) == {'glm', 'qwen'} and value['recent'] == [dict(experiment_id='e', why='ok')]


@pytest.mark.parametrize('query', ['run=x', 'run=devexp-' + 'a' * 24 + '&view=../x', 'run=devexp-' + 'a' * 24 + '&refresh=1', ''])
def test_a_cover_picture_is_asked_for_by_name_only(query):
    with pytest.raises(policy.Refused):policy.home_scene(query)
    

def test_a_cover_picture_keeps_only_its_run_and_view():
    assert policy.home_scene('run=devexp-' + 'a' * 24 + '&view=top') == '/api/home/scene?run=devexp-' + 'a' * 24 + '&view=top'


def _board(row, **options):
    return policy.board(dict(dev_sessions=[row]), owners={row['experiment_id']: 'u-1'}, nicknames={'u-1': 'Fox-1'}, queue=[], limits=Limits(), **{'viewer': 'u-1', **options})


def test_a_paused_run_says_paused_and_keeps_its_place():
    row = dict(experiment_id='devexp-' + 'b' * 24, state='planned', experiment_state='paused')
    board = _board(row)
    card = board['robot']['open'][0]
    assert card['state'] == 'paused' and card['robot'] == dict(state='paused') and board['robot']['running'] is None
    assert policy.active_runs(dict(dev_sessions=[row]), {row['experiment_id']}) == 1  # still counts toward the person's limit


def test_a_run_waiting_for_its_owner_says_so_in_the_lobby():
    wait = dict(deadline_at=1100, seconds=120, question='What next?', execution_id='e000001')
    row = dict(experiment_id='devexp-' + 'a' * 24, state='running', experiment_state='running', human_wait=wait)
    board = _board(row, now=1040)
    card = board['robot']['open'][0]
    assert board['robot']['running'] is None  # Waiting for a person is not using the robot.
    assert card['state'] == 'waiting_human' and card['help_waiting_seconds'] == 60 and card['waiting'] == dict(question='What next?')
    assert board['counts']['needs_you'] == 1
    assert _board(row, now=1040, viewer='u-2')['counts']['needs_you'] == 0  # Everyone sees the state; it needs only its owner.


def test_a_finished_run_is_not_waiting_whatever_the_row_still_says():
    row = dict(experiment_id='devexp-' + 'a' * 24, state='failed', experiment_state='failed', human_wait=dict(deadline_at=1, seconds=1))
    assert _board(row)['recent'][0]['state'] == 'finished'


def test_a_run_that_could_not_start_carries_the_reason():
    eid = 'devexp-' + 'a' * 24
    card = _board(dict(experiment_id=eid, state='planned', experiment_state='planned'), start_errors={eid: 'no GPU'})['recent'][0]
    assert card['state'] == 'created' and card['start_error'] == 'no GPU'


def test_the_lobby_shows_every_open_run_and_which_one_is_on_the_robot():
    rows = [dict(experiment_id='devexp-' + c * 24, state='running', experiment_state='running', created_at=n, robot=robot)
            for n, (c, robot) in enumerate([('a', dict(state='executing')), ('b', dict(state='waiting', ahead=1, since=5)), ('c', None)])]
    board = policy.board(dict(dev_sessions=rows), owners={r['experiment_id']: 'u-1' for r in rows}, nicknames={'u-1': 'Fox-1'}, queue=[], limits=Limits(run_slots=3), viewer='u-1')
    assert [c['robot'] for c in board['robot']['open']] == [dict(state='executing'), dict(state='waiting', ahead=1, reason=None), dict(state='thinking')]
    assert board['robot']['running']['experiment_id'] == 'devexp-' + 'a' * 24 and board['robot']['slots'] == 3 and board['robot']['waiting'] == 1
    assert board['counts']['running'] == 3


def test_a_place_in_line_has_no_time_estimate_because_runs_have_no_time_limit():
    rows = [dict(experiment_id='devexp-' + 'a' * 24, state='planned', experiment_state='planned')]
    board = policy.board(dict(dev_sessions=rows), owners={rows[0]['experiment_id']: 'u-1'}, nicknames={}, queue=[dict(experiment_id=rows[0]['experiment_id'], user_id='u-1')], limits=Limits(), viewer='u-1')
    assert board['queue'][0]['queue_position'] == 1 and board['queue'][0]['eta_start_seconds'] is None


def test_task_picker_pictures_and_manifest_are_the_only_new_ui_files():
    # 11-10 task picker: generated pictures + manifest under ui/tasks/, nothing else from that folder.
    assert policy.ui_asset('tasks/manifest.json') == 'application/json; charset=utf-8'
    assert policy.ui_asset('tasks/turn_on_microwave-101-start.jpg') == 'image/jpeg'
    assert policy.ui_asset('tasks/pick_place_counter_to_sink-102-done.jpg') == 'image/jpeg'
    assert policy.ui_asset('live.js') == 'text/javascript; charset=utf-8'
    for name in ('tasks/render-log.jsonl', 'tasks/../index.html', 'tasks/x-101-start.png', 'tasks/X-101-start.jpg',
                 'tasks/a/b-101-done.jpg', 'tasks/manifest.json.bak', 'index.html', 'tasks/'):
        assert policy.ui_asset(name) is None, name


def test_franka_task_pictures_have_a_separate_strict_allowlist():
    assert policy.ui_asset('tasks/franka/manifest.json') == 'application/json; charset=utf-8'
    for task in ('turn_on_microwave', 'task_365', 'a', 'a' * 64):
        for suffix in ('start', 'done'):
            assert policy.ui_asset(f'tasks/franka/{task}-{suffix}.jpg') == 'image/jpeg'
    for name in ('', 'manifest.json.bak', 'close_fridge-goal.jpg', 'close_fridge-start.png',
                 'close_fridge-start.jpeg', 'close_fridge-start.jpg.bak', 'CloseFridge-start.jpg',
                 '-start.jpg', 'a' * 65 + '-start.jpg', 'task-name-start.jpg',
                 '../manifest.json', '%2e%2e/manifest.json', 'a/b-start.jpg',
                 'render-log.jsonl', 'close_fridge-start.jpg\n'):
        assert policy.ui_asset('tasks/franka/' + name) is None, name
    # The local harness serves precisely the same additional names, without importing its runtime.
    import ast
    from pathlib import Path
    import re
    tree = ast.parse((Path(__file__).resolve().parents[2] / 'benchmarks/attention_harness/ui_server.py').read_text())
    assignment = next(n for n in tree.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == 'TASK_PICTURE' for t in n.targets))
    pattern = re.compile(ast.literal_eval(assignment.value.args[0]))
    for name in ('manifest.json', 'task_365-start.jpg', '../manifest.json', 'close_fridge-done.jpg',
                 'close_fridge-start.jpg.bak', 'a' * 65 + '-start.jpg'):
        asset = 'tasks/franka/' + name
        assert bool(pattern.fullmatch('/ui/' + asset)) == bool(policy.ui_asset(asset))


def test_franka_generator_manifest_assembly_needs_no_simulator():
    # Import guards let us check the public asset contract in the CPU-only policy suite.
    from types import SimpleNamespace
    from scripts.attentionbench import franka_task_pictures as pictures
    task = SimpleNamespace(id='turn_on_microwave', env_name='TurnOnMicrowave')
    instruction = 'Press the microwave start button.'
    entry = pictures.task_entry(task, instruction)
    result = pictures.manifest([entry])
    assert result['schema'] == 'attentionbench.task-picker.franka.v1'
    assert result['seed'] == 7 and result['scene_index'] == 0
    seed = result['tasks'][0]['seeds'][0]
    assert seed['seed'] == 7 and seed['pictures'] is True
    assert seed['start'] == 'franka/turn_on_microwave-start.jpg' and seed['done'] is None
    assert seed['sentence'] == pictures.task_text(task.id)['sentence'] and seed['marks'] == []
    assert seed['alt_start'].startswith('Example scene · ') and 'seed' not in seed['alt_start'].lower()
    assert seed['alt_start'].endswith(instruction) and seed['alt_done'] == ''
    assert policy.ui_asset('tasks/' + seed['start']) == 'image/jpeg'
    for text in ('', instruction):
        failed = pictures.task_entry(task, text, reason='rebuild/render: RuntimeError')['seeds'][0]
        assert failed['pictures'] is False and failed['reason'] == 'rebuild/render: RuntimeError'
        assert failed['start'] is None and failed['done'] is None and failed['marks'] == []
        assert failed['sentence'] == pictures.task_text(task.id)['sentence']


def test_franka_generator_single_task_is_json_only_and_does_not_write(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from types import SimpleNamespace
    from scripts.attentionbench import franka_task_pictures as pictures
    task = SimpleNamespace(id='close_fridge', env_name='CloseFridge')
    monkeypatch.setitem(sys.modules, 'benchmarks.attention_harness.franka365.tasks', SimpleNamespace(TASKS=[task]))
    calls = []

    def fresh(selected, out, write, keep_start=False):
        calls.append((selected, out, write))
        return pictures.task_entry(selected, 'Close the fridge.')

    monkeypatch.setattr(pictures, 'fresh', fresh)
    out = tmp_path / 'not-created'
    assert pictures.main(['--task', task.id, '--out', str(out)]) == 0
    assert calls == [(task, out, False)] and not out.exists()
    entry = json.loads(capsys.readouterr().out)
    assert entry['task_id'] == task.id and entry['seeds'][0]['sentence'] == pictures.task_text(task.id)['sentence']


def test_home_background_media_are_servable_and_nothing_else_in_media():
    assert policy.ui_asset('media/home-bg.mp4') == 'video/mp4'
    assert policy.ui_asset('media/home-bg-poster.jpg') == 'image/jpeg'
    for name in ('media/', 'media/../index.html', 'media/other.mp4', 'media/home-bg.mp4.bak'):
        assert policy.ui_asset(name) is None, name


def test_arm_motion_long_passes_and_nothing_else_does():
    # 11-12 (user): long arm moves on Remote too.
    assert 'arm_motion' not in rebuilt(body())
    assert 'arm_motion' not in rebuilt(body(arm_motion='short'))
    assert rebuilt(body(arm_motion='long'))['arm_motion'] == 'long'
    with pytest.raises(policy.Refused):
        rebuilt(body(arm_motion='fast'))


def test_extra_scene_confirmation_takes_only_two_extra_scenes():
    # 11-20 (user): on by default (the harness decides), and the only value a browser may send is {"extra": 2}.
    made = lambda **extra: policy.rebuild(body(mode='experiment', **extra), user='u-1', options=OPTIONS, limits=LIMITS, credentials=MINE, manager=True)
    assert 'cross_seed' not in made() and made(cross_seed={'extra': 2})['cross_seed'] == {'extra': 2}
    for bad in ({'extra': 3}, {'extra': 0}, None, True, {'extra': 2, 'pool': 'x'}, 2):
        with pytest.raises(policy.Refused):made(cross_seed=bad)


def test_a_run_gets_the_default_versions_and_may_ask_for_up_to_the_maximum():
    low, high = Limits(versions=5), Limits(versions=5, max_versions=20)
    assert high.public()['versions'] == 20 and high.public()['defaultVersions'] == 5
    with pytest.raises(ValueError):Limits(versions=6, max_versions=5)
    with pytest.raises(ValueError):Limits(max_versions=21)
    assert low.max_versions == 20 and low.versions == 5


# 11-22 (user): control permission is independent of help-reply ownership; audit identities stay private.
@pytest.mark.parametrize('viewer,manager,manage', [('u-1', False, True), ('u-2', False, False), ('u-m', True, True), (None, False, False)])
def test_board_manager_permissions_and_public_action(viewer, manager, manage):
    eid = 'devexp-' + 'b' * 24
    board = _board(dict(experiment_id=eid, state='paused'), viewer=viewer, manager=manager,
                   managed={eid:dict(action='pause', at=123, email='private@example.com', manager_id='secret')})
    card = board['robot']['open'][0]
    assert card['mine'] is (viewer == 'u-1') and card['manage'] is manage
    assert card['managed'] == dict(action='pause', at=123)
    assert board['me'] == (dict(nickname='Fox-1' if viewer == 'u-1' else None, manager=manager) if viewer else None)
    plain = _board(dict(experiment_id=eid, state='planned'))['recent'][0]
    assert plain['manage'] is True and 'managed' not in plain


def test_three_executing_runs_and_sim_capacity_are_all_listed():
    rows=[dict(experiment_id='devexp-'+c*24,state='running',created_at=i,robot=dict(state='executing')) for i,c in enumerate('abc')]
    board=policy.board(dict(dev_sessions=rows,sim=dict(slots=4,per_run=2)),owners={r['experiment_id']:'u-1' for r in rows},nicknames={},queue=[],viewer='u-1',limits=Limits())
    robot=board['robot']
    assert [c['experiment_id'] for c in robot['executing']]==[r['experiment_id'] for r in rows]
    assert robot['running']==robot['executing'][0]
    assert (robot['sim_slots'],robot['sim_per_run'],robot['sim_in_use'])==(4,2,3)
    assert policy.robot_state(dict(robot=dict(state='waiting',ahead=0,reason='gpu_memory')))==dict(state='waiting',ahead=0,reason='gpu_memory')
    assert _board(rows[0])['robot']['sim_slots'] is None


def test_sim_in_use_is_the_hosts_count_when_the_harness_gives_it():
    # Cross-seed scenes and the other harness hold simulators without an executing card of their own.
    rows=[dict(experiment_id='devexp-'+'a'*24,state='running',created_at=0,robot=dict(state='executing'))]
    board=policy.board(dict(dev_sessions=rows,sim=dict(slots=4,per_run=2,in_use=3)),owners={rows[0]['experiment_id']:'u-1'},nicknames={},queue=[],viewer='u-1',limits=Limits())
    assert board['robot']['sim_in_use']==3
    board=policy.board(dict(dev_sessions=rows,sim=dict(slots=4,per_run=2,in_use=None)),owners={rows[0]['experiment_id']:'u-1'},nicknames={},queue=[],viewer='u-1',limits=Limits())
    assert board['robot']['sim_in_use']==1


FRANKA = dict(tasks=[dict(id='close_fridge', env_name='CloseFridge', group='atomic_seen', horizon=900)],
              scene_count=3, seed=7, robot='PandaOmron', execution_arm='single')


def franka_rebuilt(**changes):
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    return policy.rebuild(body(embodiment='franka', tasks=['close_fridge'], seeds=[7], **changes),
                          user='u-1', options=options, limits=LIMITS, credentials=MINE, manager=True)


def test_franka_options_and_valid_selection():
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    assert policy.filter_options(options, LIMITS)['dev_v2']['franka'] == FRANKA
    for mode in ('interactive', 'experiment'):
        result = franka_rebuilt(mode=mode, cross_seed={'extra': 2})
        assert result['embodiment'] == 'franka' and result['tasks'] == ['close_fridge'] and result['seeds'] == [policy.FRANKA_SEED_PLACEHOLDER]
        assert result['dev_mode'] == 'agent' and result['mode'] == mode
        assert 'rules_profile' not in result and result['arm_motion'] == 'long'


@pytest.mark.parametrize('change,code', [
    (dict(tasks=['open_cabinet']), 'task_not_offered'),
    (dict(tasks=['unknown']), 'task_not_offered'),
    (dict(rules_profile='r5'), 'franka_unsupported'),
    (dict(rules_profile=None), 'franka_unsupported'),
    (dict(fixture={}), 'franka_unsupported'),
    (dict(fork={}), 'invalid_body'),
    (dict(memory_authority='x'), 'franka_unsupported'),
    (dict(cross_seed={'extra': 1}), 'invalid_body'),
])
def test_franka_refuses_unoffered_tasks_and_openarm_options(change, code):
    selection = body(embodiment='franka', tasks=['close_fridge'], seeds=[7])
    selection['selection'].update(change)
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    with pytest.raises(policy.Refused) as refused:
        policy.rebuild(selection, user='u-1', options=options, limits=LIMITS, credentials=MINE)
    assert refused.value.code == code


def test_openarm_result_stays_byte_identical_with_franka_offered():
    import json
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    for changes in ({}, dict(arm_motion='long'), dict(tasks=['turn_on_microwave'], rules_profile='r5')):
        expected = json.dumps(rebuilt(body(**changes)), separators=(',', ':'))
        for embodiment in ({}, dict(embodiment='openarm')):
            actual = policy.rebuild(body(**changes, **embodiment), user='u-1', options=options, limits=LIMITS, credentials=MINE)
            assert json.dumps(actual, separators=(',', ':')) == expected
    for value in ('unknown', None, {}, ['franka']):
        with pytest.raises(policy.Refused) as refused:rebuilt(body(embodiment=value))
        assert refused.value.code == 'invalid_embodiment'


def test_home_retains_public_franka_tab_identity_only_for_franka():
    recent = policy.filter_home(dict(recent=[dict(execution_profile='franka', task_id='close_fridge'),
                                           dict(execution_profile='legacy', task_id='open_cabinet')]))['recent']
    assert recent == [dict(task_id='close_fridge', embodiment='franka'), dict(task_id='open_cabinet')]


def test_franka_fork_payload_is_identifiers_only():
    fork = dict(experiment_id='devexp-'+'a'*24, cell='b'*64, version=2, carry='feedback')
    result = franka_rebuilt(mode='interactive', fork=fork)
    assert result['fork'] == fork and result['embodiment'] == 'franka'
    for change in ({'record': {'uri': '/tmp/secret', 'sha256': 'c'*64}}, {'version': True},
                   {'carry': 'memory'}, {'cell': 'invalid'}):
        with pytest.raises(policy.Refused):franka_rebuilt(mode='interactive', fork=dict(fork, **change))
    with pytest.raises(policy.Refused):franka_rebuilt(mode='experiment', fork=fork)


@pytest.mark.parametrize('seed', [0, 7, 19, 101, 9999, 2**32-1])
def test_franka_client_seed_is_ignored(seed):
    # 11-23 (user): the harness draws a random seed for every new Franka run; a client cannot choose one.
    selection = body(embodiment='franka', tasks=['close_fridge'], seeds=[seed])
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    result = policy.rebuild(selection, user='u', options=options, limits=LIMITS, credentials=MINE)
    assert result['seeds'] == [policy.FRANKA_SEED_PLACEHOLDER]


@pytest.mark.parametrize('sent', [dict(seeds=[-1]), dict(seeds=[2**32]), dict(seeds=['x']), dict(seeds=[]), dict(seeds=[1, 2]), dict()])
def test_franka_accepts_any_or_no_seed_from_old_and_new_clients(sent):
    selection = body(embodiment='franka', tasks=['close_fridge'], seeds=[7])
    selection['selection'].pop('seeds', None)
    selection['selection'].update(sent)
    options = dict(OPTIONS, dev_v2=dict(OPTIONS['dev_v2'], franka=FRANKA))
    assert policy.rebuild(selection, user='u', options=options, limits=LIMITS, credentials=MINE)['seeds'] == [policy.FRANKA_SEED_PLACEHOLDER]


def test_openarm_still_requires_and_validates_its_seed():
    for seeds in ([], [1, 2], [0], ['x']):
        selection = body(tasks=['pick_place_counter_to_sink'], seeds=seeds)
        with pytest.raises(policy.Refused):
            policy.rebuild(selection, user='u', options=OPTIONS, limits=LIMITS, credentials=MINE)

@pytest.mark.parametrize('motion', ['short', 'long'])
def test_franka_motion_uses_shared_selection_validation(motion):
    result = franka_rebuilt(arm_motion=motion)
    assert result['arm_motion'] == motion
    with pytest.raises(policy.Refused, match='Arm motion'):
        franka_rebuilt(arm_motion='fast')


def test_visitors_start_only_runs_where_help_happens_and_a_person_answers():
    # 11-24 (user): Remote is a playground; AI only, Zero shot, Demo first and frozen comparisons are the lab's (managers).
    made = lambda manager=False, **extra: policy.rebuild(body(**extra), user='u-1', options=OPTIONS, limits=LIMITS, credentials=MINE, manager=manager)
    assert made()['policies'] == ['reactive_help'] and made(help_mode='human_only')['help_mode'] == 'human_only'
    for bad in (dict(policies=['autonomous']), dict(help_mode='ai'), dict(mode='experiment')):
        with pytest.raises(policy.Refused) as refused:made(**bad)
        assert refused.value.code == 'lab_only'
        assert made(manager=True, **bad)


def test_remote_runs_have_no_help_cap():
    # 11-24 (user): whatever the page sends, the harness gets its unlimited help budget.
    for sent in (2, 21, None, 'x'):assert rebuilt(body(help_budget=sent))['help_budget'] == policy.UNLIMITED_HELP == 1000


def test_every_finished_run_has_its_card_in_the_run_list_while_the_lobby_lists_the_newest_40():
    # 11-28 (user: "补卡片要做"): runs past the newest 40 had no card, so the bundle leaderboard dropped them.
    rows = [dict(experiment_id=f'devexp-{i:024x}', state='completed', experiment_state='completed', created_at=i) for i in range(45)]
    owners = {r['experiment_id']: 'u-1' for r in rows}
    board = policy.board(dict(dev_sessions=rows), owners=owners, nicknames={'u-1': 'Fox-1'}, queue=[], limits=Limits(), viewer='u-1')
    assert [c['experiment_id'] for c in board['recent']] == [r['experiment_id'] for r in reversed(rows)][:policy.LOBBY_RECENT]
    assert len(board['earlier']) == 45 - policy.LOBBY_RECENT
    listed = policy.filter_runs(dict(dev_sessions=rows), owners, board)['dev_sessions']
    assert len(listed) == 45 and all(r['lobby']['person'] == 'Fox-1' for r in listed)
    assert 'earlier' not in policy.lobby_view(board) and policy.lobby_view(board)['recent'] == board['recent']


def test_a_person_message_is_rebuilt_from_named_fields():
    cell = 'a' * 64
    assert policy.person_message(dict(cell=cell, content='Go left.', by='spoofed')) == dict(cell=cell, content='Go left.', interrupt=False)
    assert policy.person_message(dict(cell=cell, content='Go left.', interrupt=True, compose_seconds=3)) == dict(cell=cell, content='Go left.', interrupt=True, compose_seconds=3)
    for bad in (dict(cell='x', content='a'), dict(cell=cell, content=' '), dict(cell=cell, content='a' * 2001), dict(cell=cell),
                dict(cell=cell, content='a', interrupt='yes'), dict(cell=cell, content='a', compose_seconds=-1), []):
        with pytest.raises(policy.Refused):policy.person_message(bad)


def test_visitors_may_choose_anytime():
    assert 'shared_help' in policy.VISITOR_POLICIES


def test_every_file_the_run_page_loads_is_servable():
    """11-29: hint_editor.js was added to the page but not to UI_ASSETS, so Remote answered 404 and the NEEDS YOU pen did nothing.
    Every script, stylesheet and icon index.html names must be servable, so the next new file fails here instead of on live."""
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[2] / 'benchmarks/attention_harness/ui/index.html').read_text(encoding='utf-8')
    names = set(re.findall(r'(?:src|href)="(?:/ui/|\./)?([A-Za-z0-9_./-]+\.(?:js|css|svg|png|jpg|webp))(?:[?#][^"]*)?"', html))
    assert 'hint_editor.js' in names and 'live.js' in names
    missing = sorted(n for n in names if policy.ui_asset(n) is None)
    assert not missing, missing


def test_a_run_that_continues_an_attempt_keeps_its_requested_eval():
    """11-29 (owner): only new runs are aligned; a fork keeps what it asked for (no history is rewritten)."""
    fork = dict(experiment_id='devexp-'+'a'*24, cell='b'*64, version=2, carry='feedback')
    mine = dict(credential='mine', provider='deepseek', model='m')
    roles = franka_rebuilt(mode='interactive', fork=fork, agent_provider=dict(roles=dict(dev=PARCC(), eval=mine, advisor=PARCC())))['agent_provider']['roles']
    assert roles['eval'] == mine and roles['dev'] == PARCC()
