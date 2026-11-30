"""The HTTP side: login, the page, and the few routes a browser may use. Anything not listed here answers 404."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlencode, urlsplit
from base64 import urlsafe_b64decode, urlsafe_b64encode

from . import attention_log, gpu, policy, prices
from .pages import AVAILABILITY_SCRIPT, LOGIN_PAGE, INVITE_FORM, ADMIN_FORM, GOOGLE_FORM, WELCOME_FORM, SIGNED_IN_PAGE
from .store import LiveRuns, LiveView, Stage2View, Store, admin_code_key, digest
from .upstream import Upstream, UpstreamError

COOKIE = 'ab_session'
JSON_LIMIT = 8192
HINT_LIMIT = 1_150_000
# The page matches each camera frame to its identity with the X- headers, and throws away a frame that comes without them.
PASSED_HEADERS = ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag', 'Last-Modified',
                  'X-Frame-Sequence', 'X-Frame-Version', 'X-Frame-Sha256', 'X-Frame-Age', 'X-Episode-Id', 'X-Preview-State', 'X-Live-State')
BASE_HEADERS = {'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
UNOWNED = policy.Refused('not_found', 'Not found.', 404)
SETTLE_SECONDS = 60  # How long a stopped run's processes may take to exit.
PUBLIC = 'public'  # Who the harness sees for anything anyone may read. It holds no keys.
SCRIPT = re.compile(r'<script>(.*?)</script>', re.S)


class RateLimits:
    """Per person, a token bucket; failed logins counted by address, code prefix and hour."""
    def __init__(self, limits, clock):
        self.limits, self.clock, self.lock = limits, clock, threading.Lock()
        self.login_lock = threading.Lock()
        self.buckets, self.failures = {}, {}

    def take(self, user, live=False):
        rate, burst = (self.limits.live_requests_per_second, self.limits.live_request_burst) if live else (self.limits.requests_per_second, self.limits.request_burst)
        with self.lock:
            now = self.clock();tokens, last = self.buckets.get((user, live), (burst, now))
            tokens = min(burst, tokens + (now - last) * rate)
            if tokens < 1:
                self.buckets[(user, live)] = (tokens, now)
                return False
            self.buckets[(user, live)] = (tokens - 1, now)
            return True

    def login_keys(self, address, code):
        # Keep no clear invite prefix, even in memory. Shared prefixes limit guessing the rest of a code.
        return (('address', address), ('code', sha256(code[:6].encode()).hexdigest()), ('global', ''))

    def login_allowed(self, address, code=''):
        with self.lock:
            hour = int(self.clock() // 3600)
            self.failures = {key: value for key, value in self.failures.items() if key[1] == hour}
            caps = (self.limits.logins_per_hour, self.limits.logins_per_code_per_hour, self.limits.logins_global_per_hour)
            return all(self.failures.get((key, hour), 0) < cap for key, cap in zip(self.login_keys(address, code), caps))

    def login_failed(self, address, code=''):
        with self.lock:
            for group in self.login_keys(address, code):
                key = (group, int(self.clock() // 3600))
                self.failures[key] = self.failures.get(key, 0) + 1


class Audit:
    """What happened, never what was said: no bodies, cookies, keys or addresses."""
    def __init__(self, path, clock):
        self.path, self.clock, self.lock = path, clock, threading.Lock()
        path.touch(mode=0o600, exist_ok=True)

    def write(self, **row):
        with self.lock, self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(at=round(self.clock(), 3), **row), sort_keys=True) + '\n')


# 11-24 (user): Sign in with OpenRouter (OAuth PKCE, https://openrouter.ai/docs/use-cases/oauth-pkce).
OPENROUTER_KEYS = 'https://openrouter.ai/api/v1/auth/keys'
PKCE_VERIFIER = re.compile(r'[A-Za-z0-9._~-]{43,128}')
# The pop-up page: BroadcastChannel reaches the New run page on this site even when OpenRouter's page cut window.opener.
OPENROUTER_DONE = (
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>OpenRouter</title>'
    '<body style="font:15px/1.5 system-ui,sans-serif;margin:40px;color:#222;background:#f6f4ee"><p id="m">Finishing sign-in…</p>'
    '<script>(function(){var q=new URLSearchParams(location.search),c=q.get("code"),m=document.getElementById("m");'
    'if(!c){m.textContent="OpenRouter did not sign you in. You can close this window and try again.";return;}'
    'try{new BroadcastChannel("hail-openrouter").postMessage({code:c});}catch(e){}'
    'm.textContent="Signed in. You can close this window.";setTimeout(function(){window.close();},400);})();</script></body>')


def openrouter_exchange(code, verifier, *, timeout=20):
    """The person's OpenRouter key for this sign-in, or Refused. Plain HTTPS; nothing is logged."""
    request = urllib.request.Request(OPENROUTER_KEYS, data=json.dumps(dict(code=code, code_verifier=verifier, code_challenge_method='S256')).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:value = json.loads(response.read(65536))
    except urllib.error.HTTPError as exc:
        raise policy.Refused('openrouter_refused', 'OpenRouter did not accept the sign-in. Try again.', 400) from None
    except (OSError, ValueError):
        raise policy.Refused('openrouter_unreachable', 'OpenRouter could not be reached. Try again in a minute.', 502) from None
    key = value.get('key') if isinstance(value, dict) else None
    if not isinstance(key, str) or not 0 < len(key) <= 512:raise policy.Refused('openrouter_refused', 'OpenRouter did not return a key. Try again.', 502)
    return key


# 11-25 (user: "collect as little data as possible but allow auth ... log in with a google account", limited to the
# google_email_suffixes list): Google sign-in, authorization code flow with PKCE, state and nonce, asking only for
# "openid email". What is kept: Google's account number (sub) -> person, and the verified email (user_emails).
GOOGLE_AUTH = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN = 'https://oauth2.googleapis.com/token'
GOOGLE_ISSUERS = ('https://accounts.google.com', 'accounts.google.com')
GOOGLE_COOKIE = 'ab_google'
GOOGLE_PENDING_SECONDS = 600
GOOGLE_PENDING_MAX = 2000
HOST = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::[0-9]{1,5})?')


class GoogleClient:
    """The Web application client Google Cloud gives as "Download JSON", kept at <state_dir>/google-client.json, owner-only.
    Read when it changes, so dropping the file in needs no restart. Not there, unreadable or readable by others: off."""
    def __init__(self, path):
        self.path = Path(path);self.seen = None;self.value = None;self.lock = threading.Lock()

    def get(self):
        try:st = self.path.stat()
        except OSError:return None
        key = (st.st_mtime_ns, st.st_size, st.st_mode)
        with self.lock:
            if key == self.seen:return self.value
            self.seen = key;self.value = None
            if stat.S_IMODE(st.st_mode) & 0o077:
                print('google sign-in off: google-client.json must be readable by its owner only (chmod 600)', file=sys.stderr, flush=True)
                return None
            try:
                raw = json.loads(self.path.read_text(encoding='utf-8'))
                web = raw.get('web') if isinstance(raw, dict) and isinstance(raw.get('web'), dict) else raw
                client_id, secret = web.get('client_id'), web.get('client_secret')
            except (OSError, ValueError, AttributeError):client_id = secret = None
            if not (isinstance(client_id, str) and 0 < len(client_id) <= 256 and isinstance(secret, str) and 0 < len(secret) <= 256):
                print('google sign-in off: google-client.json has no web client_id and client_secret', file=sys.stderr, flush=True)
                return None
            self.value = dict(client_id=client_id, client_secret=secret)
            return self.value


def email_allowed(email, suffixes):
    """The address's domain is a listed suffix or ends in "." + one (seas.upenn.edu for upenn.edu)."""
    domain = email.rsplit('@', 1)[-1].lower() if isinstance(email, str) and email.count('@') == 1 else ''
    return bool(domain) and any(domain == s or domain.endswith('.' + s) for s in suffixes)


def b64url(raw):return urlsafe_b64encode(raw).rstrip(b'=').decode()


def google_exchange(code, verifier, redirect_uri, client, *, timeout=15):
    """The ID token's claims for this sign-in, or Refused. The token comes straight from Google's token endpoint over
    TLS, so (OpenID Connect Core 3.1.3.7, item 6) the TLS server check stands in for checking the token's signature;
    the claims are still checked by the caller (issuer, audience, expiry, nonce, verified email)."""
    body = urlencode(dict(code=code, client_id=client['client_id'], client_secret=client['client_secret'], redirect_uri=redirect_uri,
                          grant_type='authorization_code', code_verifier=verifier)).encode()
    request = urllib.request.Request(GOOGLE_TOKEN, data=body, headers={'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:value = json.loads(response.read(65536))
    except urllib.error.HTTPError:raise policy.Refused('google_refused', 'Google did not accept the sign-in.', 400) from None
    except (OSError, ValueError):raise policy.Refused('google_unreachable', 'Google could not be reached.', 502) from None
    token = value.get('id_token') if isinstance(value, dict) else None
    parts = token.split('.') if isinstance(token, str) and len(token) <= 8192 else []
    if len(parts) != 3:raise policy.Refused('google_refused', 'Google returned no ID token.', 502)
    try:claims = json.loads(urlsafe_b64decode(parts[1] + '=' * (-len(parts[1]) % 4)))
    except ValueError:raise policy.Refused('google_refused', 'Google returned an unreadable ID token.', 502) from None
    if not isinstance(claims, dict):raise policy.Refused('google_refused', 'Google returned an unreadable ID token.', 502)
    return claims


def google_claims_ok(claims, *, client_id, nonce, now):
    """The checks every ID token must pass, whatever its email."""
    exp, iat = claims.get('exp'), claims.get('iat')
    return (claims.get('iss') in GOOGLE_ISSUERS and claims.get('aud') == client_id and type(exp) in (int, float) and exp > now
            and type(iat) in (int, float) and iat <= now + 300 and isinstance(nonce, str) and claims.get('nonce') == nonce
            and claims.get('email_verified') is True and isinstance(claims.get('sub'), str) and 0 < len(claims['sub']) <= 255
            and isinstance(claims.get('email'), str) and valid_email(claims['email']) is not None)



def with_help_split(row, clock):
    """The owner's active seconds per class during each help request of the run (attention.helps, from the ledger)."""
    att = (row.get('agent_resources') or {}).get('attention') if isinstance(row.get('agent_resources'), dict) else None
    helps = att.get('helps') if isinstance(att, dict) else None
    if not isinstance(helps, list) or not helps:return row
    eid = row.get('experiment_id')
    helps = [dict(h, active=clock.help_split(eid, h.get('requested_at'), h.get('answered_at'))) if isinstance(h, dict) else h for h in helps]
    return dict(row, agent_resources=dict(row['agent_resources'], attention=dict(att, helps=helps)))

class Gateway:
    def __init__(self, config, *, clock=time.time, secret=None):
        self.openrouter_exchange = openrouter_exchange  # 11-24: tests stand in for OpenRouter here
        self.google_exchange = google_exchange  # 11-25: and for Google here
        self.google_client = GoogleClient(config.state_dir / 'google-client.json')
        self.google_pending = {};self.google_lock = threading.Lock()
        self.config, self.clock = config, clock
        self.store = Store(config.database, clock=clock)
        secret = secret if secret is not None else config.secret()
        # 11-24 (yishao): stage 2 = live runs read-only (live_upstream) next to its own (upstream); see Stage2View.
        self.stage2 = config.live_upstream is not None
        if self.stage2:self.store = Stage2View(self.store, LiveRuns(config.live_view, clock=clock))
        elif config.live_view is not None:self.store = LiveView(self.store, LiveRuns(config.live_view, clock=clock))
        self.upstream = Upstream(config.upstream, secret, clock=clock)
        self.live_upstream = Upstream(config.live_upstream, secret, clock=clock) if self.stage2 else None
        self.rate = RateLimits(config.limits, clock)
        self.audit = Audit(config.audit_file, clock)
        self.attention_log = attention_log.AttentionLog(config.state_dir / 'attention-log', clock)
        self.active_clock = attention_log.ActiveClock(config.state_dir / 'active-time.json', clock)  # 11-25: owner's time on their own run's page
        self.prices = prices.OpenRouterPrices(config.state_dir / 'openrouter-prices.json', clock)  # 11-25: OpenRouter list prices for every run

        # Runs started in the last 30 seconds, which the host may not list as running yet: they hold their slot meanwhile.
        self.dispatching = threading.Lock();self.settling_until = 0.0;self.starting = {}
        self.free_vram_mb = gpu.free_vram_mb  # tests replace the reader
        # 11-24 GPU admission: when recent runs started (spacing + reservation) and why the head of the line waits.
        self.started_at = [];self.queue_wait = None
        # 11-11: every page refresh, lobby poll and notice check asked the host for its whole run list (2-4 s of host CPU
        # each); with a few pages open the harness ran at 100% and pages took 30-50 s. One shared answer serves all
        # readers for LISTING_TTL seconds, and only one request to the host is in flight at a time. Decisions (starting,
        # resuming, dispatching) still read fresh.
        self.listing_ttl = self.LISTING_TTL;self.listing_lock = threading.Lock();self.listing_cache = None;self.listing_writes = 0
        self.upstream.on_write = self.forget_listing  # someone's own Start / Pause / Stop must show at once

    def google(self):
        """Google's client when Google sign-in is on (the file is there and the suffix list is not empty), else None."""
        return self.google_client.get() if self.config.google_email_suffixes else None

    def google_begin(self, redirect_uri):
        """A new sign-in's (state, nonce, PKCE challenge); kept here for GOOGLE_PENDING_SECONDS."""
        state, nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        now = self.clock()
        with self.google_lock:
            for key in [k for k, v in self.google_pending.items() if now - v['at'] > GOOGLE_PENDING_SECONDS]:del self.google_pending[key]
            while len(self.google_pending) >= GOOGLE_PENDING_MAX:self.google_pending.pop(next(iter(self.google_pending)))
            self.google_pending[state] = dict(nonce=nonce, verifier=verifier, redirect=redirect_uri, at=now)
        return state, nonce, b64url(sha256(verifier.encode()).digest())

    def google_take(self, state):
        """The pending sign-in for this state, once; None when unknown, used or too old."""
        with self.google_lock:pending = self.google_pending.pop(state, None)
        return pending if pending and self.clock() - pending['at'] <= GOOGLE_PENDING_SECONDS else None

    def new_run(self, user, body):
        """11-24 (user): the batch command's way in. The same checks and selection as New run on the page (limits, task,
        models, lab Codex switch); the run is recorded as the person's and joins the line, which the serving gateway starts."""
        reason = self.unavailable()
        if reason:raise reason
        limits = self.config.limits
        if self.store.runs_today(user) >= limits.runs_per_day:
            raise policy.Refused('daily_limit', f'{user} has used the {limits.runs_per_day} runs for today.', 429)
        queued = sum(row['user_id'] == user for row in self.store.queue())
        if policy.active_runs(self.listing(fresh=True), self.store.runs_of(user)) + queued >= limits.active_runs:
            raise policy.Refused('run_active', f'{user} already has {limits.active_runs} runs going.', 409)
        status, options = self.upstream.json(user, 'GET', '/api/run-options')
        if status != 200:raise UpstreamError('the run host did not list its tasks')
        status, credentials = self.upstream.json(user, 'GET', '/api/provider/credentials')
        if status != 200:raise UpstreamError('the run host did not list the keys')
        settings = dict(lab_codex=self.config.lab_codex) if self.config.lab_codex is not None else {}
        selection = policy.rebuild(body, user=user, options=options, limits=limits, credentials=credentials, manager=self.store.is_manager(user), **settings)
        codex = self.config.lab_codex is not None and policy.uses_lab_codex(selection)
        reason = self.unavailable(codex=codex)
        if reason:raise reason
        status, made = self.upstream.json(user, 'POST', '/api/dev-v2/experiments', dict(selection=selection, start=False))
        if status != 200:raise policy.Refused('host_refused', str(policy.scrub(made))[:300], status)
        self.store.record_run(made['experiment_id'], user, self.config.host_id, lab_codex=codex)
        self.store.start_retried(made['experiment_id']);self.store.enqueue(made['experiment_id'], user)
        return made['experiment_id']

    def paused(self):
        return self.config.pause_file.exists() or any(Path(path).exists() for path in self.config.stop_files)

    def pause_message(self):
        # A stop file may carry one plain line for visitors (abctl writes one while it deploys).
        for path in (*self.config.stop_files, self.config.pause_file):
            try:line = Path(path).read_text(encoding='utf-8').strip().splitlines()[0].strip()
            except (OSError, UnicodeDecodeError, IndexError):continue
            if line:return line[:200]
        return 'New runs are paused for now; runs already going keep going.'

    def unavailable(self, *, codex=False):
        if self.paused():return policy.Refused('runs_paused', self.pause_message(), 503)
        if self.config.disk_path is not None:
            try:free = shutil.disk_usage(self.config.disk_path).free / 1024 ** 3
            except OSError:return policy.Refused('disk_low', 'New runs are paused: free disk space could not be checked.', 503)
            if free < self.config.min_free_gb:return policy.Refused('disk_low', 'New runs are paused: free disk space is below the required minimum.', 503)
        lab = self.config.lab_codex
        # A run recorded as Lab Codex was created while lab_codex was on; once it is off, such runs do not start.
        # The test gateway offers Codex without lab_codex, so its runs are never recorded as Lab Codex and are not stopped here.
        if codex and lab is None:return policy.Refused('lab_source_not_offered', 'Lab Codex runs are not offered right now.', 400)
        if codex and lab and self.store.codex_today() >= lab['runs_per_day']:
            return policy.Refused('codex_daily_limit', f'Lab Codex has reached its UTC daily limit of {lab["runs_per_day"]} runs. PARCC and your own keys remain available.', 429)
        return None

    LISTING_TTL = 2.0

    def forget_listing(self):self.listing_writes += 1;self.listing_cache = None

    def listing(self, fresh=False):
        with self.listing_lock:  # concurrent readers wait for the one request in flight instead of sending their own
            cached = self.listing_cache
            if not fresh and cached and time.monotonic() - cached[0] < self.listing_ttl:return json.loads(cached[1])
            writes = self.listing_writes
            status, value = self.upstream.json(PUBLIC, 'GET', '/api/runs')
            if status != 200:raise UpstreamError('the run host did not list its runs')
            self.store.observe_finished(value, policy.ENDED_STATES)
            if self.stage2:value = self.with_live_runs(value)
            # an answer that was already on its way when someone pressed Start / Pause may predate it: do not keep it
            if writes == self.listing_writes:self.listing_cache = (time.monotonic(), json.dumps(value))
            return value

    def with_live_runs(self, own):
        """Stage 2's listing: its own runs, then the live ones (read-only harness). Its own runs win on a clash; the simulator
        state is stage 2's harness's, which shares the host's lock with live."""
        status, live = self.live_upstream.json(PUBLIC, 'GET', '/api/runs')
        if status != 200:raise UpstreamError('the live run host did not list its runs')
        mine = {row.get('experiment_id') for row in own.get('dev_sessions', [])}
        return dict(own, dev_sessions=[dict(row, stage2=True) for row in own.get('dev_sessions', [])]
                    + [row for row in live.get('dev_sessions', []) if row.get('experiment_id') not in mine])

    def run_of_page(self, named):
        """The experiment a run page URL names: #exp=devexp-… directly, ?dev=<session> through the run list (cached 2 s)."""
        kind, value = named
        if kind == 'exp':return value
        try:rows = self.listing().get('dev_sessions', [])
        except Exception:return None
        return next((row.get('experiment_id') for row in rows if row.get('session_id') == value), None)

    def run_ended(self, experiment_id):
        """11-25 (user: "it should not tick the time for failed or stopped runs"): True once every row of the run is in an
        ended state (solved, failed, stopped, cancelled...), from the run list (cached 2 s). Unknown: not ended."""
        try:rows = [row for row in self.listing().get('dev_sessions', []) if row.get('experiment_id') == experiment_id]
        except Exception:return False
        return bool(rows) and all((row.get('experiment_state') or row.get('state')) in policy.ENDED_STATES | {'timed_out'} for row in rows)

    def going_runs(self, user):
        """11-29 (owner, paper III-B): the person's own runs that are going, for their time on other people's runs (peer)."""
        try:rows = self.listing().get('dev_sessions', [])
        except Exception:return []
        owned = self.store.runs_of(user)
        return sorted({row.get('experiment_id') for row in rows if row.get('experiment_id') in owned and policy.running(row)})

    def run_uncounted(self, experiment_id):
        """No owner time counts on this run: it has ended, or it is Zero shot throughout (11-25, user: a Zero shot run gets
        no help, so watching it is not help)."""
        if self.run_ended(experiment_id):return True
        try:rows = [row for row in self.listing().get('dev_sessions', []) if row.get('experiment_id') == experiment_id]
        except Exception:return False
        def policies(row):
            seg = row.get('policy_ids') or row.get('policy_segments')
            seg = seg if isinstance(seg, list) and seg else [row.get('policy_id')] if row.get('policy_id') else []
            return [x if isinstance(x, str) else (x or {}).get('policy_id') for x in seg]
        ids = [p for row in rows for p in policies(row)]
        return bool(ids) and all(p == 'autonomous' for p in ids)

    def own_listing(self, listing):
        """The runs this gateway starts and counts slots for: on stage 2 only its own."""
        if not self.stage2:return listing
        return dict(listing, dev_sessions=[row for row in listing.get('dev_sessions', []) if row.get('stage2')])

    def upstream_for(self, experiment_id):
        """Stage 2: a live run is read from the read-only live harness, its own runs from its own."""
        if self.stage2 and not self.store.is_own(experiment_id):return self.live_upstream
        return self.upstream

    def board(self, viewer, listing=None, *, manager=False):
        listing = listing if listing is not None else self.listing()
        board = policy.board(listing, owners=self.store.owners(), nicknames=self.store.nicknames(), queue=self.store.queue(), viewer=viewer, limits=self.config.limits, now=self.clock(), start_errors=self.store.start_failures(), run_order=self.store.run_order(), manager=manager, managed=self.store.last_manager_actions())
        reason = self.unavailable(codex=self.config.lab_codex is not None or any(self.store.codex_run(row['experiment_id']) for row in board['queue']))
        board['availability'] = dict(code=reason.code, message=reason.message) if reason else None
        # 11-24: why the line is not moving (the dispatcher's last decision, a few seconds old at most).
        wait = self.queue_wait if self.queue_wait and self.clock() - self.queue_wait['at'] < 30 else None
        for card in board.get('queue', []):
            if wait and wait['code'] != 'unavailable':card['wait_reason'] = wait['code']
        if self.stage2:
            own = self.store.own_runs()
            robot = board.get('robot') or {}
            for card in [*(robot.get('open') or []), robot.get('running'), *board.get('queue', []), *board.get('recent', []), *board.get('earlier', [])]:
                if isinstance(card, dict) and card.get('experiment_id') in own and not card.get('stage2'):
                    card['stage2'] = True;card['nickname'] = f'{card.get("nickname") or "Someone"} · stage 2'
        return board

    def open_runs(self, listing):
        """Runs holding a slot: those the host lists as running, and those started moments ago that it may not list yet."""
        now = self.clock();rows = {row.get('experiment_id'): row for row in listing.get('dev_sessions', [])}
        self.starting = {eid: until for eid, until in self.starting.items() if until > now and not (eid in rows and policy._state(rows[eid]) in policy.ENDED_STATES)}
        return {eid for eid, row in rows.items() if policy.running(row)} | set(self.starting)

    def dispatch(self):
        """Start the next run in line if a run slot is free. Returns what the host said about that run, or None if nothing started.
        The robot itself is not held here: the harness takes it for one execution at a time."""
        if self.config.live_view is not None and not self.stage2:return None  # the live site starts its own line
        # A start can hold the host for 20 seconds or more. Whoever joins the line meanwhile keeps their place and is answered at once; the loop starts them.
        if not self.dispatching.acquire(blocking=False):return None
        try:return self.start_next()
        finally:self.dispatching.release()

    def start_next(self):
        line = self.store.queue()
        listing = self.own_listing(self.listing(fresh=True))
        if not line:return None
        head = line[0];now = self.clock();values = gpu.admission(self.config.limits)
        self.started_at = [at for at in self.started_at if now - at < max(values['spacing'], values['reserve_seconds'])]
        def wait(code):
            self.queue_wait = dict(code=code, at=now);return None
        # A paused run still holds its own slot, so resuming it needs no free one.
        if len(self.open_runs(listing) - {head['experiment_id']}) >= values['run_slots']:return wait('run_slot')
        reason = self.unavailable(codex=self.store.codex_run(head['experiment_id']))
        if reason:return wait('unavailable')
        # 11-24: one start per spacing window, so each run's planners allocate before the next run is admitted.
        if self.started_at and now - max(self.started_at) < values['spacing']:return wait('spacing')
        # GPU-memory floor (11-24): several runs starting together ran the cuRobo warmup out of memory. The run keeps
        # its place in line and a later pass starts it once free GPU memory, less what recent starts will still take,
        # is back above the floor.
        if gpu.short_of_memory(self.free_vram_mb(), self.started_at, now, values):return wait('gpu_memory')
        self.queue_wait = None
        status, value = self.upstream.json(head['user_id'], 'POST', f'/api/dev-v2/experiments/{head["experiment_id"]}/run', {})
        if status != 200:print('dispatch refused:', status, str(value.get('error') if isinstance(value, dict) else value)[:200], file=sys.stderr, flush=True)
        # A stopped run is listed as ended before its processes are gone, so for a while a refusal keeps this one's place and the next pass retries.
        # The host counting one more open run than the list shows is the same race: the place is kept.
        if status == 409 and (self.clock() < self.settling_until or 'run slots are in use' in str(value.get('error') if isinstance(value, dict) else value)):
            return None
        self.store.dequeue(head['experiment_id'])
        if status == 200:
            self.store.started(head['experiment_id'])
            self.starting[head['experiment_id']] = self.clock() + 30
            self.started_at.append(self.clock())
        else:
            # Whoever waited in line may be away; the reason stays on the run for them to read.
            self.store.start_failed(head['experiment_id'], str(value.get('error') if isinstance(value, dict) and value.get('error') else f'The run host refused the start (HTTP {status}).')[:300])
        return head['experiment_id'], status, value

    def loop(self, stop):
        while not stop.wait(3):
            try:self.dispatch()
            except Exception as error:print('dispatch error:', type(error).__name__, file=sys.stderr, flush=True)


EMAIL = re.compile(r'[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}')


def valid_email(value):
    """A plain address (name@domain.tld), lower-cased; None otherwise. Nothing is sent to it."""
    value = value.strip().lower()
    return value if len(value) <= 254 and EMAIL.fullmatch(value) else None


NAME = re.compile(r"[\w .'-]{1,32}")


def valid_name(value):
    """A public name: 1-32 letters, digits, spaces, . _ ' -, with at least one letter or digit; '' when left blank; None if not allowed."""
    value = ' '.join(value.split())
    if not value:return ''
    return value if NAME.fullmatch(value) and any(ch.isalnum() for ch in value) else None


class Handler(BaseHTTPRequestHandler):
    server_version = 'gateway'
    sys_version = ''
    timeout = 30  # An idle or stalled connection gives its thread back.

    def log_message(self, *args):pass  # The audit log below is the only record.

    @property
    def gateway(self):return self.server.gateway

    def serve(self):
        started = time.monotonic();self.status = 0;self.user = None;self.manager_action = None
        try:
            self.route()
        except policy.Refused as refused:
            self.send_json(dict(error=refused.message, code=refused.code), refused.status)
        except UpstreamError as error:
            self.send_json(dict(error=f'{str(error).capitalize()}.', code='run_host_unavailable'), 502)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as error:
            print('gateway error:', type(error).__name__, file=sys.stderr, flush=True)  # The type only: a message can quote a request.
            self.send_json(dict(error='Something went wrong.', code='internal'), 500)
        finally:
            # 11-22 (user): include refusals and upstream failures, with this session's email and tag.
            if self.manager_action:self.gateway.store.record_manager_action(**self.manager_action, status=self.status)
            self.gateway.audit.write(user=self.user, method=self.command, route=policy.audit_route(urlsplit(self.path).path), status=self.status,
                                     ms=round((time.monotonic() - started) * 1000))
    do_GET = do_POST = do_PUT = do_DELETE = serve

    # Answers
    def send_bytes(self, body, content_type, status=200, headers=None):
        self.status = status
        self.send_response(status)
        for name, value in {**BASE_HEADERS, 'Content-Type': content_type, 'Content-Length': str(len(body)), 'Cache-Control': 'no-store', **(headers or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value, status=200, headers=None):
        self.send_bytes(json.dumps(value, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status, headers)

    def redirect(self, location, status=303, cookie=None):
        headers = {'Location': location, **({'Set-Cookie': cookie} if cookie else {})}
        self.send_bytes(b'', 'text/plain; charset=utf-8', status, headers)

    # Who is asking
    def session_token(self):
        cookie = SimpleCookie()
        try:cookie.load(self.headers.get('Cookie', ''))
        except CookieError:return None
        return cookie[COOKIE].value if COOKIE in cookie else None

    def client_ip(self):
        peer = self.client_address[0]
        try:
            if self.gateway.config.trusted_proxy and ip_address(peer).is_loopback:
                return str(ip_address(self.headers.get('X-Real-IP', '')))
        except ValueError:pass
        return peer

    def read_body(self, limit=JSON_LIMIT):
        try:size = int(self.headers.get('Content-Length', '0'))
        except ValueError:raise policy.Refused('invalid_body', 'Invalid request.', 400) from None
        if not 0 <= size <= limit:raise policy.Refused('body_too_large', 'Request too large.', 413)
        return self.rfile.read(size)

    def read_json(self, limit=JSON_LIMIT):
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':raise policy.Refused('invalid_body', 'JSON required.', 400)
        try:return json.loads(self.read_body(limit))
        except ValueError:raise policy.Refused('invalid_body', 'JSON required.', 400) from None

    def cookie(self, value, max_age):
        secure = '; Secure' if self.gateway.config.cookie_secure else ''
        return f'{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}'

    # Routes
    def route(self):
        parts = urlsplit(self.path);path = parts.path
        if len(self.path) > 2048 or not self.path.startswith('/') or not policy.safe_target(path):raise UNOWNED
        if path == '/login':return self.login(parts)
        if path in ('/login/google', '/login/google/done', '/login/welcome'):return self.google_route(parts, path)
        token = self.session_token()
        session = self.gateway.store.session(token) if token else None
        if session is None and not self.open_to_all(path):raise policy.Refused('login_required', 'Please log in.', 401)
        self.user = session['user_id'] if session else None
        self.login_email = session['email'] if session else None
        # 11-22 (user): a non-secret hash prefix distinguishes shared administrator sessions.
        self.session_tag = digest(token)[:12] if session else None
        # 11-22 (user): manager membership alone grants nothing to an invite session.
        self.admin = bool(session and session['admin'] and self.gateway.store.is_manager(session['user_id']))
        # The page's own files are cheap and never reach the harness; losing one would break the page.
        if not path.startswith('/ui/') and not self.gateway.rate.take(self.user or self.client_ip(), live=path.endswith(('/live', '/live/frame')) or '/agent/files/free-view/live/' in path):raise policy.Refused('too_many_requests', 'Too many requests. Wait a moment.', 429)
        if session and self.command != 'GET' and not secrets.compare_digest(self.headers.get('X-Attention-Token', ''), session['csrf']):
            raise policy.Refused('csrf_token_required', 'Reload the page and try again.', 403)
        # 11-23 (yishao): staging over the live data only watches; signing in and out and the page's attention log still work.
        if self.gateway.config.live_view is not None and not self.gateway.stage2 and self.command != 'GET' and path not in ('/api/session', '/api/attention-log'):
            raise policy.Refused('live_read_only', 'This staging site shows the live runs read-only: starting, pausing, stopping and replying are off here.', 403)
        # 11-10 (user): the site opens on Home; its New run leads a visitor to the invite page.
        if path in ('/', '/ui'):return self.redirect('/ui/home.html', 302)
        # 11-20 (user): no gallery; everyone gets the run page (a visitor read-only). Old gallery links land there too.
        if path == '/ui/gallery' and self.command == 'GET':return self.redirect('/ui/', 302)
        if path == '/ui/' and self.command == 'GET':return self.page(session, 'index.html')
        if path in policy.UI_PAGES and self.command == 'GET':return self.page(session, policy.UI_PAGES[path])
        if path == '/ui/free_view.html' and self.command == 'GET':return self.free_view()
        if path == '/ui/openrouter-done' and self.command == 'GET':return self.openrouter_done()
        if path.startswith('/ui/') and self.command == 'GET':return self.asset(path[4:])
        if path == '/api/session':return self.session_route(session, token)
        if path == '/api/home/status' and self.command == 'GET':
            status, value = self.gateway.upstream.json(PUBLIC, 'GET', path)
            return self.send_json(policy.filter_home(value) if status == 200 else policy.scrub(value), status)
        if path == '/api/home/scene' and self.command == 'GET':return self.relay(policy.home_scene(parts.query))
        if path == '/api/lobby' and self.command == 'GET':return self.send_json(policy.scrub(policy.lobby_view(self.gateway.board(self.user, manager=self.admin))))
        if path == '/api/run-options' and self.command == 'GET':return self.options()
        if path == '/api/runs' and self.command == 'GET':return self.runs()
        if path == '/api/notices' and self.command == 'GET':return self.send_json(dict(generated_at=None, notices=[]))
        if path == '/api/provider/openrouter' and self.command == 'POST':return self.openrouter_signin()
        if path.startswith('/api/provider/'):return self.provider(parts)
        if path == '/api/attention-log' and self.command == 'POST':return self.attention_events()
        if path == '/api/dev-v2/experiments' and self.command == 'POST':return self.create()
        match = policy.EXPERIMENT.fullmatch(path)
        if match:return self.experiment(parts, *match.groups())
        raise UNOWNED

    def attention_events(self):
        """11-23: raw page events from a signed-in user's run page, kept for human-attention analysis (attention_log.py)."""
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':raise policy.Refused('invalid_body', 'JSON required.', 400)
        try:batch = json.loads(self.read_body(attention_log.BODY_LIMIT))
        except ValueError:raise policy.Refused('invalid_body', 'JSON required.', 400) from None
        try:result = self.gateway.attention_log.append(batch, user=self.user, session=self.session_tag, admin=self.admin, ua=self.headers.get('User-Agent'))
        except attention_log.Refused as refused:raise policy.Refused(refused.code, 'Not recorded.', refused.status) from None
        try:self.gateway.active_clock.observe(batch, user=self.user, resolve=self.gateway.run_of_page, owner_of=self.gateway.store.owner, ended=self.gateway.run_uncounted, going_of=self.gateway.going_runs)
        except Exception as error:print('active clock:', type(error).__name__, file=sys.stderr, flush=True)  # the log line is kept either way
        return self.send_json(result)

    def open_to_all(self, path):
        """Anyone may watch: the page and everyone's runs. Everything that starts, changes or uses a key needs an invite."""
        if self.command != 'GET':return False
        return path in ('/', '/ui', '/ui/', '/api/run-options', '/api/runs', '/api/lobby', '/api/notices', '/api/home/status', '/api/home/scene') or path.startswith('/ui/') or policy.EXPERIMENT.fullmatch(path) is not None

    def login(self, parts):
        if self.command == 'GET':
            query = parse_qs(parts.query);failed = query.get('failed', [''])[0]
            mode = query.get('mode', [''])[0]
            suffixes = self.gateway.config.google_email_suffixes
            # 11-25 (user): Google first; the invite form stays one link away ("Have an invite code?").
            google = GOOGLE_FORM.replace('__SUFFIXES__', escape(' or '.join(suffixes))) if self.gateway.google() and mode != 'invite' else None
            form = ADMIN_FORM if mode == 'admin' else google or INVITE_FORM
            message = {'1': 'That code is not valid.', 'admin': 'That administrator code is not valid.', 'email': 'Enter a valid email address.',
                       'name': 'Use up to 32 letters, numbers, spaces and . _ \' - for your nickname.',
                       'name_taken': 'Someone else already uses that nickname. Pick another.',
                       'live_first': 'Stage 2 uses your live account. This invite has not been used yet: sign in with it on the live site once, then here.',
                       'google': 'Google sign-in did not finish. Try again.',
                       'google_domain': f"Use a Google account with an email at {' or '.join(self.gateway.config.google_email_suffixes) or 'an allowed school'}.",
                       'google_revoked': 'This account can no longer sign in.',
                       'google_off': 'Google sign-in is not set up on this site.',
                       'google_live_first': 'Stage 2 uses your live account. Sign in with Google on the live site once, then here.'}.get(failed, '')
            return self.send_bytes(LOGIN_PAGE.replace('__FORM__', form).replace('__MESSAGE__', message).encode(), 'text/html; charset=utf-8',
                                   headers={'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})
        if self.command != 'POST':raise UNOWNED
        address = self.client_ip()
        form = parse_qs(self.read_body(1024).decode(errors='replace'), max_num_fields=5)
        admin = form.get('mode', [''])[0] == 'admin'
        code = form.get('code', [''])[0].strip()
        # 11-22 (user): administrator codes alone identify the account; ignore email and name.
        email = None;name = ''
        if not admin:
            # 11-09 (user): an invite still requires an email before its code is bound to a person.
            email = valid_email(form.get('email', [''])[0])
            if email is None:return self.redirect('/login?failed=email')
            # 11-10 (user): an optional public name; blank keeps the current one.
            name = valid_name(form.get('name', [''])[0])
            if name is None:return self.redirect('/login?failed=name')
        # Check and record together: concurrent guesses must not all pass the last available failure slot.
        with self.gateway.rate.login_lock:
            # 11-22 (user): every administrator code starts HAIL-; key the per-code bucket on the words, so guesses cannot lock the real code out cheaply.
            bucket = re.sub(r'^hail-', '', admin_code_key(code)) if admin else code
            if not self.gateway.rate.login_allowed(address, bucket):raise policy.Refused('too_many_logins', 'Too many attempts. Try again later.', 429)
            user = (self.gateway.store.manager_by_code(code) if admin else self.gateway.store.redeem(code)) if code else None
            if user is None:self.gateway.rate.login_failed(address, bucket)
        if user is None:
            if not admin and code and self.gateway.stage2 and self.gateway.store.unbound_invite(code):return self.redirect('/login?failed=live_first')
            return self.redirect('/login?failed=admin&mode=admin' if admin else '/login?failed=1')
        if name and not self.gateway.store.set_name(user, name):return self.redirect('/login?failed=name_taken')
        if not admin:self.gateway.store.record_email(user, email)
        self.user = user
        config = self.gateway.config
        token, _ = self.gateway.store.new_session(user, hours=config.session_hours, email=email, admin=admin)
        # 11-10 (user): signing in lands on Home; its New run then opens the form. (The Run page would open on
        # the newest run, often someone else's, which read as being dropped into a stranger's run.)
        self.redirect('/ui/home.html', cookie=self.cookie(token, config.session_hours * 3600))

    # 11-25: Google sign-in
    def google_route(self, parts, path):
        if self.command not in (('GET', 'POST') if path == '/login/welcome' else ('GET',)):raise UNOWNED
        if path == '/login/welcome':return self.google_welcome()
        client = self.gateway.google()
        if client is None:return self.redirect('/login?failed=google_off')
        address = self.client_ip()
        if path == '/login/google':
            with self.gateway.rate.login_lock:
                if not self.gateway.rate.login_allowed(address):raise policy.Refused('too_many_logins', 'Too many attempts. Try again later.', 429)
            host = self.headers.get('Host', '')
            if not HOST.fullmatch(host):raise policy.Refused('invalid_host', 'Invalid request.', 400)
            redirect_uri = f"{'https' if self.gateway.config.cookie_secure else 'http'}://{host}/login/google/done"
            state, nonce, challenge = self.gateway.google_begin(redirect_uri)
            target = GOOGLE_AUTH + '?' + urlencode(dict(client_id=client['client_id'], redirect_uri=redirect_uri, response_type='code', scope='openid email',
                                                       state=state, nonce=nonce, code_challenge=challenge, code_challenge_method='S256', prompt='select_account'))
            secure = '; Secure' if self.gateway.config.cookie_secure else ''
            return self.redirect(target, 302, cookie=f'{GOOGLE_COOKIE}={state}; Path=/login/google; HttpOnly; SameSite=Lax; Max-Age={GOOGLE_PENDING_SECONDS}{secure}')
        query = parse_qs(parts.query)
        state, code = query.get('state', [''])[0], query.get('code', [''])[0]
        cookie = SimpleCookie()
        try:cookie.load(self.headers.get('Cookie', ''))
        except CookieError:pass
        mine = cookie[GOOGLE_COOKIE].value if GOOGLE_COOKIE in cookie else ''
        pending = self.gateway.google_take(state) if state and mine and secrets.compare_digest(state, mine) else None
        def failed(why):
            with self.gateway.rate.login_lock:self.gateway.rate.login_failed(address)
            return self.redirect(f'/login?failed={why}')
        if pending is None or query.get('error') or not code or len(code) > 1024:return failed('google')
        try:claims = self.gateway.google_exchange(code, pending['verifier'], pending['redirect'], client)
        except policy.Refused:return failed('google')
        if not google_claims_ok(claims, client_id=client['client_id'], nonce=pending['nonce'], now=self.gateway.clock()):return failed('google')
        email = valid_email(claims['email'])
        if not email_allowed(email, self.gateway.config.google_email_suffixes):return failed('google_domain')
        user, created = self.gateway.store.google_user(claims['sub'])
        if user is None:
            if self.gateway.stage2 and not self.gateway.store.google_known(claims['sub']):return failed('google_live_first')
            return failed('google_revoked')
        self.gateway.store.record_email(user, email)
        self.user = user
        hours = self.gateway.config.session_hours
        token, _ = self.gateway.store.new_session(user, hours=hours, email=email)
        # The session cookie is SameSite=Strict and this answer follows Google's cross-site redirect, so a redirect here
        # would arrive without it; this page moves on by itself (same site) and the cookie goes along.
        nxt = '/login/welcome' if created and not self.gateway.stage2 else '/ui/home.html'
        return self.send_bytes(SIGNED_IN_PAGE.replace('__NEXT__', nxt).encode(), 'text/html; charset=utf-8', headers={'Set-Cookie': self.cookie(token, hours * 3600),
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    def google_welcome(self):
        """After a first Google sign-in: an optional public name and an optional "you may email me about this study"."""
        token = self.session_token()
        session = self.gateway.store.session(token) if token else None
        if session is None or session['admin']:return self.redirect('/login')
        if self.command == 'GET':
            failed = parse_qs(urlsplit(self.path).query).get('failed', [''])[0]
            message = {'name': 'Use up to 32 letters, numbers, spaces and . _ \' - for your nickname.', 'name_taken': 'Someone else already uses that nickname. Pick another.'}.get(failed, '')
            page = LOGIN_PAGE.replace('__FORM__', WELCOME_FORM).replace('__CSRF__', escape(session['csrf'])).replace('__MESSAGE__', message)
            return self.send_bytes(page.encode(), 'text/html; charset=utf-8', headers={'Content-Security-Policy':
                "default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})
        form = parse_qs(self.read_body(1024).decode(errors='replace'), max_num_fields=5)
        if not secrets.compare_digest(form.get('csrf', [''])[0], session['csrf']):raise policy.Refused('csrf_token_required', 'Reload the page and try again.', 403)
        self.user = session['user_id']
        name = valid_name(form.get('name', [''])[0])
        if name is None:return self.redirect('/login/welcome?failed=name')
        if name and not self.gateway.store.set_name(self.user, name):return self.redirect('/login/welcome?failed=name_taken')
        return self.redirect('/ui/home.html')

    def page(self, session, name='index.html'):
        page = (self.gateway.config.ui_dir / name).read_text(encoding='utf-8')
        if urlsplit(self.path).path == '/ui/franka':
            page = page.replace('data-mode="live"', 'data-mode="live" data-embodiment="franka"', 1)
        # The session's CSRF token stands where the operator page has its control token, so the page needs no second code path.
        marks = f'data-control-token="{session["csrf"]}"' if session else 'data-guest="1"'
        page = page.replace('data-mode="live"', f'data-mode="live" {marks} data-gateway="1" data-remote="1"', 1)
        if name != 'index.html':page = page.replace('<body', f'<body data-gateway="1"{"" if session else " data-guest=" + chr(34) + "1" + chr(34)}{" data-admin=" + chr(34) + "1" + chr(34) if self.admin else ""}', 1)
        reason = self.gateway.unavailable(codex=self.gateway.config.lab_codex is not None)
        notice = f'<p id="gateway-availability" role="status" style="position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:1000;margin:0;padding:10px 18px;max-width:calc(100% - 32px);box-sizing:border-box;width:max-content;background:#242822;color:#f8f6f0;border-radius:999px;box-shadow:0 10px 24px -10px #000000aa;font:500 14px/1.4 DM Sans,system-ui,sans-serif;text-align:center"{"" if reason else " hidden"}>{escape(reason.message) if reason else ""}</p>'
        page = re.sub(r'(<body\b[^>]*>)', lambda match:match[0] + notice, page, count=1)
        page = page.replace('</body>', AVAILABILITY_SCRIPT + '</body>', 1)
        page = page.replace(' media="print" onload="this.media=\'all\'"', '', 1)  # An inline handler would need a looser policy.
        inline = ' '.join("'sha256-%s'" % b64encode(sha256(script.encode()).digest()).decode() for script in SCRIPT.findall(page))
        self.send_bytes(page.encode(), 'text/html; charset=utf-8', headers={'Content-Security-Policy':
            f"default-src 'none'; script-src 'self' {inline}; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})

    def free_view(self):
        """The look-only 3D replay page. It runs inside the run page (same site only) and may read this site, nothing else."""
        page = (self.gateway.config.ui_dir / 'free_view.html').read_text(encoding='utf-8')
        inline = ' '.join("'sha256-%s'" % b64encode(sha256(script.encode()).digest()).decode() for script in SCRIPT.findall(page))
        self.send_bytes(page.encode(), 'text/html; charset=utf-8', headers={'X-Frame-Options': 'SAMEORIGIN', 'Content-Security-Policy':
            f"default-src 'none'; script-src {inline}; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"})

    def asset(self, name):
        kind = policy.ui_asset(name)
        file = self.gateway.config.ui_dir / name
        if kind is None or not file.is_file():raise UNOWNED
        # Task picker JPEGs may be cached briefly so switching tasks does not re-download them (11-10 flicker fix).
        body = file.read_bytes()
        if name.startswith('media/'):
            # Home background: ranges let Safari play the video; both files are public and cacheable.
            headers = {'Cache-Control': 'public, max-age=3600', 'Accept-Ranges': 'bytes'}
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
            if match and (match[1] or match[2]):
                start = int(match[1]) if match[1] else max(0, len(body) - int(match[2]))
                end = min(int(match[2]) if match[1] and match[2] else len(body) - 1, len(body) - 1)
                if start > end or start >= len(body):return self.send_bytes(b'', kind, 416, {'Content-Range': f'bytes */{len(body)}'})
                return self.send_bytes(body[start:end + 1], kind, 206, {**headers, 'Content-Range': f'bytes {start}-{end}/{len(body)}'})
            return self.send_bytes(body, kind, headers=headers)
        self.send_bytes(body, kind, headers={'Cache-Control': 'private, max-age=300'} if kind == 'image/jpeg' else None)

    def session_route(self, session, token):
        if self.command == 'GET':
            limits = self.gateway.config.limits
            return self.send_json(dict(user=self.user, manager=self.admin, runs_today=self.gateway.store.runs_today(self.user), runs_per_day=limits.runs_per_day))
        if self.command != 'DELETE':raise UNOWNED
        self.gateway.store.end_session(token)
        self.send_json(dict(ok=True), headers={'Set-Cookie': self.cookie('', 0)})

    def options(self):
        status, value = self.gateway.upstream.json(self.user or PUBLIC, 'GET', '/api/run-options')
        if status != 200:raise UpstreamError('the run host did not list its tasks')
        self.send_json(policy.filter_options(value, self.gateway.config.limits, lab_codex=self.gateway.config.lab_codex))

    def runs(self):
        listing = self.gateway.listing()
        value = policy.filter_runs(listing, self.gateway.store.owners(), self.gateway.board(self.user, listing, manager=self.admin))
        # 11-25 (user): how long each owner has spent on their own run's page (attention_log.ActiveClock), for the run list's score.
        # 11-29 (owner, paper III-B): T_adv = active time (shown, focused, input in the last 10 s) in four classes; the
        # seconds counted before 11-29 by the old rule are kept unsplit (owner_active_split.legacy). Each help request
        # carries the owner's time in each class while it was open (paper V-d).
        clock = self.gateway.active_clock;active = clock.seconds()
        value['dev_sessions'] = [with_help_split(dict(row, owner_active_seconds=round(active.get(row.get('experiment_id'), 0.0)),
                                                      owner_active_split=clock.detail(row.get('experiment_id'))), clock)
                                 for row in value['dev_sessions']]
        # 11-25 (user): every run is priced at OpenRouter's list price for its model(s); only the models in this list are sent.
        value['prices'] = dict(source='openrouter', read_at=self.gateway.prices.read_at_time(),
                               models=self.gateway.prices.for_models(set().union(*map(prices.run_models, value['dev_sessions'])) if value['dev_sessions'] else set()))
        self.send_json(value)

    def provider(self, parts):
        path = parts.path
        if parts.query:raise UNOWNED
        if path == '/api/provider/presets' and self.command == 'GET':
            status, value = self.gateway.upstream.json(self.user, 'GET', path)
            return self.send_json(policy.filter_presets(value) if status == 200 else value, status)
        match = policy.CREDENTIAL.fullmatch(path)
        if not match:raise UNOWNED
        name, action = match.groups()
        allowed = {None: ('GET', 'PUT', 'DELETE') if name else ('GET', 'DELETE'), '/models': ('GET',), '/test': ('POST',)}[action]
        if self.command not in allowed:raise UNOWNED
        if name == 'lab':raise policy.Refused('invalid_key_name', 'That key name is reserved.', 400)
        self.relay(self.path, self.read_body() if self.command in ('POST', 'PUT') else b'')

    def openrouter_signin(self):
        """11-24 (user): Sign in with OpenRouter. The page sends the code OpenRouter gave the pop-up and its PKCE verifier; this
        trades them for the person's key (the page may only talk to this site) and saves it as their key 'openrouter',
        exactly like a pasted key (held by the harness for 24 hours). The key never goes back to the page."""
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':raise policy.Refused('invalid_body', 'JSON required.', 400)
        try:body = json.loads(self.read_body(4096))
        except ValueError:raise policy.Refused('invalid_body', 'JSON required.', 400) from None
        code, verifier = (body.get('code'), body.get('code_verifier')) if isinstance(body, dict) else (None, None)
        if not isinstance(code, str) or not 0 < len(code) <= 512 or not isinstance(verifier, str) or not PKCE_VERIFIER.fullmatch(verifier):
            raise policy.Refused('invalid_body', 'Sign in with OpenRouter again.', 400)
        key = self.gateway.openrouter_exchange(code, verifier)
        status, saved = self.gateway.upstream.json(self.user, 'PUT', '/api/provider/credentials/openrouter', dict(provider='openrouter', key=key))
        if status != 200:raise policy.Refused('key_not_saved', 'OpenRouter signed you in, but the key could not be saved. Try again.', 502)
        self.send_json(dict(ok=True, credential_id='openrouter', provider='openrouter', expires_at=saved.get('expires_at')))

    def openrouter_done(self):
        """Where OpenRouter sends the pop-up back: hand the code to the New run form (same site) and close."""
        page = OPENROUTER_DONE
        inline = ' '.join("'sha256-%s'" % b64encode(sha256(script.encode()).digest()).decode() for script in SCRIPT.findall(page))
        self.send_bytes(page.encode(), 'text/html; charset=utf-8', headers={'Content-Security-Policy':
            f"default-src 'none'; script-src {inline}; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    def guard_new_run(self):
        reason = self.gateway.unavailable()
        if reason:raise reason
        limits = self.gateway.config.limits
        if self.gateway.store.runs_today(self.user) >= limits.runs_per_day:
            raise policy.Refused('daily_limit', f'You have used your {limits.runs_per_day} runs for today.', 429)
        self.guard_active()

    def guard_active(self, experiment_id=None, *, user=None):
        user = self.user if user is None else user
        reason = self.gateway.unavailable(codex=self.gateway.store.codex_run(experiment_id) if experiment_id else False)
        if reason:raise reason
        limits = self.gateway.config.limits
        # Resuming your own paused run is not a second run: the run itself is left out of the count.
        queued = sum(row['user_id'] == user and row['experiment_id'] != experiment_id for row in self.gateway.store.queue())
        if policy.active_runs(self.gateway.listing(fresh=True), self.gateway.store.runs_of(user) - {experiment_id}) + queued >= limits.active_runs:
            raise policy.Refused('run_active', 'You already have a run going. Finish or cancel it first.' if limits.active_runs == 1 else f'You already have {limits.active_runs} runs going. Finish or cancel one first.', 409)

    def create(self):
        body = self.read_json()
        self.guard_new_run()
        upstream = self.gateway.upstream
        status, options = upstream.json(self.user, 'GET', '/api/run-options')
        if status != 200:raise UpstreamError('the run host did not list its tasks')
        status, credentials = upstream.json(self.user, 'GET', '/api/provider/credentials')
        if status != 200:raise UpstreamError('the run host did not list your keys')
        settings = dict(lab_codex=self.gateway.config.lab_codex) if self.gateway.config.lab_codex is not None else {}
        selection = policy.rebuild(body, user=self.user, options=options, limits=self.gateway.config.limits, credentials=credentials,
                                   manager=self.gateway.store.is_manager(self.user), **settings)
        # Counted and capped only under this gateway's own lab_codex switch (see unavailable()).
        codex = self.gateway.config.lab_codex is not None and policy.uses_lab_codex(selection)
        reason = self.gateway.unavailable(codex=codex)
        if reason:raise reason
        # Created first, started second: a run that cannot start stays owned and can be started from its page.
        status, made = upstream.json(self.user, 'POST', '/api/dev-v2/experiments', dict(selection=selection, start=False))
        if status != 200:return self.send_json(policy.scrub(made), status)
        self.gateway.store.record_run(made['experiment_id'], self.user, self.gateway.config.host_id, lab_codex=codex)
        if body.get('start') is True:
            refused = self.join_queue(made['experiment_id'])
            if refused:return self.send_json(policy.scrub(refused[1]), refused[0])
        self.send_json(policy.scrub(made))

    def join_queue(self, experiment_id, *, user=None):
        """Into the line, and straight onto the robot if it is free. A host that refuses the start says so to the person who asked."""
        self.gateway.store.start_retried(experiment_id)
        self.gateway.store.enqueue(experiment_id, self.user if user is None else user)
        started = self.gateway.dispatch()
        if started and started[0] == experiment_id and started[1] != 200:return started[1], started[2]
        return None

    def experiment(self, parts, experiment_id, suffix):
        upstream = self.gateway.upstream_for(experiment_id)
        if self.command == 'GET':
            if not self.gateway.store.known(experiment_id) or not policy.readable(suffix) or not policy.QUERY.fullmatch(parts.query):raise UNOWNED
            return self.relay(self.path, headers={'Range': self.headers['Range']} if 'Range' in self.headers else None, upstream=upstream)
        if upstream is not self.gateway.upstream:
            raise policy.Refused('live_read_only', 'This is a live run: stage 2 shows it read-only. Runs started here can be paused, stopped and answered.', 403)
        owner = self.gateway.store.owner(experiment_id)
        manager = owner != self.user
        if manager:
            # A manager never answers help or writes to someone else's robot (standards/remote-manager.md).
            if not owner or self.command != 'POST' or suffix in ('help-reply', 'message') or not self.admin or suffix not in policy.COMMANDS:raise UNOWNED
            self.manager_action = dict(experiment_id=experiment_id, owner_id=owner, manager_id=self.user, email=self.login_email,
                                       action={'pause':'pause', 'run':'resume', 'cancel':'stop'}[suffix], session_tag=self.session_tag)
        if self.command == 'POST' and suffix == 'help-reply' and not parts.query:
            # relay signs self.user; the harness records that login as replied_by.
            # Browser-supplied identities are discarded by help_reply.
            # 11-28 (DIY hint): a reply may carry its marked-up picture (the harness allows up to 1.2 MB).
            return self.relay(self.path, json.dumps(policy.help_reply(self.read_json(HINT_LIMIT))).encode())
        if self.command == 'POST' and suffix == 'message' and not parts.query:
            # 11-29 ("You or the agent, anytime"): the owner's message to the robot; relay signs self.user as its sender.
            return self.relay(self.path, json.dumps(policy.person_message(self.read_json())).encode())
        if self.command != 'POST' or suffix not in policy.COMMANDS or parts.query:raise UNOWNED
        if self.read_json() != {}:raise policy.Refused('invalid_body', 'This command takes no settings.', 400)
        if suffix == 'run':
            # 11-22 (user): a manager only resumes; limits, queue identity and harness keys remain the owner's.
            if manager and not self.gateway.store.was_started(experiment_id):raise policy.Refused('manager_cannot_start', 'A manager can resume a run, not start it.', 403)
            self.guard_active(experiment_id, user=owner)
            refused = self.join_queue(experiment_id, user=owner)
            if refused:return self.send_json(policy.scrub(refused[1]), refused[0])
            return self.send_json(dict(experiment_id=experiment_id, queued=True))
        if suffix == 'cancel':
            self.gateway.store.dequeue(experiment_id)
            self.gateway.settling_until = self.gateway.clock() + SETTLE_SECONDS
        # 11-22: pause/cancel are signed as the run's owner, as the harness has always seen them; the manager_actions row says who acted.
        self.relay(self.path, b'{}', owner=owner)

    def relay(self, target, body=b'', headers=None, owner=None, upstream=None):
        """One signed call. JSON is scrubbed on its way through; everything else (video, frames) streams untouched."""
        connection, response = (upstream or self.gateway.upstream).open(owner or self.user or PUBLIC, self.command, target, body, headers)
        try:
            kind = response.getheader('Content-Type', '')
            if kind.startswith('application/json'):
                raw = response.read()
                try:return self.send_json(policy.scrub(json.loads(raw)), response.status)
                except ValueError:raise UpstreamError('the run host gave an unreadable answer') from None
            self.status = response.status
            self.send_response(response.status)
            for name, value in BASE_HEADERS.items():self.send_header(name, value)
            for name in PASSED_HEADERS:
                if response.getheader(name):self.send_header(name, response.getheader(name))
            self.send_header('Cache-Control', 'private, no-store')
            self.end_headers()
            while chunk := response.read(65536):self.wfile.write(chunk)
        finally:connection.close()


def create_server(config, *, clock=time.time, secret=None):
    server = ThreadingHTTPServer((config.listen_host, config.listen_port), Handler)
    server.gateway = Gateway(config, clock=clock, secret=secret)
    return server
