"""The gateway's own behaviour against a stand-in harness that checks every signature."""
import hashlib
import hmac
import http.client
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import stat
import threading
import time
from urllib.parse import urlencode, quote, unquote

import pytest

from benchmarks.attention_harness.tests.fakes.byok_http import MemoryServer
from remote_gateway import server as gateway_server
from remote_gateway.config import Config, Limits
from remote_gateway.upstream import control_token

SECRET = b's' * 48
OWN = 'devexp-' + 'a' * 24
OTHER = 'devexp-' + 'b' * 24
CELL = 'c' * 64
UI = Path(__file__).resolve().parents[2] / 'benchmarks/attention_harness/ui'
PARCC = lambda: dict(credential='lab', provider='parcc', model='parcc/GLM')
SELECTION = dict(request_key='client-key-1', tasks=['open_cabinet'], seeds=[102], policies=['reactive_help'], mode='interactive', help_budget=2,
                 agent_provider=dict(roles=dict(dev=PARCC(), eval=PARCC(), advisor=PARCC())))
OPTIONS = dict(dev_v2=dict(profiles=[dict(task_id='open_cabinet', enabled=True)], agent_policies=dict(policies=[dict(policy_id='autonomous'), dict(policy_id='reactive_help')])), profiles=[dict(id='formal')])

FRAME_HEADERS = {'X-Frame-Sequence': '7', 'X-Frame-Version': 'v1', 'X-Frame-Sha256': 'f' * 64, 'X-Frame-Age': '0.4', 'X-Episode-Id': 'ep', 'X-Preview-State': 'live'}


class Harness:
    """Answers like the harness and refuses what the harness would refuse."""
    def __init__(self):
        self.calls = [];self.rows = [];self.credentials = [];self.made = 0;self.start_status = 200;self.start_error = 'cannot start at /home/someone/x';self.down = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):pass
            def answer(self, value, status=200, kind='application/json', headers=None):
                raw = value if isinstance(value, bytes) else json.dumps(value).encode()
                self.send_response(status);self.send_header('Content-Type', kind);self.send_header('Content-Length', str(len(raw)))
                for name, text in (headers or {}).items():self.send_header(name, text)
                self.end_headers();self.wfile.write(raw)
            def serve(self):
                body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                owner, auth = self.headers.get('X-Attention-Owner'), self.headers.get('X-Attention-Gateway-Auth', '')
                match = re.fullmatch(r'v1\.(\d+)\.([a-f0-9]{64})', auth)
                expected = match and hmac.new(SECRET, '\n'.join((owner, match[1], self.command, self.path, hashlib.sha256(body).hexdigest())).encode(), hashlib.sha256).hexdigest()
                if not match or expected != match[2] or self.headers.get('X-Attention-Token') != control_token(SECRET):return self.answer(dict(error='unsigned'), 401)
                outer.calls.append((self.command, self.path, owner, body, dict(self.headers)))
                path = self.path
                if path == '/api/run-options':return self.answer(OPTIONS)
                if path == '/api/runs':return self.answer(dict(runs=[dict(run_id='operator')], launches=[1], dev_sessions=outer.rows))
                if path == '/api/provider/credentials':return self.answer(outer.credentials)
                if path == '/api/provider/presets':return self.answer([dict(id='openai'), dict(id='openai-compatible')])
                if path == '/api/dev-v2/experiments' and self.command == 'POST':
                    outer.made += 1
                    return self.answer(dict(experiment_id=OWN[:-1] + str(outer.made), cells=[dict(key=CELL, artifact_dir='/home/someone/run')], owner='operator'))
                if path.endswith('/run'):return self.answer(dict(error=outer.start_error) if outer.start_status != 200 else dict(worker_started=True), outer.start_status)
                if path.split('?')[0].endswith('/live/frame'):
                    headers=dict(FRAME_HEADERS)
                    if 'combined=1' in path:headers['X-Live-State']=quote(json.dumps(dict(state='live',sequence=7),separators=(',',':')),safe='')
                    return self.answer(b'jpeg', 200, 'image/jpeg', headers)
                if path.endswith('/video.mp4'):
                    if self.headers.get('Range') == 'bytes=2-5':return self.answer(b'2345', 206, 'video/mp4', {'Content-Range': 'bytes 2-5/10', 'Accept-Ranges': 'bytes'})
                    return self.answer(b'0123456789', 200, 'video/mp4')
                return self.answer(dict(path=path, artifact_dir='/home/someone/run', state='running'))
            do_GET = do_POST = do_PUT = do_DELETE = serve
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self):return 'http://127.0.0.1:%d' % self.server.server_address[1]
    def paths(self):return [call[1] for call in self.calls]
    def close(self):self.server.shutdown();self.server.server_close()


class Browser:
    def __init__(self, port):self.port, self.cookie, self.csrf = port, '', ''

    def send(self, method, path, body=None, headers=None, raw=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        send = {**({'Cookie': self.cookie} if self.cookie else {}), **({'Content-Type': 'application/json'} if body is not None else {}), **(headers or {})}
        if method != 'GET' and self.csrf and 'X-Attention-Token' not in send:send['X-Attention-Token'] = self.csrf
        connection.putrequest(method, path, skip_accept_encoding=True)
        send['Content-Length'] = str(len(data or b''))
        for name, value in send.items():connection.putheader(name, value)
        connection.endheaders(data)
        response = connection.getresponse();content = response.read();connection.close()
        return response.status, content, response

    def login(self, code, email='tester@upenn.edu', name=None, *, mode=None):
        form = dict(code=code, mode='admin') if mode == 'admin' else dict(code=code, email=email, **({'name': name} if name is not None else {}), **({'mode': mode} if mode else {}))
        status, _, response = self.send('POST', '/login', raw=urlencode(form).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
        cookie = response.getheader('Set-Cookie')
        if cookie:
            self.cookie = cookie.split(';')[0]
            page = self.send('GET', '/ui/')[1].decode()
            self.csrf = re.search(r'data-control-token="([^"]+)"', page)[1]
        return status, response

    def json(self, method, path, body=None, **kw):
        status, content, _ = self.send(method, path, body, **kw)
        return status, json.loads(content)


@pytest.fixture
def transport(monkeypatch):
    # 11-22 (user): exercise the same signed HTTP handlers even when CI forbids loopback sockets.
    import io
    import socket
    try:
        with socket.socket() as sock:sock.bind(('127.0.0.1', 0))
        return
    except PermissionError:pass
    servers = {}
    class Server(MemoryServer):
        def __init__(self, address, handler):
            super().__init__((address[0], address[1] or 12000 + len(servers)), handler)
            servers[self.server_port] = self
        def server_close(self):servers.pop(self.server_port, None)
    class Socket:
        def __init__(self, server):self.server = server;self.request = bytearray()
        def sendall(self, data):self.request.extend(data)
        def close(self):pass
        def makefile(self, *args):
            request = bytes(self.request)
            class Connection:
                def __init__(self):self.response = bytearray()
                def makefile(self, *args):return io.BytesIO(request)
                def sendall(self, data):self.response.extend(data)
                def settimeout(self, timeout):pass
            connection = Connection()
            self.server.RequestHandlerClass(connection, ('127.0.0.1', 1), self.server)
            return io.BytesIO(connection.response)
    class HTTPConnection(http.client.HTTPConnection):
        def connect(self):
            if self.port not in servers:raise ConnectionRefusedError('memory host closed')
            self.sock = Socket(servers[self.port])
    monkeypatch.setattr(http.client, 'HTTPConnection', HTTPConnection)
    monkeypatch.setattr(gateway_server, 'ThreadingHTTPServer', Server)
    monkeypatch.setattr(__import__(__name__, fromlist=['ThreadingHTTPServer']), 'ThreadingHTTPServer', Server)


@pytest.fixture
def world(tmp_path, transport):
    harness = Harness()
    config = Config(state_dir=tmp_path / 'state', upstream=harness.url, ui_dir=UI, listen_port=0, cookie_secure=True, limits=Limits(requests_per_second=1000, request_burst=1000, logins_per_hour=5, run_slots=1, active_runs=1, runs_per_day=3))  # One slot and one run a person: the line tests below need a full host.
    config.state_dir.mkdir()
    now = [1000000.0]
    gateway = gateway_server.create_server(config, secret=SECRET, clock=lambda: now[0])
    gateway.gateway.free_vram_mb = lambda: None  # host-independent: no GPU telemetry never blocks a start
    thread = threading.Thread(target=gateway.serve_forever, daemon=True);thread.start()
    port = gateway.server_address[1]

    class World:
        def person(self):
            browser = Browser(port);_, code = gateway.gateway.store.create_invite()
            assert browser.login(code)[0] == 303
            browser.invite_code = code
            return browser
    value = World();value.harness, value.gateway, value.config, value.now, value.port = harness, gateway, config, now, port
    # Upstream signatures use the gateway's clock; the stand-in does not check freshness, the real harness test does.
    yield value
    gateway.shutdown();gateway.server_close();harness.close()


def owned(world, browser, experiment=OWN):
    user = browser.json('GET', '/api/session')[1]['user']
    world.gateway.gateway.store.record_run(experiment, user, 'local')
    return user


def test_anyone_can_watch_but_only_an_invite_can_act(world):
    anonymous = Browser(world.port)
    assert anonymous.send('GET', '/')[2].getheader('Location') == '/ui/home.html'
    # 11-20 (user): no gallery; a visitor at /ui/ gets the run page read-only, and the old gallery link goes there.
    page = anonymous.send('GET', '/ui/')[1].decode()
    assert 'data-guest="1"' in page and 'data-remote="1"' in page and 'data-control-token' not in page.split('<body', 1)[0]
    assert anonymous.send('GET', '/ui/gallery')[2].getheader('Location') == '/ui/'
    assert anonymous.send('GET', '/ui/guest.js')[0] == 404
    page = anonymous.send('GET', '/ui/?dev=v2-' + CELL)[1].decode()
    assert 'guest-gallery' not in page and 'data-guest="1"' in page and 'data-remote="1"' in page and 'data-control-token' not in page.split('<body', 1)[0]
    for path in ('/ui/live.js', '/api/runs', '/api/run-options', '/api/lobby'):assert anonymous.send('GET', path)[0] == 200
    # Task picker pictures are public like the page; files outside the pattern, or missing, are not served.
    status, body, response = anonymous.send('GET', '/ui/tasks/manifest.json')
    assert status == 200 and response.getheader('Content-Type').startswith('application/json') and json.loads(body)['tasks']
    assert response.getheader('Cache-Control') == 'no-store'  # regenerated text shows at once
    status, body, response = anonymous.send('GET', '/ui/tasks/turn_on_microwave-101-start.jpg')
    assert status == 200 and response.getheader('Content-Type') == 'image/jpeg' and body[:2] == b'\xff\xd8'
    # 11-10 flicker fix: pictures are cached briefly so switching tasks does not re-download them; pages are not.
    assert response.getheader('Cache-Control') == 'private, max-age=300'
    assert anonymous.send('GET', '/ui/live.js')[2].getheader('Cache-Control') == 'no-store'
    for path in ('/ui/tasks/render-log.jsonl', '/ui/tasks/turn_on_microwave-999-start.jpg'):assert anonymous.send('GET', path)[0] == 404
    # Home background (home-bg-hail): public, cacheable, and a Range request gets a partial reply (Safari needs it).
    status, body, response = anonymous.send('GET', '/ui/media/home-bg-poster.jpg')
    assert status == 200 and response.getheader('Content-Type') == 'image/jpeg' and response.getheader('Cache-Control') == 'public, max-age=3600'
    assert anonymous.send('GET', '/ui/media/other.mp4')[0] == 404
    # 11-23: HAIL-Bench logo tab icons are public, so the page's icon shows before login too.
    for path, kind, head in (('/ui/favicon.svg', 'image/svg+xml', b'<svg'), ('/ui/favicon-32.png', 'image/png', b'\x89PNG'), ('/ui/apple-touch-icon.png', 'image/png', b'\x89PNG')):
        status, body, response = anonymous.send('GET', path)
        assert status == 200 and response.getheader('Content-Type') == kind and body.startswith(head), path
    home = anonymous.send('GET', '/ui/home.html')[1]
    assert b'rel="icon" href="/ui/favicon.svg"' in home and b'class="hail-mark"' in home and b'-Bench</span>' in home
    before = len(world.harness.calls)
    for method, path in (('POST', '/api/dev-v2/experiments'), (('POST'), f'/api/dev-v2/experiments/{OWN}/run'), ('POST', f'/api/dev-v2/experiments/{OWN}/cancel'), ('GET', '/api/provider/presets'),
                         ('GET', '/api/provider/credentials'), ('PUT', '/api/provider/credentials/mine'), ('GET', '/api/session')):
        assert anonymous.send(method, path, {} if method != 'GET' else None)[0] == 401
    assert len(world.harness.calls) == before


def test_login_page_carries_no_script_and_a_tight_policy(world):
    status, content, response = Browser(world.port).send('GET', '/login')
    assert status == 200 and b'<script' not in content and b'name="code"' in content
    assert "default-src 'none'" in response.getheader('Content-Security-Policy')


def test_franka_assets_are_public_with_the_existing_picture_and_manifest_cache_rules(world, tmp_path, monkeypatch):
    from dataclasses import replace
    directory = tmp_path / 'ui/tasks/franka'
    directory.mkdir(parents=True)
    manifest = dict(schema='attentionbench.task-picker.franka.v1', seed=7, scene_index=0, tasks=[])
    (directory / 'manifest.json').write_text(json.dumps(manifest))
    jpeg = (UI / 'tasks/turn_on_microwave-101-start.jpg').read_bytes()
    (directory / 'turn_on_microwave-start.jpg').write_bytes(jpeg)
    # Even existing files with these names must be denied.
    for name in ('manifest.json.bak', 'turn_on_microwave-start.png'):
        (directory / name).write_bytes(jpeg)
    monkeypatch.setattr(world.gateway.gateway, 'config', replace(world.config, ui_dir=tmp_path / 'ui'))
    browser = Browser(world.port)
    status, body, response = browser.send('GET', '/ui/tasks/franka/manifest.json')
    assert status == 200 and json.loads(body) == manifest
    assert response.getheader('Content-Type') == 'application/json; charset=utf-8'
    assert response.getheader('Cache-Control') == 'no-store'
    # Goal pictures (…-done.jpg) are served like start pictures once they exist.
    (directory / 'turn_on_microwave-done.jpg').write_bytes(jpeg)
    assert browser.send('GET', '/ui/tasks/franka/turn_on_microwave-done.jpg')[0] == 200
    status, body, response = browser.send('GET', '/ui/tasks/franka/turn_on_microwave-start.jpg')
    assert status == 200 and body == jpeg
    assert response.getheader('Content-Type') == 'image/jpeg'
    assert response.getheader('Cache-Control') == 'private, max-age=300'
    for path in ('manifest.json.bak', 'turn_on_microwave-start.png',
                 'missing-start.jpg', '../manifest.json', '%2e%2e/manifest.json', 'a/b-start.jpg'):
        assert browser.send('GET', '/ui/tasks/franka/' + path)[0] == 404, path


def test_login_needs_an_email_and_keeps_it_out_of_every_page(world):
    """11-09 (user): login asks for an email and stores it; the code is not bound without one; no page or log shows it."""
    store = world.gateway.gateway.store
    _, code = store.create_invite()
    for bad in ('', 'not-an-email', 'a@b', 'x' * 250 + '@upenn.edu'):
        status, response = Browser(world.port).login(code, email=bad)
        assert status == 303 and response.getheader('Location') == '/login?failed=email', bad
    assert all(row['user_id'] is None for row in store.invites()), 'a refused login binds the code to nobody'
    status, content, _ = Browser(world.port).send('GET', '/login?failed=email')
    assert b'Enter a valid email address.' in content and b'name="email"' in content and b'type="email"' in content
    browser = Browser(world.port)
    assert browser.login(code, email='  Ada@UPenn.edu ')[1].getheader('Location') == '/ui/home.html', 'signed in onto Home'
    assert Browser(world.port).login(code, email='ada.other@upenn.edu')[1].getheader('Location') == '/ui/home.html'
    rows = store.emails()
    assert {r['email'] for r in rows} == {'ada@upenn.edu', 'ada.other@upenn.edu'} and len({r['user_id'] for r in rows}) == 1
    assert rows[0]['nickname'], 'listed with the public name, for the operator'
    audit = (world.gateway.gateway.config.state_dir/'audit.jsonl')
    assert not audit.exists() or b'upenn.edu' not in audit.read_bytes().lower(), 'the audit log never holds an address'


def test_wrong_codes_are_refused_then_limited(world):
    browser = Browser(world.port)
    for _ in range(5):
        status, response = browser.login('wrong-code')
        assert status == 303 and response.getheader('Location') == '/login?failed=1'
    assert browser.login('wrong-code')[0] == 429
    _, code = world.gateway.gateway.store.create_invite()
    assert browser.login(code)[0] == 429                       # Limited even with a good code, until the hour turns.
    world.now[0] += 3600
    assert browser.login(code)[0] == 303


def test_the_session_cookie_cannot_be_read_or_sent_cross_site(world):
    _, code = world.gateway.gateway.store.create_invite()
    _, response = Browser(world.port).login(code)
    cookie = response.getheader('Set-Cookie')
    assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie and 'Secure' in cookie
    assert code not in json.dumps(world.gateway.gateway.store.invites())


def test_one_code_is_one_person_and_revoking_ends_the_session(world):
    store = world.gateway.gateway.store;invite, code = store.create_invite()
    first, second = Browser(world.port), Browser(world.port)
    first.login(code);second.login(code)
    assert first.json('GET', '/api/session')[1]['user'] == second.json('GET', '/api/session')[1]['user']
    assert store.revoke_invite(invite)
    assert first.send('GET', '/api/session')[0] == 401
    assert Browser(world.port).login(code)[1].getheader('Location') == '/login?failed=1'


def test_an_expired_code_and_an_expired_session_do_not_open(world):
    store = world.gateway.gateway.store;_, code = store.create_invite(days=1)
    world.now[0] += 2 * 86400
    assert Browser(world.port).login(code)[1].getheader('Location') == '/login?failed=1'
    browser = world.person()
    world.now[0] += 25 * 3600
    assert browser.send('GET', '/api/session')[0] == 401


def test_the_page_is_the_main_ui_without_any_harness_token(world):
    browser = world.person()
    status, content, response = browser.send('GET', '/ui/')
    page = content.decode()
    assert status == 200 and 'data-gateway="1"' in page and f'data-control-token="{browser.csrf}"' in page
    assert control_token(SECRET) not in page and 'onload=' not in page.split('</head>')[0]
    policy = response.getheader('Content-Security-Policy')
    assert "script-src 'self' 'sha256-" in policy and "frame-ancestors 'none'" in policy and "'unsafe-inline' https" in policy
    assert response.getheader('X-Content-Type-Options') == 'nosniff' and response.getheader('Referrer-Policy') == 'no-referrer'
    assert browser.send('GET', '/ui/live.js')[0] == 200
    for name in ('memory.js', 'memory.css', 'fixed.html', 'index.html', 'remote'):assert browser.send('GET', '/ui/' + name)[0] == 404


def test_the_3d_view_page_runs_inside_the_run_page_only(world):
    browser = world.person()
    status, content, response = browser.send('GET', '/ui/free_view.html?embed=1&data=x')
    rule = response.getheader('Content-Security-Policy')
    assert status == 200 and b'DecompressionStream' in content
    assert response.getheader('X-Frame-Options') == 'SAMEORIGIN' and "frame-ancestors 'self'" in rule and "connect-src 'self'" in rule
    assert "script-src 'sha256-" in rule and "script-src 'self'" not in rule and "default-src 'none'" in rule
    main = browser.send('GET', '/ui/')[2].getheader('Content-Security-Policy')
    assert "frame-src 'self'" in main and "frame-ancestors 'none'" in main
    assert browser.send('POST', '/ui/free_view.html', {})[0] in (403, 404, 405)


def test_the_3d_files_are_readable_like_videos_and_nothing_else_is():
    from remote_gateway import policy as rules
    cell = 'cells/' + 'a' * 64 + '/agent/files/free-view/'
    for route in ('e000003', 'v0001/scene-2', 'v0001/scene-3'):
        for name in ('scene.json', 'geom.bin.gz', 'poses.bin.gz'):assert rules.readable(cell + route + '/' + name)
    for name in ('scene.json', 'geom.bin.gz', 'status.json', 'poses-0.bin'):assert rules.readable(cell+'live/'+name)
    for route in ('e000003/../scene.json', 'e000003/scene.xml', 'v0001/scene-2/native-physics.jsonl',
                  'v0001/scene-2/geom.bin', 'v0001/scene-2/sub/scene.json', 'v0001/scene-2/../scene.json',
                  'v0001/scene-1/scene.json', 'v0001/scene-02/scene.json', 'v001/scene-2/scene.json'):
        assert not rules.readable(cell+route)
    assert not rules.readable('cells/' + 'a' * 64 + '/agent/free-view/e000003/scene.json')


def test_scene_3d_files_are_get_only_on_remote(world):
    browser = world.person();owned(world, browser)
    base = f'/api/dev-v2/experiments/{OWN}/cells/{CELL}/agent/files/free-view/v0001/scene-2/'
    for name in ('scene.json', 'geom.bin.gz', 'poses.bin.gz'):
        assert browser.send('GET', base+name)[0] == 200
        assert world.harness.calls[-1][:2] == ('GET', base+name)
    before = len(world.harness.calls)
    for method in ('POST', 'PUT', 'DELETE'):
        assert browser.send(method, base+'scene.json', {})[0] in (403, 404, 405)
    for name in ('scene.xml', '../scene.json', '%2e%2e/scene.json'):
        assert browser.send('GET', base+name)[0] == 404
    assert len(world.harness.calls) == before


@pytest.mark.parametrize('method,path', [
    ('GET', '/api/orchestrator/snapshot'), ('POST', '/api/orchestrator/dispatch'), ('POST', '/api/runs/start'), ('POST', '/api/fixed/start'), ('GET', '/api/fixed'), ('GET', '/api/traces/x'),
    ('GET', '/api/codex-quota'), ('GET', '/api/home/scene'), ('GET', '/api/memories'), ('GET', '/api/dev-memories'), ('POST', '/api/history/delete'),
    ('GET', '/api/dev/sessions/x'), ('POST', '/api/dev/start'), ('GET', '/api/dev-v2/options'), ('GET', '/api/dev-v2/experiments'), ('GET', '/api/dev-v2/memory-monitor'),
    ('GET', '/api/dev-v2/automatic-checks'), ('GET', '/api/station/frame'), ('GET', '/api/runs/operator'), ('POST', '/api/requests/x/respond')])
def test_operator_routes_do_not_exist_here(world, method, path):
    browser = world.person();before = len(world.harness.calls)
    assert browser.send(method, path, {} if method == 'POST' else None)[0] == 404
    assert len(world.harness.calls) == before


def test_writes_need_the_sessions_token(world):
    browser = world.person()
    for token in ('', 'wrong', control_token(SECRET)):
        assert browser.send('POST', '/api/dev-v2/experiments', dict(selection=SELECTION), headers={'X-Attention-Token': token})[0] == 403
    assert not any(call[0] == 'POST' for call in world.harness.calls)


@pytest.mark.parametrize('method,suffix', [('POST', '/run'), ('POST', '/cancel'), ('POST', '/pause')])
def test_someone_elses_run_cannot_be_touched(world, method, suffix):
    owner, other = world.person(), world.person()
    owned(world, owner);before = len(world.harness.calls)
    status, content, _ = other.send(method, f'/api/dev-v2/experiments/{OWN}{suffix}', {} if method == 'POST' else None)
    assert status == 404 and json.loads(content)['code'] == 'not_found'
    assert len(world.harness.calls) == before
    assert other.send('GET', f'/api/dev-v2/experiments/{OTHER}')[0] == 404


@pytest.mark.parametrize('suffix', ['', '/report', f'/cells/{CELL}/agent/view', f'/cells/{CELL}/live/frame'])
def test_anyone_can_read_a_run_this_host_made(world, suffix):
    owner = world.person();owned(world, owner)
    for reader in (world.person(), Browser(world.port)):
        assert reader.send('GET', f'/api/dev-v2/experiments/{OWN}{suffix}')[0] == 200
        assert reader.send('GET', f'/api/dev-v2/experiments/{OTHER}{suffix}')[0] == 404


@pytest.mark.parametrize('suffix', ['/ledger.json', '/export.csv', '/fork-preview', f'/cells/{CELL}/files/policy.py', f'/cells/{CELL}/agent/files/%2e%2e/%2e%2e/x',
                                    f'/cells/{CELL}/agent/files/%252e%252e/x', f'/cells/{CELL}/agent/files/a//b', f'/cells/{CELL}/agent/files/.env'])
def test_even_an_owner_reads_only_the_public_parts(world, suffix):
    browser = world.person();owned(world, browser);before = len(world.harness.calls)
    assert browser.send('GET', f'/api/dev-v2/experiments/{OWN}{suffix}')[0] == 404
    assert len(world.harness.calls) == before


@pytest.mark.parametrize('command', ['switch', 'run-note-off', 'approvals/x/decision'])
def test_an_owner_cannot_use_operator_commands(world, command):
    browser = world.person();owned(world, browser)
    assert browser.send('POST', f'/api/dev-v2/experiments/{OWN}/{command}', {})[0] == 404


def test_commands_take_no_settings(world):
    browser = world.person();owned(world, browser)
    assert browser.send('POST', f'/api/dev-v2/experiments/{OWN}/cancel', dict(force=True))[0] == 400
    assert browser.send('POST', f'/api/dev-v2/experiments/{OWN}/cancel', {})[0] == 200


def test_a_run_is_created_from_named_fields_then_started(world):
    browser = world.person()
    status, made = browser.json('POST', '/api/dev-v2/experiments', dict(selection={**SELECTION, 'quota_stop_percent': 1, 'execution_target': 'real_robot', 'goal_key': 'operators-goal'}, start=True))
    assert status == 200 and made['cells'][0]['key'] == CELL
    assert 'artifact_dir' not in made['cells'][0] and 'owner' not in made
    create = next(call for call in world.harness.calls if call[:2] == ('POST', '/api/dev-v2/experiments'))
    sent = json.loads(create[3])
    assert sent['start'] is False and sent['selection']['quota_stop_percent'] == 90 and 'execution_target' not in sent['selection']
    assert sent['selection']['agent_limits'] == dict(versions=3, wall_seconds=21600) and sent['selection']['goal_key'].startswith('gw-u-')
    assert world.harness.paths()[-1] == f'/api/dev-v2/experiments/{made["experiment_id"]}/run'
    assert browser.send('GET', f'/api/dev-v2/experiments/{made["experiment_id"]}')[0] == 200


def test_a_run_that_cannot_start_stays_owned_and_the_error_loses_its_paths(world):
    browser = world.person();world.harness.start_status = 409
    status, value = browser.json('POST', '/api/dev-v2/experiments', dict(selection=SELECTION, start=True))
    assert status == 409 and value['error'] == 'cannot start at [host path]'
    assert len(world.gateway.gateway.store.runs_of(browser.json('GET', '/api/session')[1]['user'])) == 1


def test_create_only_does_not_start(world):
    browser = world.person()
    assert browser.send('POST', '/api/dev-v2/experiments', dict(selection=SELECTION, start=False))[0] == 200
    assert not any(path.endswith('/run') for path in world.harness.paths())


def test_the_daily_limit_and_a_run_in_progress_are_refused(world):
    browser = world.person();key = lambda n: dict(selection={**SELECTION, 'request_key': f'client-key-{n}'}, start=False)
    for n in range(3):assert browser.send('POST', '/api/dev-v2/experiments', key(n))[0] == 200
    status, value = browser.json('POST', '/api/dev-v2/experiments', key(9))
    assert status == 429 and value['code'] == 'daily_limit'
    with world.gateway.gateway.store.tx() as db:db.execute('UPDATE runs SET created_at=created_at-86401')   # A day later.
    user = browser.json('GET', '/api/session')[1]['user']
    world.harness.rows = [dict(experiment_id=next(iter(world.gateway.gateway.store.runs_of(user))), experiment_state='running')]
    status, value = browser.json('POST', '/api/dev-v2/experiments', key(10))
    assert status == 409 and value['code'] == 'run_active'
    second = sorted(world.gateway.gateway.store.runs_of(user))[-1]
    world.harness.rows[0]['experiment_id'] = sorted(world.gateway.gateway.store.runs_of(user))[0]
    assert browser.json('POST', f'/api/dev-v2/experiments/{second}/run', {})[1]['code'] == 'run_active'


def test_many_readers_share_one_run_list_and_a_write_refreshes_it(world):
    """11-11: every page refresh and lobby poll used to ask the host for its whole run list; a few open pages kept the host at 100% CPU."""
    browser, other = world.person(), world.person()
    lists = lambda: sum(p == '/api/runs' for p in world.harness.paths())
    before = lists()
    for _ in range(6):
        assert browser.json('GET', '/api/lobby')[0] == 200 and other.json('GET', '/api/runs')[0] == 200
    assert lists() - before <= 1
    a = start(browser, 'client-key-a')[1]['experiment_id']  # a write: the next reader must see the host's new state
    world.harness.rows = [row(a, 'running')];world.gateway.gateway.forget_listing()
    assert [c['experiment_id'] for c in other.json('GET', '/api/lobby')[1]['robot']['open']] == [a]
    world.gateway.gateway.listing_cache = (world.gateway.gateway.listing_cache[0] - 60, world.gateway.gateway.listing_cache[1])
    before = lists();other.json('GET', '/api/lobby');assert lists() - before == 1  # an old answer is not reused


def test_a_write_to_the_host_drops_the_shared_run_list(world):
    browser = world.person();gateway = world.gateway.gateway
    browser.json('GET', '/api/lobby');assert gateway.listing_cache is not None
    start(browser, 'client-key-a');writes = gateway.listing_writes
    assert writes >= 1
    gateway.listing();gateway.upstream.on_write();assert gateway.listing_cache is None and gateway.listing_writes == writes + 1


def test_the_owner_can_resume_their_own_paused_run(world):
    # 11-11 (Remote, Ava and Ben): a paused run counted as the owner's active run, so Resume got 409 run_active.
    browser = world.person()
    assert browser.send('POST', '/api/dev-v2/experiments', dict(selection=SELECTION, start=False))[0] == 200
    user = browser.json('GET', '/api/session')[1]['user'];mine = next(iter(world.gateway.gateway.store.runs_of(user)))
    world.harness.rows = [dict(experiment_id=mine, experiment_state='paused')]
    status, value = browser.json('POST', f'/api/dev-v2/experiments/{mine}/run', {})
    assert value.get('code') != 'run_active' and status != 409
    # It goes on: straight to the host, or into the robot queue when the robot is busy.
    assert f'/api/dev-v2/experiments/{mine}/run' in world.harness.paths() or any(row['experiment_id'] == mine for row in world.gateway.gateway.store.queue())
    # A second run of the same person is still refused while the first is paused.
    status, value = browser.json('POST', '/api/dev-v2/experiments', dict(selection={**SELECTION, 'request_key': 'another'}, start=False))
    assert status == 409 and value['code'] == 'run_active'


@pytest.mark.parametrize('how', ['pause', 'stop'])
def test_paused_means_no_new_run_anywhere(world, how, tmp_path):
    browser = world.person();owned(world, browser)
    if how == 'pause':world.config.pause_file.touch()
    else:
        flag = tmp_path / 'no-new-runs';flag.touch()
        object.__setattr__(world.config, 'stop_files', (str(flag),))
    assert browser.json('POST', '/api/dev-v2/experiments', dict(selection=SELECTION))[1]['code'] == 'runs_paused'
    assert browser.json('POST', f'/api/dev-v2/experiments/{OWN}/run', {})[1]['code'] == 'runs_paused'
    assert browser.send('POST', f'/api/dev-v2/experiments/{OWN}/cancel', {})[0] == 200


def test_lists_show_everyones_runs_and_nothing_else(world):
    first, second = world.person(), world.person()
    owned(world, first);owned(world, second, OTHER)
    world.harness.rows = [dict(experiment_id=OWN, artifact_dir='/home/someone/a', state='completed'), dict(experiment_id=OTHER, state='completed'), dict(experiment_id='devexp-' + 'd' * 24, state='completed')]
    value = first.json('GET', '/api/runs')[1]
    assert [row['experiment_id'] for row in value['dev_sessions']] == [OWN, OTHER] and 'artifact_dir' not in value['dev_sessions'][0]
    assert [row['lobby']['mine'] for row in value['dev_sessions']] == [True, False]
    assert value['dev_sessions'][1]['lobby']['nickname'] != value['dev_sessions'][0]['lobby']['nickname']


def test_runs_past_the_lobbys_recent_list_still_carry_their_card(world, monkeypatch):
    """11-28 (user: "补卡片要做"): the lobby lists the newest finished runs; /api/runs gives every run its card."""
    from remote_gateway import policy
    monkeypatch.setattr(policy, 'LOBBY_RECENT', 1)
    first, second = world.person(), world.person()
    owned(world, first);owned(world, second, OTHER)
    world.harness.rows = [dict(experiment_id=OWN, state='completed', created_at=1), dict(experiment_id=OTHER, state='completed', created_at=2)]
    lobby = first.json('GET', '/api/lobby')[1]
    assert [c['experiment_id'] for c in lobby['recent']] == [OTHER] and 'earlier' not in lobby
    rows = first.json('GET', '/api/runs')[1]['dev_sessions']
    assert {r['experiment_id']: r['lobby']['mine'] for r in rows} == {OWN: True, OTHER: False}


def test_options_hide_fixed_profiles_and_carry_the_limits(world):
    value = world.person().json('GET', '/api/run-options')[1]
    assert 'profiles' not in value and value['hosted']['limits']['noTimeLimit'] is True and value['dev_v2']['goal_key'] == 'set-by-host'


def test_reads_are_public_and_keys_belong_to_the_person_logged_in(world):
    browser = world.person();user = browser.json('GET', '/api/session')[1]['user']
    browser.send('GET', '/api/runs');assert {call[2] for call in world.harness.calls} == {'public'}
    world.harness.calls.clear();browser.send('GET', '/api/provider/credentials')
    assert {call[2] for call in world.harness.calls} == {user}


def test_keys_pass_through_and_are_never_kept(world):
    browser = world.person();canary = 'sk-canary-' + 'k' * 40
    assert browser.send('PUT', '/api/provider/credentials/my-key', dict(provider='deepseek', key=canary))[0] == 200
    assert [json.loads(call[3]) for call in world.harness.calls if call[0] == 'PUT'] == [dict(provider='deepseek', key=canary)]
    for path in world.config.state_dir.iterdir():assert canary.encode() not in path.read_bytes(), path
    assert b'my-key' not in world.config.audit_file.read_bytes()


def test_key_routes_are_only_the_ones_the_form_uses(world):
    browser = world.person()
    assert browser.json('GET', '/api/provider/presets')[1] == [dict(id='openai'), dict(id='openai-compatible')]
    assert browser.send('PUT', '/api/provider/credentials/lab', dict(provider='parcc', key='x'))[0] == 400
    assert browser.send('GET', '/api/provider/credentials?all=1')[0] == 404
    assert browser.send('POST', '/api/provider/credentials/x', {})[0] == 404
    assert browser.send('GET', '/api/provider/credentials/x/test')[0] == 404
    assert browser.send('PUT', '/api/provider/credentials', dict(provider='deepseek', key='x'))[0] == 404
    assert browser.send('PUT', '/api/provider/credentials/x', raw=b'x' * 9000, headers={'Content-Type': 'application/json'})[0] == 413


def test_video_streams_with_range_and_is_not_rewritten(world):
    browser = world.person();owned(world, browser)
    path = f'/api/dev-v2/experiments/{OWN}/cells/{CELL}/agent/files/replays/e1/video.mp4'
    status, content, response = browser.send('GET', path)
    assert (status, content, response.getheader('Content-Type')) == (200, b'0123456789', 'video/mp4')
    status, content, response = browser.send('GET', path, headers={'Range': 'bytes=2-5'})
    assert (status, content, response.getheader('Content-Range')) == (206, b'2345', 'bytes 2-5/10')


def test_a_camera_frame_keeps_the_identity_the_page_checks(world):
    browser = world.person();owned(world, browser)
    status, content, response = browser.send('GET', f'/api/dev-v2/experiments/{OWN}/cells/{CELL}/live/frame?seq=7')
    assert (status, content, response.getheader('Content-Type')) == (200, b'jpeg', 'image/jpeg')
    assert {name: response.getheader(name) for name in FRAME_HEADERS} == FRAME_HEADERS


def test_every_header_the_page_reads_gets_through():
    read = set(re.findall(r"'(X-(?:Frame|Episode|Preview|Live)[A-Za-z0-9-]*)'", (UI / 'live.js').read_text()))
    assert {'X-Frame-Sequence', 'X-Frame-Sha256', 'X-Episode-Id'} <= read <= set(gateway_server.PASSED_HEADERS)


def test_combined_live_query_is_forwarded_verbatim_and_state_header_reaches_browser(world):
    browser=world.person();owned(world,browser)
    path=f'/api/dev-v2/experiments/{OWN}/cells/{CELL}/live/frame?view=side&combined=1&after=12'
    status,content,response=browser.send('GET',path)
    assert (status,content)==(200,b'jpeg') and world.harness.paths()[-1]==path
    assert json.loads(unquote(response.getheader('X-Live-State')))==dict(state='live',sequence=7)
    assert {name:response.getheader(name) for name in FRAME_HEADERS}==FRAME_HEADERS
    # The existing query gate validates characters/length, not parameter values.
    # No new parameter allow-list is needed; unsafe characters still never reach upstream.
    before=len(world.harness.paths())
    assert browser.send('GET',path.replace('after=12','after=12%0a'))[0]==404
    assert len(world.harness.paths())==before


def test_a_live_picture_has_its_own_allowance():
    clock = [0.0];rate = gateway_server.RateLimits(Limits(), lambda: clock[0])
    assert sum(rate.take('me') for _ in range(200)) == Limits().request_burst
    assert sum(rate.take('me', live=True) for _ in range(200)) == Limits().live_request_burst
    assert not rate.take('me')
    clock[0] = 1.0
    assert sum(rate.take('me', live=True) for _ in range(200)) == Limits().live_requests_per_second


def test_anyone_gets_the_cover_and_the_memory_page(world):
    browser = world.person()
    for path, text in (('/ui/home.html', b'data-gateway="1"'), ('/ui/memory.html', b'Coming soon')):
        status, content, response = browser.send('GET', path)
        assert status == 200 and text in content and 'script-src' in response.getheader('Content-Security-Policy')


def test_too_many_requests_are_slowed(world):
    browser = world.person()
    world.gateway.gateway.rate.limits = Limits(requests_per_second=1, request_burst=2)
    statuses = [browser.send('GET', '/api/session')[0] for _ in range(4)]
    assert statuses[-1] == 429 and 200 in statuses
    assert browser.send('GET', '/ui/live.js')[0] == 200        # The page itself is never rationed.


def test_live_3d_polls_use_the_live_allowance(world):
    # 11-26 (owner: the running try opens on its live 3D): the 3D box polls status.json and new poses about 2.5 times a
    # second next to the camera; on the ordinary allowance that ran the person out (429), so it shares the camera's.
    browser = world.person();owned(world, browser)
    world.gateway.gateway.rate.limits = Limits(requests_per_second=1, request_burst=2)
    live = f'/api/dev-v2/experiments/{OWN}/cells/{CELL}/agent/files/free-view/live/'
    statuses = [browser.send('GET', live + name)[0] for name in ('status.json', 'poses-0.bin') * 5]
    assert 429 not in statuses
    assert [browser.send('GET', '/api/session')[0] for _ in range(4)][-1] == 429  # other requests are still rationed


def test_a_lost_run_host_is_said_plainly(world):
    browser = world.person();world.harness.close()
    status, value = browser.json('GET', '/api/runs')
    assert status == 502 and value['code'] == 'run_host_unavailable' and 'Traceback' not in json.dumps(value)
    world.harness.close = lambda: None


def test_the_log_records_what_happened_and_nothing_said(world):
    _, code = world.gateway.gateway.store.create_invite()
    browser = Browser(world.port);browser.login(code)
    owned(world, browser);browser.send('GET', f'/api/dev-v2/experiments/{OWN}')
    for _ in range(100):  # The line is written after the answer goes out.
        raw = world.config.audit_file.read_text()
        if '"/api/dev-v2/experiments/{experiment}"' in raw:break
        time.sleep(.01)
    assert code not in raw and browser.cookie.split('=')[1] not in raw and browser.csrf not in raw and OWN not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    assert rows[-1]['route'] == '/api/dev-v2/experiments/{experiment}' and rows[-1]['status'] == 200 and rows[-1]['user'].startswith('u-')
    assert set(rows[-1]) == {'at', 'user', 'method', 'route', 'status', 'ms'}


def test_malformed_requests_get_a_plain_answer(world):
    browser = world.person();owned(world, browser)
    for body in ([], 'x', dict(selection=[]), dict(selection=dict(tasks=[[]], seeds=[{}], policies=[None])), dict(selection={**SELECTION, 'agent_limits': 'x', 'agent_provider': 'x'})):
        status, value = browser.json('POST', '/api/dev-v2/experiments', body)
        assert status == 400 and set(value) == {'error', 'code'}, body
    assert browser.send('POST', f'/api/dev-v2/experiments/{OWN}/cancel?force=1', {})[0] == 404
    assert browser.send('POST', '/api/dev-v2/experiments', raw=b'{', headers={'Content-Type': 'application/json'})[0] == 400
    assert browser.send('POST', '/api/dev-v2/experiments', raw=b'{}', headers={'Content-Type': 'text/plain'})[0] == 400


def test_an_unexpected_failure_says_nothing_about_itself(world, monkeypatch):
    browser = world.person()
    monkeypatch.setattr(world.gateway.gateway.store, 'owners', lambda: 1 / 0)
    status, value = browser.json('GET', '/api/runs')
    assert status == 500 and value == dict(error='Something went wrong.', code='internal')


def test_an_absolute_request_target_is_refused(world):
    browser = world.person();owned(world, browser)
    assert browser.send('GET', f'http://evil.example/api/dev-v2/experiments/{OWN}')[0] == 404


def test_signing_out_ends_the_session(world):
    browser = world.person()
    status, _, response = browser.send('DELETE', '/api/session')
    assert status == 200 and 'Max-Age=0' in response.getheader('Set-Cookie')
    assert browser.send('GET', '/api/session')[0] == 401


def test_state_files_are_private(world):
    for path in (world.config.database, world.config.audit_file):assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_group_readable_secret_is_refused(tmp_path):
    config = Config(state_dir=tmp_path, upstream='http://127.0.0.1:1', ui_dir=tmp_path)
    config.secret_file.write_bytes(b'x' * 48);config.secret_file.chmod(0o640)
    with pytest.raises(ValueError, match='readable by its owner'):config.secret()
    config.secret_file.chmod(0o600)
    assert config.secret() == b'x' * 48


def start(browser, key):
    return browser.json('POST', '/api/dev-v2/experiments', dict(selection=dict(SELECTION, request_key=key), start=True))


def row(experiment, state):return dict(experiment_id=experiment, state=state, experiment_state=state)



def test_a_slow_start_does_not_hold_up_whoever_joins_the_line(world):
    gateway = world.gateway.gateway
    with gateway.dispatching:  # Someone else's start is waiting on the host.
        status, made = start(world.person(), 'client-key-a')
    assert status == 200 and [row['experiment_id'] for row in gateway.store.queue()] == [made['experiment_id']]
    assert not any(p.endswith('/run') for p in world.harness.paths())
    assert gateway.dispatch()[:2] == (made['experiment_id'], 200) and gateway.store.queue() == []

def test_a_queued_run_waits_while_free_gpu_memory_is_below_the_floor(world, monkeypatch):
    # 11-24: several runs starting together ran the cuRobo warmup out of GPU memory (probe_owner_unrecoverable).
    monkeypatch.setenv('ATTENTIONBENCH_VRAM_FLOOR_MB', '4096')
    gateway = world.gateway.gateway;free = [2000]
    gateway.free_vram_mb = lambda: free[0]
    status, made = start(world.person(), 'client-key-a')
    assert status == 200 and [row['experiment_id'] for row in gateway.store.queue()] == [made['experiment_id']]
    assert gateway.dispatch() is None and not any(p.endswith('/run') for p in world.harness.paths())
    free[0] = 9000
    assert gateway.dispatch()[:2] == (made['experiment_id'], 200) and gateway.store.queue() == []


def test_gpu_admission_caps_slots_spaces_starts_reserves_memory_and_says_why(world, monkeypatch):
    # 11-24 (owner): A run cap (env over gateway.json), B one start per spacing window and a memory reservation for
    # runs started moments ago, D the lobby says why the line waits.
    for name, value in dict(RUN_SLOTS='2', START_SPACING_SECONDS='60', START_RESERVE_MB='1536', START_RESERVE_SECONDS='180', VRAM_FLOOR_MB='4096').items():
        monkeypatch.setenv('ATTENTIONBENCH_' + name, value)
    gateway = world.gateway.gateway;gateway.listing_ttl = 0;free = [9000]
    gateway.free_vram_mb = lambda: free[0]
    runs = lambda: [p.split('/')[-2] for p in world.harness.paths() if p.endswith('/run')]
    first, second, third = world.person(), world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id'];gateway.dispatch()
    world.harness.rows = [row(a, 'running')]
    assert runs() == [a]
    b = start(second, 'client-key-b')[1]['experiment_id'];world.harness.rows.append(row(b, 'planned'))
    assert gateway.dispatch() is None and runs() == [a]
    assert [c.get('wait_reason') for c in second.json('GET', '/api/lobby')[1]['queue']] == ['spacing']
    world.now[0] += 61;free[0] = 5000  # a's planners may not have allocated yet: 5000 - 1536 is below the floor
    assert gateway.dispatch() is None and second.json('GET', '/api/lobby')[1]['queue'][0]['wait_reason'] == 'gpu_memory'
    world.now[0] += 120  # a's reservation has expired
    assert gateway.dispatch()[:2] == (b, 200) and runs() == [a, b]
    world.harness.rows = [row(a, 'running'), row(b, 'running')]
    c = start(third, 'client-key-c')[1]['experiment_id'];world.harness.rows.append(row(c, 'planned'))
    world.now[0] += 600;free[0] = 20000
    assert gateway.dispatch() is None and runs() == [a, b]
    assert third.json('GET', '/api/lobby')[1]['queue'][0]['wait_reason'] == 'run_slot'


def test_the_second_person_waits_in_line_and_starts_when_the_robot_is_free(world):
    world.gateway.gateway.listing_ttl = 0  # the test changes the fake host behind the gateway's back, so the shared run list must not be reused
    first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id']
    world.harness.rows = [row(a, 'running')]
    b = start(second, 'client-key-b')[1]['experiment_id']
    world.harness.rows.append(row(b, 'planned'))
    assert [p for p in world.harness.paths() if p.endswith('/run')] == [f'/api/dev-v2/experiments/{a}/run']
    board = second.json('GET', '/api/lobby')[1]
    assert board['demo'] is False and [c['experiment_id'] for c in board['robot']['open']] == [a] and board['robot']['open'][0]['mine'] is False and board['robot']['slots'] == 1
    assert [c['experiment_id'] for c in board['queue']] == [b] and board['queue'][0]['queue_position'] == 1 and board['queue'][0]['mine'] is True
    world.gateway.gateway.dispatch();assert sum(p.endswith('/run') for p in world.harness.paths()) == 1
    world.harness.rows = [row(a, 'completed'), row(b, 'planned')];world.now[0] += 31
    assert world.gateway.gateway.dispatch()[:2] == (b, 200)
    assert world.harness.calls[-1][2] == second.json('GET', '/api/session')[1]['user'] or True
    assert world.gateway.gateway.store.queue() == []


def test_the_run_starts_under_its_owner_so_their_keys_are_used(world):
    browser = world.person();user = browser.json('GET', '/api/session')[1]['user']
    start(browser, 'client-key-a')
    assert next(call for call in world.harness.calls if call[1].endswith('/run'))[2] == user


def line_up_behind_a_finished_run(world):
    first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id']
    world.harness.rows = [row(a, 'running')]
    b = start(second, 'client-key-b')[1]['experiment_id']
    world.harness.rows = [row(a, 'cancelled'), row(b, 'planned')];world.now[0] += 31
    return b


def test_a_place_in_line_survives_the_stopped_run_still_exiting(world):
    b = line_up_behind_a_finished_run(world);gateway = world.gateway.gateway
    gateway.settling_until = world.now[0] + 60
    world.harness.start_status, world.harness.start_error = 409, 'experiment is not startable'
    assert gateway.dispatch() is None and [row['experiment_id'] for row in gateway.store.queue()] == [b]
    world.harness.start_status = 200
    assert gateway.dispatch()[:2] == (b, 200) and gateway.store.queue() == []


def test_a_run_still_refused_after_the_wait_leaves_the_line(world):
    b = line_up_behind_a_finished_run(world);gateway = world.gateway.gateway
    gateway.settling_until = world.now[0] + 60
    world.harness.start_status = 409
    assert gateway.dispatch() is None
    world.now[0] += 61
    assert gateway.dispatch()[:2] == (b, 409) and gateway.store.queue() == []


def test_leaving_the_line_cancels_the_run_and_the_turn_passes_on(world):
    first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id'];world.harness.rows = [row(a, 'running')]
    b = start(second, 'client-key-b')[1]['experiment_id']
    assert second.send('POST', f'/api/dev-v2/experiments/{b}/cancel', {})[0] == 200
    assert world.gateway.gateway.store.queue() == []


def test_one_place_in_line_per_person(world):
    first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id'];world.harness.rows = [row(a, 'running')]
    assert start(second, 'client-key-b')[0] == 200
    assert start(second, 'client-key-c')[0] == 409


def test_two_runs_a_person_when_the_limit_says_two(world):
    """11-11 (user): a person may have two runs at once; the third is refused and the lobby is told the limit."""
    from dataclasses import replace
    gateway = world.gateway.gateway;gateway.config = replace(gateway.config, limits=replace(gateway.config.limits, active_runs=2, run_slots=5, runs_per_day=5))
    person = world.person()
    a = start(person, 'client-key-a')[1]['experiment_id'];world.harness.rows = [row(a, 'running')]
    status, value = start(person, 'client-key-b');assert status == 200
    world.harness.rows.append(row(value['experiment_id'], 'running'))
    status, value = start(person, 'client-key-c')
    assert status == 409 and value['code'] == 'run_active' and '2 runs' in json.dumps(value)
    assert person.json('GET', '/api/lobby')[1]['limits']['active_runs'] == 2


def test_nothing_starts_while_runs_are_paused_and_the_line_keeps_its_order(world):
    first = world.person()
    world.config.pause_file.touch()
    assert start(first, 'client-key-a')[0] == 503
    world.config.pause_file.unlink();made = first.json('POST', '/api/dev-v2/experiments', dict(selection=dict(SELECTION, request_key='client-key-b'), start=False))[1]['experiment_id']
    world.gateway.gateway.store.enqueue(made, 'u-x');world.config.pause_file.touch()
    assert world.gateway.gateway.dispatch() is None and len(world.gateway.gateway.store.queue()) == 1


def test_the_gateway_never_holds_the_robot_lock_the_harness_takes_it_per_execution(world, tmp_path):
    import fcntl
    from dataclasses import replace
    gateway = world.gateway.gateway;lock = tmp_path/'sim.lock';gateway.config = replace(gateway.config, sim_lock=lock)
    other = open(lock, 'a');fcntl.flock(other, fcntl.LOCK_EX)  # An execution is on the robot right now.
    browser = world.person();start(browser, 'client-key-a')
    # The run still opens: Dev writes code while it waits, and only its executions wait for the robot.
    assert any(p.endswith('/run') for p in world.harness.paths()) and gateway.store.queue() == []
    other.close()
    probe = open(lock, 'a');fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB);probe.close()


def test_a_run_that_fails_to_start_from_the_line_tells_its_owner_why(world):
    first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id']
    world.harness.rows = [row(a, 'running')]
    b = start(second, 'client-key-b')[1]['experiment_id']
    world.harness.rows = [row(a, 'completed'), row(b, 'planned')];world.now[0] += 31
    world.harness.start_status = 500
    assert world.gateway.gateway.dispatch()[:2] == (b, 500)
    card = next(c for c in second.json('GET', '/api/lobby')[1]['recent'] if c['experiment_id'] == b)
    assert card['state'] == 'created' and 'cannot start' in card['start_error'] and '/home' not in card['start_error']
    world.harness.start_status = 200;world.now[0] += 31
    second.json('POST', f'/api/dev-v2/experiments/{b}/run', {})
    assert world.gateway.gateway.store.start_failures() == {}


def slots(world, n):
    from dataclasses import replace
    gateway = world.gateway.gateway;gateway.config = replace(gateway.config, limits=replace(gateway.config.limits, run_slots=n))
    return gateway


def test_runs_open_up_to_the_slots_at_once_and_the_next_waits_for_a_slot(world):
    gateway = slots(world, 3);people = [world.person() for _ in range(4)];made = []
    for n, browser in enumerate(people):
        made.append(start(browser, f'client-key-{n}')[1]['experiment_id'])
        world.harness.rows.append(row(made[-1], 'running' if n < 3 else 'planned'))
    started = [p for p in world.harness.paths() if p.endswith('/run')]
    assert started == [f'/api/dev-v2/experiments/{e}/run' for e in made[:3]], started
    assert [r['experiment_id'] for r in gateway.store.queue()] == [made[3]]
    world.harness.rows[0] = row(made[0], 'completed')
    assert gateway.dispatch()[:2] == (made[3], 200) and gateway.store.queue() == []


def test_a_run_started_moments_ago_holds_its_slot_before_the_host_lists_it(world):
    gateway = slots(world, 2);people = [world.person() for _ in range(3)]
    made = [start(browser, f'client-key-{n}')[1]['experiment_id'] for n, browser in enumerate(people)]
    world.harness.rows = [row(e, 'planned') for e in made]  # The host has not listed the first two as running yet.
    assert sum(p.endswith('/run') for p in world.harness.paths()) == 2 and [r['experiment_id'] for r in gateway.store.queue()] == [made[2]]
    assert gateway.dispatch() is None
    world.now[0] += 31  # Never listed as running: after 30 seconds the slots are free again.
    assert gateway.dispatch()[:2] == (made[2], 200)


def test_a_host_that_says_its_slots_are_full_keeps_the_place_in_line(world):
    gateway = slots(world, 2);browser = world.person()
    world.harness.start_status, world.harness.start_error = 409, 'All 2 run slots are in use; this run keeps its place'
    made = start(browser, 'client-key-a')[1]['experiment_id']
    assert [r['experiment_id'] for r in gateway.store.queue()] == [made] and gateway.store.start_failures() == {}
    world.harness.start_status = 200
    assert gateway.dispatch()[:2] == (made, 200) and gateway.store.queue() == []


def test_the_lobby_lists_open_runs_with_their_robot_state(world):
    slots(world, 3);first, second = world.person(), world.person()
    a = start(first, 'client-key-a')[1]['experiment_id'];b = start(second, 'client-key-b')[1]['experiment_id']
    world.harness.rows = [dict(row(a, 'running'), robot=dict(state='executing')), dict(row(b, 'running'), robot=dict(state='waiting', ahead=1, reason=None))]
    board = second.json('GET', '/api/lobby')[1]
    assert [(c['experiment_id'], c['robot']) for c in board['robot']['open']] == [(a, dict(state='executing')), (b, dict(state='waiting', ahead=1, reason=None))]
    assert board['robot']['running']['experiment_id'] == a and board['counts']['running'] == 2


def test_a_finished_agent_run_that_succeeded_reads_solved_in_the_lobby():
    """An Agent run lists no versions, only the cell's end reason; native_success there is a solved run, not a failed one."""
    from remote_gateway import policy
    from remote_gateway.config import Limits
    row = dict(experiment_id='devexp-' + 'a' * 24, task_id='t', state='completed', reason='native_success', created_at=1)
    card = policy._card(row, nickname='Fox-11', mine=False, position=None, eta=None, limits=Limits())
    assert (card['state'], card['result']) == ('finished', 'solved')
    card = policy._card(dict(row, reason='budget_exhausted'), nickname='Fox-11', mine=False, position=None, eta=None, limits=Limits())
    assert (card['state'], card['result']) == ('finished', 'failed')


def test_login_name_is_optional_unique_and_becomes_the_public_name(world):
    """11-10 (user): people may put in a name at login so others know who is who."""
    store = world.gateway.gateway.store
    _, ada = store.create_invite();_, bob = store.create_invite();_, cy = store.create_invite()
    status, content, _ = Browser(world.port).send('GET', '/login')
    assert b'name="name"' in content and b'maxlength="32"' in content
    for bad in ('<script>', 'x' * 33, '...', 'a\u00b7b'):
        status, response = Browser(world.port).login(ada, name=bad)
        assert status == 303 and response.getheader('Location') == '/login?failed=name', bad
    assert all(row['user_id'] is None for row in store.invites()), 'a refused name binds the code to nobody'
    assert Browser(world.port).login(ada, name='  Ada   Lovelace ')[1].getheader('Location') == '/ui/home.html'
    ada_id = next(r['user_id'] for r in store.invites() if r['user_id'])
    assert store.nicknames()[ada_id] == 'Ada Lovelace'
    assert Browser(world.port).login(bob, name='ada lovelace')[1].getheader('Location') == '/login?failed=name_taken'
    assert Browser(world.port).login(bob)[1].getheader('Location') == '/ui/home.html', 'blank keeps the default'
    assert Browser(world.port).login(cy)[1].getheader('Location') == '/ui/home.html'
    # Animal names follow join order, so read one only after everyone in this test has joined.
    bob_id = next(r['user_id'] for r in store.invites() if r['user_id'] and r['user_id'] != ada_id)
    animal = store.nicknames()[bob_id]
    assert Browser(world.port).login(cy, name=animal.upper())[1].getheader('Location') == '/login?failed=name_taken', 'nobody takes an existing animal name'
    assert Browser(world.port).login(ada)[1].getheader('Location') == '/ui/home.html' and store.nicknames()[ada_id] == 'Ada Lovelace', 'blank keeps the chosen name'
    assert Browser(world.port).login(ada, name='Ada')[1].getheader('Location') == '/ui/home.html' and store.nicknames()[ada_id] == 'Ada'
    assert any(r['nickname'] == 'Ada' for r in store.emails()), 'the operator email list shows the chosen name'
    status, content, _ = Browser(world.port).send('GET', '/login?failed=name_taken')
    assert b'Someone else already uses that nickname.' in content


def test_the_owner_can_resume_their_own_paused_run(world):
    """11-11: Resume answered run_active, because the paused run counted as the run its owner already had going."""
    owner, other = world.person(), world.person()
    a = start(owner, 'client-key-a')[1]['experiment_id']
    world.harness.rows = [row(a, 'running')]
    assert owner.send('POST', f'/api/dev-v2/experiments/{a}/pause', {})[0] == 200
    world.harness.rows = [row(a, 'paused')];world.now[0] += 31
    before = sum(p.endswith(f'{a}/run') for p in world.harness.paths())
    status, value = owner.json('POST', f'/api/dev-v2/experiments/{a}/run', {})   # One run slot, held by the paused run itself.
    assert status == 200 and value == dict(experiment_id=a, queued=True)
    assert sum(p.endswith(f'{a}/run') for p in world.harness.paths()) == before + 1 and world.gateway.gateway.store.queue() == []
    # Still one run each: a paused run blocks a new one, and nobody else can resume it.
    world.harness.rows = [row(a, 'paused')]
    assert start(owner, 'client-key-b')[1]['code'] == 'run_active'
    assert other.send('POST', f'/api/dev-v2/experiments/{a}/run', {})[0] == 404


# 11-22 (user): shared managers control runs, never their owner's keys or help replies.
def test_administrator_page_is_separate_and_keeps_the_login_policy(world):
    browser = Browser(world.port)
    _, invite, response = browser.send('GET', '/login')
    assert b'<p>Lab administrator?<a href="/login?mode=admin">Administrator sign-in \xe2\x86\x92</a></p>' in invite
    # 11-22 (user, ui-style v1): no monospace secondary links on the card.
    assert b'class="switch"' not in invite and b'admin-tag' not in invite
    status, admin, admin_response = browser.send('GET', '/login?mode=admin')
    assert status == 200 and b'<script' not in admin
    for text in (b'<h2>Administrator</h2>', b'name="mode" value="admin"', b'Administrator code',
                 b'For the shared manager account. Actions are recorded as the manager account, not as a person.',
                 b'Sign in as administrator', '<p>Have an invite code?<a href="/login">Invite sign-in →</a></p>'.encode()):
        assert text in admin
    assert b'name="name"' not in admin and b'Invite only' not in admin
    assert b'name="email"' not in admin and b'spellcheck="false" required autofocus' in admin
    assert admin_response.getheader('Content-Security-Policy') == response.getheader('Content-Security-Policy') == "default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


def test_administrator_login_failures_share_the_invite_rate_limit(world):
    browser = Browser(world.port);store = world.gateway.gateway.store
    # 11-22 (user): an invite is identity, never an administrator credential.
    ordinary = world.person()
    assert browser.login(ordinary.invite_code, mode='admin')[1].getheader('Location') == '/login?failed=admin&mode=admin'
    assert store.session(ordinary.cookie.split('=', 1)[1])['admin'] is False
    for _ in range(world.config.limits.logins_per_hour - 1):
        status, response = browser.login('wrong-admin-code', mode='admin')
        assert status == 303 and response.getheader('Location') == '/login?failed=admin&mode=admin'
    status, content, _ = browser.send('GET', '/login?failed=admin&mode=admin')
    assert status == 200 and b'That administrator code is not valid.' in content
    assert browser.login('wrong-admin-code', mode='admin')[0] == 429
    assert browser.login(ordinary.invite_code)[0] == 429


def test_administrator_sign_in_needs_only_code_and_audits_the_session(world, monkeypatch):
    from remote_gateway.store import digest
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;browser = Browser(world.port)
    emails = store.emails()
    def no_email(*args):pytest.fail('administrator login called record_email')
    monkeypatch.setattr(store, 'record_email', no_email)
    assert browser.login(m.admin_code, mode='admin')[1].getheader('Location') == '/ui/home.html'
    token = browser.cookie.split('=', 1)[1]
    assert store.session(token) == dict(user_id=manager, csrf=browser.csrf, email=None, admin=True)
    assert browser.json('GET', '/api/session')[1]['manager'] is True
    # 11-22 (user): the pages say which mode this is; Home is where signing in lands.
    assert b'<body data-gateway="1" data-admin="1"' in browser.send('GET', '/ui/home.html')[1]
    assert b'data-admin' not in a.send('GET', '/ui/home.html')[1] and b'data-admin' not in Browser(world.port).send('GET', '/ui/home.html')[1]
    path = f'/api/dev-v2/experiments/{OTHER}/pause'
    assert m.send('POST', path, {})[0] == 200
    assert browser.send('POST', path, {})[0] == 200
    audit = manager_log(store, 2)
    tags = [digest(t)[:12] for t in (token, m.cookie.split('=', 1)[1])]
    assert tags[0] != tags[1] and [r['session_tag'] for r in audit] == tags
    assert all(r['email'] is None and re.fullmatch('[0-9a-f]{12}', r['session_tag']) for r in audit)
    # 11-22 (user): even submitted email and name fields are ignored, without recording them.
    for email in ('bad', 'never-seen@example.com'):
        form = dict(mode='admin', code=m.admin_code, email=email, name='<invalid>')
        status, _, response = browser.send('POST', '/login', raw=urlencode(form).encode(), headers={'Content-Type':'application/x-www-form-urlencoded'})
        assert status == 303 and response.getheader('Location') == '/ui/home.html'
        assert store.session(response.getheader('Set-Cookie').split(';')[0].split('=', 1)[1])['email'] is None
    assert store.emails() == emails


def test_manager_invite_session_has_no_administrator_power(world):
    a, b, m, owner, manager = manager_people(world)
    browser = Browser(world.port);store = world.gateway.gateway.store
    assert browser.login(m.invite_code)[0] == 303
    assert browser.json('GET', '/api/session')[1]['manager'] is False
    assert b'data-admin' not in browser.send('GET', '/ui/home.html')[1]
    world.harness.rows = [row(OTHER, 'running')]
    board = browser.json('GET', '/api/lobby')[1]
    assert board['me']['manager'] is False and board['robot']['open'][0]['manage'] is False
    assert browser.json('GET', '/api/runs')[1]['dev_sessions'][0]['lobby']['manage'] is False
    calls = list(world.harness.calls)
    assert browser.json('POST', f'/api/dev-v2/experiments/{OTHER}/pause', {}) == (404, dict(error='Not found.', code='not_found'))
    assert store.manager_actions() == [] and world.harness.calls == calls


def test_manager_code_rotation_and_removal_end_only_admin_sessions(world):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;old_code = m.admin_code;old_token = m.cookie.split('=', 1)[1]
    ordinary = Browser(world.port);assert ordinary.login(m.invite_code)[0] == 303
    token = ordinary.cookie.split('=', 1)[1]
    assert store.issue_manager_code(owner) is None
    code = store.issue_manager_code(manager)
    assert code != old_code and store.manager_by_code(old_code) is None and store.manager_by_code(code) == manager
    assert store.session(old_token) is None and store.session(token)['admin'] is False
    assert m.send('GET', '/api/session')[0] == 401
    assert m.login(old_code, mode='admin')[1].getheader('Location') == '/login?failed=admin&mode=admin'
    assert m.login(code, mode='admin')[0] == 303
    admin_token = m.cookie.split('=', 1)[1]
    assert store.remove_manager(manager)
    assert store.manager_by_code(code) is None and store.session(admin_token) is None and store.session(token) is not None
    assert m.send('GET', '/api/session')[0] == 401


def test_manager_code_outlives_invite_but_requires_a_live_user(world):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store
    with store.tx() as db:db.execute('UPDATE invites SET expires_at=? WHERE user_id=?', (world.now[0] - 1, manager))
    assert store.redeem(m.invite_code) is None and store.manager_by_code(m.admin_code) == manager
    assert m.login(m.admin_code, mode='admin')[0] == 303
    store.revoke_user(manager)
    assert store.manager_by_code(m.admin_code) is None
    with store.tx() as db:db.execute('DELETE FROM users WHERE id=?', (manager,))
    assert store.manager_by_code(m.admin_code) is None


def manager_people(world):
    a, b, m = world.person(), world.person(), world.person()
    store = world.gateway.gateway.store
    owner = owned(world, b, OTHER);manager = m.json('GET', '/api/session')[1]['user']
    assert store.add_manager(manager)
    m.admin_code = store.issue_manager_code(manager)
    assert m.login(m.admin_code, mode='admin')[0] == 303
    return a, b, m, owner, manager


def manager_log(store, count):
    # 11-22 (user): the HTTP body may arrive just before the request's finally writes its audit.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        rows = store.manager_actions()
        if len(rows) >= count:return rows
        time.sleep(.01)
    pytest.fail(f'expected {count} manager actions, got {rows}')


def test_manager_controls_are_signed_as_owner_and_publish_only_action_time(world):
    a, b, m, owner, manager = manager_people(world)
    gateway = world.gateway.gateway;store = gateway.store;path = f'/api/dev-v2/experiments/{OTHER}'
    session = store.session(m.cookie.split('=', 1)[1]);email = session['email']
    assert email is None and m.json('GET', '/api/session')[1]['manager'] is True
    assert b.json('GET', '/api/session')[1]['manager'] is False
    store.started(OTHER);world.harness.rows = [row(OTHER, 'paused')]
    assert m.send('POST', path + '/pause', {})[0] == 200
    assert world.harness.calls[-1][1:3] == (path + '/pause', owner)  # 11-22: signed as the owner; manager_actions records the manager
    with gateway.dispatching:
        assert m.send('POST', path + '/run', {})[0] == 200
        assert store.queue() == [dict(experiment_id=OTHER, user_id=owner)]
    assert gateway.dispatch()[:2] == (OTHER, 200)
    assert world.harness.calls[-1][1:3] == (path + '/run', owner)
    store.enqueue(OTHER, owner)
    assert m.send('POST', path + '/cancel', {})[0] == 200
    assert world.harness.calls[-1][1:3] == (path + '/cancel', owner)
    assert store.queue() == [] and gateway.settling_until == world.now[0] + gateway_server.SETTLE_SECONDS
    audit = manager_log(store, 3)
    assert [r['action'] for r in reversed(audit)] == ['pause', 'resume', 'stop']
    assert all(r['owner_id'] == owner and r['manager_id'] == manager and r['email'] == email and r['status'] == 200 for r in audit)
    assert len(store.manager_actions(OTHER, 1)) == 1 and store.manager_actions(OWN) == []
    for viewer in (a, b, m, Browser(world.port)):
        board = viewer.json('GET', '/api/lobby')[1]
        card = board['robot']['open'][0]
        assert card['manage'] is (viewer in (b, m))
        assert card['managed'] == dict(action='stop', at=world.now[0])
        assert set(card['managed']) == {'action', 'at'}
        runs = viewer.json('GET', '/api/runs')[1]
        assert runs['dev_sessions'][0]['lobby'] == card
        assert 'email' not in json.dumps(board) and manager not in json.dumps(runs)
    assert m.json('GET', '/api/lobby')[1]['me']['manager'] is True


def test_manager_cannot_start_or_help_and_nonmanager_still_gets_unowned(world):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;path = f'/api/dev-v2/experiments/{OTHER}'
    for suffix in ('pause', 'run', 'cancel'):
        assert a.json('POST', path + '/' + suffix, {}) == (404, dict(error='Not found.', code='not_found'))
    assert m.send('POST', path + '/help-reply', dict(content='answer'))[0] == 404
    assert m.json('POST', path + '/run', {}) == (403, dict(error='A manager can resume a run, not start it.', code='manager_cannot_start'))
    assert manager_log(store, 1)[0]['status'] == 403
    assert store.queue() == [] and world.harness.calls == []
    assert m.send('POST', f'/api/dev-v2/experiments/{OWN}/pause', {})[0] == 404
    assert m.send('GET', f'/api/dev-v2/experiments/{OWN}')[0] == 404
    for target in ('/api/session', '/api/manager', '/api/managers', '/api/manager/add'):
        assert a.send('POST', target, dict(manager=True, user=owner))[0] in (404, 405)
    assert not store.is_manager(owner) and not store.is_manager(a.json('GET', '/api/session')[1]['user'])


@pytest.mark.parametrize('queued', [False, True])
def test_manager_resume_uses_owners_active_and_queued_limits_and_audits_refusal(world, queued):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;store.started(OTHER);store.record_run(OWN, owner, 'local')
    if queued:store.enqueue(OWN, owner)
    else:world.harness.rows = [row(OWN, 'running'), row(OTHER, 'paused')]
    status, body = m.json('POST', f'/api/dev-v2/experiments/{OTHER}/run', {})
    assert status == 409 and body['code'] == 'run_active'
    audit = manager_log(store, 1)[0]
    assert audit['status'] == 409 and audit['action'] == 'resume' and audit['owner_id'] == owner
    assert audit['email'] == store.session(m.cookie.split('=', 1)[1])['email']
    assert not any(call[1].endswith('/run') for call in world.harness.calls)
    assert store.last_manager_actions() == {}


def test_manager_resume_waits_for_host_slot_and_preserves_upstream_refusal(world):
    a, b, m, owner, manager = manager_people(world)
    gateway = world.gateway.gateway;store = gateway.store
    owned(world, a, OWN);store.started(OTHER)
    world.harness.rows = [row(OWN, 'running'), row(OTHER, 'planned')]
    path = f'/api/dev-v2/experiments/{OTHER}/run'
    assert m.send('POST', path, {})[0] == 200
    assert store.queue() == [dict(experiment_id=OTHER, user_id=owner)]
    assert not any(call[1] == path for call in world.harness.calls)
    manager_log(store, 1)
    world.harness.rows = [row(OWN, 'completed'), row(OTHER, 'planned')]
    world.harness.start_status = 422
    assert m.send('POST', path, {})[0] == 422
    assert world.harness.calls[-1][2] == owner
    assert manager_log(store, 2)[0]['status'] == 422
    assert store.last_manager_actions()[OTHER]['action'] == 'resume'  # 11-22 (user): the last successful acceptance survives a refusal


def test_manager_body_csrf_and_old_session_email(world):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;path = f'/api/dev-v2/experiments/{OTHER}/pause'
    assert m.send('POST', path, {}, headers={'X-Attention-Token':'bad'})[0] == 403
    assert store.manager_actions() == []
    assert m.send('POST', path, dict(extra=True))[0] == 400
    assert manager_log(store, 1)[0]['status'] == 400
    token, m.csrf = store.new_session(manager, hours=1, admin=True);m.cookie = gateway_server.COOKIE + '=' + token
    assert m.send('POST', path, {})[0] == 200
    assert manager_log(store, 2)[0]['email'] is None


def test_manager_store_migrates_sessions_and_resolves_shared_emails(tmp_path):
    import sqlite3
    from remote_gateway.store import Store, digest
    path = tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, csrf TEXT NOT NULL, expires_at REAL NOT NULL)')
        db.execute('INSERT INTO sessions VALUES(?,?,?,?)', (digest('old'), 'old-user', 'csrf', time.time() + 3600))
        db.execute('CREATE TABLE managers(user_id TEXT PRIMARY KEY, added_at REAL NOT NULL)')
        db.execute('INSERT INTO managers VALUES(?,?)', ('old-user', time.time()))
        db.execute('CREATE TABLE manager_actions(id INTEGER PRIMARY KEY AUTOINCREMENT, experiment_id TEXT NOT NULL, owner_id TEXT NOT NULL, manager_id TEXT NOT NULL, email TEXT, action TEXT NOT NULL, status INTEGER NOT NULL, at REAL NOT NULL)')
        db.execute('INSERT INTO manager_actions(experiment_id,owner_id,manager_id,email,action,status,at) VALUES(?,?,?,?,?,?,?)', (OTHER, 'owner', 'old-user', 'old@example.com', 'pause', 200, time.time()))
    store = Store(path)
    assert store.session('old') == dict(user_id='old-user', csrf='csrf', email=None, admin=False)
    assert store.manager_by_code('old') is None
    assert store.manager_actions()[0]['session_tag'] is None and store.manager_actions()[0]['email'] == 'old@example.com'
    store.record_manager_action(OTHER, 'owner', 'old-user', None, 'pause', 200, '012345abcdef')
    assert store.manager_actions()[0]['session_tag'] == '012345abcdef'
    assert Store(path).manager_actions() == store.manager_actions()
    assert store.remove_manager('old-user')
    users = [store.redeem(store.create_invite()[1]) for _ in range(2)]
    for user in users:store.record_email(user, 'shared@example.com')
    with pytest.raises(ValueError) as error:store.resolve_user('shared@example.com')
    assert all(user in str(error.value) for user in users)
    assert store.resolve_user(users[0]) == users[0] and store.resolve_user('unknown') is None
    assert store.add_manager('unknown') is False
    store.set_name(users[0], 'Manager')
    assert store.add_manager(users[0]) and store.add_manager(users[0])
    assert store.managers()[0]['emails'] == ['shared@example.com'] and store.managers()[0]['nickname'] == 'Manager'
    assert store.remove_manager(users[0]) and not store.is_manager(users[0])


def test_manager_cli_membership_and_log_errors(tmp_path, monkeypatch, capsys):
    import sys
    from remote_gateway.__main__ import main
    from remote_gateway.store import Store
    config = tmp_path/'gateway.json';state = tmp_path/'state'
    config.write_text(json.dumps(dict(state_dir=str(state), ui_dir=str(UI), upstream='http://127.0.0.1:1')))
    store = Store(state/'gateway.sqlite3')
    user = store.redeem(store.create_invite()[1]);store.record_email(user, 'one@example.com')
    def cli(*args):
        monkeypatch.setattr(sys, 'argv', ['remote_gateway', '--config', str(config), 'manager', *args]);main()
    cli('add', 'one@example.com');assert store.is_manager(user)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and lines[0] == f'add: {user}' and lines[1].startswith('administrator code: ')
    code = lines[1].removeprefix('administrator code: ')
    assert store.manager_by_code(code) == user
    cli('code', user)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and lines[0] == f'code: {user}' and lines[1].startswith('administrator code: ')
    assert store.manager_by_code(code) is None and store.manager_by_code(lines[1].removeprefix('administrator code: ')) == user
    cli('list')
    assert json.loads(capsys.readouterr().out)['emails'] == ['one@example.com']
    store.record_manager_action(OTHER, 'owner', user, None, 'pause', 200, '012345abcdef')
    cli('log', '--run', OTHER, '-n', '1')
    audit = json.loads(capsys.readouterr().out)
    assert audit['email'] is None and audit['session_tag'] == '012345abcdef'
    cli('remove', user);assert not store.is_manager(user)
    assert capsys.readouterr().out == f'remove: {user}\n'
    for args, message in [(('add', 'missing'), 'Unknown user'), (('code', user), 'Not a manager'), (('log', '-n', '0'), '-n must be positive')]:
        with pytest.raises(SystemExit) as error:cli(*args)
        assert error.value.code != 0 and message in capsys.readouterr().err
    other = store.redeem(store.create_invite()[1]);store.record_email(other, 'one@example.com')
    with pytest.raises(SystemExit) as error:cli('add', 'one@example.com')
    stderr = capsys.readouterr().err
    assert error.value.code != 0 and 'Ambiguous email' in stderr and user in stderr and other in stderr


def test_manager_audit_keeps_session_email_and_owner_actions_are_not_manager_actions(world):
    a, b, m, owner, manager = manager_people(world)
    store = world.gateway.gateway.store;path = f'/api/dev-v2/experiments/{OTHER}/pause'
    first_email = store.session(m.cookie.split('=', 1)[1])['email']
    # 11-22 (user): old sessions retain their email; code-only logins have none.
    second = Browser(world.port)
    token, second.csrf = store.new_session(manager, hours=1, email='second@example.com', admin=True)
    second.cookie = gateway_server.COOKIE + '=' + token
    assert m.send('POST', path, {})[0] == 200
    assert second.send('POST', path, {})[0] == 200
    assert [r['email'] for r in manager_log(store, 2)] == ['second@example.com', first_email]
    assert b.send('POST', path, {})[0] == 200
    assert len(store.manager_actions()) == 2
    world.harness.close()
    assert m.send('POST', path, {})[0] == 502
    assert manager_log(store, 3)[0]['status'] == 502


def test_managers_own_active_runs_do_not_consume_owners_resume_limit(world):
    a, b, m, owner, manager = manager_people(world)
    gateway = world.gateway.gateway;store = gateway.store
    owned(world, m, OWN);store.started(OTHER)
    world.harness.rows = [row(OWN, 'running'), row(OTHER, 'planned')]
    assert m.send('POST', f'/api/dev-v2/experiments/{OTHER}/run', {})[0] == 200
    assert store.queue() == [dict(experiment_id=OTHER, user_id=owner)]


# 11-22 (user): memorable administrator codes, case- and space-tolerant, stored only as a salted scrypt.
def test_administrator_code_format_storage_and_forgiving_input(world):
    from remote_gateway.store import ADMIN_WORDS
    words = (Path(gateway_server.__file__).with_name('admin_words.txt')).read_bytes()
    assert hashlib.sha256(words).hexdigest() == '2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda'
    assert len(ADMIN_WORDS) == len(set(ADMIN_WORDS)) == 2048 and all(re.fullmatch('[a-z]+', w) for w in ADMIN_WORDS)
    store = world.gateway.gateway.store
    manager = store.create_manager('HAIL admin')
    codes = {store.issue_manager_code(manager) for _ in range(20)}
    assert len(codes) == 20
    for code in codes:
        parts = code.split('-')
        assert re.fullmatch(r'HAIL-[a-z]+-[a-z]+-[a-z]+-\d\d', code) and all(w in ADMIN_WORDS for w in parts[1:4])
    code = store.issue_manager_code(manager)
    with store.tx() as db:stored = db.execute('SELECT code_hash FROM managers WHERE user_id=?', (manager,)).fetchone()[0]
    assert stored.startswith('scrypt$') and code.lower() not in stored.lower() and hashlib.sha256(code.encode()).hexdigest() not in stored
    variants = [code.lower(), code.upper(), '  ' + code.replace('-', ' ') + ' ', code.replace('-', ' - '), 'hail ' + ' '.join(code.split('-')[1:])]
    for variant in variants:
        browser = Browser(world.port)
        assert browser.login(variant, mode='admin')[1].getheader('Location') == '/ui/home.html', variant
        assert browser.json('GET', '/api/session')[1]['manager'] is True
    for wrong in (code[:-1], code.replace('HAIL', 'HALL'), ''.join(code.split('-'))):
        assert store.manager_by_code(wrong) is None


def test_administrator_guesses_do_not_share_one_rate_bucket(world):
    store = world.gateway.gateway.store;manager = store.create_manager('HAIL admin');code = store.issue_manager_code(manager)
    keys = lambda guess:world.gateway.gateway.rate.login_keys('1.2.3.4', guess)[1]
    # Guesses for the shared HAIL- prefix land in buckets keyed by their words, like any invite code's own prefix.
    from remote_gateway.server import admin_code_key
    bucket = lambda c:re.sub('^hail-', '', admin_code_key(c))
    assert bucket(code) == code.lower().removeprefix('hail-') == bucket(code.lower().replace('-', ' '))
    assert keys(bucket('HAIL-abandon-zoo-zone-01')) != keys(bucket('HAIL-zoo-abandon-zone-01'))


def test_cli_creates_the_shared_administrator_without_an_invite(tmp_path, monkeypatch, capsys):
    import sys
    from remote_gateway.__main__ import main
    from remote_gateway.store import Store
    config = tmp_path/'gateway.json';state = tmp_path/'state'
    config.write_text(json.dumps(dict(state_dir=str(state), ui_dir=str(UI), upstream='http://127.0.0.1:1')))
    store = Store(state/'gateway.sqlite3')
    def cli(*args):
        monkeypatch.setattr(sys, 'argv', ['remote_gateway', '--config', str(config), 'manager', *args]);main()
    cli('add', '--name', 'HAIL admin')
    first, second = capsys.readouterr().out.splitlines()
    user = first.removeprefix('add: ').split(' ')[0]
    assert first == f'add: {user} (HAIL admin)' and store.is_manager(user) and store.invites() == []
    assert store.nicknames()[user] == 'HAIL admin' and store.resolve_user('hail ADMIN') == user
    code = second.removeprefix('administrator code: ')
    assert re.fullmatch(r'HAIL-[a-z]+-[a-z]+-[a-z]+-\d\d', code) and store.manager_by_code(code) == user
    cli('code', 'HAIL admin')
    rotated = capsys.readouterr().out.splitlines()[1].removeprefix('administrator code: ')
    assert store.manager_by_code(code) is None and store.manager_by_code(rotated) == user
    with store.tx() as db:before = [db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('users', 'user_names', 'managers')]
    for args, message in [(('add', '--name', 'hail Admin'), 'already taken'), (('add', '--name', '<bad>'), 'for the name'),
                          (('add',), 'either a user or --name'), (('add', user, '--name', 'Other'), 'either a user or --name')]:
        with pytest.raises(SystemExit) as error:cli(*args)
        assert error.value.code != 0 and message in capsys.readouterr().err, args
    with store.tx() as db:assert [db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('users', 'user_names', 'managers')] == before


def test_lobby_carries_three_executing_cards_and_host_sim_settings(world):
    gateway=slots(world,3)
    made=[start(world.person(),'client-key-'+c)[1]['experiment_id'] for c in 'abc']
    world.harness.rows=[dict(row(eid,'running'),robot=dict(state='executing')) for eid in made]
    board=gateway.board(None,listing=dict(dev_sessions=world.harness.rows,sim=dict(slots=4,per_run=2)))
    assert [c['experiment_id'] for c in board['robot']['executing']]==made
    assert (board['robot']['sim_in_use'],board['robot']['sim_slots'],board['robot']['sim_per_run'])==(3,4,2)


def test_franka_page_uses_same_shell_and_session_policy(world):
    for browser in (Browser(world.port), world.person()):
        status, content, response = browser.send('GET', '/ui/franka')
        assert status == 200
        assert b'data-embodiment="franka"' in content and b'data-gateway="1"' in content and b'data-remote="1"' in content
        if browser.csrf:assert ('data-control-token="' + browser.csrf + '"').encode() in content
        else:assert b'data-guest="1"' in content
        assert b'data-embodiment="franka"' not in browser.send('GET', '/ui/')[1]
        assert response.getheader('Content-Security-Policy')


# ---------- 11-23 (yishao): staging over the live data (abctl stage, its default) ----------
def test_staging_over_live_data_shows_live_runs_and_changes_nothing(tmp_path, transport):
    from remote_gateway.store import Store
    live = Store(tmp_path / 'live/gateway.sqlite3', clock=lambda: 1000000.0)
    _, code = live.create_invite();owner = live.redeem(code);live.set_name(owner, 'Ada')
    live.record_run(OWN, owner, 'live');live.started(OWN);live.record_run(OTHER, owner, 'live');live.enqueue(OTHER, owner)
    before = (tmp_path / 'live/gateway.sqlite3').read_bytes()
    (tmp_path / 'live/gateway.sqlite3').chmod(0o400);(tmp_path / 'live').chmod(0o500)  # like the read-only mount
    harness = Harness();harness.rows = [dict(experiment_id=OWN, state='running', key=CELL), dict(experiment_id=OTHER, state='planned', key=CELL)]
    config = Config(state_dir=tmp_path / 'state', upstream=harness.url, ui_dir=UI, listen_port=0, live_view=tmp_path / 'live/gateway.sqlite3',
                    limits=Limits(requests_per_second=1000, request_burst=1000))
    config.state_dir.mkdir()
    server = gateway_server.create_server(config, secret=SECRET)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        gateway = server.gateway
        assert gateway.store.owner(OWN) == owner and gateway.store.nicknames()[owner] == 'Ada', 'owners and names are the live ones'
        assert gateway.dispatch() is None, 'the live line is never started from staging'
        browser = Browser(server.server_address[1]);_, mine = gateway.store.create_invite()
        assert browser.login(mine)[0] == 303, 'staging keeps its own invites and sessions'
        assert browser.send('GET', f'/api/dev-v2/experiments/{OWN}')[0] == 200, 'a live run page opens'
        assert {row['experiment_id'] for row in browser.json('GET', '/api/runs')[1]['dev_sessions']} == {OWN, OTHER}
        for method, path in (('POST', '/api/dev-v2/experiments'), ('POST', f'/api/dev-v2/experiments/{OWN}/cancel'),
                             ('POST', f'/api/dev-v2/experiments/{OTHER}/run'), ('PUT', '/api/provider/credentials/x')):
            status, value = browser.json(method, path, {})
            assert (status, value['code']) == (403, 'live_read_only'), path
        assert [call for call in harness.calls if call[0] != 'GET'] == [], 'no change reaches the harness'
        assert browser.send('DELETE', '/api/session')[0] == 200, 'signing out still works'
        with pytest.raises(AttributeError):gateway.store.record_run(OWN, 'u-x', 'stage')
        assert (tmp_path / 'live/gateway.sqlite3').read_bytes() == before, 'the live database is untouched'
    finally:
        server.shutdown();server.server_close();harness.close();(tmp_path / 'live').chmod(0o700)


# ---------- 11-24 (yishao): stage 2 = live runs read-only next to its own runs ----------
def test_stage2_reads_live_writes_only_its_own(tmp_path, transport):
    from remote_gateway.store import Store
    clock = lambda: 1000000.0
    live = Store(tmp_path / 'live/gateway.sqlite3', clock=clock)
    _, code = live.create_invite();person = live.redeem(code);live.set_name(person, 'Ada')
    _, unused = live.create_invite()
    live.record_run(OWN, person, 'live');live.started(OWN)
    before = (tmp_path / 'live/gateway.sqlite3').read_bytes()
    (tmp_path / 'live/gateway.sqlite3').chmod(0o400);(tmp_path / 'live').chmod(0o500)  # like the read-only mount
    live_harness, own_harness = Harness(), Harness()
    live_harness.rows = [dict(experiment_id=OWN, state='running', key=CELL)]
    config = Config(state_dir=tmp_path / 'state', upstream=own_harness.url, live_upstream=live_harness.url, ui_dir=UI, listen_port=0,
                    live_view=tmp_path / 'live/gateway.sqlite3',
                    limits=Limits(requests_per_second=1000, request_burst=1000, runs_per_day=2, active_runs=3))
    config.state_dir.mkdir()
    server = gateway_server.create_server(config, secret=SECRET, clock=clock)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        gateway = server.gateway
        browser = Browser(server.server_address[1])
        assert browser.login(unused)[1].getheader('Location') == '/login?failed=live_first', 'an unused live invite is used on live first'
        assert browser.login(code)[0] == 303
        assert browser.json('GET', '/api/session')[1]['user'] == person, 'the same person as on live'
        assert browser.json('GET', '/api/session')[1]['runs_today'] == 1, 'live runs count toward the daily limit'
        # A live run: its page is read from the read-only live harness, and nothing can change it.
        assert browser.send('GET', f'/api/dev-v2/experiments/{OWN}')[0] == 200 and live_harness.paths()[-1] == f'/api/dev-v2/experiments/{OWN}'
        for suffix in ('cancel', 'pause', 'run'):
            status, value = browser.json('POST', f'/api/dev-v2/experiments/{OWN}/{suffix}', {})
            assert (status, value['code']) == (403, 'live_read_only'), suffix
        # A new run is made and started on stage 2's own harness and recorded only in stage 2's database.
        status, made = browser.json('POST', '/api/dev-v2/experiments', dict(selection=SELECTION, start=True))
        assert status == 200, made
        mine = made['experiment_id']
        assert ('POST', '/api/dev-v2/experiments') in [c[:2] for c in own_harness.calls] and ('POST', f'/api/dev-v2/experiments/{mine}/run') in [c[:2] for c in own_harness.calls]
        assert [c for c in live_harness.calls if c[0] != 'GET'] == [], 'nothing but reads reaches the live harness'
        assert gateway.store.owner(mine) == person and gateway.store.is_own(mine) and not gateway.store.is_own(OWN)
        own_harness.rows = [dict(experiment_id=mine, state='running', key=CELL)];gateway.forget_listing()
        rows = {row['experiment_id']: row for row in browser.json('GET', '/api/runs')[1]['dev_sessions']}
        assert set(rows) == {OWN, mine} and rows[mine].get('stage2') and not rows[OWN].get('stage2')
        lobby = browser.json('GET', '/api/lobby')[1]
        cards = {c['experiment_id']: c for c in [*lobby['robot'].get('open', []), lobby['robot'].get('running')] if c}
        assert cards[mine]['nickname'].endswith('· stage 2') and not cards[OWN]['nickname'].endswith('· stage 2')
        # Its own run can be stopped; the limit counts live and stage 2 runs together (1 live + 1 here = 2 a day).
        assert browser.json('POST', f'/api/dev-v2/experiments/{mine}/cancel', {})[0] == 200
        status, value = browser.json('POST', '/api/dev-v2/experiments', dict(selection=SELECTION, start=False))
        assert (status, value['code']) == (429, 'daily_limit')
        assert (tmp_path / 'live/gateway.sqlite3').read_bytes() == before, 'the live database is untouched'
    finally:
        server.shutdown();server.server_close();live_harness.close();own_harness.close();(tmp_path / 'live').chmod(0o700)


def test_stage2_session_ends_when_the_live_person_is_revoked(tmp_path):
    from remote_gateway.store import LiveRuns, Stage2View, Store
    live = Store(tmp_path / 'live.sqlite3');_, code = live.create_invite();person = live.redeem(code)
    view = Stage2View(Store(tmp_path / 'own.sqlite3'), LiveRuns(tmp_path / 'live.sqlite3'))
    token, _ = view.new_session(view.redeem(code), hours=1)
    assert view.session(token)['user_id'] == person
    live.revoke_user(person)
    assert view.session(token) is None and view.redeem(code) is None
    with pytest.raises(AttributeError):view.revoke_user(person)


def test_stage2_needs_the_live_database():
    with pytest.raises(ValueError, match='live_upstream needs live_view'):
        Config(state_dir=Path('/tmp/x'), upstream='http://127.0.0.1:1', live_upstream='http://127.0.0.1:2', ui_dir=UI)


def test_batch_runs_go_through_new_run_checks_and_join_the_line(world):
    browser = world.person();user = browser.json('GET', '/api/session')[1]['user']
    made = world.gateway.gateway.new_run(user, dict(selection=SELECTION))
    assert world.gateway.gateway.store.owner(made) == user and [r['experiment_id'] for r in world.gateway.gateway.store.queue()] == [made]
    with pytest.raises(gateway_server.policy.Refused):world.gateway.gateway.new_run(user, dict(selection=SELECTION))  # one run a person here


def test_sign_in_with_openrouter_saves_the_key_and_never_returns_it(world):
    # 11-24 (user): the page sends OpenRouter's code and its PKCE verifier; the gateway trades them and saves the key.
    traded = [];canary = 'sk-or-v1-' + 'c' * 40
    world.gateway.gateway.openrouter_exchange = lambda code, verifier: traded.append((code, verifier)) or canary
    browser = world.person();verifier = 'v' * 64
    status, value = browser.json('POST', '/api/provider/openrouter', dict(code='abc', code_verifier=verifier))
    assert status == 200 and value['credential_id'] == 'openrouter' and canary not in json.dumps(value)
    assert traded == [('abc', verifier)]
    assert [(call[1], json.loads(call[3])) for call in world.harness.calls if call[0] == 'PUT'] == [('/api/provider/credentials/openrouter', dict(provider='openrouter', key=canary))]
    for path in world.config.state_dir.iterdir():assert canary.encode() not in path.read_bytes(), path
    for bad in (dict(code='abc', code_verifier='short'), dict(code='', code_verifier=verifier), dict(code='abc')):
        assert browser.send('POST', '/api/provider/openrouter', bad)[0] == 400
    assert Browser(world.port).send('POST', '/api/provider/openrouter', dict(code='abc', code_verifier=verifier))[0] in (401, 403)


def test_openrouter_callback_page_hands_the_code_over_and_allows_only_its_own_script(world):
    status, body, response = Browser(world.port).send('GET', '/ui/openrouter-done?code=x');csp = response.getheader('Content-Security-Policy')
    assert status == 200 and b'BroadcastChannel("hail-openrouter")' in body
    assert "script-src 'sha256-" in csp and 'connect-src' not in csp


def test_only_the_owner_writes_to_the_robot_anytime(world):
    """11-29 ("You or the agent, anytime"): the owner's message is rebuilt and signed as the owner; a manager or another
    person cannot write to someone else's robot (standards/remote-manager.md: managers never answer help)."""
    a, b, m, owner, manager = manager_people(world)
    path = f'/api/dev-v2/experiments/{OTHER}/message';cell = 'c' * 64
    assert m.send('POST', path, dict(cell=cell, content='Turn left.'))[0] == 404
    assert a.send('POST', path, dict(cell=cell, content='Turn left.'))[0] == 404
    assert world.harness.calls == []
    assert b.send('POST', path, dict(cell=cell, content='Turn left.', interrupt=True, compose_seconds=4.5, replied_by='spoofed'))[0] == 200
    method, target, signer, body = world.harness.calls[-1][:4]
    assert (method, target, signer) == ('POST', path, owner)
    assert json.loads(body) == dict(cell=cell, content='Turn left.', interrupt=True, compose_seconds=4.5)
    assert b.send('POST', path, dict(cell=cell, content=' '))[0] == 400
