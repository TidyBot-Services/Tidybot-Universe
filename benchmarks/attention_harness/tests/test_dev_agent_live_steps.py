"""11-25 (user): the run page's live steps read the running model turn's events.jsonl. Only the agent's own short messages
and a plain kind of each action leave the server; command text, outputs, prompts and reasoning never do."""
import json

from benchmarks.attention_harness.dev_agent_view import LIVE_ITEMS, live_action, live_activity


def write_turn(private, turn, events):
    folder = private/'turns'/turn
    folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in events) + '{"type": "item.started", "item": {"id"')


def command(n, text, *, done=True, code=0):
    item = dict(id=f'item_{n}', type='command_execution', command=f"/bin/bash -lc '{text}'", aggregated_output='SECRET OUTPUT', status='completed' if done else 'in_progress')
    started = dict(type='item.started', item=dict(item, status='in_progress'))
    return [started, dict(type='item.completed', item=dict(item, exit_code=code))] if done else [started]


def test_only_words_and_plain_action_kinds_leave_the_server(tmp_path):
    events = [dict(type='turn.started'),
              dict(type='item.completed', item=dict(id='item_0', type='reasoning', text='PRIVATE REASONING')),
              dict(type='item.completed', item=dict(id='item_1', type='agent_message', text='I will read the task in /home/qifei/ab-live-data/x first.')),
              *command(2, 'cat task.json; ls executions'), *command(3, 'sed -n 1,40p docs/sdk.md'),
              *command(4, 'cat > work/main.py <<EOF\nprint(1)\nEOF'),
              dict(type='item.completed', item=dict(id='item_5', type='file_change', changes=[dict(path='/home/qifei/secret/work/main.py')], status='completed')),
              *command(6, 'OPENBLAS_NUM_THREADS=1 python scratch/review.py', code=1),
              *command(7, '/usr/bin/python3 docs/devtool.py run --skill work/main.py', done=False)]
    write_turn(tmp_path, 't000002', events)
    live = live_activity(tmp_path, 't000002', 123.0)
    assert live['turn'] == 't000002' and live['started_at'] == 123.0
    assert [(i['kind'], i.get('text') or (i['label'], i['state'], i['n'])) for i in live['items']] == [
        ('say', 'I will read the task in [host path] first.'),
        ('act', ('Looked at files', 'done', 2)),
        ('act', ('Edited files', 'done', 2)),
        ('act', ('Ran a script', 'failed', 1)),
        ('act', ('Started a practice run', 'running', 1))]
    text = json.dumps(live)
    for hidden in ('SECRET OUTPUT', 'PRIVATE REASONING', 'task.json', 'devtool', 'main.py', 'scratch', '/home/qifei'):
        assert hidden not in text, hidden


def test_the_latest_words_stay_in_view_and_items_are_capped(tmp_path):
    events = [dict(type='item.completed', item=dict(id='item_0', type='agent_message', text='Planning the grasp. ' * 40))]
    for n in range(1, 30):events += command(n, 'python -' if n % 2 else 'ls')
    write_turn(tmp_path, 't000001', events)
    items = live_activity(tmp_path, 't000001')['items']
    assert len(items) == LIVE_ITEMS and items[0]['kind'] == 'say' and len(items[0]['text']) <= 320 and items[0]['text'].endswith('…')


def test_bad_turn_names_and_missing_logs_give_nothing(tmp_path):
    assert live_activity(tmp_path, '../x') is None and live_activity(tmp_path, 't000009') is None


def test_robot_tool_kinds():
    tool = lambda sub: live_action(dict(type='command_execution', command=f'/usr/bin/python3 docs/devtool.py {sub} --x 1'))
    assert [tool(s) for s in ('submit', 'observe', 'segment_camera_3d', 'ik_check', 'wait', 'mystery')] == [
        'Submitted a version', 'Looked through the robot camera', 'Located objects in the camera view', 'Checked the arm can reach',
        'Waited for the robot', 'Used the robot tools']


def test_a_receipt_that_is_not_a_process_record_belongs_to_no_live_process():
    """11-25: stage 2 once wrote a `null` worker receipt; reading it refused every later start with a TypeError."""
    from benchmarks.attention_harness.dev_loop import owner_alive, process_identity
    assert owner_alive(process_identity())
    for bad in (None, [], 'x', {}, {'pid': None}, {'pid': '1'}):
        assert owner_alive(bad) is False, bad
