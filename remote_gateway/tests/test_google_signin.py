"""11-25 (user): Google sign-in that keeps as little as possible: Google's account number and the verified email, limited to the
google_email_suffixes list (upenn.edu), with an optional "you may email me about this study" asked once. Google is never
called here: the token exchange is replaced."""
from base64 import urlsafe_b64encode
from hashlib import sha256
import json
import sqlite3
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from remote_gateway import server as gateway_server
from remote_gateway.config import Config, Limits, load
from remote_gateway.store import LiveRuns, Stage2View, Store
from remote_gateway.tests.test_gateway import SECRET, UI, Browser, Harness, transport  # noqa: F401  (transport is a fixture)

CLIENT = dict(web=dict(client_id='cid.apps.googleusercontent.com', client_secret='not-a-real-secret', redirect_uris=[]))
NOW = 1_800_000_000.0


def write_client(state, mode=0o600, value=CLIENT):
    path = state / 'google-client.json'
    path.write_text(json.dumps(value));path.chmod(mode)
    return path


def serve(config, now):
    gateway = gateway_server.create_server(config, secret=SECRET, clock=lambda: now[0])
    threading.Thread(target=gateway.serve_forever, daemon=True).start()
    return gateway


@pytest.fixture
def gw(tmp_path, transport):  # noqa: F811
    harness = Harness()
    config = Config(state_dir=tmp_path / 'state', upstream=harness.url, ui_dir=UI, listen_port=0, cookie_secure=False,
                    limits=Limits(logins_per_hour=50, logins_per_code_per_hour=50), google_email_suffixes=('upenn.edu',))
    config.state_dir.mkdir()
    now = [NOW]
    server = serve(config, now)
    claims_for = {}
    seen = []

    def exchange(code, verifier, redirect_uri, client):
        seen.append(dict(code=code, verifier=verifier, redirect=redirect_uri, client=client))
        if code not in claims_for:raise gateway_server.policy.Refused('google_refused', 'no', 400)
        return dict(claims_for[code])
    server.gateway.google_exchange = exchange

    class G:
        port = server.server_address[1];gateway = server.gateway

        def start(self, browser):
            """Press "Sign in with Google": the state cookie and Google's address."""
            status, _, response = browser.send('GET', '/login/google', headers={'Host': f'127.0.0.1:{self.port}'})
            assert status == 302, status
            cookie = response.getheader('Set-Cookie')
            browser.google_cookie = cookie.split(';')[0]
            return response.getheader('Location'), cookie

        def finish(self, browser, claims=None, *, state=None, cookie=True, code='code-1', **over):
            """Google sends the browser back with a code for these claims."""
            target, _ = self.start(browser)
            query = parse_qs(urlsplit(target).query)
            base = dict(iss='https://accounts.google.com', aud=CLIENT['web']['client_id'], exp=NOW + 3600, iat=NOW - 1, nonce=query['nonce'][0],
                        email_verified=True, sub='111', email='ann@upenn.edu')
            claims_for[code] = {**base, **(claims or {}), **over}
            headers = {'Cookie': browser.google_cookie} if cookie else {}
            status, content, response = browser.send('GET', '/login/google/done?' + urlencode(dict(state=state or query['state'][0], code=code)), headers=headers)
            set_cookie = response.getheader('Set-Cookie')
            if set_cookie and set_cookie.startswith('ab_session='):browser.cookie = set_cookie.split(';')[0]
            return status, content, response, query

    value = G();value.config, value.now, value.seen, value.harness = config, now, seen, harness
    yield value
    server.shutdown();server.server_close();harness.close()


def where(response):return response.getheader('Location') or ''


def test_google_sign_in_is_on_only_with_an_owner_only_client_file_and_a_suffix_list(gw, tmp_path):
    page = Browser(gw.port).send('GET', '/login')[1].decode()
    assert 'Sign in with Google' not in page and 'Invite only' in page
    assert where(Browser(gw.port).send('GET', '/login/google')[2]) == '/login?failed=google_off'
    write_client(gw.config.state_dir, 0o644)  # others could read the secret: off
    assert 'Sign in with Google' not in Browser(gw.port).send('GET', '/login')[1].decode()
    write_client(gw.config.state_dir, 0o600)  # dropped in, no restart
    page = Browser(gw.port).send('GET', '/login')[1].decode()
    assert 'Sign in with Google' in page and 'Use your upenn.edu Google account.' in page and '<script' not in page
    assert 'href="/login?mode=invite"' in page and 'Invite only' in Browser(gw.port).send('GET', '/login?mode=invite')[1].decode()
    assert 'Administrator' in Browser(gw.port).send('GET', '/login?mode=admin')[1].decode()
    write_client(gw.config.state_dir, 0o600, dict(web=dict(client_id='x')))  # no secret: off
    assert 'Sign in with Google' not in Browser(gw.port).send('GET', '/login')[1].decode()


def test_the_redirect_asks_google_for_openid_email_only_with_pkce_state_and_nonce(gw):
    write_client(gw.config.state_dir)
    target, cookie = gw.start(Browser(gw.port))
    parts = urlsplit(target);query = parse_qs(parts.query)
    assert f'{parts.scheme}://{parts.netloc}{parts.path}' == 'https://accounts.google.com/o/oauth2/v2/auth'
    assert query['scope'] == ['openid email'] and query['response_type'] == ['code'] and query['client_id'] == [CLIENT['web']['client_id']]
    assert query['redirect_uri'] == [f'http://127.0.0.1:{gw.port}/login/google/done'] and query['code_challenge_method'] == ['S256']
    assert query['prompt'] == ['select_account'] and len(query['state'][0]) >= 40 and len(query['nonce'][0]) >= 40
    assert cookie.startswith(f"ab_google={query['state'][0]};") and 'HttpOnly' in cookie and 'SameSite=Lax' in cookie and 'Path=/login/google' in cookie
    # the exchange gets the verifier whose S256 is the challenge, and the same redirect address
    browser = Browser(gw.port)
    status, _, _, q = gw.finish(browser)
    assert status == 200
    used = gw.seen[-1]
    assert urlsafe_b64encode(sha256(used['verifier'].encode()).digest()).rstrip(b'=').decode() == q['code_challenge'][0]
    assert used['redirect'] == q['redirect_uri'][0] and used['client']['client_secret'] == 'not-a-real-secret'
    # a bad Host never becomes a redirect address
    # (http.client sends its own Host first, so the pattern is checked directly)
    for bad in ('evil.com/x?', 'a b', 'x@evil.com', '', 'evil.com:99999999'):assert not gateway_server.HOST.fullmatch(bad), bad
    for good in ('hail-bench.com', '127.0.0.1:8863'):assert gateway_server.HOST.fullmatch(good)


def test_state_must_match_the_browser_cookie_and_is_used_once(gw):
    write_client(gw.config.state_dir)
    # no cookie (another browser started it): refused
    status, _, response, _ = gw.finish(Browser(gw.port), cookie=False)
    assert where(response) == '/login?failed=google' and 'Set-Cookie' not in str(response.getheaders())
    # a state that is not this browser's: refused
    status, _, response, _ = gw.finish(Browser(gw.port), state='x' * 43)
    assert where(response) == '/login?failed=google'
    # replay of a finished sign-in: refused
    browser = Browser(gw.port)
    status, _, response, query = gw.finish(browser)
    assert status == 200
    again = browser.send('GET', '/login/google/done?' + urlencode(dict(state=query['state'][0], code='code-1')), headers={'Cookie': browser.google_cookie})[2]
    assert where(again) == '/login?failed=google'
    # Google said no (the person cancelled)
    b = Browser(gw.port);target, _ = gw.start(b)
    q = parse_qs(urlsplit(target).query)
    assert where(b.send('GET', '/login/google/done?' + urlencode(dict(state=q['state'][0], error='access_denied')), headers={'Cookie': b.google_cookie})[2]) == '/login?failed=google'
    # too old
    b = Browser(gw.port);target, _ = gw.start(b);q = parse_qs(urlsplit(target).query)
    gw.now[0] += 601
    assert where(b.send('GET', '/login/google/done?' + urlencode(dict(state=q['state'][0], code='c')), headers={'Cookie': b.google_cookie})[2]) == '/login?failed=google'


@pytest.mark.parametrize('bad', [dict(aud='other-client'), dict(iss='https://evil.example'), dict(exp=NOW - 1), dict(iat=NOW + 3600),
                                 dict(nonce='wrong'), dict(email_verified=False), dict(email_verified='true'), dict(sub=''), dict(email='not-an-email')])
def test_every_id_token_check(gw, bad):
    write_client(gw.config.state_dir)
    status, _, response, _ = gw.finish(Browser(gw.port), bad)
    assert status == 303 and where(response) == '/login?failed=google'


@pytest.mark.parametrize('email,ok', [('ann@upenn.edu', True), ('Ann@SEAS.UPENN.EDU', True), ('ann@gmail.com', False), ('ann@notupenn.edu', False),
                                      ('ann@upenn.edu.evil.com', False), ('ann@upenn.education', False)])
def test_only_the_listed_email_suffixes_sign_in(gw, email, ok):
    write_client(gw.config.state_dir)
    status, _, response, _ = gw.finish(Browser(gw.port), dict(email=email))
    assert (status == 200) is ok
    if not ok:assert where(response) == '/login?failed=google_domain'
    page = Browser(gw.port).send('GET', '/login?failed=google_domain')[1].decode()
    assert 'Use a Google account with an email at upenn.edu.' in page


def test_a_first_sign_in_asks_two_optional_questions_then_later_sign_ins_go_home(gw):
    write_client(gw.config.state_dir)
    browser = Browser(gw.port)
    status, content, response, _ = gw.finish(browser)
    # the answer to Google's redirect moves on by itself (the session cookie is SameSite=Strict)
    assert status == 200 and b'content="0;url=/login/welcome"' in content and response.getheader('Set-Cookie').startswith('ab_session=')
    page = browser.send('GET', '/login/welcome')[1].decode()
    assert 'You may email me about this study' in page and 'type="checkbox" name="contact" value="yes"' in page and ' checked' not in page
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    form = lambda **f: browser.send('POST', '/login/welcome', raw=urlencode(f).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
    assert form(name='Ann', contact='yes')[0] == 403  # no csrf
    assert where(form(csrf=csrf, name='<b>')[2]) == '/login/welcome?failed=name'
    assert where(form(csrf=csrf, name='Ann', contact='yes')[2]) == '/ui/home.html'
    store = gw.gateway.store
    user = browser.json('GET', '/api/session')[1]['user']
    assert store.nicknames()[user] == 'Ann'
    [row] = store.emails()
    assert row['email'] == 'ann@upenn.edu' and row['contact'] is True and row['user_id'] == user
    # the same Google account later: the same person, straight home
    again = Browser(gw.port)
    status, content, _, _ = gw.finish(again, code='code-2')
    assert status == 200 and b'content="0;url=/ui/home.html"' in content and again.json('GET', '/api/session')[1]['user'] == user
    # someone else who leaves the box empty
    other = Browser(gw.port)
    gw.finish(other, dict(sub='222', email='bo@seas.upenn.edu'), code='code-3')
    csrf = other.send('GET', '/login/welcome')[1].decode().split('name="csrf" value="')[1].split('"')[0]
    other.send('POST', '/login/welcome', raw=urlencode(dict(csrf=csrf, name='')).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
    assert {r['email']: r['contact'] for r in store.emails()} == {'ann@upenn.edu': True, 'bo@seas.upenn.edu': False}
    # without a session the welcome page goes to sign-in
    assert where(Browser(gw.port).send('GET', '/login/welcome')[2]) == '/login'


def test_a_revoked_person_cannot_sign_in_with_google(gw):
    write_client(gw.config.state_dir)
    browser = Browser(gw.port)
    gw.finish(browser)
    user = browser.json('GET', '/api/session')[1]['user']
    gw.gateway.store.revoke_user(user)
    status, _, response, _ = gw.finish(Browser(gw.port), code='code-2')
    assert where(response) == '/login?failed=google_revoked'


def test_only_the_account_number_the_email_and_the_answer_are_kept(gw):
    write_client(gw.config.state_dir)
    browser = Browser(gw.port)
    gw.finish(browser, dict(name='Ann Lee', picture='https://x/p.jpg', given_name='Ann', locale='en', hd='upenn.edu'))
    db = sqlite3.connect(gw.config.database)
    assert [tuple(r) for r in db.execute('SELECT sub FROM google_accounts')] == [('111',)]
    assert [c[1] for c in db.execute('PRAGMA table_info(google_accounts)')] == ['sub', 'user_id', 'created_at']
    assert [c[1] for c in db.execute('PRAGMA table_info(contact_consent)')] == ['user_id', 'ok', 'at']
    dump = '\n'.join(db.iterdump())
    for word in ('Ann Lee', 'p.jpg', 'given_name', 'locale'):assert word not in dump


def test_stage_2_signs_in_only_google_accounts_the_live_site_knows(tmp_path):
    live = Store(tmp_path / 'live.sqlite3', clock=lambda: NOW)
    user, created = live.google_user('111')
    assert created and live.google_user('111') == (user, False) and live.google_known('111')
    view = Stage2View(Store(tmp_path / 'own.sqlite3', clock=lambda: NOW), LiveRuns(tmp_path / 'live.sqlite3', clock=lambda: NOW))
    assert view.google_user('111') == (user, False)
    assert view.google_user('999') == (None, False) and not view.google_known('999')  # never made on stage 2
    assert view.google_known('111')
    live.revoke_user(user)
    assert view.google_user('111') == (None, False) and view.google_known('111')
    # an older live database without the table knows nobody
    sqlite3.connect(tmp_path / 'old.sqlite3').execute('CREATE TABLE users(id TEXT)')
    old = Stage2View(Store(tmp_path / 'own2.sqlite3'), LiveRuns(tmp_path / 'old.sqlite3'))
    assert old.google_user('111') == (None, False) and old.google_known('111') is False


def test_stage_2_page_says_to_sign_in_on_live_first(tmp_path, transport):  # noqa: F811
    harness = Harness()
    Store(tmp_path / 'live.sqlite3')
    config = Config(state_dir=tmp_path / 'state', upstream=harness.url, ui_dir=UI, listen_port=0, cookie_secure=False, live_view=tmp_path / 'live.sqlite3',
                    live_upstream=harness.url, limits=Limits(logins_per_hour=50), google_email_suffixes=('upenn.edu',))
    config.state_dir.mkdir()
    write_client(config.state_dir)
    now = [NOW]
    server = serve(config, now)
    try:
        nonce = {}
        server.gateway.google_exchange = lambda code, verifier, redirect, client: dict(iss='accounts.google.com', aud=CLIENT['web']['client_id'], exp=NOW + 60,
                                                                                         iat=NOW, nonce=nonce['n'], email_verified=True, sub='777', email='cy@upenn.edu')
        b = Browser(server.server_address[1])
        response = b.send('GET', '/login/google', headers={'Host': '127.0.0.1:8863'})[2]
        q = parse_qs(urlsplit(response.getheader('Location')).query);nonce['n'] = q['nonce'][0]
        assert q['redirect_uri'] == [f'http://127.0.0.1:{server.server_address[1]}/login/google/done']
        done = b.send('GET', '/login/google/done?' + urlencode(dict(state=q['state'][0], code='c')), headers={'Cookie': response.getheader('Set-Cookie').split(';')[0]})[2]
        assert where(done) == '/login?failed=google_live_first'
        assert 'Sign in with Google on the live site once' in b.send('GET', '/login?failed=google_live_first')[1].decode()
        # known on live: signs in, straight home (the welcome questions are asked on live)
        Store(tmp_path / 'live.sqlite3').google_user('777')
        response = b.send('GET', '/login/google', headers={'Host': '127.0.0.1:8863'})[2]
        q = parse_qs(urlsplit(response.getheader('Location')).query);nonce['n'] = q['nonce'][0]
        status, content, _ = b.send('GET', '/login/google/done?' + urlencode(dict(state=q['state'][0], code='c')), headers={'Cookie': response.getheader('Set-Cookie').split(';')[0]})
        assert status == 200 and b'url=/ui/home.html' in content
    finally:
        server.shutdown();server.server_close();harness.close()


def test_the_suffix_list_is_checked_when_the_settings_load(tmp_path):
    base = dict(state_dir=str(tmp_path), upstream='http://127.0.0.1:1', ui_dir=str(tmp_path))
    def loads(value):
        path = tmp_path / 'g.json';path.write_text(json.dumps({**base, **value}));return load(path)
    assert loads(dict(google_email_suffixes=['upenn.edu', 'seas.upenn.edu'])).google_email_suffixes == ('upenn.edu', 'seas.upenn.edu')
    assert loads({}).google_email_suffixes == ()
    for bad in (['@upenn.edu'], ['.upenn.edu'], ['UPENN.edu'], ['edu'], ['upenn.edu', 'upenn.edu'], 'upenn.edu', [3]):
        with pytest.raises(ValueError):loads(dict(google_email_suffixes=bad))
    # the deployed template lists upenn.edu
    template = (UI.parents[2] / 'remote_gateway/deploy/host/gateway.json.in').read_text()
    assert '"google_email_suffixes": ["upenn.edu"]' in template


def test_the_operator_email_list_says_who_agreed_to_be_contacted(tmp_path, capsys, monkeypatch):
    store = Store(tmp_path / 'state' / 'gateway.sqlite3', clock=lambda: NOW)
    a, _ = store.google_user('1');store.record_email(a, 'a@upenn.edu');store.set_contact(a, True)
    b, _ = store.google_user('2');store.record_email(b, 'b@upenn.edu');store.set_contact(b, False)
    c, _ = store.google_user('3');store.record_email(c, 'c@upenn.edu')
    assert {r['email']: r['contact'] for r in store.emails()} == {'a@upenn.edu': True, 'b@upenn.edu': False, 'c@upenn.edu': None}
    import remote_gateway.__main__ as cli
    source = (UI.parents[2] / 'remote_gateway/__main__.py').read_text()
    assert "contact {({True: 'yes', False: 'no'}).get(row.get('contact'), '-')}" in source
    assert cli is not None


def test_google_button_is_a_link_not_a_form_submit():
    # 11-25: the login page's CSP has form-action 'self'; a form whose answer redirects to Google is blocked by browsers.
    from remote_gateway import pages
    assert 'href="/login/google"' in pages.GOOGLE_FORM
    assert 'action="/login/google"' not in pages.GOOGLE_FORM
