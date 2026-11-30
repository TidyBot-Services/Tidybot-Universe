"""The crowd test's own parts, without a browser. The browser run itself is `python -m remote_gateway.simtest.run_sim`."""
import hashlib
import hmac
import http.client
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

from remote_gateway.config import Limits, load
from remote_gateway.simtest import cleanup, fake_harness, monitor, run_sim, sim_users
from remote_gateway.upstream import control_token
from remote_gateway.tests.test_gateway import transport  # noqa: F401 (socket-free HTTP fixture)

SECRET = b's' * 48
BEGIN = dict(kind='begin', at=1, people=[dict(lane='U1', name='甲', story='认真回复'), dict(lane='G1', name='乙', story='访客')])
LAB = dict(credential='lab', provider='parcc', model='parcc/GLM')
SELECTION = dict(request_key='client-key-1', policies=['reactive_help'], seeds=[101], tasks=['open_cabinet'], mode='interactive', human_reply_seconds=30, agent_provider=dict(roles=dict(dev=LAB, eval=LAB, advisor=LAB)))


def state(card, **extra):
    return dict(kind='state', lane='U1', at=2, run_id='r', page={**dict(lobby=True, card=card, reply=False, viewing='r'), **extra})


def test_a_lane_follows_what_the_page_said():
    folded = monitor.fold([BEGIN, state(dict(state='queued', position=3)), dict(state(dict(state='running')), at=5), dict(state(dict(state='running'), reply=True), at=6)])
    lane = folded['lanes'][0]
    assert lane['status'] == 'reply' and [s['status'] for s in lane['segments']] == ['queued', 'running', 'reply']
    assert folded['lanes'][0]['segments'][0]['to'] == 5


def test_a_reply_form_on_someone_elses_run_is_not_my_wait():
    row = dict(state(dict(state='queued', position=1), reply=True));row['page']['viewing'] = 'other'
    assert monitor.fold([BEGIN, row])['lanes'][0]['status'] == 'queued'


@pytest.mark.parametrize('row', [
    dict(kind='problem', lane='U1', at=2, source='x', message='y'),
    dict(kind='http', lane='U1', at=2, status=429, route='/api/lobby', method='GET', expected=False),
    dict(kind='check', lane='U1', at=2, check='c', ok=False),
    dict(kind='done', lane='U1', at=2, ok=False, error='e')])
def test_every_kind_of_failure_shows_and_fails_the_test(row):
    folded = monitor.fold([BEGIN, row, dict(kind='end', at=3)])
    assert folded['problems'] and folded['lanes'][0]['problems']
    assert monitor.verdict(folded)['verdict'] == 'fail'


def test_expected_refusals_and_frame_races_are_counted_but_do_not_fail():
    rows = [BEGIN, dict(kind='http', lane='U1', at=2, status=404, route='/x', method='POST', expected=True), dict(kind='http', lane='U1', at=2, status=409, route='/live/frame', method='GET', expected=False, level='notice'),
            dict(kind='done', lane='U1', at=3, ok=True), dict(kind='done', lane='G1', at=3, ok=True), dict(kind='end', at=4)]
    totals = monitor.verdict(monitor.fold(rows))
    assert totals['verdict'] == 'pass' and totals['expected_refusals'] == 1 and totals['notices'] == 1


def test_no_verdict_before_the_end_and_a_violation_always_fails():
    folded = monitor.fold([BEGIN])
    assert monitor.verdict(folded)['verdict'] == 'running'
    assert monitor.verdict(folded, [dict(started='a')])['verdict'] == 'fail'


def test_a_stopped_test_says_why():
    assert monitor.fold([BEGIN, dict(kind='guard', at=2, message='磁盘低于底线')])['problems'][0]['source'] == '测试叫停'


def test_reading_the_sim_lock_never_takes_it(tmp_path):
    import fcntl
    path = tmp_path / 'sim.lock';path.touch()
    assert monitor.lock_holder(path)['state'] == '空闲'
    with open(path, 'a') as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)  # Would raise if the reader had kept it.
        assert monitor.lock_holder(path)['state'] == '占用中'
    assert monitor.lock_holder(None)['state'] == '未使用'


def test_invite_codes_never_reach_the_log(tmp_path):
    log = sim_users.Log(tmp_path / 'e.jsonl', ['secret-code-123'])
    log.write(lane='U1', kind='problem', message='bad code secret-code-123')
    assert 'secret-code-123' not in (tmp_path / 'e.jsonl').read_text(encoding='utf-8')


def test_no_limit_lives_in_the_test_instance_and_nowhere_else(tmp_path):
    path = run_sim.gateway_config(tmp_path, port=8871, upstream='http://127.0.0.1:8872')
    limits = load(path).limits
    assert (limits.runs_per_day, limits.versions, limits.help_requests, limits.wall_seconds, limits.active_runs, limits.run_slots) == (100000, 10, 10, 21600, 1000, 3)
    assert limits.requests_per_second >= 100000 and limits.live_requests_per_second >= 100000 and limits.logins_per_hour >= 100000
    assert Limits() == Limits(versions=3, wall_seconds=3600, help_requests=5, runs_per_day=5, active_runs=2, run_slots=5, requests_per_second=10, request_burst=60, live_requests_per_second=30, live_request_burst=120, logins_per_hour=10)


CODEX = dict(credential='lab', provider='openai', model='gpt-6.1-sol')
GATEWAY_OPTIONS = dict(dev_v2=dict(profiles=[dict(task_id='open_cabinet', enabled=True)], agent_policies=dict(policies=[dict(policy_id='reactive_help')])))


def test_gateway_run(monkeypatch, **roles):
    """A run as the test gateway builds it from the form's roles."""
    from remote_gateway import policy
    from remote_gateway.simtest.codex_gateway import with_lab_codex_roles, with_test_roles
    monkeypatch.setattr(policy, '_roles', with_lab_codex_roles(policy._roles))
    body = dict(selection=dict(SELECTION, help_budget=1, agent_provider=dict(roles=dict(dict(dev=LAB, eval=LAB, advisor=LAB), **roles))))
    return with_test_roles(policy.rebuild)(body, user='u-1', options=GATEWAY_OPTIONS, limits=Limits(), credentials=[])
test_gateway_run.__test__ = False


def test_the_test_gateway_runs_parcc_when_the_person_picks_parcc(monkeypatch):
    from benchmarks.attention_harness.dev_agent_config import configuration
    made = test_gateway_run(monkeypatch)
    assert made['agent_provider']['roles'] == dict(dev=LAB, eval=LAB, advisor=LAB)
    assert made['dev_model'] == made['eval_model'] == made['advisor_model'] == 'parcc/GLM' and made['quota_stop_percent'] == 77
    final = configuration(made)
    assert final['dev_model'] == 'parcc/GLM' and final['eval_agent']['model'] == final['advisor_proxy']['model'] == 'parcc/GLM'


def test_the_test_gateway_runs_gpt_6_1_sol_high_when_the_person_picks_lab_codex(monkeypatch):
    from benchmarks.attention_harness.dev_agent_config import configuration, provider_roles
    made = test_gateway_run(monkeypatch, dev=CODEX, eval=CODEX, advisor=CODEX)
    assert made['dev_model'] == made['eval_model'] == made['advisor_model'] == 'gpt-6.1-sol'
    assert made['dev_reasoning_effort'] == 'high' and made['quota_stop_percent'] == 77
    assert [provider_roles(made['agent_provider'])['roles'][r]['provider'] for r in ('dev', 'eval', 'advisor')] == ['openai'] * 3
    final = configuration(made)
    assert final['quota_stop_percent'] == 77 and final['dev_model'] == 'gpt-6.1-sol' and final['dev_reasoning_effort'] == 'high'
    assert final['eval_agent']['model'] == final['advisor_proxy']['model'] == 'gpt-6.1-sol'


def test_the_test_gateway_keeps_dev_and_advisor_where_the_person_put_them_and_eval_follows_dev(monkeypatch):
    # 11-29 (owner, paper III): Eval is Dev's source and model; a Codex Dev makes a real Codex Eval (no placeholder left)
    made = test_gateway_run(monkeypatch, dev=CODEX)
    assert made['agent_provider']['roles'] == dict(dev=CODEX, eval=CODEX, advisor=LAB) and (made['dev_model'], made['eval_model']) == ('gpt-6.1-sol', 'gpt-6.1-sol')
    made = test_gateway_run(monkeypatch, eval=CODEX)
    assert made['agent_provider']['roles'] == dict(dev=LAB, eval=LAB, advisor=LAB), 'an Eval-only Codex choice follows Dev back to the lab'
    made = test_gateway_run(monkeypatch, advisor=dict(CODEX))
    assert made['agent_provider']['roles'] == dict(dev=LAB, eval=LAB, advisor=CODEX)


def test_the_test_gateway_offers_only_its_one_codex_model(monkeypatch):
    from remote_gateway.policy import Refused
    with pytest.raises(Refused, match='gpt-6.1-sol only'):test_gateway_run(monkeypatch, dev=dict(CODEX, model='gpt-6-astra'))
    with pytest.raises(Refused):test_gateway_run(monkeypatch, advisor=dict(CODEX, credential='someone-else'))
    # an Eval choice is replaced by Dev's, so a wrong one there is not refused (11-29, paper III)
    assert test_gateway_run(monkeypatch, eval=dict(CODEX, credential='someone-else'))['agent_provider']['roles']['eval'] == LAB


def test_the_test_gateway_tells_the_page_and_the_public_gateway_still_refuses_codex():
    from remote_gateway import policy
    from remote_gateway.simtest.codex_gateway import with_test_options
    offered = with_test_options(policy.filter_options)(GATEWAY_OPTIONS, Limits())
    assert offered['hosted']['lab_codex'] == dict(model='gpt-6.1-sol', reasoning_effort='high', quota_stop_percent=77, run_token_caps=dict(before_first_version_m=100, without_version_m=50, total_m=200))
    assert 'limits' in offered['hosted']
    assert 'lab_codex' not in policy.filter_options(GATEWAY_OPTIONS, Limits())['hosted']  # The public page lists no Codex.
    body = dict(selection=dict(SELECTION, help_budget=1, agent_provider=dict(roles=dict(dev=CODEX, eval=LAB, advisor=LAB))))
    with pytest.raises(policy.Refused, match='Only the lab PARCC'):policy.rebuild(body, user='u-1', options=GATEWAY_OPTIONS, limits=Limits(), credentials=[])
    body = dict(selection=dict(SELECTION, help_budget=1))
    assert policy.rebuild(body, user='u-1', options=GATEWAY_OPTIONS, limits=Limits(), credentials=[])['quota_stop_percent'] == 90  # The public gateway is untouched.


def test_the_harness_caps_a_run_at_the_tokens_the_page_quotes():
    from benchmarks.attention_harness.dev_agent_token_caps import TOKENS_BEFORE_FIRST_VERSION, TOKENS_PER_RUN, TOKENS_WITHOUT_VERSION
    from remote_gateway.simtest import codex_gateway
    assert codex_gateway.RUN_TOKEN_CAPS == dict(before_first_version_m=TOKENS_BEFORE_FIRST_VERSION // 10**6, without_version_m=TOKENS_WITHOUT_VERSION // 10**6, total_m=TOKENS_PER_RUN // 10**6) == dict(before_first_version_m=100, without_version_m=50, total_m=200)


def test_a_run_shown_as_prepared_for_a_moment_is_not_a_lost_start():
    from remote_gateway.simtest.sim_users import START_GRACE_SECONDS, start_lost
    assert not start_lost('PREPARED / NOT STARTED', 3)
    assert start_lost('✕ DID NOT START', 0) and start_lost('PREPARED / NOT STARTED', START_GRACE_SECONDS)


def test_the_disk_check_survives_files_that_vanish_but_not_a_missing_total(tmp_path, monkeypatch):
    from remote_gateway.simtest import run_sim
    bin_dir = tmp_path / 'bin';bin_dir.mkdir()
    du = bin_dir / 'du';du.write_text('#!/bin/sh\necho "du: cannot access x: No such file or directory" >&2\necho "8192\t$2"\nexit 1\n');du.chmod(0o755)
    monkeypatch.setenv('PATH', f'{bin_dir}:{os.environ["PATH"]}')
    assert run_sim.host_disk('', tmp_path)[1] == 8192  # du walked past a file a run had just deleted.
    du.write_text('#!/bin/sh\nexit 1\n')
    with pytest.raises(IndexError):run_sim.host_disk('', tmp_path)  # No total at all: the guard treats this as over the limit.


def sign(owner, method, target, body=b''):
    now = str(int(time.time()))
    mac = hmac.new(SECRET, '\n'.join((owner, now, method, target, hashlib.sha256(body).hexdigest())).encode(), hashlib.sha256).hexdigest()
    return {'X-Attention-Owner': owner, 'X-Attention-Gateway-Auth': f'v1.{now}.{mac}', 'X-Attention-Token': control_token(SECRET), 'Content-Type': 'application/json'}


@pytest.fixture
def fake(transport,monkeypatch):
    from remote_gateway import server as gateway_server
    monkeypatch.setattr(fake_harness,'ThreadingHTTPServer',gateway_server.ThreadingHTTPServer)
    world = fake_harness.World(speed=100, secret=SECRET, tries=1, try_seconds=50, think_seconds=1)
    server = fake_harness.create_server(0, world)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield world, server.server_address[1]
    server.shutdown();server.server_close()


def call(port, method, path, value=None, *, owner='u-1', signed=True):
    body = json.dumps(value).encode() if value is not None else b''
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    connection.request(method, path, body=body or None, headers=sign(owner, method, path, body) if signed else {})
    response = connection.getresponse();raw = response.read();connection.close()
    return response.status, json.loads(raw)


def made(port, key, owner='u-1'):
    return call(port, 'POST', '/api/dev-v2/experiments', dict(selection=dict(SELECTION, request_key=key)), owner=owner)[1]['experiment_id']


def test_the_fake_host_refuses_anything_unsigned(fake):
    assert call(fake[1], 'GET', '/api/runs', signed=False)[0] == 401


def test_more_open_runs_than_slots_is_a_violation(fake):
    world, port = fake;world.slots = 2
    runs = [made(port, f'client-key-{n}', f'u-{n}') for n in range(3)]
    assert [call(port, 'POST', f'/api/dev-v2/experiments/{r}/run', {}, owner=f'u-{n}')[0] for n, r in enumerate(runs)] == [200, 200, 409]
    assert world.summary()['violations'][0]['started'] == runs[2] and world.summary()['peak_open'] == 2


def wait_for(test, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if test():return True
        time.sleep(.02)
    return False


def test_open_runs_take_turns_on_the_robot_first_come_first_served_and_waiting_is_not_counted(fake):
    world, port = fake;world.sim_slots = 2;world.tries = 2;world.try_seconds = 30;world.think_seconds = .5  # At speed 100: Tries of .3 s, thinking .005 s.
    runs = [made(port, f'client-key-{n}', f'u-{n}') for n in range(3)]
    for n, r in enumerate(runs):assert call(port, 'POST', f'/api/dev-v2/experiments/{r}/run', {}, owner=f'u-{n}')[0] == 200
    seen = []
    def look():
        rows = call(port, 'GET', '/api/runs')[1]['dev_sessions']
        seen.append({row['experiment_id']: (row.get('robot') or {}).get('state') for row in rows})
        return all(world.runs[r].state == 'failed' for r in runs)
    assert wait_for(look, 20)
    summary = world.summary()
    assert summary['violations'] == [] and summary['peak_open'] == 3
    grants = summary['grants']
    assert len(grants) == 6 and grants[:3] == runs  # Everyone's first Try before anyone's second: a run that just used the robot goes behind.
    assert all(a != b for a, b in zip(grants, grants[1:]))
    assert any(list(states.values()).count('waiting') >= 1 and list(states.values()).count('executing') == 2 for states in seen)
    assert all(list(states.values()).count('executing') <= 2 for states in seen)
    waited = world.runs[runs[2]].waited;assert waited > .1
    view = world.view(world.runs[runs[2]])['agent']
    assert view['wall_limit'] is None and view['sim_wait_seconds'] == round(waited)


def test_a_stalled_run_ends_itself_with_no_progress_not_as_a_cancel(fake):
    world, port = fake;world.no_progress_seconds = 50;world.fault = dict(stall='u-1')
    run = made(port, 'client-key-1');call(port, 'POST', f'/api/dev-v2/experiments/{run}/run', {})
    assert wait_for(lambda:world.runs[run].state != 'running', 5)
    assert (world.runs[run].state, world.runs[run].reason) == ('failed', 'no_progress') and 'no new execution' in world.runs[run].stop_detail


def test_through_the_real_gateway_three_runs_open_and_the_fourth_waits_for_a_slot(fake, tmp_path):
    from remote_gateway.config import load
    from remote_gateway.server import Gateway
    world, port = fake;world.sim_slots = 2;world.tries = 1;world.try_seconds = 200;world.think_seconds = 1
    config = run_sim.gateway_config(tmp_path, port=8899, upstream=f'http://127.0.0.1:{port}', slots=3)
    (tmp_path / 'gateway-state').mkdir(mode=0o700);secret = tmp_path / 'gateway-state/gateway.secret';secret.write_bytes(SECRET);secret.chmod(0o600)
    gateway = Gateway(load(config))
    runs = [made(port, f'client-key-{n}', f'u-{n}') for n in range(4)]
    for n, r in enumerate(runs):gateway.store.record_run(r, f'u-{n}', 'local');gateway.store.enqueue(r, f'u-{n}')
    for _ in range(4):gateway.dispatch()
    assert [world.runs[r].state for r in runs] == ['running'] * 3 + ['planned'] and [q['experiment_id'] for q in gateway.store.queue()] == [runs[3]]
    assert wait_for(lambda:any((c['robot'] or {}).get('state') == 'waiting' for c in gateway.board('u-0')['robot']['open']), 30)  # 11-30: 5 s failed once on a busy host (suite 270 s vs 174 s)
    board = gateway.board('u-0')
    assert len(board['robot']['open']) == 3 and board['robot']['running'] is not None and board['robot']['slots'] == 3
    assert wait_for(lambda:world.runs[runs[0]].state == 'failed', 30)
    gateway.starting.clear()  # Past the 30 s start allowance, without waiting for it.
    assert gateway.dispatch()[:2] == (runs[3], 200) and world.summary()['violations'] == []


def test_a_run_asks_then_takes_one_reply_only(fake):
    world, port = fake
    run = made(port, 'client-key-1');call(port, 'POST', f'/api/dev-v2/experiments/{run}/run', {})
    deadline = time.time() + 5
    while time.time() < deadline and not world.runs[run].wait:time.sleep(.02)
    body = dict(cell='c' * 64, execution_id='e000001', content='lower')
    assert call(port, 'POST', f'/api/dev-v2/experiments/{run}/help-reply', body)[0] == 200
    assert call(port, 'POST', f'/api/dev-v2/experiments/{run}/help-reply', body)[0] == 409
    assert world.runs[run].helped[0]['provider'] == 'human'


def test_cleanup_touches_only_this_tests_runs(tmp_path):
    database = tmp_path / 'g.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE runs(experiment_id TEXT, created_at REAL)')
        db.executemany('INSERT INTO runs VALUES(?,1)', [('devexp-' + 'a' * 24,), ('../../home',)])
    root = tmp_path / 'runs';(root / ('devexp-' + 'a' * 24)).mkdir(parents=True);(root / ('devexp-' + 'b' * 24)).mkdir()
    command = [sys.executable, '-m', 'remote_gateway.simtest.cleanup', '--database', str(database), '--run-root', str(root)]
    assert '没有删除' in subprocess.run(command, capture_output=True, text=True, check=True).stdout
    assert (root / ('devexp-' + 'a' * 24)).exists()
    subprocess.run(command + ['--delete'], capture_output=True, text=True, check=True)
    assert not (root / ('devexp-' + 'a' * 24)).exists() and (root / ('devexp-' + 'b' * 24)).exists()


@pytest.mark.parametrize('extra, words', [([], '没有放行'), (['--release-commit', 'deadbeef'], '没有放行')])
def test_real_mode_needs_a_release(tmp_path, extra, words):
    done = subprocess.run([sys.executable, '-m', 'remote_gateway.simtest.run_sim', '--dir', str(tmp_path), '--real', *extra], capture_output=True, text=True)
    assert done.returncode != 0 and words in done.stderr


def test_a_run_left_in_the_line_or_on_the_robot_at_the_end_is_an_error_and_is_stopped(fake, tmp_path):
    from remote_gateway.config import load
    from remote_gateway.server import Gateway
    world, port = fake
    config = run_sim.gateway_config(tmp_path, port=8899, upstream=f'http://127.0.0.1:{port}')
    (tmp_path / 'gateway-state').mkdir(mode=0o700);secret = tmp_path / 'gateway-state/gateway.secret';secret.write_bytes(SECRET);secret.chmod(0o600)
    store = Gateway(load(config)).store
    waiting, running, gone = made(port, 'waiting'), made(port, 'running'), made(port, 'someone-elses')
    for run in (waiting, running):store.record_run(run, 'u-1', 'local')
    store.enqueue(waiting, 'u-1')
    assert call(port, 'POST', f'/api/dev-v2/experiments/{running}/run', {})[0] == 200
    left = run_sim.sweep(config, tmp_path / 'events.jsonl', [], settle_seconds=0)
    assert sorted(left) == sorted([(waiting, '在排队'), (running, '在运行')]) and store.queue() == []
    assert world.runs[running].state == 'cancelled' and world.runs[gone].state != 'cancelled'  # Only this test's own runs.
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    folded = monitor.fold([BEGIN, *rows, dict(kind='end', at=time.time())])
    totals = monitor.verdict(folded)
    assert totals['errors'] == 2 and totals['verdict'] == 'fail' and {p['source'] for p in folded['problems']} == {'遗留 run'}


def test_a_help_request_that_never_reached_anyone_is_an_error_with_the_hosts_reason(tmp_path):
    from remote_gateway.simtest import run_sim
    run_id = 'devexp-' + 'c' * 24
    agent = tmp_path / 'runs' / run_id / 'artifacts' / run_id / 'cells' / ('d' * 64) / 'agent'
    (agent / 'ws' / 'history').mkdir(parents=True);(agent / 'private' / 'help' / 'e000002').mkdir(parents=True)
    rows = [dict(execution_id='e000001', decision=dict(action='request'), delivered=True, status='completed'),
            dict(execution_id='e000002', decision=dict(action='request'), delivered=False, status='unavailable', reason='public_view_unavailable'),
            dict(execution_id='e000003', decision=dict(action='none'), delivered=False)]
    (agent / 'ws' / 'history' / 'help.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    (agent / 'private' / 'help' / 'e000002' / 'error.json').write_text(json.dumps(dict(error='evaluation-derived text rejected at Dev boundary')))
    events = tmp_path / 'events.jsonl'
    events.write_text(json.dumps(dict(lane='U7', kind='state', run_id=run_id)) + '\n' + json.dumps(dict(lane='G1', kind='state', run_id=run_id)) + '\n')
    assert run_sim.help_checks(tmp_path / 'runs', events, []) == 1
    problem = json.loads(events.read_text().splitlines()[-1])
    assert problem['lane'] == 'U7' and problem['level'] == 'error' and problem['source'] == '求助没送到'
    assert 'e000002' in problem['message'] and 'Dev boundary' in problem['message']


def test_a_holder_killed_on_the_robot_is_taken_over_and_the_others_go_on(fake):
    world, port = fake;world.tries = 2;world.try_seconds = 30;world.think_seconds = .5;world.fault = dict(kill_holder='u-0')
    runs = [made(port, f'client-key-{n}', f'u-{n}') for n in range(2)]
    for n, r in enumerate(runs):assert call(port, 'POST', f'/api/dev-v2/experiments/{r}/run', {}, owner=f'u-{n}')[0] == 200
    assert wait_for(lambda:all(world.runs[r].state != 'running' for r in runs), 20)
    summary = world.summary()
    assert (world.runs[runs[0]].state, world.runs[runs[0]].reason) == ('failed', 'worker_lost')
    assert world.runs[runs[1]].reason == 'agent_idle' and len(world.runs[runs[1]].tries) == 2
    assert [t for t in summary['turns'] if t.get('reclaimed')] and summary['violations'] == []


def test_a_repeat_grant_is_allowed_when_a_waiter_had_a_free_slot(fake):
    world, port = fake
    a, b = (fake_harness.Run(f'devexp-{n * 24}', n, f'u-{n}', dict(SELECTION, request_key=n), 0) for n in 'ab')
    for run in (a, b):run.state = 'running';world.runs[run.experiment_id] = run
    assert world.take_robot(a)
    ticket = dict(run=b, asked=time.time());world.line.append(ticket)
    world.give_robot(a)
    assert world.take_robot(a)  # b has a free slot too; this is not monopolising capacity.
    world.give_robot(a);world.line.remove(ticket)
    assert world.summary()['violations'] == []


def test_a_story_sets_its_own_run_pace_on_the_fake_host(fake):
    world, port = fake;run = made(port, 'client-key-1')
    request = urllib.request.Request(f'http://127.0.0.1:{port}/sim/pace', data=json.dumps({run: {'think': 0}}).encode(), method='POST')
    with urllib.request.urlopen(request, timeout=5) as response:assert json.load(response) == {run: {'think': 0}}
    assert world.pace[run] == {'think': 0}


def test_slot_monitor_and_queue_probe_report_slots_without_locking(tmp_path):
    import fcntl
    from benchmarks.attention_harness.sim_timeshare import SimToken
    from remote_gateway.simtest.timeshare_probe import tickets
    lock=tmp_path/'sim.lock';token=SimToken(lock,label='r',free_vram_mb=lambda:None)
    with token.hold() as first,token.hold() as second:
        holders=monitor.lock_holder(lock)['holders']
        assert sorted(h['slot'] for h in holders if h['slot'] is not None)==[first.slot,second.slot]
        assert sorted(t['slot'] for t in tickets(token.queue_path).values())==[0,1]
    for slot in range(2):
        with open(tmp_path/f'sim.lock.{slot}','a') as handle:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)


def test_fake_tokens_allow_concurrency_and_skip_a_capped_run(fake):
    world,_=fake;world.sim_slots=3;world.sim_per_run=2
    runs=[fake_harness.Run('devexp-'+c*24,c,c,dict(SELECTION),0) for c in 'ab']
    for run in runs:run.state='running';world.runs[run.experiment_id]=run
    entered=[threading.Event() for _ in range(4)];release=[threading.Event() for _ in range(4)]
    def hold(i):
        run=runs[i==3]
        if world.take_robot(run):entered[i].set();release[i].wait(5);world.give_robot(run)
    threads=[threading.Thread(target=hold,args=(i,)) for i in range(4)]
    try:
        for i in range(2):threads[i].start();assert entered[i].wait(5)
        threads[2].start();assert wait_for(lambda:world.line)
        assert not entered[2].is_set()
        threads[3].start();assert entered[3].wait(5)
        assert len(world.holders)==3 and not entered[2].is_set()
        release[0].set();assert entered[2].wait(5)
    finally:
        for event in release:event.set()
        for thread in threads:
            if thread.ident is not None:thread.join(5)
    assert world.summary()['violations']==[] and world.summary()['peak_executing']==3


def test_timeshare_cast_requires_observed_concurrency_and_obeys_capacity():
    class Log:
        def __init__(self):self.rows=[]
        def write(self,**row):self.rows.append(row)
    world=dict(runs={},slots=3,sim_slots=3,peak_open=3,turns=[dict(run='a',granted=1,released=3),dict(run='b',granted=2,released=4)])
    log=Log();run_sim.timeshare_checks(world,[],[],log)
    assert all(r['ok'] for r in log.rows)
    world['turns'][1].update(granted=3,released=4)
    log=Log();run_sim.timeshare_checks(world,[],[],log)
    assert [r['check'] for r in log.rows if not r['ok']]==['Concurrent executions observed']
