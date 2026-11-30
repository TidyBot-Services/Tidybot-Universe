"""11-23: raw page-behaviour log (remote_gateway/attention_log.py, ui/attention_log.js)."""
import json
import re

import pytest

from remote_gateway import attention_log
from remote_gateway.attention_log import AttentionLog, Refused, check
from remote_gateway.tests.test_gateway import Browser, transport, world  # noqa: F401  (fixtures)

PAGE = 'a' * 24


def batch(events=None, **extra):
    return dict(v=1, page=PAGE, seq=0, sent_at=1.7e12, url='/ui/?dev=v2-x#exp=devexp-' + '0' * 24,
                events=[[1.7e12, 'start', 'en-US', 'America/New_York', 300, 'fine', 'visible', True, 'default', 'on', 1.7e12],
                        [1.7e12 + 90, 'm', 10, 20], [1.7e12 + 95, 'click', 10, 20, 'button "Send" @help-C'],
                        [1.7e12 + 99, 'video.play', 'cam /api/x.mp4', 1.5, 1, 30.0, True, False]] if events is None else events, **extra)


def test_check_takes_only_short_flat_events():
    check(batch())
    bad = [dict(batch(), v=2), dict(batch(), page='../x'), dict(batch(), seq=-1), dict(batch(), url='http://x'),
           batch([[1, 'Bad Kind']]), batch([[1, 'm', {'x': 1}]]), batch([[1, 'm', 'x' * 301]]), batch([['1', 'm']]),
           batch([[1, 'm', float('nan')]]), batch([[1]]), batch([[1, 'm']] * (attention_log.MAX_EVENTS + 1)), []]
    for value in bad:
        with pytest.raises(Refused):check(value)


def test_append_keeps_the_batch_as_received_one_line_per_batch(tmp_path):
    log = AttentionLog(tmp_path / 'attention-log', clock=lambda: 1795400000.0, free_bytes=lambda _: 10 ** 12)
    assert log.append(batch(), user='u1', session='s' * 12, admin=False, ua='UA') == dict(ok=True, seq=0)
    log.append(dict(batch(), seq=1), user='u1', session='s' * 12, admin=False, ua='UA')
    [path] = (tmp_path / 'attention-log').glob('*/*.jsonl')
    assert path.name == PAGE + '.jsonl' and re.fullmatch(r'\d{4}-\d{2}-\d{2}', path.parent.name)
    assert oct(path.stat().st_mode & 0o777) == '0o600' and oct(path.parent.stat().st_mode & 0o777) == '0o700'
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r['seq'] for r in rows] == [0, 1] and rows[0]['events'] == batch()['events']
    assert rows[0]['user'] == 'u1' and rows[0]['received_at'] == 1795400000.0 and rows[0]['url'].startswith('/ui/')


def test_append_stops_at_the_file_cap_and_the_disk_floor(tmp_path, monkeypatch):
    free = [10 ** 12]
    log = AttentionLog(tmp_path, free_bytes=lambda _: free[0])
    monkeypatch.setattr(attention_log, 'FILE_LIMIT', 900)
    log.append(batch(), user='u', session='s', admin=False, ua='')
    with pytest.raises(Refused) as full:log.append(batch(), user='u', session='s', admin=False, ua='')
    assert full.value.status == 413
    free[0] = attention_log.DISK_FLOOR + 100
    with pytest.raises(Refused) as low:log.append(dict(batch(), page='b' * 24), user='u', session='s', admin=False, ua='')
    assert low.value.status == 507 and not list(tmp_path.glob('*/' + 'b' * 24 + '.jsonl'))


def test_gateway_records_signed_in_people_only(world):
    anonymous = Browser(world.port)
    assert anonymous.send('POST', '/api/attention-log', batch())[0] == 401
    person = world.person()
    assert person.send('POST', '/api/attention-log', batch(), headers={'X-Attention-Token': 'wrong'})[0] == 403
    assert person.send('POST', '/api/attention-log', dict(batch(), v=9))[0] == 400
    assert person.send('POST', '/api/attention-log', batch(), headers={'Content-Type': 'text/plain'})[0] == 400
    status, body, _ = person.send('POST', '/api/attention-log', batch())
    assert status == 200 and json.loads(body) == dict(ok=True, seq=0)
    [path] = (world.config.state_dir / 'attention-log').glob('*/*.jsonl')
    row = json.loads(path.read_text())
    user = world.gateway.gateway.store.session(person.cookie.split('=', 1)[1])['user_id']
    assert row['user'] == user and len(row['session']) == 12 and row['admin'] is False and row['events'][2][1] == 'click'
    # The page loads the recorder; it is served like the other run-page scripts.
    assert b'<script src="./attention_log.js" defer></script>' in person.send('GET', '/ui/')[1]
    status, _, response = anonymous.send('GET', '/ui/attention_log.js')
    assert status == 200 and response.getheader('Content-Type').startswith('text/javascript')


def test_about_and_analysis_pages_are_public(world):
    """11-23: About and Analysis pages, open to visitors like Home; Analysis reads the public run list."""
    anonymous = Browser(world.port)
    for path, text in (('/ui/about.html', b'When should agentic robots'), ('/ui/analysis.html', b'id="an-wage"')):
        status, body, _ = anonymous.send('GET', path)
        assert status == 200 and text in body and b'data-page="analysis">Analysis</a>' in body and b'data-page="about">About</a>' in body
    for path, kind in (('/ui/analysis.js', 'text/javascript'), ('/ui/pages.css', 'text/css')):
        status, _, response = anonymous.send('GET', path)
        assert status == 200 and response.getheader('Content-Type').startswith(kind)
    assert b'data-page="about">About</a>' in anonymous.send('GET', '/ui/home.html')[1]
    # The About page's author photo is served from the site itself (the page policy allows only its own images).
    for photo in ('/ui/author-yifei-shao.jpg', '/ui/author-zhuohan-fang.jpg'):
        status, body, response = anonymous.send('GET', photo)
        assert status == 200 and response.getheader('Content-Type') == 'image/jpeg' and body[:2] == b'\xff\xd8'
    assert b'href="https://shaoyifei96.github.io/"' in anonymous.send('GET', '/ui/about.html')[1]


# 11-25 (user): the owner's time on their own run's page advances only while they are there and active.
from remote_gateway.attention_log import ActiveClock  # noqa: E402
from remote_gateway.tests.test_gateway import OTHER, OWN, owned  # noqa: E402

T0 = 1.7e12
NOW = 1795400000.0


def page(seq, url, events, *, page=PAGE, start=0):
    """A batch: the run page's URL, then events at T0 + start + ms ([ms, kind, ...values])."""
    return dict(v=1, page=page, seq=seq, sent_at=T0 + start + max([0] + [e[0] for e in events]), url=url,
                events=[[T0 + start, 'url', url]] + [[T0 + start + e[0], *e[1:]] for e in events])


def moving(*ms):
    return [[t, 'm', 10, 20] for t in ms]


def args(user='u1', owners=None, ended=None, going=None):
    owners = owners or {OWN: 'u1', OTHER: 'u2'}
    resolve = lambda named: named[1] if named[0] == 'exp' else {'v2-own': OWN}.get(named[1])
    return dict(user=user, resolve=resolve, owner_of=owners.get, ended=lambda e: bool((ended or {}).get(e)), going_of=lambda u: (going or {}).get(u, []))


def test_time_counts_only_while_shown_focused_and_used_with_a_10_s_idle_pause(tmp_path):
    """11-29 (owner, paper III-B): each input keeps the page active for 10 s; hidden, unfocused or idle stops it."""
    clock = ActiveClock(tmp_path / 'active-time.json', clock=lambda: NOW)
    # moves every 5 s for 20 s, then nothing for a minute: 20 s + the 10 s after the last move
    assert clock.observe(page(0, '/ui/franka?dev=v2-own', moving(0, 5000, 10000, 15000, 20000) + [[80000, 'beat', 'visible', True, 60000]]), **args()) == 30
    assert clock.seconds() == {OWN: 30} and clock.detail(OWN) == dict(watch=30, draw=0, type=0, peer=0, legacy=0)
    # a hidden tab and an unfocused window count nothing, and stop the stretch at once
    clock2 = ActiveClock(tmp_path / 'b.json', clock=lambda: NOW)
    events = moving(0, 4000) + [[6000, 'vis', 'hidden']] + moving(7000) + [[8000, 'vis', 'visible'], [9000, 'focus', False]] + moving(9500) + [[12000, 'focus', True]] + moving(13000) + [[15000, 'pagehide', False]]
    assert clock2.observe(page(0, f'/ui/#exp={OWN}', events), **args()) == 8  # 0-6 s, then 13-15 s
    # a page that is not a run, and a signed-out visitor, count nothing
    assert clock.observe(page(0, '/ui/analysis.html', moving(0, 1000), page='d' * 24), **args()) == 0
    assert clock.observe(page(0, f'/ui/#exp={OWN}', moving(0, 1000), page='e' * 24), **args(user=None)) == 0
    assert attention_log.IDLE_MS == 10_000


def test_drawing_and_typing_are_split_from_watching(tmp_path):
    clock = ActiveClock(tmp_path / 'active-time.json', clock=lambda: NOW)
    events = (moving(0, 5000) + [[9000, 'act', 'draw']] + moving(9000, 14000) + [[18000, 'act', 'type'], [18000, 'key', 'char', False, 'textarea#he-text.he-text "Hint text" @help']]
              + [[22000, 'key', 'char', False, 'textarea#he-text.he-text']] + [[25000, 'act', 'watch']] + moving(25000) + [[40000, 'pagehide', False]])
    assert clock.observe(page(0, f'/ui/#exp={OWN}', events), **args()) == 9 + 9 + 7 + 10
    assert clock.detail(OWN) == dict(watch=19, draw=9, type=7, peer=0, legacy=0)
    # an older page sends no 'act': a key in a text field is still typing, everything else watching
    old = ActiveClock(tmp_path / 'old.json', clock=lambda: NOW)
    assert old.observe(page(0, f'/ui/#exp={OWN}', moving(0) + [[3000, 'key', 'char', False, 'input.he-name "Name for mark 1"'], [5000, 'key', 'arrow', False, 'video'], [20000, 'pagehide', False]]), **args()) == 15
    assert old.detail(OWN) == dict(watch=13, draw=0, type=2, peer=0, legacy=0)


def test_time_on_someone_elses_run_is_the_viewers_peer_time_never_the_watched_runs(tmp_path):
    """11-29 (owner): peer time goes to the viewer, shared over the viewer's own runs that are going; never to the run watched."""
    clock = ActiveClock(tmp_path / 'active-time.json', clock=lambda: NOW)
    mine = 'devexp-' + '3' * 24
    assert clock.observe(page(0, f'/ui/#exp={OTHER}', moving(0, 5000) + [[20000, 'pagehide', False]]), **args(owners={OWN: 'u1', OTHER: 'u2', mine: 'u1'}, going={'u1': [OWN, mine]})) == 15
    assert clock.detail(OTHER)['peer'] == 0 and OTHER not in clock.seconds(), 'the watched run gets nothing'
    assert clock.detail(OWN)['peer'] == 7.5 and clock.detail(mine)['peer'] == 7.5 and clock.person('u1')['peer'] == 15
    # with none of their own runs going it stays the person's only; an ended run of theirs gets none
    assert clock.observe(page(0, f'/ui/#exp={OTHER}', moving(0) + [[20000, 'pagehide', False]], page='f' * 24), **args(going={'u1': [OWN]}, ended={OWN: True})) == 10
    assert clock.detail(OWN)['peer'] == 7.5 and clock.person('u1')['peer'] == 25


def test_no_time_counts_on_an_ended_run(tmp_path):
    """11-25 (user): "it should not tick the time for failed or stopped runs" (nor a solved one)."""
    clock = ActiveClock(tmp_path / 'active-time.json')
    assert clock.observe(page(0, f'/ui/#exp={OWN}', moving(0, 5000) + [[20000, 'pagehide', False]]), **args()) == 15
    assert clock.observe(page(1, f'/ui/#exp={OWN}', moving(0, 5000) + [[20000, 'pagehide', False]], start=60000), **args(ended={OWN: True})) == 0
    assert clock.seconds() == {OWN: 15}


def test_the_gateway_calls_a_run_ended_once_every_row_is_in_an_ended_state():
    from remote_gateway import server
    listing = {'dev_sessions': [{'experiment_id': OWN, 'state': 'running'}, {'experiment_id': OTHER, 'state': 'failed'}]}
    gw = type('G', (), {'listing': lambda self: listing})()
    ended = lambda eid: server.Gateway.run_ended(gw, eid)
    assert ended(OWN) is False and ended(OTHER) is True and ended('devexp-' + 'f' * 24) is False
    for state in ('completed', 'failed', 'cancelled', 'stopped', 'budget_exhausted', 'timed_out'):
        listing['dev_sessions'][0]['state'] = state;assert ended(OWN) is True
    listing['dev_sessions'][0].update(state='running', experiment_state='cancelled');assert ended(OWN) is True


def test_a_zero_shot_run_counts_no_owner_time():
    """11-25 (user): a Zero shot run gets no help, so watching it is not counted; a run that changed to a help mode is."""
    from remote_gateway import server
    listing = {'dev_sessions': [{'experiment_id': OWN, 'state': 'running', 'policy_segments': ['autonomous']},
                                {'experiment_id': OTHER, 'state': 'running', 'policy_segments': ['autonomous', 'reactive_help']}]}
    gw = type('G', (), {'listing': lambda self: listing})()
    gw.run_ended = lambda eid: server.Gateway.run_ended(gw, eid)
    uncounted = lambda eid: server.Gateway.run_uncounted(gw, eid)
    assert uncounted(OWN) is True and uncounted(OTHER) is False
    listing['dev_sessions'][0] = {'experiment_id': OWN, 'state': 'running', 'policy_id': 'autonomous'};assert uncounted(OWN) is True
    listing['dev_sessions'][0] = {'experiment_id': OWN, 'state': 'running', 'policy_id': 'reactive_help'};assert uncounted(OWN) is False
    listing['dev_sessions'][0] = {'experiment_id': OWN, 'state': 'failed', 'policy_id': 'reactive_help'};assert uncounted(OWN) is True


def test_a_batch_sent_twice_counts_once_old_totals_stay_and_everything_survives_a_restart(tmp_path):
    path = tmp_path / 'active-time.json'
    # a file from before 11-29: its totals (the old 60 s rule) are kept as they are, never recounted, and stay unsplit
    path.write_text(json.dumps(dict(runs={OWN: 54.0}, pages={})))
    clock = ActiveClock(path, clock=lambda: NOW)
    one = page(3, f'/ui/#exp={OWN}', moving(0, 5000))
    assert clock.observe(one, **args()) == 5 and clock.observe(one, **args()) == 0
    # the next batch of the same page carries on the open stretch (5 s to 15 s), then its own
    later = page(4, f'/ui/#exp={OWN}', moving(8000) + [[30000, 'beat', 'visible', True, 22000]])
    later['events'] = later['events'][1:]  # same URL, no new 'url' event
    assert clock.observe(later, **args()) == 13
    assert ActiveClock(path).seconds() == {OWN: 54 + 18}
    assert ActiveClock(path).detail(OWN) == dict(watch=18, draw=0, type=0, peer=0, legacy=54)
    assert oct(path.stat().st_mode & 0o777) == '0o600'


def test_each_help_request_gets_the_time_in_each_class_while_it_was_open(tmp_path):
    """11-29 (owner, paper V-d): the stretches are kept with gateway times, so a help window can be read per class."""
    clock = ActiveClock(tmp_path / 'active-time.json', clock=lambda: NOW)
    events = moving(0, 5000) + [[10000, 'act', 'draw']] + moving(10000) + [[30000, 'pagehide', False]]
    assert clock.observe(page(0, f'/ui/#exp={OWN}', events), **args()) == 20  # 0-10 s watching, 10-20 s drawing
    start = NOW - 30  # the batch was sent at browser T0 + 30 s = gateway NOW
    assert clock.help_split(OWN, start, start + 30) == dict(watch=10.0, draw=10.0, type=0.0, peer=0.0)
    assert clock.help_split(OWN, start + 8, start + 12) == dict(watch=2.0, draw=2.0, type=0.0, peer=0.0)
    assert clock.help_split(OTHER, start, start + 30) is None and clock.help_split(OWN, None, start) is None
    assert oct((tmp_path / 'active-time' / f'{OWN}.jsonl').stat().st_mode & 0o777) == '0o600'


def test_the_run_list_carries_the_owners_time_by_class_and_per_help_request(world):
    person = world.person();owned(world, person)
    asked = 1.7e9
    world.harness.rows = [dict(experiment_id=OWN, state='running', session_id='v2-own',
                               agent_resources=dict(attention=dict(help_count=1, helps=[dict(id='help:1', requested_at=asked, answered_at=asked + 600, provider='human', reply_type='both', reply_seconds=600)]))),
                          dict(experiment_id=OTHER, state='completed')]
    assert person.send('POST', '/api/attention-log', page(0, '/ui/franka?dev=v2-own', moving(0, 5000) + [[20000, 'pagehide', False]]))[0] == 200
    rows = {row['experiment_id']: row for row in person.json('GET', '/api/runs')[1]['dev_sessions'] if row['experiment_id'] in (OWN, OTHER)}
    assert rows[OWN]['owner_active_seconds'] == 15 and rows[OWN]['owner_active_split'] == dict(watch=15, draw=0, type=0, peer=0, legacy=0)
    assert rows.get(OTHER, {}).get('owner_active_seconds', 0) == 0
    help_row = rows[OWN]['agent_resources']['attention']['helps'][0]
    assert help_row['reply_type'] == 'both' and help_row['reply_seconds'] == 600 and set(help_row['active']) == {'watch', 'draw', 'type', 'peer'}
