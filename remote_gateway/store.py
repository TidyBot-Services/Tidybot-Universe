"""Who may log in and who owns which run. The gateway keeps no keys and no run data, only these rows."""
from contextlib import contextmanager
import hashlib
import hmac
import math
import re
from pathlib import Path
import secrets
import sqlite3
import threading
import time

SCHEMA = '''
CREATE TABLE IF NOT EXISTS invites(id TEXT PRIMARY KEY, code_hash TEXT UNIQUE NOT NULL, user_id TEXT, created_at REAL NOT NULL, expires_at REAL NOT NULL, revoked_at REAL);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, created_at REAL NOT NULL, revoked_at REAL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, csrf TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs(experiment_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, host_id TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS runs_user ON runs(user_id);
CREATE TABLE IF NOT EXISTS queue(experiment_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, queued_at REAL NOT NULL);
-- 11-09 (user): invite logins give an email; keep when each address was first and last used.
CREATE TABLE IF NOT EXISTS user_emails(user_id TEXT NOT NULL, email TEXT NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, PRIMARY KEY(user_id, email));
-- 11-10 (user): a person may pick the name others see; name_key keeps it unique regardless of case.
CREATE TABLE IF NOT EXISTS user_names(user_id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT UNIQUE NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS start_failures(experiment_id TEXT PRIMARY KEY, message TEXT NOT NULL, failed_at REAL NOT NULL);
-- 11-22 (user): manager flags are CLI-only; shared logins are distinguished by session tag in the audit.
CREATE TABLE IF NOT EXISTS managers(user_id TEXT PRIMARY KEY, added_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS manager_actions(id INTEGER PRIMARY KEY AUTOINCREMENT, experiment_id TEXT NOT NULL, owner_id TEXT NOT NULL, manager_id TEXT NOT NULL, email TEXT, action TEXT NOT NULL, status INTEGER NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS manager_actions_run ON manager_actions(experiment_id);
-- 11-25 (user: "collect as little data as possible but allow auth"): Google sign-in keeps only Google's account number (sub)
-- and which person it is; the email goes to user_emails like an invite's. Nothing else from Google (no name, no picture).
CREATE TABLE IF NOT EXISTS google_accounts(sub TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL);
-- 11-25 (user: "later email them about if they want to provide more info"): an optional yes, asked once after the first sign-in.
CREATE TABLE IF NOT EXISTS contact_consent(user_id TEXT PRIMARY KEY, ok INTEGER NOT NULL, at REAL NOT NULL);
'''


ANIMALS = ('Fox', 'Panda', 'Badger', 'Otter', 'Heron', 'Lynx', 'Marten', 'Wren', 'Ibex', 'Tapir')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


# 11-22 (user): administrator codes are HAIL-<word>-<word>-<word>-<NN>. The words are the BIP39 English list
# (2048 words, sha256 2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda): 3*11 + log2(100) ~ 39.6 bits,
# so the stored value is a salted scrypt, not a fast hash.
ADMIN_WORDS = tuple((Path(__file__).with_name('admin_words.txt')).read_text(encoding='utf-8').split())
assert len(ADMIN_WORDS) == len(set(ADMIN_WORDS)) == 2048


def admin_code_key(code):
    """Case does not matter and spaces count as hyphens: 'hail river orbit table 07' is HAIL-river-orbit-table-07."""
    return re.sub(r'[\s-]+', '-', code.strip().lower()).strip('-')


def admin_code_hash(code, salt=None):
    salt = salt if salt is not None else secrets.token_bytes(16)
    return 'scrypt$' + salt.hex() + '$' + hashlib.scrypt(admin_code_key(code).encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


def admin_code_matches(code, stored):
    try:kind, salt, _ = stored.split('$')
    except (AttributeError, ValueError):return False
    return kind == 'scrypt' and hmac.compare_digest(admin_code_hash(code, bytes.fromhex(salt)), stored)


class Store:
    def __init__(self, path, *, clock=time.time):
        self.path = Path(path);self.clock = clock;self.lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.tx() as db:db.executescript(SCHEMA)
        with self.tx() as db:
            columns = {r['name'] for r in db.execute('PRAGMA table_info(runs)')}
            for name, kind in (('lab_codex', 'INTEGER NOT NULL DEFAULT 0'), ('started_at', 'REAL'), ('ended_at', 'REAL')):
                if name not in columns:db.execute(f'ALTER TABLE runs ADD COLUMN {name} {kind}')
            if 'email' not in {r['name'] for r in db.execute('PRAGMA table_info(sessions)')}:db.execute('ALTER TABLE sessions ADD COLUMN email TEXT')
            # 11-22 (user): administrator codes and sessions are separate from expiring invites.
            if 'admin' not in {r['name'] for r in db.execute('PRAGMA table_info(sessions)')}:db.execute('ALTER TABLE sessions ADD COLUMN admin INTEGER NOT NULL DEFAULT 0')
            if 'code_hash' not in {r['name'] for r in db.execute('PRAGMA table_info(managers)')}:db.execute('ALTER TABLE managers ADD COLUMN code_hash TEXT')
            if 'session_tag' not in {r['name'] for r in db.execute('PRAGMA table_info(manager_actions)')}:db.execute('ALTER TABLE manager_actions ADD COLUMN session_tag TEXT')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS managers_code ON managers(code_hash)')
        self.path.chmod(0o600)

    @contextmanager
    def tx(self):
        with self.lock:
            db = sqlite3.connect(self.path);db.row_factory = sqlite3.Row
            try:
                with db:yield db
            finally:db.close()

    def create_invite(self, *, days=14):
        """The code exists in clear only in this return value; rows keep its hash."""
        code = secrets.token_urlsafe(24);invite = secrets.token_hex(4);now = self.clock()
        with self.tx() as db:db.execute('INSERT INTO invites VALUES(?,?,NULL,?,?,NULL)', (invite, digest(code), now, now + days * 86400))
        return invite, code

    def invites(self):
        with self.tx() as db:return [dict(r) for r in db.execute('SELECT id,user_id,created_at,expires_at,revoked_at FROM invites ORDER BY created_at')]

    def revoke_invite(self, invite):
        with self.tx() as db:
            row = db.execute('SELECT user_id FROM invites WHERE id=?', (invite,)).fetchone()
            if row is None:return False
            db.execute('UPDATE invites SET revoked_at=? WHERE id=?', (self.clock(), invite))
            if row['user_id']:db.execute('DELETE FROM sessions WHERE user_id=?', (row['user_id'],))
            return True

    def redeem(self, code):
        """One code is one person: the first login creates the user, later logins are that same user."""
        now = self.clock()
        with self.tx() as db:
            row = db.execute('SELECT * FROM invites WHERE code_hash=?', (digest(code),)).fetchone()
            if row is None or row['revoked_at'] is not None or row['expires_at'] <= now:return None
            if row['user_id']:
                user = db.execute('SELECT revoked_at FROM users WHERE id=?', (row['user_id'],)).fetchone()
                return row['user_id'] if user and user['revoked_at'] is None else None
            user_id = 'u-' + secrets.token_hex(8)
            db.execute('INSERT INTO users VALUES(?,?,NULL)', (user_id, now))
            db.execute('UPDATE invites SET user_id=? WHERE id=?', (user_id, row['id']))
            return user_id

    def record_email(self, user_id, email):
        now = self.clock()
        with self.tx() as db:
            db.execute('INSERT INTO user_emails VALUES(?,?,?,?) ON CONFLICT(user_id, email) DO UPDATE SET last_seen=excluded.last_seen', (user_id, email, now, now))

    def emails(self):
        """Every address with its person's public name, newest use first. For the operator only: no page shows them.
        contact: True/False when the person answered "you may email me about this study" (Google sign-in), else None."""
        names = self.nicknames()
        with self.tx() as db:
            rows = db.execute('SELECT * FROM user_emails ORDER BY last_seen DESC').fetchall()
            consent = {r['user_id']: bool(r['ok']) for r in db.execute('SELECT user_id, ok FROM contact_consent')}
        return [dict(user_id=r['user_id'], nickname=names.get(r['user_id']), email=r['email'], first_seen=r['first_seen'], last_seen=r['last_seen'],
                     contact=consent.get(r['user_id'])) for r in rows]

    def google_user(self, sub, *, create=True):
        """(user_id, created) for a Google account, or (None, False) when its person was revoked (or, without create, unknown).
        The first sign-in makes the person; later sign-ins are that same person."""
        now = self.clock()
        with self.tx() as db:
            row = db.execute('SELECT g.user_id, u.revoked_at FROM google_accounts g LEFT JOIN users u ON u.id=g.user_id WHERE g.sub=?', (sub,)).fetchone()
            if row is not None:return (row['user_id'], False) if row['revoked_at'] is None else (None, False)
            if not create:return None, False
            user_id = 'u-' + secrets.token_hex(8)
            db.execute('INSERT INTO users VALUES(?,?,NULL)', (user_id, now))
            db.execute('INSERT INTO google_accounts VALUES(?,?,?)', (sub, user_id, now))
            return user_id, True

    def google_known(self, sub):
        with self.tx() as db:return db.execute('SELECT 1 FROM google_accounts WHERE sub=?', (sub,)).fetchone() is not None

    def set_contact(self, user_id, ok):
        with self.tx() as db:
            db.execute('INSERT INTO contact_consent VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET ok=excluded.ok, at=excluded.at', (user_id, int(bool(ok)), self.clock()))

    def revoke_user(self, user_id):
        with self.tx() as db:
            db.execute('UPDATE users SET revoked_at=? WHERE id=?', (self.clock(), user_id))
            db.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))

    def new_session(self, user_id, *, hours, email=None, admin=False):
        token = secrets.token_urlsafe(32);csrf = secrets.token_urlsafe(32)
        with self.tx() as db:db.execute('INSERT INTO sessions(token_hash,user_id,csrf,expires_at,email,admin) VALUES(?,?,?,?,?,?)', (digest(token), user_id, csrf, self.clock() + hours * 3600, email, int(admin)))
        return token, csrf

    def session(self, token):
        with self.tx() as db:
            db.execute('DELETE FROM sessions WHERE expires_at<=?', (self.clock(),))
            row = db.execute('SELECT user_id,csrf,email,admin FROM sessions WHERE token_hash=?', (digest(token),)).fetchone()
            return dict(row, admin=bool(row['admin'])) if row else None

    def end_session(self, token):
        with self.tx() as db:db.execute('DELETE FROM sessions WHERE token_hash=?', (digest(token),))

    def record_run(self, experiment_id, user_id, host_id, *, lab_codex=False):
        with self.tx() as db:db.execute('INSERT OR IGNORE INTO runs(experiment_id,user_id,host_id,created_at,lab_codex) VALUES(?,?,?,?,?)', (experiment_id, user_id, host_id, self.clock(), int(lab_codex)))

    def run_order(self):
        with self.tx() as db:return [r[0] for r in db.execute('SELECT experiment_id FROM runs ORDER BY created_at,rowid')]

    def codex_run(self, experiment_id):
        with self.tx() as db:
            row = db.execute('SELECT lab_codex FROM runs WHERE experiment_id=?', (experiment_id,)).fetchone()
            return bool(row and row[0])

    def codex_today(self):
        start = int(self.clock() // 86400) * 86400
        with self.tx() as db:return db.execute('SELECT count(*) FROM runs WHERE lab_codex=1 AND started_at>=? AND started_at<?', (start, start + 86400)).fetchone()[0]

    def started(self, experiment_id):
        with self.tx() as db:db.execute('UPDATE runs SET started_at=?,ended_at=NULL WHERE experiment_id=?', (self.clock(), experiment_id))

    def observe_finished(self, listing, ended_states):
        """Use a listed end time, or conservatively the first observed end, never directory timestamps.
        A resumed or unknown state clears the end. Missing rows cannot establish an end."""
        states = {}
        for row in listing.get('dev_sessions', []):
            states.setdefault(row.get('experiment_id'), []).append(row)
        with self.tx() as db:
            for eid, rows in states.items():
                if all((row.get('experiment_state') or row.get('state')) in ended_states for row in rows):
                    ends = [row.get('ended_at') for row in rows];now = self.clock()
                    ended = max(ends) if all(type(end) in (int, float) and math.isfinite(end) and 0 < end <= now for end in ends) else now
                    db.execute('UPDATE runs SET ended_at=COALESCE(ended_at,?) WHERE experiment_id=? AND experiment_id NOT IN (SELECT experiment_id FROM queue)', (ended, eid))
                else:db.execute('UPDATE runs SET ended_at=NULL WHERE experiment_id=?', (eid,))

    def finished_before(self, before):
        with self.tx() as db:return {r['experiment_id']: r['ended_at'] for r in db.execute('SELECT experiment_id,ended_at FROM runs WHERE ended_at<? AND experiment_id NOT IN (SELECT experiment_id FROM queue)', (before,))}

    def forget_run(self, experiment_id):
        with self.tx() as db:
            for table in ('queue', 'start_failures', 'runs'):db.execute(f'DELETE FROM {table} WHERE experiment_id=?', (experiment_id,))

    def owns(self, user_id, experiment_id):
        with self.tx() as db:return db.execute('SELECT 1 FROM runs WHERE experiment_id=? AND user_id=?', (experiment_id, user_id)).fetchone() is not None

    def runs_of(self, user_id):
        with self.tx() as db:return {r['experiment_id'] for r in db.execute('SELECT experiment_id FROM runs WHERE user_id=?', (user_id,))}

    @staticmethod
    def _nicknames(db):
        rows = db.execute('SELECT id FROM users ORDER BY created_at,id').fetchall()
        chosen = {r['user_id']: r['name'] for r in db.execute('SELECT user_id,name FROM user_names')}
        return {r['id']: chosen.get(r['id']) or f'{ANIMALS[i % len(ANIMALS)]}-{i + 1}' for i, r in enumerate(rows)}

    def nicknames(self):
        """The public name for each person: the name they chose at login, else a stable animal name from the order they joined."""
        with self.tx() as db:return self._nicknames(db)

    def set_name(self, user_id, name):
        """Give user_id this public name. False when someone else already shows that name (any case), including an animal default."""
        key = name.casefold()
        with self.tx() as db:
            if any(n.casefold() == key for uid, n in self._nicknames(db).items() if uid != user_id):return False
            db.execute('INSERT INTO user_names VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, name_key=excluded.name_key, updated_at=excluded.updated_at',
                       (user_id, name, key, self.clock()))
            return True

    def owners(self):
        with self.tx() as db:return {r['experiment_id']: r['user_id'] for r in db.execute('SELECT experiment_id,user_id FROM runs')}

    def owner(self, experiment_id):
        with self.tx() as db:
            row = db.execute('SELECT user_id FROM runs WHERE experiment_id=?', (experiment_id,)).fetchone()
            return row['user_id'] if row else None

    def was_started(self, experiment_id):
        with self.tx() as db:return db.execute('SELECT 1 FROM runs WHERE experiment_id=? AND started_at IS NOT NULL', (experiment_id,)).fetchone() is not None

    def is_manager(self, user_id):
        with self.tx() as db:return db.execute('SELECT 1 FROM managers WHERE user_id=?', (user_id,)).fetchone() is not None

    def add_manager(self, user_id):
        with self.tx() as db:
            if db.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone() is None:return False
            db.execute('INSERT OR IGNORE INTO managers(user_id,added_at) VALUES(?,?)', (user_id, self.clock()))
            return True

    def issue_manager_code(self, user_id):
        # 11-22 (user): the code alone identifies the account; words from secrets, shown once, kept only as a salted scrypt.
        code = 'HAIL-' + '-'.join(secrets.choice(ADMIN_WORDS) for _ in range(3)) + f'-{secrets.randbelow(100):02d}'
        with self.tx() as db:
            if not db.execute('UPDATE managers SET code_hash=? WHERE user_id=?', (admin_code_hash(code), user_id)).rowcount:return None
            db.execute('DELETE FROM sessions WHERE user_id=? AND admin=1', (user_id,))
        return code

    def manager_by_code(self, code):
        with self.tx() as db:
            rows = db.execute('SELECT m.user_id,m.code_hash FROM managers m JOIN users u ON u.id=m.user_id WHERE m.code_hash IS NOT NULL AND u.revoked_at IS NULL').fetchall()
        # Check every row, so the time taken does not say which manager (if any) came close.
        found = [r['user_id'] for r in rows if admin_code_matches(code, r['code_hash'])]
        return found[0] if found else None

    def create_manager(self, name):
        """11-22 (user): the shared administrator account needs no invite: a new user with this public name, flagged manager."""
        key = name.casefold();now = self.clock()
        with self.tx() as db:
            if any(n.casefold() == key for n in self._nicknames(db).values()):return None
            user_id = 'u-' + secrets.token_hex(8)
            db.execute('INSERT INTO users VALUES(?,?,NULL)', (user_id, now))
            # The new user takes the next animal default; the chosen name must not collide with that either.
            db.execute('INSERT INTO user_names VALUES(?,?,?,?)', (user_id, name, key, now))
            db.execute('INSERT INTO managers(user_id,added_at) VALUES(?,?)', (user_id, now))
            return user_id

    def remove_manager(self, user_id):
        with self.tx() as db:
            removed = db.execute('DELETE FROM managers WHERE user_id=?', (user_id,)).rowcount > 0
            db.execute('DELETE FROM sessions WHERE user_id=? AND admin=1', (user_id,))
            return removed

    def managers(self):
        with self.tx() as db:
            names = self._nicknames(db)
            return [dict(r, nickname=names.get(r['user_id']), emails=[e[0] for e in db.execute('SELECT email FROM user_emails WHERE user_id=? ORDER BY email', (r['user_id'],))])
                    for r in db.execute('SELECT user_id,added_at FROM managers ORDER BY added_at,user_id')]

    def resolve_user(self, email_or_id):
        with self.tx() as db:
            if db.execute('SELECT 1 FROM users WHERE id=?', (email_or_id,)).fetchone():return email_or_id
            named = db.execute('SELECT user_id FROM user_names WHERE name_key=?', (email_or_id.strip().casefold(),)).fetchone()
            if named:return named['user_id']
            ids = [r[0] for r in db.execute('SELECT DISTINCT user_id FROM user_emails WHERE email=? ORDER BY user_id', (email_or_id.strip().lower(),))]
            if len(ids) > 1:raise ValueError('Ambiguous email; use a user id: ' + ', '.join(ids))
            return ids[0] if ids else None

    def record_manager_action(self, experiment_id, owner_id, manager_id, email, action, status, session_tag=None):
        with self.tx() as db:db.execute('INSERT INTO manager_actions(experiment_id,owner_id,manager_id,email,action,status,at,session_tag) VALUES(?,?,?,?,?,?,?,?)', (experiment_id, owner_id, manager_id, email, action, status, self.clock(), session_tag))

    def manager_actions(self, experiment_id=None, limit=100):
        with self.tx() as db:return [dict(r) for r in db.execute('SELECT * FROM manager_actions' + (' WHERE experiment_id=?' if experiment_id is not None else '') + ' ORDER BY id DESC LIMIT ?', ((experiment_id, limit) if experiment_id is not None else (limit,)))]

    def last_manager_actions(self):
        with self.tx() as db:return {r['experiment_id']: dict(action=r['action'], at=r['at']) for r in db.execute('SELECT experiment_id,action,at FROM manager_actions WHERE id IN (SELECT MAX(id) FROM manager_actions WHERE status=200 GROUP BY experiment_id)')}

    def known(self, experiment_id):
        with self.tx() as db:return db.execute('SELECT 1 FROM runs WHERE experiment_id=?', (experiment_id,)).fetchone() is not None

    def enqueue(self, experiment_id, user_id):
        with self.tx() as db:
            db.execute('UPDATE runs SET ended_at=NULL WHERE experiment_id=?', (experiment_id,))
            db.execute('INSERT OR IGNORE INTO queue VALUES(?,?,?)', (experiment_id, user_id, self.clock()))

    def dequeue(self, experiment_id):
        with self.tx() as db:return db.execute('DELETE FROM queue WHERE experiment_id=?', (experiment_id,)).rowcount > 0

    def queue(self):
        """First come, first served."""
        with self.tx() as db:return [dict(r) for r in db.execute('SELECT experiment_id,user_id FROM queue ORDER BY queued_at,rowid')]

    def start_failed(self, experiment_id, message):
        """A run left the line because the host would not start it. Kept so its owner can read why, whenever they look."""
        with self.tx() as db:db.execute('INSERT OR REPLACE INTO start_failures VALUES(?,?,?)', (experiment_id, message, self.clock()))

    def start_retried(self, experiment_id):
        with self.tx() as db:db.execute('DELETE FROM start_failures WHERE experiment_id=?', (experiment_id,))

    def start_failures(self):
        with self.tx() as db:return {r['experiment_id']: r['message'] for r in db.execute('SELECT experiment_id,message FROM start_failures')}

    def runs_today(self, user_id):
        with self.tx() as db:
            return db.execute('SELECT count(*) FROM runs WHERE user_id=? AND created_at>?', (user_id, self.clock() - 86400)).fetchone()[0]


class LiveRuns(Store):
    """11-23 (yishao): the live gateway's database, opened read-only, for staging over the live data. The staging units also
    mount the live data read-only, so a write that slipped through would fail there too."""
    def __init__(self, path, *, clock=time.time):
        self.path = Path(path);self.clock = clock;self.lock = threading.Lock()
        if not self.path.is_file():raise FileNotFoundError(f'live gateway database missing: {self.path}')

    @contextmanager
    def tx(self):
        with self.lock:
            db = sqlite3.connect(f'file:{self.path}?mode=ro', uri=True);db.row_factory = sqlite3.Row
            try:
                with db:yield db
            finally:db.close()


class LiveView:
    """Staging over the live data: logins, sessions and managers are staging's own; runs, owners, names and the line are
    the live site's. Anything else (recording, queueing, starting a run) is not here, so it cannot reach the live rows."""
    OWN = frozenset({'session', 'new_session', 'end_session', 'redeem', 'record_email', 'set_name', 'is_manager', 'manager_by_code',
                     'create_invite', 'invites', 'revoke_invite', 'revoke_user', 'add_manager', 'issue_manager_code', 'create_manager',
                     'remove_manager', 'managers', 'resolve_user', 'emails', 'record_manager_action', 'manager_actions',
                     'google_user', 'google_known', 'set_contact'})
    LIVE = frozenset({'owners', 'owner', 'owns', 'known', 'runs_of', 'run_order', 'queue', 'start_failures', 'last_manager_actions',
                      'codex_run', 'codex_today', 'was_started', 'finished_before', 'runs_today'})

    def __init__(self, own, live):self.own, self.live = own, live

    def nicknames(self):return {**self.own.nicknames(), **self.live.nicknames()}

    def observe_finished(self, listing, ended_states):pass  # the live gateway records end times

    def __getattr__(self, name):
        if name in self.OWN:return getattr(self.own, name)
        if name in self.LIVE:return getattr(self.live, name)
        raise AttributeError(f'{name}: staging over the live data does not change the live site')


class Stage2View:
    """11-24 (yishao): stage 2 shows the live runs and its own, and writes only its own.

    Accounts are the live site's, read through the read-only live database: sign in with a live invite or administrator code
    and be the same person here. An invite never used on live would have to write the live accounts to bind, so it is refused
    here (use it on live once). Sessions, emails and administrator actions taken here are stage 2's own rows.
    Runs: stage 2 records, queues and starts only its own; owners, names and daily counts read both, so a person's limits
    count their live and stage 2 runs together. The live data is also mounted read-only under every stage 2 process."""
    OWN = frozenset({'new_session', 'end_session', 'record_email', 'record_run', 'started', 'enqueue', 'dequeue', 'queue',
                     'start_failed', 'start_retried', 'start_failures', 'observe_finished', 'finished_before', 'forget_run',
                     'record_manager_action', 'manager_actions', 'emails', 'create_invite', 'invites'})
    LIVE = frozenset({'is_manager', 'manager_by_code', 'managers', 'resolve_user'})

    def __init__(self, own, live):self.own, self.live = own, live

    def __getattr__(self, name):
        if name in self.OWN:return getattr(self.own, name)
        if name in self.LIVE:return getattr(self.live, name)
        raise AttributeError(f'{name}: not available on stage 2')

    def redeem(self, code):
        """A live invite that is already bound to a live person, read only. Unbound, expired or revoked: None."""
        with self.live.tx() as db:
            row = db.execute('SELECT i.user_id FROM invites i JOIN users u ON u.id=i.user_id WHERE i.code_hash=? AND i.revoked_at IS NULL '
                             'AND i.expires_at>? AND u.revoked_at IS NULL', (digest(code), self.live.clock())).fetchone()
        return row['user_id'] if row else None

    def unbound_invite(self, code):
        """True for a valid live invite nobody has used yet: the login page then says to use it on live first."""
        with self.live.tx() as db:
            return db.execute('SELECT 1 FROM invites WHERE code_hash=? AND user_id IS NULL AND revoked_at IS NULL AND expires_at>?',
                              (digest(code), self.live.clock())).fetchone() is not None

    def session(self, token):
        """A stage 2 session, as long as its person is still allowed on live."""
        found = self.own.session(token)
        if found is None:return None
        with self.live.tx() as db:
            user = db.execute('SELECT revoked_at FROM users WHERE id=?', (found['user_id'],)).fetchone()
        return found if user is not None and user['revoked_at'] is None else None

    def set_name(self, user_id, name):return True  # names are the live site's; a new one is set on live

    def google_user(self, sub, *, create=True):
        """11-25: a Google account the live site already knows (read only); stage 2 never makes a person. An older live database
        without the table knows nobody."""
        try:
            with self.live.tx() as db:
                row = db.execute('SELECT g.user_id, u.revoked_at FROM google_accounts g JOIN users u ON u.id=g.user_id WHERE g.sub=?', (sub,)).fetchone()
        except sqlite3.OperationalError:return None, False
        return (row['user_id'], False) if row is not None and row['revoked_at'] is None else (None, False)

    def google_known(self, sub):
        """True when the live site has this Google account (revoked or not), so the login page can say "sign in on live first"."""
        try:
            with self.live.tx() as db:return db.execute('SELECT 1 FROM google_accounts WHERE sub=?', (sub,)).fetchone() is not None
        except sqlite3.OperationalError:return False

    def set_contact(self, user_id, ok):pass  # consent is the live site's; it is asked there

    def nicknames(self):return self.live.nicknames()

    def owners(self):return {**self.live.owners(), **self.own.owners()}

    def owner(self, experiment_id):return self.own.owner(experiment_id) or self.live.owner(experiment_id)

    def owns(self, user_id, experiment_id):return self.own.owns(user_id, experiment_id) or self.live.owns(user_id, experiment_id)

    def known(self, experiment_id):return self.own.known(experiment_id) or self.live.known(experiment_id)

    def is_own(self, experiment_id):return self.own.known(experiment_id)

    def own_runs(self):return set(self.own.owners())

    def runs_of(self, user_id):return self.live.runs_of(user_id) | self.own.runs_of(user_id)

    def run_order(self):
        live = self.live.run_order();return live + [eid for eid in self.own.run_order() if eid not in set(live)]

    def was_started(self, experiment_id):return self.own.was_started(experiment_id) or self.live.was_started(experiment_id)

    def codex_run(self, experiment_id):return self.own.codex_run(experiment_id) if self.own.known(experiment_id) else self.live.codex_run(experiment_id)

    def last_manager_actions(self):return {**self.live.last_manager_actions(), **self.own.last_manager_actions()}

    # 11-24 (user): limits count live and stage 2 runs together (same machine, simulator and Codex quota).
    def runs_today(self, user_id):return self.live.runs_today(user_id) + self.own.runs_today(user_id)

    def codex_today(self):return self.live.codex_today() + self.own.codex_today()
