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
