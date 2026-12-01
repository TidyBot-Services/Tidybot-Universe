"""Trusted per-cell broker. D1 counters; no service endpoints exposed to Dev.

All collaborators receive absolute monotonic deadlines and must implement cancel().
An unacknowledged timeout quarantines the cell, preserving its charge and excluding
subsequent work. The caller never retries an ambiguous moving execution.
"""
from contextlib import contextmanager, nullcontext
import concurrent.futures
import fcntl
from .dev_agent_quota import quota_stop_reason
import hashlib
import json
import math
import os
import re
import threading
import time
from .dev_agent_workspace import read_beneath, atomic_write, encode, REQUEST_LIMIT, SOURCE_LIMIT
from .dev_agent_diagnostics import screen_text, redact_text, public_observation, project_planner_result
from .dev_agent_feedback import public_outcome
from .dev_agent_eval import feedback, unavailable
from .sim_timeshare import SimWaitCancelled
from .planner_slots import PlannerSlotsBusy

SCHEMA = 'attentionbench.dev-agent-request.v1'
OPS = {'submit', 'run', 'observe', 'segment_camera_3d', 'find_fixtures', 'ik_check', 'plan_dry_run', 'base_placement', 'ask_help', 'status', 'reply'}
PROBES = {'observe', 'segment_camera_3d', 'find_fixtures', 'ik_check', 'plan_dry_run', 'base_placement'}  # each prober validates its own
# Probes that take --scene K (one scene of a cross-seed run). 11-25: base_placement was missing from these tables,
# so the broker rejected every base_placement request as invalid_payload before the prober saw it.
SCENE_PROBES = ('observe', 'segment_camera_3d', 'ik_check', 'plan_dry_run', 'base_placement')
PAYLOAD_FIELDS = {
    'submit': {'entry', 'reason', 'summary'}, 'run': {'entry', 'reason', 'scene'}, 'ask_help': {'question'},
    'reply': {'text', 'ask'},  # shared_help only (dev_agent_steer)
    'segment_camera_3d': {'text_prompt', 'camera_id'},
    'ik_check': {'target', 'start_joints', 'base_offset', 'held_object', 'attachment'},
    'plan_dry_run': {'action', 'start_joints', 'base_offset', 'held_object', 'attachment'},
    'base_placement': {'target', 'top'},
}
PAYLOAD_FORMS = {
    'ik_check': '--target JSON [--base-offset JSON] [--scene K]',
    'plan_dry_run': '--action JSON [--base-offset JSON] [--scene K]',
    'base_placement': '--target JSON [--top N] [--scene K]',
    'segment_camera_3d': '--text-prompt TEXT [--camera-id NAME] [--scene K]',
}


def payload_fields(op):
    fields = set(PAYLOAD_FIELDS.get(op, ()))
    return fields | {'scene'} if op in SCENE_PROBES else fields


BASE_OFFSET_KEYS = ('dx', 'dy', 'dyaw')


def complete_base_offset(payload):
    """11-26 (owner): a probe base_offset may name only the axes that move, e.g. {"dx": -0.21}; the missing axes are 0.
    A Dev on 11-26 sent {"dx": -0.21} five times, got invalid_base_offset each time and the reject-loop guard ended the
    run. Anything else (unknown keys, non-numbers, over the probe limit) is still refused by the prober's validator."""
    offset = payload.get('base_offset') if isinstance(payload, dict) else None
    if isinstance(offset, dict) and offset and set(offset) <= set(BASE_OFFSET_KEYS):
        payload['base_offset'] = {key: offset.get(key, 0.) for key in BASE_OFFSET_KEYS}


def invalid_payload_detail(op, unexpected, allowed):
    form = PAYLOAD_FORMS.get(op)
    text = ('unexpected field(s) ' + ', '.join(sorted(map(str, unexpected))) + ' for ' + str(op)
            + '; accepted fields: ' + (', '.join(sorted(allowed)) or 'none')
            + ('; devtool form: devtool.py ' + str(op) + ' ' + form if form else ''))
    return redact_text(text)[:500]
TIMEOUTS = dict(validation=5., observe=10., segment_camera_3d=10., ik_check=240.,
                plan_dry_run=240., base_placement=240., run=1920., submit=1920., evaluate=900., ask_help=120.,
                # A cold probe owner builds the simulator scene first (~55 s measured).
                probe_startup=300.)
HELP_TIMEOUT_MARGIN = 10.  # Public-view preparation and durable receipt writes.
# 11-24: the same rejection (error + message) on this many consecutive requests stops the run instead of letting
# Dev spin and burn quota (devexp-8414588d…: 360 identical invalid_policy rejections). status reads and transient
# waits neither count nor reset the streak; any other non-rejected request resets it.
# 11-25 (owner): 5 identical rejections in a row stop the run (was 8). Only a completed practice or submission
# resets the streak; a probe or status read between rejections does not.
REPEATED_REJECTION_LIMIT = 5
RESET_OPS = {'run', 'submit'}
# 11-26 (owner): validation_timeout is the harness being slow (a loaded host, the 5 s validation clock), not Dev
# repeating a mistake: EASY15 lost 6 of 15 live runs to 5 timeouts in a row while other practices of the same run
# passed. It neither counts nor resets the streak; the 10-quiet-turn guard still stops a run that never gets through.
REPEATED_REJECTION_IGNORED = {'busy', 'validation_timeout'}


UNCHANGED_HINT = ('This bundle is byte-identical to your previous formal version, so it was not accepted and no '
                  'version was charged. Change the code, or use run --no-eval to check repeatability.')

def never_ran(result, not_dispatched=False):
    """The try never started: not dispatched, an execution_error, or an empty initial observation (e.g. planner
    warmup 503). Such a try publishes no initial_observation.json, so Eval could only fail on it (FileNotFoundError,
    52 times on 11-24); it is recorded as not evaluated instead."""
    if not_dispatched or result.get('status')=='execution_error':return True
    return 'initial_observation' in result and not result['initial_observation']


LIMIT_NAMES = dict(control_steps=('control-step', 'control steps'), sdk_calls=('SDK-call', 'SDK calls'),
                   wall_seconds=('time', 'seconds'))


def limit_exceeded(result, overshoot):
    """An execution whose measured usage went over a per-execution cap failed, whatever it reached. Its evidence
    (trace, observations, frames) stays; the public reason is said plainly, and the completion read sees
    limit_exceeded and records no success."""
    from .dev_agent_ledger import EXECUTION_LIMITS
    lines = []
    for name in sorted(overshoot):
        label, unit = LIMIT_NAMES.get(name, (name, ''))
        cap = EXECUTION_LIMITS[name]
        used = cap + overshoot[name]
        shown = (f'{used:.1f}' if isinstance(used, float) else str(used)) + f' {unit} used, limit {cap}'
        lines.append(f'execution_limit_exceeded: this execution exceeded the {label} limit ({shown}); it counts as failed.')
    return dict(result, error='execution_limit_exceeded', limit_exceeded=sorted(overshoot),
                stderr=result.get('stderr', '') + ''.join(line + '\n' for line in lines))


class BrokerInvariant(RuntimeError):
    """The only failures allowed to end a run from inside one request."""


def soft_error(exc):
    return dict(error_class=type(exc).__name__, message=redact_text(str(exc))[:500])


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


class Budget:
    def __init__(self, *, versions=10, executions=40, probes=300, wall_seconds=21600):
        self.limits = dict(versions=versions, executions=executions, probes=probes)
        self.counts = dict.fromkeys(self.limits, 0)
        self.deadline = time.monotonic() + min(wall_seconds, 21600)
        if any(type(v) is not int or not 0 <= v <= cap for v, cap in
               zip((versions, executions, probes), (10, 40, 300))):
            raise ValueError('invalid_budget')

    def charge(self, **resources):
        if time.monotonic() + .05 >= self.deadline: raise ValueError('wall_stop')
        if any(self.counts[k] + v > self.limits[k] for k, v in resources.items()):
            raise ValueError('budget_exhausted')
        for key, value in resources.items(): self.counts[key] += value


class Helper:
    def ask(self, payload, *, deadline):
        return dict(status='policy_denied', reason='help_integration_unavailable')
    def cancel(self): pass


class FakeEvaluator:
    def evaluate(self, execution, *, deadline):
        return dict(passed=False, reason='Fake evaluation', evidence=[], advice='Inspect the public trace.')
    def cancel(self): pass


class Broker:
    def __init__(self, workspace, *, executor, prober, evaluator, helper=None, budget=None,
                 agent_mode=False, timeouts=None, quota=None, on_cut=None, on_version=None,
                 on_execution=None, on_settled=None, quiesce=nullcontext, memory=None, before_step=lambda kind:True,
                 agent_policy_version='agent-policy-v1', validation=False, sim_token=None, prespawn=False,
                 cross_seed=None, scene_prober_factory=None, scene_executor_factory=None, on_scenes_start=None):
        if agent_mode is not True: raise ValueError('agent_mode_required')
        self.on_scenes_start=on_scenes_start  # item 12: called once scene 1 of a submit holds its simulator
        # Try speed-up 2: pre-starting the next execution's worker is opt-in, local runs only (never Remote).
        if prespawn and (sim_token is not None or validation):raise ValueError('prespawn is for local runs only')
        self.prespawn_enabled=prespawn is True
        # Remote time-share only (sim_timeshare.SimToken): each execution waits its turn for the host's simulator slots.
        self.sim_token=sim_token
        if agent_policy_version not in ('agent-policy-v1','agent-policy-v2'):
            raise ValueError('unsupported agent policy version')
        if helper and getattr(helper,'agent_policy_version',agent_policy_version)!=agent_policy_version:
            raise ValueError('helper policy version mismatch')
        version_path=workspace.private/'agent-policy-version.json'
        if version_path.exists() and json.loads(read_beneath(workspace.private,'agent-policy-version.json'))!=agent_policy_version:
            raise ValueError('broker policy version mismatch')
        if agent_policy_version=='agent-policy-v2':
            if helper is None and not validation:raise ValueError('v2 helper required')
            atomic_write(workspace.private,'agent-policy-version.json',encode(agent_policy_version))
        self.agent_policy_version=agent_policy_version
        self.workspace = workspace
        self.quota=quota; self.stop_reason=None
        self.on_cut=on_cut; self.on_version=on_version; self.on_execution=on_execution
        self.on_settled=on_settled; self.quiesce=quiesce
        self.memory=memory
        self.before_step=before_step
        self.executor, self.prober, self.evaluator = executor, prober, evaluator
        self.cross_seed=cross_seed
        self.scene_prober_factory=scene_prober_factory
        self.scene_executor_factory=scene_executor_factory
        self.scene_probers={}
        self.helper, self.budget = (None if validation else helper or Helper()), budget or Budget()
        self.validation=validation
        self.timeouts = dict(TIMEOUTS)
        help_config = getattr(self.helper, 'config', {})
        human_wait = help_config.get('human_reply_seconds') or 0
        if human_wait > 0:
            advisor = help_config['advisor_proxy']
            self.timeouts['ask_help'] = (human_wait + advisor['max_attempts'] *
                                         advisor['attempt_timeout_seconds'] + HELP_TIMEOUT_MARGIN)
        self.timeouts.update(timeouts or {})
        self.timeouts.setdefault('find_fixtures',self.timeouts['segment_camera_3d'])
        self.lock = threading.RLock(); self.closing = threading.Event()
        # 11-24: a person's help wait (Only you waits until a reply) ends as soon as the run closes.
        if self.helper is not None:
            try: self.helper.cancelled = self.closing.is_set
            except AttributeError: pass
        # 11-29 (owner, "You or the agent, anytime"): the person's queued messages ride on Dev's next devtool response.
        self.steering = self.helper is not None and getattr(self.helper, 'policy', None) == 'shared_help'
        self._steer_done = set()
        self.records = {}; self.active = None; self.quarantined = False; self.failure = None; self.owner_start_failures = 0; self.step_errors = []
        self.rejection_streak = None; self.repeated_rejection = None
        self.histories = {k: [] for k in ('versions', 'executions', 'probes')}
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='agent-broker')
        self.lease = (workspace.private / 'broker.lock').open('a')
        try: fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException: self.lease.close(); self.pool.shutdown(); raise
        # D3 supplies durable accounting. Refuse ambiguous restart in D1.
        self.journal = workspace.private / 'journal'; self.journal.mkdir(exist_ok=True)
        if any(self.journal.iterdir()):
            if not hasattr(self.budget,'ledger'):
                self.lease.close(); self.pool.shutdown(); raise ValueError('recovery_requires_review')
            jobs={r['id']:r for r in self.budget.ledger.jobs()}
            for path in sorted(self.journal.glob('*.json')):
                record=json.loads(path.read_bytes()); self.records[path.stem]=record
                job=jobs.get('request:'+path.stem,{})
                if job.get('state')=='settled':record['response']=job['receipt']
                if record['response']['status'] in ('accepted','running','needs_review'):
                    self.quarantined=True
            for kind in self.histories:
                path=workspace.canonical/'history'/(kind+'.jsonl')
                if path.exists():self.histories[kind]=[json.loads(line) for line in path.read_bytes().splitlines()]
            workspace.published={str(p.relative_to(workspace.canonical)) for p in workspace.canonical.rglob('*') if p.is_file()}
            workspace.regenerate()
            self._steer_done.update(self.records)  # a recovered receipt is replayed as it was, never given new messages
            for record in self.records.values():self._publish(record['response'])

    def status(self):
        return dict(counts=dict(self.budget.counts), limits=dict(self.budget.limits),
                    active=self.active, quarantined=self.quarantined)

    def _publish(self, response):
        rid = response['request_id']
        if self.steering and response['status'] in ('completed','rejected','needs_review') and rid not in self._steer_done:
            # First final receipt only: a replayed request id returns the same receipt, so a message is delivered once.
            self._steer_done.add(rid)
            from . import dev_agent_steer as steer
            try:rows = steer.take(self.workspace.private, 'request:' + rid)
            except Exception as exc:
                rows = [];response['person_messages_error'] = redact_text(type(exc).__name__ + ': ' + str(exc))[:300]
            if rows:response.update(person_messages=rows, person_message_text=steer.for_dev(rows))
        atomic_write(self.journal, rid + '.json', encode(self.records[rid]))
        if response['status'] in ('completed','rejected','needs_review'):
            self._regenerate_history()
            self.workspace.regenerate()
        self.workspace.publish('rpc/responses/' + rid + '.json', response)
        self.workspace.publish('rpc/status.json', self.status())
        return response

    def accept(self, request):
        # Freeze the complete acceptance cut, including source validation and
        # private copies. Background tools cannot change code between the bundle
        # and pre-submit snapshot. Reentrant quiesce also covers snapshot hooks.
        with self.quiesce():
            try:return self._watch_rejections(self._accept(request))
            except Exception as exc:
                # Request boundary: a failure while accepting a well-formed request
                # becomes that request's rejection; malformed envelopes still raise.
                rid=request.get('request_id') if isinstance(request,dict) else None
                record=self.records.get(rid) if isinstance(rid,str) else None
                if record is None or record['response']['status']!='accepted' or self.active==rid:raise
                record['response'].update(status='rejected',error='request_failed',
                    validation_error=redact_text(type(exc).__name__+': '+str(exc))[:500])
                return self._publish(record['response'])

    def _watch_rejections(self, response):
        # Only fresh requests count; a replayed request id returns its old receipt.
        seq=response.get('sequence')
        if response.get('op')=='status' or seq is None or (self.rejection_streak and seq<=self.rejection_streak['last']):return response
        if response.get('status')!='rejected':
            if response.get('status')=='completed' and response.get('op') in RESET_OPS:self.rejection_streak=None
            return response
        if response.get('error') in REPEATED_REJECTION_IGNORED or self.stop_reason:return response
        key=[response.get('error'),response.get('validation_error')]  # a list: the streak is saved as JSON in loop.json
        streak=self.rejection_streak
        if streak and streak['key']==key:streak.update(count=streak['count']+1,last=seq)
        else:streak=self.rejection_streak=dict(key=key,count=1,last=seq)
        if streak['count']>=REPEATED_REJECTION_LIMIT and not getattr(self,'paper_stops',False):
            self.repeated_rejection=dict(error=key[0],validation_error=key[1],count=streak['count'],op=response.get('op'))
            self.stop_reason='repeated_rejection'
        return response

    def _accept(self, request):
        if (not isinstance(request, dict) or set(request) != {'schema', 'request_id', 'op', 'payload'}
                or request.get('schema') != SCHEMA or request.get('op') not in OPS
                or not isinstance(request.get('request_id'), str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', request['request_id'])
                or not isinstance(request.get('payload'), dict)):
            raise ValueError('invalid_request')
        data = canonical(request)
        if len(data) > REQUEST_LIMIT: raise ValueError('request_oversize')
        rid, op, payload = request['request_id'], request['op'], request['payload']
        digest = hashlib.sha256(data).hexdigest()
        if op in ('ik_check', 'plan_dry_run'):complete_base_offset(payload)  # after the digest: receipts keep what Dev sent
        with self.lock:
            if rid in self.records:
                if self.quota:
                    try:self.quota.check('broker:retry:'+op)
                    except Exception as exc:
                        self.stop_reason=quota_stop_reason(exc)
                record = self.records[rid]
                if record['digest'] != digest:
                    # Do not overwrite the first request's authoritative receipt.
                    return dict(schema='attentionbench.dev-agent-response.v1', request_id=rid,
                                digest=digest, op=op, status='rejected', error='request_id_conflict')
                return self._publish(record['response'])
            response = dict(schema='attentionbench.dev-agent-response.v1', request_id=rid,
                            digest=digest, op=op, status='accepted', sequence=len(self.records)+1, charged={})
            self.records[rid] = dict(digest=digest, request=request, response=response)
            def reject(reason):
                response.update(status='rejected', error=reason)
                return self._publish(response)
            if self.quota:
                try:self.quota.check('broker:'+op)
                except Exception as exc:
                    self.stop_reason=quota_stop_reason(exc)
                    return reject(self.stop_reason)
            if self.stop_reason and op!='status':return reject(self.stop_reason)
            if self.validation and op=='ask_help':return reject('policy_denied')
            if op == 'status':
                response.update(status='completed', result=self.status())
                return self._publish(response)
            if op == 'reply':
                # Dev's answer to the person (shared_help only). Never waits, costs nothing, allowed while a practice runs.
                if not self.steering:return reject('policy_denied')
                if set(payload) - payload_fields(op):
                    response['validation_error']=invalid_payload_detail(op,set(payload)-payload_fields(op),payload_fields(op))
                    return reject('invalid_payload')
                from . import dev_agent_steer as steer
                try:response.update(status='completed', result=steer.reply(self.workspace.private, payload.get('text'), ask=payload.get('ask', False), request_id=rid))
                except ValueError as exc:
                    response['validation_error']=str(exc);return reject('invalid_reply')
                return self._publish(response)
            if self.quarantined: return reject('needs_review')
            if self.active is not None: return reject('busy')
            if op in ('submit','run') and not self.before_step('execute'):
                self.stop_reason='operator_paused'
                return reject('operator_paused')
            allowed = payload_fields(op)
            if set(payload) - allowed:
                # 11-25 (owner: surface every error): name the field and the accepted form.
                response['validation_error']=invalid_payload_detail(op,set(payload)-allowed,allowed)
                return reject('invalid_payload')
            scenes=payload.get('scene',[1] if op=='run' else 1)
            if op=='run' and (not isinstance(scenes,list) or not scenes or any(type(k) is not int or k not in (1,2,3) for k in scenes)):
                return reject('invalid_request')
            if op in SCENE_PROBES and (type(scenes) is not int or scenes not in (1,2,3)):
                return reject('invalid_request')
            if (op=='run' or op in SCENE_PROBES) and (scenes!=[1] if op=='run' else scenes!=1) and not (self.cross_seed and self.cross_seed.v3):
                return reject('invalid_request')
            if op == 'submit':
                summary = payload.get('summary')
                if not isinstance(summary, str) or not summary.strip() or len(summary) > 80 or '\n' in summary or '\r' in summary:
                    return reject('invalid_summary')
                if screen_text(summary) != summary:
                    return reject('unsafe_summary')
            if op == 'submit' and self.agent_policy_version=='agent-policy-v2' and self.helper and self.helper.pending_ask:
                response['result']=dict(self.helper.pending_ask)
                receipt=reject('ask_required')
                # Publish the immutable rejection before queueing help; provider work
                # must never block the acceptance lock or revive this submission.
                self.active='fallback:'+rid
                self.pool.submit(self._force_pending,rid)
                return receipt
            source = None; invalid = False; frozen = None; validation_error=None
            if hasattr(self.budget,'request_id'):self.budget.request_id=rid
            try:
                if op in ('submit', 'run'):
                    # 11-27: the validation clock covers validation only. It used to start at request entry, so the quota
                    # read and the lock wait before it (seconds on a loaded host) were charged to the program.
                    validation_started = time.monotonic()
                    entry = payload.get('entry')
                    if entry is not None and (not isinstance(entry,str) or not entry.startswith('work/') or not entry.endswith('.py')):
                        return reject('invalid_entry')
                    try:
                        from .dev_agent_bundle import bundle
                        from curobo_v2.fixture_interaction import config_enabled
                        config=getattr(self.workspace,'fixture_config',None)
                        with self.quiesce():frozen=bundle(self.workspace.ws,entry,**({'config':config} if config_enabled(config) or (config or {}).get('embodiment')=='franka' else {}))
                        source=frozen.script
                    except (ValueError, SyntaxError, UnicodeError, OSError) as exc:
                        # 11-25: keep the named line and alternative; only paths and reserved words are replaced.
                        invalid=True;validation_error=redact_text(str(exc))[:1000]
                        response['validation_error']=validation_error
                        # Invalid submissions consume a version but never dispatch.
                        # Preserve readable authored entry as evidence, not executable code.
                        try:source=read_beneath(self.workspace.ws,entry or 'work/main.py',SOURCE_LIMIT)
                        except (ValueError,OSError):source=b''
                    if op == 'run' and invalid: return reject('invalid_source')
                    if op == 'submit' and not invalid and hashlib.sha256(source).hexdigest() == self._previous_formal_sha256():
                        # Identical-source guard (10-29): recoverable, no version charged.
                        response['hint'] = UNCHANGED_HINT
                        return reject('unchanged_source')
                    if time.monotonic() - validation_started > self.timeouts['validation']: return reject('validation_timeout')
                    if not invalid and self.memory:
                        from .dev_agent_memory import MemoryRevoked
                        try:self.memory.recheck()
                        except MemoryRevoked:
                            response['result']=dict(ok=False,rejected=True,reason='memory_revoked')
                            return reject('memory_revoked')
                    executions=len(scenes) if op=='run' and not invalid else int(not invalid)
                    self.budget.charge(**({'versions': 1} if op == 'submit' else {}),
                                       **({'executions': executions} if not invalid else {}))
                    response['charged'] = dict(versions=int(op=='submit'), executions=executions)
                    if op == 'submit': response['version_id'] = 'v%04d' % self.budget.counts['versions']
                    if not invalid:
                        response['execution_id'] = 'e%06d' % (self.budget.counts['executions']-executions+1)
                        if op=='run':response['execution_ids']=['e%06d'%(self.budget.counts['executions']-executions+i+1) for i in range(executions)]
                elif op in PROBES:
                    target=self._scene_prober(scenes)
                    target.validate(op, {k:v for k,v in payload.items() if k!='scene'})
                    self.budget.charge(probes=1)
                    response['probe_id'] = 'p%06d' % self.budget.counts['probes']
                    response['charged'] = {'probes':1}
                else: self.budget.charge()
            except Exception as exc:
                # Any validation failure (e.g. PlanningRejected from validate_delta, r4)
                # rejects this request only; it never reaches the controller loop.
                if str(exc) in {'budget_exhausted','wall_stop'}:return reject(str(exc))
                # 11-25: redact paths and reserved words only, so the named reason (e.g. "top must be an integer 1..8") survives.
                if op in PROBES:response['validation_error']=redact_text(type(exc).__name__+': '+str(exc))[:500]
                return reject('invalid_request')
            self.active = rid
            try:
                self.records[rid]['validation_error']=validation_error
                self.records[rid]['source_sha256'] = hashlib.sha256(source).hexdigest() if source is not None else None
                if source is not None:
                    atomic_write(self.workspace.private, 'sources/' + rid + '.py', source)
                if frozen:
                    record=self.records[rid]
                    record['bundle_map']=frozen.source_map
                    for name,data in frozen.sources.items():
                        atomic_write(self.workspace.private,'sources/'+rid+'/'+name,data)
                    atomic_write(self.workspace.private,'sources/'+rid+'/bundle-map.json',encode(frozen.source_map))
                if self.on_cut and op=='submit':self._step(rid,'cut_pre_submit',self.on_cut,'pre-submit',response)
                self._publish(response)
                self.pool.submit(self._dispatch, rid, source, invalid)
            except BaseException:
                self.active=None;self.quarantined=True
                response.update(status='needs_review',error='acceptance_failure')
                atomic_write(self.journal,rid+'.json',encode(self.records[rid]))
                try:self._publish(response)
                except (OSError,ValueError):pass
            return dict(response)

    def _force_pending(self,rid):
        try:
            result=self.helper.force_pending(trigger='next_submit',deadline=self.budget.deadline)
            if result is not None:self.workspace.publish('events/fallback-'+rid+'.json',result)
        except Exception as exc:
            atomic_write(self.workspace.private,'errors/fallback-'+rid+'.json',encode(soft_error(exc)))
        finally:
            with self.lock:
                self.active=None
                self._regenerate_history()
                self.workspace.regenerate()

    def _metadata(self,response,*,dispatched=False):
        prior=[r['response'] for r in self.records.values() if r['request']['op']=='submit'
               and r['response'].get('version_id') and r['response']['sequence']<response['sequence']]
        generation=response.get('version_id') or 'v%04d'%(len(prior)+1)
        return dict(request_id=response['request_id'],execution_id=response.get('execution_id'),
                    sequence=response['sequence'],op=response['op'],
                    generation_id=generation,source_sha256=self.records[response['request_id']].get('source_sha256'),
                    execution_dispatched=dispatched,agent_policy_version=self.agent_policy_version)

    def _scene_prober(self,number):
        if number==1:return self.prober
        if number not in self.scene_probers:
            if not self.scene_prober_factory:raise ValueError('scene_prober_unavailable')
            self.scene_probers[number]=self.scene_prober_factory(self.cross_seed.slots()['slots'][str(number)]['seed'])
        return self.scene_probers[number]

    def _previous_formal_sha256(self):
        rows=[r for r in self.records.values() if r['request']['op']=='submit' and r['response'].get('version_id')
              and r.get('validation_error') is None and r.get('source_sha256')]
        return max(rows,key=lambda r:r['response']['version_id'])['source_sha256'] if rows else None

    def resume_pending_eval(self):
        for rid,record in self.records.items():
            if record['response']['status']!='paused':continue
            if not self.before_step('eval'):
                self.stop_reason='operator_paused';return
            self.active=rid
            source=read_beneath(self.workspace.private,'sources/'+rid+'.py',REQUEST_LIMIT*16)
            self.pool.submit(self._dispatch,rid,source,False)
            return

    def _prespawn_next(self):
        """Try speed-up 2 (user OK 11-14), local runs only: start a FRESH worker for the next execution
        while Dev thinks. Remote time-share (sim_token) never pre-starts. Any failure is recorded and
        the next execution simply starts cold."""
        prespawn=getattr(self.executor,'prespawn',None)
        if getattr(self,'prespawn_enabled',False) is not True:return
        if prespawn is None or self.sim_token is not None or self.closing.is_set() or self.quarantined:return
        if self.stop_reason is not None:return
        try:
            counts=self.budget.counts;limits=self.budget.limits
            cap=limits.get('executions')
            if cap is not None and counts['executions']>=cap:return
            eid='e%06d'%(counts['executions']+1)
            prespawn(self.workspace.private/'executions'/eid,log=self.workspace.private/'prespawn-log.jsonl')
        except Exception as exc:
            try:atomic_write(self.workspace.private,'errors/prespawn.json',encode(dict(error='prespawn_failed',**soft_error(exc))))
            except OSError:pass

    def _robot(self):
        """Hold the host's simulator token for exactly this one execution (Remote time-share), or nothing."""
        if self.sim_token is None:return nullcontext()
        from .sim_timeshare import write_state
        from .dev_loop import process_identity
        private=self.workspace.private;owner=process_identity()
        ledger=getattr(self.budget,'ledger',None);waiting_active=False
        def waiting(ahead):
            nonlocal waiting_active
            if ledger and not waiting_active:ledger.sim_wait_begin();waiting_active=True
            write_state(private,dict(state='waiting',ahead=ahead,reason=self.sim_token.wait_reason,slots=self.sim_token.slots,since=time.time(),owner=owner))
        def granted(waited):
            nonlocal waiting_active
            if ledger and waiting_active:ledger.sim_wait_end();waiting_active=False
            write_state(private,dict(state='executing',slot=self.sim_token.slot,slots=self.sim_token.slots,since=time.time(),waited_seconds=round(waited,1),owner=owner))
        @contextmanager
        def hold():
            try:
                with self.sim_token.hold(cancelled=self.closing.is_set,on_wait=waiting,on_granted=granted) as grant:yield grant
            finally:
                if ledger and waiting_active:ledger.sim_wait_end()
                write_state(private,None)
        return hold()

    def _bounded(self, collaborator, method, *args, timeout, quarantine=True):
        deadline = min(self.budget.deadline, time.monotonic() + timeout)
        done = threading.Event(); result = []
        def invoke():
            try: result.append((True, method(*args, deadline=deadline)))
            except BaseException as exc: result.append((False, exc))
            finally: done.set()
        threading.Thread(target=invoke, daemon=True).start()
        while not done.wait(min(.05, max(0, deadline-time.monotonic()))):
            if self.closing.is_set() or time.monotonic() >= deadline: break
        if not done.is_set():
            if quarantine:self.quarantined = True
            # Never wait indefinitely for cancellation, nor reuse this simulator.
            threading.Thread(target=collaborator.cancel, daemon=True).start()
            raise TimeoutError('collaborator_timeout after %.1f s' % timeout)
        ok, value = result[0]
        if not ok: raise value
        return value

    def _step(self, rid, name, fn, *args, **kwargs):
        """Run one per-version step; a failure is recorded privately and skipped."""
        try:return fn(*args, **kwargs)
        except BrokerInvariant:raise
        except Exception as exc:
            row=dict(request_id=rid, step=name, **soft_error(exc))
            self.step_errors.append(row)
            try:atomic_write(self.workspace.private,'step-errors/%s-%s.json'%(rid,name),encode(row))
            except OSError:pass
            return None

    @staticmethod
    def _stopped(collaborator, wait=30.):
        """After a timeout, confirm the collaborator's simulator has stopped."""
        done=threading.Event()
        def stop():
            try:collaborator.cancel()
            finally:done.set()
        threading.Thread(target=stop,daemon=True).start()
        if not done.wait(wait):return False
        check=getattr(collaborator,'stopped',None)
        return check() if callable(check) else True

    def _history(self, kind, row):
        self.histories[kind].append(row)
        self.workspace.publish('history/' + kind + '.jsonl',
            b''.join(canonical(r) + b'\n' for r in self.histories[kind]))
        self._regenerate_history()

    def _regenerate_history(self):
        from .dev_version_history import bounded
        for row in self.histories['versions']:
            path=self.workspace.canonical/'versions'/row['version_id']/'help.json'
            if path.is_file():row['help']=json.loads(path.read_bytes())
        for kind,rows in self.histories.items():
            self.workspace.publish('history/'+kind+'.jsonl',b''.join(canonical(r)+b'\n' for r in rows))
        entries=[dict(version_id=r['version_id'],execution_id=r.get('execution_id'),
                      outcome=r.get('outcome'),eval=r.get('eval'),help=r.get('help'),
                      source_sha256=r.get('source_sha256'),source_bytes=r.get('source_bytes')) for r in self.histories['versions']]
        self.workspace.publish('history/version_history.json',bounded(entries))

    def _execution(self, eid, source, result, *, base=None, history=True, scene=False, scene_number=None):
        base = base or 'executions/' + eid + '/'
        if scene:
            from .dev_agent_cross_seed import strip_seed
        def visible(value):
            value = feedback(value)
            if scene:
                value = strip_seed(value)
            return value
        artifacts = {}
        from openarm365_dev_v2.perception_boundary import public_state, public_observation as vision_observation, public_sdk_events
        public = dict((
            ('policy.py', visible(source.decode()).encode()),
            ('stdout.txt', visible(result.get('stdout', '')).encode()),
            ('stderr.txt', visible(result.get('stderr', '')).encode()),
            ('trace.json', visible(public_sdk_events(result.get('trace', [])))),
            ('state_log.json', visible([public_state(r) for r in result.get('state_log', [])])),
            ('diagnostics/planner.json', visible([project_planner_result(d) for d in result.get('diagnostics', [])]))))
        # Failed launches can have no camera snapshot. Preserve that absence as
        # missing evidence; a supplied snapshot must still pass the strict gate.
        # Cross-seed scenes (main 11-22) also strip the seed from the checked snapshot.
        for label in ('initial', 'final'):
            key = label + '_observation'
            if key in result:
                raw = result[key]
                # 11-24: a try that failed early (e.g. planner warmup 503) has no observation file, read back as {},
                # or one without perception; KeyError 'perception' then lost the try's records and replay. Absent
                # evidence stays absent; a supplied perception record still passes the strict gate.
                if not raw:continue
                if isinstance(raw, dict) and 'perception' not in raw and raw.get('embodiment') != 'franka':
                    from openarm365_dev_v2.perception_boundary import robot_values
                    observation = dict(robot=robot_values(raw.get('robot', {})))
                else:
                    observation = vision_observation(raw)
                public[key + '.json'] = strip_seed(observation) if scene else observation
            elif result.get('status') != 'execution_error':
                raise ValueError('public camera observation unavailable')
        for name, value in public.items():
            artifacts[name] = self.workspace.publish(base + name, value)
        frames=[];export_deadline=self.budget.deadline
        frame_views = ('overview', 'side', 'top', 'left_wrist') if (getattr(self.workspace, 'fixture_config', None) or {}).get('embodiment') == 'franka' else ('overview', 'left_wrist', 'right_wrist')
        for row in result.get('frames',[]):
            if self.closing.is_set():raise RuntimeError('run_stopped_during_export')
            if time.monotonic()>=export_deadline:raise TimeoutError('recording_export_timeout')
            if row.get('view') not in frame_views: continue
            data=row['data'];entry={k:v for k,v in row.items() if k!='data'}
            entry['sha256']=hashlib.sha256(data).hexdigest()
            self.workspace.publish(base+entry['filename'],data);frames.append(entry)
        artifacts['frames.json']=self.workspace.publish(base+'frames.json',frames)
        outcome = public_outcome(result.get('status'), result.get('trace', []), error=result.get('error'))
        from openarm365_dev_v2.scene_instruction import public_instruction
        outcome.update(public_instruction(result))
        if result.get('limit_exceeded'):
            outcome.update(limit_exceeded=list(result['limit_exceeded']),
                           reason='exceeded the '+' and '.join(LIMIT_NAMES.get(n,(n,))[0] for n in result['limit_exceeded'])+' limit')
        if scene:outcome = strip_seed(outcome)
        if scene_number is not None:outcome['scene']=scene_number
        artifacts['result.json'] = self.workspace.publish(base + 'result.json', outcome)
        # Try speed-up item 3: a few-KB first read built from the screened values above.
        from .dev_agent_exec_summary import build as build_summary
        sizes = {name: len(value if isinstance(value, bytes) else encode(value)) for name, value in public.items()}
        sizes.update({'frames.json': len(encode(frames)), 'result.json': len(encode(outcome))})
        artifacts['summary.json'] = self.workspace.publish(base + 'summary.json', build_summary(
            eid, outcome=outcome, trace=public['trace.json'], stdout=public['stdout.txt'].decode(),
            stderr=public['stderr.txt'].decode(), initial_observation=public.get('initial_observation.json'),
            final_observation=public.get('final_observation.json'), files=sizes,
            full_failure=self.agent_policy_version=='agent-policy-v2'))
        if history:self._history('executions', dict(execution_id=eid, outcome=outcome, artifacts=artifacts))
        return dict(outcome=outcome, artifacts=artifacts)

    def _dispatch(self, rid, source, invalid):
        from .dev_agent_memory import MemoryRevoked
        record = self.records[rid]; response = record['response']; request = record['request']
        op, payload = request['op'], request['payload']
        memory_revoked=False;parked=False;deferred=record.get('deferred_eval')
        try:
            with self.lock:
                if deferred:self.budget.ledger.resume_request('request:'+rid)
                elif hasattr(self.budget,'claim'):self.budget.claim(rid)
                response['status'] = 'running'; self._publish(response)
            if op in PROBES:
                number=payload.get('scene',1)
                selected_prober=self._scene_prober(number)
                probe_payload={k:v for k,v in payload.items() if k!='scene'}
                cold = getattr(selected_prober, 'cold', False)
                # A cold owner may first wait for the GPU-memory floor and retry a warmup OOM (sim_timeshare, 11-24).
                timeout = self.timeouts[op] + ((self.timeouts['probe_startup']*(1+getattr(selected_prober,'start_retries',0))
                                                + getattr(selected_prober,'vram_wait_seconds',0)
                                                + getattr(selected_prober,'planner_wait_seconds',0)
                                                + getattr(selected_prober,'start_retries',0)*getattr(selected_prober,'oom_retry_pause',0)) if cold else 0)
                images=None
                try:
                    value = self._bounded(selected_prober, selected_prober.probe, op, probe_payload, timeout=timeout, quarantine=False)
                    self.owner_start_failures = 0
                    if op=='observe' and getattr(selected_prober,'vision',False):
                        from .dev_agent_vision import publish_probe_images
                        images=publish_probe_images(self.workspace,response['probe_id'],value)
                    from openarm365_dev_v2.perception_boundary import public_probe_reply
                    value = public_probe_reply(op, value)
                    if images is not None:value.update(images)
                except Exception as exc:
                    # Read-only probes never touch the execution scene: report a charged
                    # probe error and restart the owner. Quarantine only if the owner
                    # cannot be started again after one restart.
                    try:selected_prober.cancel()
                    except Exception:pass
                    if getattr(selected_prober, 'start_failed', False) or (cold and isinstance(exc, TimeoutError)):self.owner_start_failures += 1
                    detail = type(exc).__name__ + ': ' + str(exc)
                    atomic_write(self.workspace.private,'errors/'+rid+'.json',encode(dict(op=op,error='probe_error',detail=detail,cold=cold)))
                    if self.owner_start_failures >= 2:
                        self.failure = dict(request_id=rid, op=op, error='probe_owner_unrecoverable', detail=detail)
                        raise BrokerInvariant('probe_owner_unrecoverable')
                    value = dict(probe_error=dict(error_class=type(exc).__name__, message=redact_text(str(exc))[:500]),
                                 owner_restarted=True, state_basis='reset_scene', physics_steps=0)
                    if images is not None:value.update(images)
                if self.agent_policy_version=='agent-policy-v2':
                    value=dict(value,**self._metadata(response))
                if self.cross_seed and self.cross_seed.v3:value=dict(value,scene=number)
                artifact = self.workspace.publish('probes/' + response['probe_id'] + '.json', value)
                self._history('probes', dict(probe_id=response['probe_id'], artifact=artifact))
            elif op in ('submit', 'run'):
                # Every per-version step answers this request; none ends the run.
                # Only BrokerInvariant (and ledger invariants raised by on_version)
                # may reach the boundary below for a moving request.
                step = lambda name, fn, *a, **kw: self._step(rid, name, fn, *a, **kw)
                value = dict(outcome=dict(status='invalid_submission',error=record.get('validation_error')))
                if deferred:
                    value=deferred['value']
                    for name,value_state in deferred['executor_state'].items():setattr(self.executor,name,value_state)
                    if hasattr(self.helper,'capture'):step('help_capture',self.helper.capture,self.executor)
                elif not invalid:
                    self.prober.close()
                    if self.cross_seed and self.cross_seed.v3:
                        for scene_prober in self.scene_probers.values():scene_prober.close()
                    run_scenes=payload.get('scene',[1]) if op=='run' else [1]
                    first_scene=run_scenes[0]
                    active_executor=(self.executor if first_scene==1 else self.scene_executor_factory(
                        self.cross_seed.slots()['slots'][str(first_scene)]['seed']))
                    eid = response['execution_id']
                    directory = self.workspace.private / 'executions' / eid
                    if first_scene!=1 and getattr(self.executor,'config',{}).get('embodiment')=='franka':
                        # Franka can pre-start scene 1 in a three-scene run. A practice
                        # request for another scene needs its own fresh worker/folder.
                        self.executor.discard_prespawn('scene_mismatch')
                        self.executor.clear_stale_prespawn(directory)
                    # A pre-started worker (try speed-up 2) already created exactly this folder.
                    claim=getattr(active_executor,'claim_prespawn',None) if first_scene==1 else None
                    claimed=bool(claim and claim(directory))
                    if not claimed and first_scene==1 and hasattr(active_executor,'clear_stale_prespawn'):active_executor.clear_stale_prespawn(directory)
                    directory.mkdir(parents=True,exist_ok=claimed)
                    errored = None;not_dispatched=False;stopped_after_timeout=None
                    try:
                        if self.memory:self.memory.recheck()
                        if hasattr(active_executor, 'bind_execution') and hasattr(self.budget, 'ledger'):
                            active_executor.bind_execution(self.budget.ledger.cell,
                                int(response['version_id'][1:]) if op == 'submit' else None, eid)
                        with self._robot() as robot:
                            if op=='submit' and self.on_scenes_start is not None:
                                # Item 12: scene 1 has its simulator; scenes 2 and 3 may start now on free slots.
                                try:self.on_scenes_start(response)
                                except Exception:__import__('traceback').print_exc()
                            try:
                                side=self.budget.ledger if op=='submit' and self.cross_seed and self.cross_seed.v3 and hasattr(self.budget,'ledger') else None
                                if side:side.side_begin()
                                try:result = self._bounded(active_executor, active_executor.execute, source, directory,
                                                           timeout=self.timeouts[op], quarantine=False)
                                finally:
                                    if side:side.side_end()
                            except TimeoutError:
                                # The robot is handed on only once this simulator is known to have stopped.
                                stopped_after_timeout=self._stopped(active_executor)
                                if not stopped_after_timeout and robot is not None:robot.keep()
                                raise
                    except SimWaitCancelled:
                        # Stopped while waiting in line: nothing ran, nothing moved.
                        not_dispatched=True;response['execution_dispatched']=False
                        result=dict(status='not_executed',error='stopped_waiting_for_robot',trace=[],stdout='',
                                    stderr='The run was stopped while it waited for the robot; this code was not executed.\n')
                    except PlannerSlotsBusy as exc:
                        # 11-24: every planner slot on the host stayed busy; nothing ran and the run goes on.
                        not_dispatched=True;response['execution_dispatched']=False
                        result=dict(status='not_executed',error='planner_slots_busy',trace=[],stdout='',
                                    stderr=str(exc)+'\nThis code was not executed; submit it again.\n')
                    except MemoryRevoked:
                        memory_revoked=True;not_dispatched=True
                        response['execution_dispatched']=False
                        result=dict(status='memory_revoked',error='memory_revoked',trace=[],
                                    stdout='',stderr='',memory_revoked=True)
                    except Exception as exc:
                        if isinstance(exc, TimeoutError) and not (stopped_after_timeout if stopped_after_timeout is not None else self._stopped(active_executor)):
                            raise BrokerInvariant('execution_not_stopped_after_timeout') from exc
                        # Each execution owns a fresh simulator (stopped above on timeout);
                        # its failure is that execution's result, not an unknown run state.
                        errored = soft_error(exc)
                        atomic_write(self.workspace.private,'errors/'+rid+'.json',encode(dict(op=op,error='execution_error',**errored)))
                        result = dict(status='execution_error', error=errored['error_class'], stdout='',
                                      stderr='execution_error: '+errored['error_class']+': '+errored['message']+'\n', trace=[])
                    if self.memory and not not_dispatched:
                        try:self.memory.recheck()
                        except MemoryRevoked:
                            memory_revoked=True
                            result['memory_revoked']=True
                    if hasattr(self.budget,'ledger'):
                        usage=(dict(sdk_calls=0,control_steps=0,wall_seconds=0) if not_dispatched else
                               getattr(active_executor,'execution_usage',None) if errored is None else None)
                        overshoot=self.budget.ledger.record_execution('request:'+rid,usage)
                        # 12-01: over a per-execution cap = this execution failed; the run goes on.
                        if overshoot and not not_dispatched and errored is None:result=limit_exceeded(result,overshoot)
                    value = step('execution_artifacts', self._execution, eid, source, result,
                                 scene=first_scene!=1,scene_number=first_scene if op=='run' and self.cross_seed and self.cross_seed.v3 else None)
                    if (self.agent_policy_version=='agent-policy-v2' or self.cross_seed and self.cross_seed.v3) and value is not None:
                        metadata=self._metadata(response,dispatched=not not_dispatched)
                        if op=='run' and self.cross_seed and self.cross_seed.v3:metadata['scene']=first_scene
                        metadata['artifacts']=value['artifacts']
                        self.workspace.publish('executions/'+eid+'/execution.json',metadata)
                        if not not_dispatched and hasattr(self.helper,'register_execution'):self.helper.register_execution(metadata)
                    if value is None:
                        value = dict(outcome=public_outcome('failed', [], error='artifacts_unavailable'), artifacts={})
                    if errored:value['execution_error']=errored
                    elif not not_dispatched and hasattr(self.helper,'capture') and first_scene==1:step('help_capture', self.helper.capture, active_executor)
                    # The trusted completion read; its failure only means "not completed".
                    if self.on_execution and errored is None:step('completion_read', self.on_execution, response, directory, result)
                    if op=='run' and len(run_scenes)>1:
                        value['scenes']=[dict(scene=first_scene,execution_id=eid,outcome=value.get('outcome'))]
                        for number,extra_eid in zip(run_scenes[1:],response['execution_ids'][1:]):
                            try:
                                extra_executor=self.executor if number==1 else self.scene_executor_factory(
                                    self.cross_seed.slots()['slots'][str(number)]['seed'])
                                extra_dir=self.workspace.private/'executions'/extra_eid
                                extra_dir.mkdir(parents=True,exist_ok=True)
                                try:
                                    with self._robot():extra_result=self._bounded(extra_executor,extra_executor.execute,source,extra_dir,
                                                                                  timeout=self.timeouts['run'],quarantine=False)
                                except Exception as exc:
                                    if isinstance(exc,TimeoutError) and not self._stopped(extra_executor):
                                        raise BrokerInvariant('execution_not_stopped_after_timeout') from exc
                                    extra_result=dict(status='execution_error',error=type(exc).__name__,trace=[],stdout='',
                                                      stderr='execution_error: '+type(exc).__name__+': '+str(exc)+'\n')
                                extra_value=self._execution(extra_eid,source,extra_result,scene=number!=1,scene_number=number)
                                if extra_value is None or not extra_value.get('artifacts'):
                                    extra_value=dict(outcome=public_outcome('failed', [], error='artifacts_unavailable'),artifacts={})
                                else:
                                    extra_meta=dict(self._metadata(response,dispatched=True),execution_id=extra_eid,scene=number)
                                    extra_meta['artifacts']=extra_value['artifacts']
                                    self.workspace.publish('executions/'+extra_eid+'/execution.json',extra_meta)
                                    if hasattr(self.helper,'register_execution'):self.helper.register_execution(extra_meta)
                                value['scenes'].append(dict(scene=number,execution_id=extra_eid,outcome=extra_value['outcome']))
                            except BrokerInvariant:
                                raise
                            except Exception as exc:
                                value['scenes'].append(dict(scene=number,execution_id=extra_eid,error=type(exc).__name__+': '+str(exc)))
                    if self.on_cut and op=='submit':step('cut_post_exec', self.on_cut, 'post-exec', response)
                elif self.on_cut and op=='submit':step('cut_post_exec', self.on_cut, 'post-exec', response)
                if op == 'submit':
                    vid = response['version_id']; base = 'versions/' + vid + '/'
                    def publish_version():
                        self.workspace.publish(base + 'policy.py', feedback(source.decode('utf-8', errors='replace')).encode())
                        self.workspace.publish(base + 'submission.json', dict(version_id=vid,
                            execution_id=response.get('execution_id'), source_sha256=record['source_sha256'],
                            summary=record['request']['payload'].get('summary', '').strip()))
                        self.workspace.publish(base+'bundle.py',feedback(source.decode('utf-8',errors='replace')).encode())
                        self.workspace.publish(base+'bundle-map.json',record.get('bundle_map',{}))
                        for path in sorted((self.workspace.private/'sources'/rid).glob('*.py')):
                            self.workspace.publish(base+'sources/'+path.name,feedback(path.read_text()).encode())
                    step('version_files', publish_version)
                    value.update(version_id=vid,execution_id=response.get('execution_id'))
                    if self.agent_policy_version=='agent-policy-v2':
                        value.update(sequence=response['sequence'],source_sha256=record['source_sha256'],
                                     execution_dispatched=response.get('execution_dispatched',not invalid))
                    from .dev_agent_eval import not_evaluated
                    if invalid or memory_revoked:
                        verdict=dict(status='memory_revoked' if memory_revoked else 'not_run_invalid_submission',passed=None)
                    elif never_ran(result, not_dispatched):
                        verdict=not_evaluated(vid)  # 11-24: no Eval call or Eval budget for a try that never started
                    else:
                        if not self.before_step('eval'):
                            state={name:getattr(self.executor,name,None) for name in ('result','episode','native_result_ref','recording','execution_usage')}
                            if state['episode'] is not None:state['episode']=str(state['episode'])
                            record['deferred_eval']=dict(value=value,executor_state=state)
                            response.update(status='paused',error='disk_low')
                            self.stop_reason='operator_paused';parked=True
                            return
                        ledger=getattr(self.budget,'ledger',None);eval_id='eval:'+rid
                        if ledger:
                            ledger.reserve(eval_id,'eval',{'eval_runs':1});ledger.claim(eval_id)
                        try:
                            verdict = self._bounded(self.evaluator, self.evaluator.evaluate, value,
                                                    timeout=self.timeouts['evaluate'],quarantine=False)
                        except BaseException as exc:
                            verdict=unavailable(vid,'timeout' if isinstance(exc,TimeoutError) else type(exc).__name__)
                        if not isinstance(verdict, dict):verdict=unavailable(vid,'invalid_verdict')
                        if ledger:ledger.settle(eval_id,verdict,usage=getattr(self.evaluator,'usage',None))
                    from .dev_agent_eval import evidence_paths
                    value['eval'] = evidence_paths(self.workspace,feedback(verdict),
                        'executions/'+response.get('execution_id','missing')+'/',1 if self.cross_seed else None)
                    step('eval_file', self.workspace.publish, base + 'eval.json', value['eval'])
                    if self.on_cut:step('cut_post_feedback', self.on_cut, 'post-feedback', response)
                    value['help'] = dict(status='not_requested')
                    step('help_file', self.workspace.publish, base + 'help.json', value['help'])
                    step('version_history', self._history, 'versions', dict(value,source_sha256=record['source_sha256'],source_bytes=len(source)))
                    # Record Eval and completion before requesting any new help.
                    # A completed run terminates here, even when Eval disagrees.
                    # on_version writes the ledger version row: a ledger invariant.
                    if self.on_version:
                        try:self.on_version(response,value)
                        except Exception as exc:raise BrokerInvariant('ledger_version_record: '+type(exc).__name__+': '+str(exc)) from exc
                    if self.stop_reason not in ('run_complete','run_error'):
                        try:
                            value['help'] = (self._bounded(self.helper,self.helper.boundary,value,timeout=self.timeouts['ask_help'],quarantine=False)
                                if hasattr(self.helper,'boundary') else dict(status='policy_denied'))
                        except Exception as exc:
                            value['help'] = dict(status='help_error',**soft_error(exc))
                        if not isinstance(value['help'], dict):value['help']=dict(status='help_error',error_class='TypeError',message='invalid help value')
                        if value['help'].get('decision',{}).get('action')=='stop' and not getattr(self,'paper_stops',False):self.stop_reason='help_policy_stop'
                        step('help_file', self.workspace.publish, base + 'help.json', value['help'])
            else:
                value = self._bounded(self.helper, self.helper.ask, payload, timeout=self.timeouts['ask_help'], quarantine=False)
                if value.get('version_id'):
                    for row in self.histories['versions']:
                        if row['version_id']==value['version_id']:row['help']=value
            if memory_revoked:
                value.update(ok=False,rejected=True,reason='memory_revoked')
                response['error']='memory_revoked'
            response.update(status='needs_review' if self.quarantined else 'rejected' if memory_revoked else 'completed', result=value)
            record.pop('deferred_eval',None)
            if response.get('error')=='disk_low':response.pop('error')
            if self.quarantined:response['error']=(self.failure or {}).get('error') or 'run_error'
        except BaseException as exc:
            if isinstance(exc, Exception) and not isinstance(exc, BrokerInvariant) and (op in PROBES or op == 'ask_help'):
                # Request boundary for read-only/help requests: any failure at any
                # stage is that request's answer; the run continues.
                kind = 'probe_error' if op in PROBES else 'help_error'
                atomic_write(self.workspace.private,'errors/'+rid+'.json',encode(dict(op=op,error=kind,**soft_error(exc))))
                response.update(status='completed', result=(
                    {kind: soft_error(exc), 'state_basis': 'reset_scene', 'physics_steps': 0} if op in PROBES
                    else dict(status=kind, **soft_error(exc))))
            elif isinstance(exc, TimeoutError):
                self.quarantined = True
                self.failure = dict(request_id=rid, op=op, error='timeout', detail=str(exc))
                atomic_write(self.workspace.private,'errors/'+rid+'.json',encode(dict(self.failure,error_class='TimeoutError')))
                response.update(status='needs_review', error='timeout')
            else:
                self.quarantined = True
                if not (self.failure and self.failure['request_id']==rid):
                    self.failure = dict(request_id=rid, op=op, error='collaborator_failure', detail=type(exc).__name__+': '+str(exc))
                atomic_write(self.workspace.private,'errors/'+rid+'.json',encode(dict(error=str(exc),error_class=type(exc).__name__)))
                response.update(status='needs_review', error='collaborator_failure')
        finally:
            with self.lock:
                try:
                    if parked:
                        self.budget.ledger.park_request('request:'+rid)
                        self._publish(response)
                        return
                    if hasattr(self.budget,'settle'):self.budget.settle(rid,response)
                    self._regenerate_history()
                    self.workspace.regenerate()
                    if self.on_settled:self.on_settled(response)
                    if self.agent_policy_version=='agent-policy-v2' and op in ('run','submit','ask_help'):
                        eid=response.get('execution_id') or (response.get('result') or {}).get('execution_id')
                        if eid and (self.workspace.ws/'executions'/eid/'result.json').is_file():
                            # A diagnosis problem is recorded and skipped: it never fails settlement or quarantines the run.
                            try:
                                from .dev_agent_diagnose import build as build_diagnosis, encode_diagnosis
                                self.workspace.publish('executions/'+eid+'/diagnose.json',encode_diagnosis(build_diagnosis(self.workspace.ws,eid)))
                            except Exception as exc:
                                try:atomic_write(self.workspace.private,'errors/diagnose-'+eid+'.json',encode(dict(error='diagnose_failed',**soft_error(exc))))
                                except OSError:pass
                    self._publish(response)
                    self._prespawn_next()
                except BaseException as exc:
                    self.quarantined=True
                    response.update(status='needs_review',error='settlement_failure')
                    atomic_write(self.workspace.private,'settlement-error.json',encode(dict(error=str(exc))))
                finally:self.active = None

    def poll(self):
        from .dev_agent_workspace import directory
        fd = directory(self.workspace.ws, ('rpc', 'requests'))
        try: names = os.listdir(fd)
        finally: os.close(fd)
        for name in sorted(names):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}\.json', name): continue
            try:
                raw = read_beneath(self.workspace.ws, 'rpc/requests/' + name, REQUEST_LIMIT)
                request = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
                if request.get('request_id') + '.json' != name: continue
                response = self.accept(request)
                inbox = directory(self.workspace.ws, ('rpc','requests'))
                try: os.unlink(name,dir_fd=inbox)
                except FileNotFoundError: pass
                finally: os.close(inbox)
                if response.get('error') == 'request_id_conflict':
                    self.workspace.publish('rpc/responses/' + request['request_id'] + '.json', response)
            except Exception:
                continue

    def serve(self, stop):
        while not stop.wait(.05): self.poll()

    def close(self):
        self.closing.set()
        self.pool.shutdown(wait=True)
        self.prober.close()
        for scene_prober in self.scene_probers.values():scene_prober.close()
        discard=getattr(self.executor,'discard_prespawn',None)
        if discard:
            try:discard('run_closed')
            except Exception as exc:
                try:atomic_write(self.workspace.private,'errors/prespawn-close.json',encode(dict(error='prespawn_discard_failed',**soft_error(exc))))
                except OSError:pass
        self.lease.close()
