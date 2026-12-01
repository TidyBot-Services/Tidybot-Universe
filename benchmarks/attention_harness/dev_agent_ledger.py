"""Agent accounting in separate tables; legacy resource dictionaries never change."""
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sqlite3
import time
import threading

LIMITS = dict(formal_versions=10, moving_executions=None, read_only_probes=None,
              eval_runs=10, help=1)
UNLIMITED_RESOURCES = ('moving_executions', 'read_only_probes')
ALIASES = dict(versions='formal_versions', executions='moving_executions', probes='read_only_probes')
EXECUTION_LIMITS = dict(sdk_calls=320, control_steps=9600, wall_seconds=1920)
# Remote time-share runs have no wall limit. What every caller reads as "time left" is then this, so deadlines built
# from it never bind; the run is bounded by its counts, quota, disk and NO_PROGRESS_SECONDS instead.
UNLIMITED_REMAINING = 10 * 365 * 86400
# Remote time-share: active seconds (waits for the robot and operator pauses excluded) with no new execution,
# version or help request before the run stops with reason no_progress.
NO_PROGRESS_SECONDS = 7200
# 11-24 (user): Remote runs have no help cap. Like UNLIMITED_REMAINING, a count far out of reach keeps every reader of
# the help budget working; pages show it as 'no limit'.
UNLIMITED_HELP = 1000


class AgentLedger:
    def __init__(self, path, cell, *, help_limit=1, clock=time.time, validation=False, budget=None, run_budget=None, wall_unlimited=False):
        if type(help_limit) is not int or not (0 <= help_limit <= 20 or help_limit == UNLIMITED_HELP):
            raise ValueError('invalid_help_budget')
        self.path, self.cell, self.clock = Path(path), cell, clock
        # Parallel side scenes share one clock interval until the last scene leaves.
        self._interval_lock = threading.Lock();self._side_depth = self._sim_wait_depth = 0
        self.limits = {**LIMITS, 'help': help_limit}
        wall_seconds=21600
        if budget is not None:
            # A frozen, reduced Agent budget (manifest agent_limits). Never above the envelope.
            from .dev_agent_config import agent_limits
            if validation or agent_limits(budget) is None:raise ValueError('invalid_agent_limits')
            self.limits.update(formal_versions=budget['versions'], eval_runs=budget['versions'])
            wall_seconds=budget['wall_seconds']
        if run_budget is not None:
            # The manifest freezes these counts, including numeric budgets on historical runs.
            self.limits.update({k:run_budget[k] for k in UNLIMITED_RESOURCES})
        if validation:
            from .memory_agent_validation import ARM_BUDGET
            if help_limit!=0:raise ValueError('agent validation help must be zero')
            self.limits={k:ARM_BUDGET[k] for k in (*LIMITS,'trial_runs')}
            wall_seconds=ARM_BUDGET['active_wall_seconds']
        self.wall_seconds=wall_seconds
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS v2_agent_runs (cell TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS v2_agent_jobs (cell TEXT, id TEXT, state TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(cell,id))')
            db.execute('CREATE TABLE IF NOT EXISTS v2_agent_quota (seq INTEGER PRIMARY KEY, cell TEXT, payload TEXT NOT NULL)')
            row = db.execute('SELECT payload FROM v2_agent_runs WHERE cell=?', (cell,)).fetchone()
            if row:
                saved=json.loads(row[0])
                # Older raised-version runs stored scaled limits in the ledger. Preserve those,
                # even where their manifest still listed the original 40/300 defaults.
                if not validation and (run_budget is None or all(run_budget[k] is not None for k in UNLIMITED_RESOURCES)):
                    self.limits.update({k:saved['limits'][k] for k in UNLIMITED_RESOURCES})
                if json.loads(row[0])['limits'] != self.limits or json.loads(row[0])['wall_seconds']!=wall_seconds: raise ValueError('immutable_agent_budget')
                if bool(json.loads(row[0]).get('wall_unlimited')) != bool(wall_unlimited): raise ValueError('immutable_agent_budget')
            else:
                self._put_run(db, dict(limits=self.limits, deadline=None, started_at=None,
                    paused_at=None, paused_seconds=0, wall_seconds=wall_seconds,
                    **(dict(wall_unlimited=True, sim_wait_at=None, sim_wait_seconds=0, progress_active_seconds=0) if wall_unlimited else {})))
        self.wall_unlimited = bool(wall_unlimited)

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally: db.close()

    def _run(self, db):
        return json.loads(db.execute('SELECT payload FROM v2_agent_runs WHERE cell=?', (self.cell,)).fetchone()[0])

    @staticmethod
    def _wall_over(run, now):
        return not run.get('wall_unlimited') and run['deadline'] is not None and now >= run['deadline']

    def _put_run(self, db, row):
        db.execute('INSERT OR REPLACE INTO v2_agent_runs VALUES (?,?)', (self.cell, json.dumps(row, sort_keys=True)))

    def _jobs(self, db):
        return [dict(json.loads(p), id=k, state=s) for k,s,p in db.execute(
            'SELECT id,state,payload FROM v2_agent_jobs WHERE cell=? ORDER BY rowid', (self.cell,))]

    def jobs(self):
        with self.tx() as db: return self._jobs(db)

    def reserve(self, jid, kind, resources, *, execution=False):
        if any(k not in {*self.limits, 'model_turns'} or type(v) is not int or v < 0 for k,v in resources.items()):
            raise ValueError('invalid_resources')
        with self.tx() as db:
            rows = self._jobs(db)
            old = next((r for r in rows if r['id']==jid), None)
            if old:
                if old['resources'] != resources or old['kind'] != kind: raise ValueError('reservation_conflict')
                return old
            run = self._run(db)
            if run['paused_at'] is not None: raise ValueError('operator_paused')
            if self._wall_over(run, self.clock()): raise ValueError('wall_stop')
            used = {k: sum(r['resources'].get(k,0) for r in rows if r['state']!='released') for k in self.limits}
            if any(cap is not None and used[k]+resources.get(k,0)>cap for k,cap in self.limits.items()): raise ValueError('budget_exhausted')
            if used['eval_runs']+resources.get('eval_runs',0)>used['formal_versions']+resources.get('formal_versions',0):
                raise ValueError('eval_without_version')
            value = dict(kind=kind, resources=resources, reserved_at=self.clock(),
                         execution_limits=EXECUTION_LIMITS if execution else None)
            db.execute('INSERT INTO v2_agent_jobs VALUES (?,?,?,?)', (self.cell,jid,'reserved',json.dumps(value)))
            return dict(value,id=jid,state='reserved')

    def release_unclaimed(self, jid):
        """Cancel an intent only while the ledger proves it was never claimed."""
        with self.tx() as db:
            row=next(r for r in self._jobs(db) if r['id']==jid)
            if row['state']!='reserved':raise ValueError('release_requires_unclaimed')
            self._put_job(db,jid,'released',row)

    def reopen_unclaimed(self, jid):
        """New reservation epoch for a released, never-dispatched help intent."""
        with self.tx() as db:
            rows=self._jobs(db);row=next(r for r in rows if r['id']==jid)
            if row['state']!='released' or row.get('claimed_at') is not None or row['kind']!='help':
                raise ValueError('reopen_requires_unclaimed_help')
            run=self._run(db)
            if run['paused_at'] is not None:raise ValueError('operator_paused')
            if self._wall_over(run,self.clock()):raise ValueError('wall_stop')
            used={k:sum(r['resources'].get(k,0) for r in rows if r['state']!='released') for k in self.limits}
            if any(cap is not None and used[k]+row['resources'].get(k,0)>cap for k,cap in self.limits.items()):
                raise ValueError('budget_exhausted')
            row.update(reserved_at=self.clock(),reservation_epoch=row.get('reservation_epoch',0)+1)
            self._put_job(db,jid,'reserved',row)

    def claim(self, jid):
        with self.tx() as db:
            row = next(r for r in self._jobs(db) if r['id']==jid)
            if row['state'] != 'reserved': raise ValueError('claim_requires_reservation')
            run = self._run(db)
            if run['paused_at'] is not None: raise ValueError('operator_paused')
            now = self.clock()
            if run['deadline'] is None:
                run.update(started_at=now, deadline=now+run['wall_seconds']); self._put_run(db,run)
            if self._wall_over(run, now): raise ValueError('wall_stop')
            row.update(claimed_at=now)
            self._put_job(db,jid,'claimed',row)

    def _put_job(self, db, jid, state, row):
        row = {k:v for k,v in row.items() if k not in ('state','id')}
        db.execute('UPDATE v2_agent_jobs SET state=?,payload=? WHERE cell=? AND id=?',
                   (state,json.dumps(row,sort_keys=True),self.cell,jid))

    def settle(self, jid, receipt, *, usage=None, unknown=False, charged=True):
        """charged=False (help only, 11-24): the provider was asked but produced no answer, so the job is settled
        with zero resources; the original reservation is kept on the row as uncharged_resources for audit."""
        with self.tx() as db:
            row = next(r for r in self._jobs(db) if r['id']==jid)
            if row['state'] not in ('claimed','unknown'): raise ValueError('settle_requires_claim')
            if not charged:
                if row['kind']!='help' or unknown:raise ValueError('uncharged_settle_requires_help')
                row.update(uncharged_resources=row['resources'],resources={k:0 for k in row['resources']})
            if usage is not None:
                if not isinstance(usage,dict) or any(type(v) is not int or v<0 for v in usage.values()):
                    raise ValueError('invalid_usage')
            row.update(receipt=receipt, usage=usage if usage is not None else 'unknown', settled_at=self.clock())
            self._put_job(db,jid,'unknown' if unknown else 'settled',row)

    def record_execution(self, jid, usage):
        """Known physical usage or explicit unknown, retaining per-execution holds.

        12-01 (EASY15-luna2b, run devexp-b52e5c95…): measured usage above a per-execution cap is that one
        execution's failure, not a broken run. The sandbox enforces no cap while the policy runs, so the last
        primitive can carry a practice past it (9580 -> 9660 control steps against 9600); raising here ended the
        whole run as broker_invariant. The actual measured value is charged (it matches the sandbox receipt, which
        later checks compare against), the amount over each cap is kept as execution_overshoot, and the overshoot
        is returned so the broker can fail that execution. Malformed values are still rejected."""
        usage=usage or {}
        actual={};overshoot={}
        for name,cap in EXECUTION_LIMITS.items():
            value=usage.get(name)
            if value is None:actual[name]='unknown';continue
            if type(value) not in (int,float) or not math.isfinite(value) or value<0:
                raise ValueError('execution_budget_exceeded:'+name)
            if name!='wall_seconds' and type(value) is not int:raise ValueError('invalid_execution_count')
            actual[name]=value
            if value>cap:overshoot[name]=value-cap
        with self.tx() as db:
            row=next(r for r in self._jobs(db) if r['id']==jid)
            if row['state']!='claimed' or row['execution_limits']!=EXECUTION_LIMITS:
                raise ValueError('execution_requires_claim')
            row['execution_usage']=actual
            row['execution_held']={k:EXECUTION_LIMITS[k] if v=='unknown' else 0 for k,v in actual.items()}
            if overshoot:row['execution_overshoot']=overshoot
            self._put_job(db,jid,'claimed',row)
        return overshoot

    def recover(self):
        """Never retry dispatched work. Unclaimed intents alone may be released."""
        with self.tx() as db:
            for row in self._jobs(db):
                if row['state']=='claimed': self._put_job(db,row['id'],'unknown',row)
                elif row['state']=='reserved': self._put_job(db,row['id'],'released',row)
            return any(r['state']=='unknown' for r in self._jobs(db))

    def park_request(self,jid):
        with self.tx() as db:
            row=next(r for r in self._jobs(db) if r['id']==jid)
            if row['state']!='claimed':raise ValueError('pause_requires_claim')
            self._put_job(db,jid,'paused',row)

    def resume_request(self,jid):
        with self.tx() as db:
            row=next(r for r in self._jobs(db) if r['id']==jid)
            if row['state']!='paused':raise ValueError('resume_requires_paused_request')
            self._put_job(db,jid,'claimed',row)

    def pause(self):
        with self.tx() as db:
            run=self._run(db)
            if run['paused_at'] is None:
                run['paused_at']=self.clock(); self._put_run(db,run)

    def resume(self):
        with self.tx() as db:
            run=self._run(db)
            if run['paused_at'] is not None:
                elapsed=max(0,self.clock()-run['paused_at'])
                if run['deadline'] is not None: run['deadline']+=elapsed
                run['paused_seconds']+=elapsed; run['paused_at']=None; self._put_run(db,run)

    def sim_wait_begin(self):
        with self._interval_lock:
            if self._sim_wait_depth == 0:self._sim_wait_begin()
            self._sim_wait_depth += 1

    def sim_wait_end(self):
        with self._interval_lock:
            if self._sim_wait_depth == 0:return
            self._sim_wait_depth -= 1
            if self._sim_wait_depth == 0:self._sim_wait_end()

    def _sim_wait_begin(self):
        """Waiting for the robot: like an operator pause for the clock, but requests are still accepted."""
        with self.tx() as db:
            run=self._run(db)
            if run.get('wall_unlimited') and run.get('sim_wait_at') is None:
                run['sim_wait_at']=self.clock(); self._put_run(db,run)

    def _sim_wait_end(self):
        with self.tx() as db:
            run=self._run(db)
            if run.get('sim_wait_at') is not None:
                elapsed=max(0,self.clock()-run['sim_wait_at'])
                if run['deadline'] is not None: run['deadline']+=elapsed
                run['sim_wait_seconds']=run.get('sim_wait_seconds',0)+elapsed; run['sim_wait_at']=None; self._put_run(db,run)

    def side_begin(self):
        with self._interval_lock:
            if self._side_depth == 0:self._side_begin()
            self._side_depth += 1

    def side_end(self):
        with self._interval_lock:
            if self._side_depth == 0:return
            self._side_depth -= 1
            if self._side_depth == 0:self._side_end()

    def _side_begin(self):
        """Cross-seed confirmation runs: like an operator pause for the clock and the no-progress timer, but it
        takes no budget, opens no job and, unlike pause(), still lets the open request settle."""
        with self.tx() as db:
            run=self._run(db)
            if run.get('side_at') is None:
                run['side_at']=self.clock(); self._put_run(db,run)

    def _side_end(self):
        with self.tx() as db:
            run=self._run(db)
            if run.get('side_at') is not None:
                elapsed=max(0,self.clock()-run['side_at'])
                if run['deadline'] is not None: run['deadline']+=elapsed
                run['side_seconds']=run.get('side_seconds',0)+elapsed; run['side_at']=None; self._put_run(db,run)

    @staticmethod
    def _active_seconds(run, now):
        """Seconds this run has been active: from its first claim, minus operator pauses and waits for the robot."""
        if run.get('started_at') is None:return 0
        open_pause=max(0,now-run['paused_at']) if run.get('paused_at') is not None else 0
        open_wait=max(0,now-run['sim_wait_at']) if run.get('sim_wait_at') is not None else 0
        side=run.get('side_seconds',0)+(max(0,now-run['side_at']) if run.get('side_at') is not None else 0)
        return max(0,now-run['started_at']-run['paused_seconds']-run.get('sim_wait_seconds',0)-open_pause-open_wait-side)

    def mark_progress(self):
        """A new execution, version or help request: the no-progress clock starts again."""
        with self.tx() as db:
            run=self._run(db)
            if run.get('wall_unlimited'):
                run['progress_active_seconds']=self._active_seconds(run,self.clock()); self._put_run(db,run)

    def snapshot(self):
        # This is a pure projection; reservations/settlements retain writer transactions.
        with sqlite3.connect(Path(self.path).resolve().as_uri()+'?mode=ro',uri=True,timeout=30) as db:
            db.execute('BEGIN')
            run=self._run(db); rows=self._jobs(db)
        used={k:sum(r['resources'].get(k,0) for r in rows if r['state'] not in ('reserved','released')) for k in self.limits}
        held={k:sum(r['resources'].get(k,0) for r in rows if r['state']=='reserved') for k in self.limits}
        now=run['paused_at'] if run['paused_at'] is not None else run['side_at'] if run.get('side_at') is not None else self.clock()
        remaining=max(0,run['deadline']-now) if run['deadline'] is not None else run['wall_seconds']
        extra={}
        if run.get('wall_unlimited'):
            active=self._active_seconds(run,self.clock())
            remaining=UNLIMITED_REMAINING
            extra=dict(active_seconds=active,idle_seconds=max(0,active-run.get('progress_active_seconds',0)),no_progress_seconds=NO_PROGRESS_SECONDS)
        return dict(run, **extra, used=used, held=held, remaining={k:None if cap is None else cap-used[k]-held[k] for k,cap in self.limits.items()}, wall_remaining=remaining,
                    model_turns=sum(r['resources'].get('model_turns',0) for r in rows if r['state']!='released'),
                    attention=dict(help_count=used['help'], **attention_summary(rows)))

    def quota(self, sample):
        with self.tx() as db:
            db.execute('INSERT INTO v2_agent_quota(cell,payload) VALUES (?,?)', (self.cell,json.dumps(sample,sort_keys=True)))


class LedgerBudget:
    """D1 broker interface backed by durable, independently keyed requests."""
    def __init__(self, ledger): self.ledger=ledger; self.request_id=None
    @property
    def limits(self): return {k:self.ledger.limits[v] for k,v in ALIASES.items()}
    @property
    def counts(self):
        snap=self.ledger.snapshot()
        return {k:snap['used'][v]+snap['held'][v] for k,v in ALIASES.items()}
    @property
    def deadline(self): return time.monotonic()+self.ledger.snapshot()['wall_remaining']
    def charge(self, **resources):
        if 'trial_runs' in self.ledger.limits and resources.get('executions') and not resources.get('versions'):
            resources=dict(resources,trial_runs=1)
        self.ledger.reserve('request:'+self.request_id,'request',
            {ALIASES.get(k,k):v for k,v in resources.items()},execution=bool(resources.get('executions')))
    def claim(self, rid): self.ledger.claim('request:'+rid)
    def settle(self, rid, response):
        self.ledger.settle('request:'+rid,response,unknown=response['status']=='needs_review')


def attention_summary(jobs):
    """Keep assisted deliveries visible without charging them as human attention."""
    helps = [j for j in jobs if j['kind'] == 'help' and j['state'] in ('settled', 'unknown')]
    return dict(hint_human_seconds=sum((j.get('receipt') or {}).get('hint_human_seconds', 0)
                    for j in helps if (j.get('receipt') or {}).get('provider') != 'human_assisted'),
                actual_human_seconds=sum((j.get('receipt') or {}).get('actual_human_seconds', 0)
                    for j in helps if (j.get('receipt') or {}).get('provider') == 'human'),
                help_by_provider={provider: sum(j['state'] == 'settled' and
                    (j.get('receipt') or {}).get('provider') == provider for j in helps)
                    for provider in ('advisor', 'human', 'human_assisted')},
                helps=[help_event(j) for j in helps])


def reply_type(row):
    """'text', 'sketch' or 'both' for a person's reply (paper V-d); 'ai' for the Advisor; None when no help was given.
    A drawn hint with marks is a sketch; typed words beside it make it both. Old rows are read the same way."""
    if row.get('provider') == 'advisor':return 'ai'
    if row.get('provider') not in ('human', 'human_assisted') or not row.get('delivered'):return None
    hint = row.get('hint') if isinstance(row.get('hint'), dict) else None
    if not hint or not hint.get('marks'):return 'text'
    typed = row.get('typed')
    return 'both' if isinstance(typed, str) and typed.strip() else 'sketch'


def help_event(job):
    """One help request as the paper logs it (V-d, 11-29 owner): when it was asked and answered (ledger clock, epoch s),
    who answered, the reply latency (actual_human_seconds: request to a person's reply) and the reply type. The person's
    active time in the four classes during [requested_at, answered_at] is added by the Remote gateway, which keeps it."""
    receipt = job.get('receipt') or {}
    return dict(id=job.get('id'), requested_at=job.get('reserved_at'), answered_at=job.get('settled_at'), provider=receipt.get('provider'),
                delivered=bool(receipt.get('delivered')), reply_seconds=receipt.get('actual_human_seconds') if receipt.get('provider') == 'human' else None,
                reply_type=receipt.get('reply_type') or reply_type(receipt))
