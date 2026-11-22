"""A stand-in for the harness: same routes, same signature check, same JSON shapes, no simulator, no model and no disk.

The real gateway and the real page sit in front of it, so everything between a browser and the harness is the real code.
Its clock runs faster than the wall (--speed). It keeps the real host's time-share rules: up to --slots runs open at once,
and --sim-slots simulator tokens (default 4), with --sim-per-run (default 2) per run, FIFO by execution.
More open runs than slots, or too many executing simulators, is recorded as a violation, and the monitor
shows it. Time waiting for the robot is not counted in a run's time. The stall fault makes a run stop progressing, and
after --no-progress-seconds it ends itself with reason no_progress, as the real harness does.

A run that used all its Tries ends as agent_idle: there is no time limit. The kill_holder fault kills the run holding the
robot before it gives it back; the next in line takes the robot over, as the real token drops a dead owner.
Taking a slot twice in a row while another eligible execution had no free slot is a violation too.

GET /sim/state, POST /sim/fault and POST /sim/pace (per-run think seconds or a stall, {experiment_id: {"think": s}})
answer without a signature, on loopback only, for the monitor, for fault tests and for a person's story.
"""
import argparse
import copy
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import random
import re
import threading
import time
from urllib.parse import parse_qs, urlsplit

from remote_gateway.upstream import control_token

TEMPLATES = json.loads((Path(__file__).parent / 'fixtures/templates.json').read_text(encoding='utf-8'))
ROUTE = re.compile(r'/api/dev-v2/experiments/(devexp-[a-f0-9]{24})(?:/(.*))?')
HELP_POLICIES = {'reactive_help', 'agent_initiated_help', 'retry_k_then_ask'}
ENDED = {'completed', 'failed', 'cancelled'}
VIEWS = {None: 'Overview', 'external': 'Overview', 'side': 'Side', 'top': 'Top-down', 'left_wrist': 'Left wrist', 'right_wrist': 'Right wrist'}


def jpeg(text, sequence):
    """A small changing picture, so a stuck stream can be seen."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (480, 270), (30 + sequence * 7 % 120, 60, 90));draw = ImageDraw.Draw(image)
    x = sequence * 11 % 440
    draw.rectangle((x, 180, x + 40, 220), fill=(240, 180, 60))
    draw.text((12, 12), text, fill=(255, 255, 255))
    out = io.BytesIO();image.save(out, 'JPEG', quality=60)
    return out.getvalue()


class Run:
    """One run's life as a list of (phase, seconds), walked by the clock."""
    def __init__(self, experiment_id, key, owner, selection, created_at):
        self.experiment_id, self.key, self.owner, self.selection, self.created_at = experiment_id, key, owner, selection, created_at
        self.state, self.reason = 'planned', None
        self.started_at = None;self.tries = [];self.executing = None;self.wait = None;self.sequence = 0
        self.helped = [];self.phase = 'not started';self.waited = 0.;self.asked_at = None;self.robot_since = None;self.stop_detail = None;self.ended_at = None


class World:
    def __init__(self, *, speed=1.0, secret=b'', tries=3, try_seconds=40, think_seconds=10, seed=1, slots=3, no_progress_seconds=7200, sim_slots=4, sim_per_run=2):
        self.speed, self.secret, self.tries, self.try_seconds, self.think_seconds = speed, secret, tries, try_seconds, think_seconds
        self.slots, self.no_progress_seconds = slots, no_progress_seconds
        if type(sim_slots) is not int or type(sim_per_run) is not int or not 1 <= sim_per_run <= sim_slots <= 16:raise ValueError('invalid_sim_slots')
        self.sim_slots, self.sim_per_run = sim_slots, sim_per_run
        self.lock = threading.RLock();self.runs = {};self.random = random.Random(seed);self.violations = [];self.fault = {};self.calls = 0;self.frames = 0;self.credentials = {}
        self.line = [];self.holders = [];self._local = threading.local();self.peak_executing = 0;self.grants = [];self.peak_open = 0
        # pace: per-run think seconds or a stall, set by a person's story. turns: every Try's ask, grant and give-back time.
        self.pace = {};self.turns = [];self.last_release = None

    # The clock
    def open_runs(self):
        return [run for run in self.runs.values() if run.state == 'running']

    def on_robot(self):
        return [t['run'] for t in self.holders]

    def start(self, run):
        with self.lock:
            others = [r.experiment_id for r in self.open_runs() if r is not run]
            if len(others) >= self.slots:
                self.violations.append(dict(at=time.time(), started=run.experiment_id, while_running=others, rule=f'more than {self.slots} runs open'))
                return False
            run.state, run.started_at, run.phase = 'running', time.time(), 'turn running'
            self.peak_open = max(self.peak_open, len(others) + 1)
            threading.Thread(target=self.live, args=(run,), daemon=True).start()
            return True

    def pause(self, run, seconds):
        """Wait out a phase. False when the run was stopped meanwhile."""
        end = time.time() + seconds / self.speed
        while time.time() < end:
            if run.state != 'running':return False
            time.sleep(.05)
        return run.state == 'running'

    def take_robot(self, run):
        """FIFO by execution; a capped run's waiting tickets do not block other runs."""
        asked = run.asked_at = time.time();ticket = dict(run=run, asked=asked)
        with self.lock:self.line.append(ticket)
        try:
            while True:
                with self.lock:
                    if run.state != 'running':return False
                    for held in self.holders[:]:
                        if held['run'].state != 'running':
                            held['turn'].update(released=time.time(), reclaimed=True);self.holders.remove(held)
                    counts = {}
                    for held in self.holders:
                        eid = held['run'].experiment_id;counts[eid] = counts.get(eid, 0) + 1
                    eligible = [t for t in self.line if counts.get(t['run'].experiment_id, 0) < self.sim_per_run]
                    free = self.sim_slots - len(self.holders)
                    if ticket in eligible and eligible.index(ticket) < free:
                        last = self.last_release
                        if last and last['run'] == run.experiment_id and any(t in self.line and t in eligible for t in last['waiting']):
                            self.violations.append(dict(at=time.time(), started=run.experiment_id, rule='took a slot twice in a row while others waited without a free slot'))
                        slot = next(i for i in range(self.sim_slots) if all(h['slot'] != i for h in self.holders))
                        run.robot_since = time.time();self.grants.append(run.experiment_id)
                        turn = dict(run=run.experiment_id, owner=run.owner, asked=asked, granted=time.time(), released=None, slot=slot)
                        ticket.update(slot=slot, turn=turn);self.holders.append(ticket);self._local.ticket = ticket
                        self.peak_executing = max(self.peak_executing, len(self.holders));self.turns.append(turn)
                        if len(self.holders) > self.sim_slots or counts.get(run.experiment_id, 0) >= self.sim_per_run:
                            self.violations.append(dict(at=time.time(), started=run.experiment_id, rule='simulator capacity exceeded'))
                        return True
                run.phase = 'waiting for robot'
                time.sleep(.02)
        finally:
            with self.lock:
                if ticket in self.line:self.line.remove(ticket)
            run.waited += time.time() - asked;run.asked_at = None

    def give_robot(self, run):
        with self.lock:
            ticket = getattr(self._local, 'ticket', None)
            if ticket in self.holders:
                blocked = self.line[:] if len(self.holders) >= self.sim_slots else []
                self.holders.remove(ticket);ticket['turn']['released'] = time.time()
                self.last_release = dict(run=run.experiment_id, waiting=[t for t in blocked if t['run'] is not run])
            run.robot_since = None

    def robot(self, run):
        """Open run state with slot capacity and eligible starts still ahead."""
        with self.lock:
            held = next((t for t in self.holders if t['run'] is run), None)
            if held:return dict(state='executing', slot=held['slot'], slots=self.sim_slots)
            ticket = next((t for t in self.line if t['run'] is run), None)
            if ticket:
                counts = {}
                for t in self.holders:
                    eid = t['run'].experiment_id;counts[eid] = counts.get(eid, 0) + 1
                eligible = [t for t in self.line if counts.get(t['run'].experiment_id, 0) < self.sim_per_run]
                free = self.sim_slots - len(self.holders)
                ahead = sum(t in eligible for t in self.line[:self.line.index(ticket)])
                reason = 'run_cap' if counts.get(run.experiment_id, 0) >= self.sim_per_run else 'slots_full' if free <= 0 else 'line'
                return dict(state='waiting', ahead=max(0, ahead-free), reason=reason, slots=self.sim_slots)
        return None

    def stall(self, run):
        """The stall fault: no new Try, version or help, so the run ends itself after the no-progress time."""
        run.phase = 'turn running'
        if not self.pause(run, self.no_progress_seconds):return
        with self.lock:
            if run.state == 'running':
                run.state, run.reason, run.phase, run.ended_at = 'failed', 'no_progress', 'stopped', time.time()
                run.stop_detail = 'Stopped automatically: no new execution, version or help request for 2 hours of active time (waits for the robot not counted).'

    def live(self, run):
        help_wanted = run.selection['policies'][0] in HELP_POLICIES and run.selection.get('human_reply_seconds')
        # A resumed run goes on from its next Try (11-22: pause/resume, for the manager check).
        for number in range(len(run.tries) + 1, self.tries + 1):
            eid = 'e%06d' % number
            run.phase = 'turn running'
            if not self.pause(run, self.pace.get(run.experiment_id, {}).get('think', self.think_seconds)):return
            if self.fault.get('stall') in (True, run.owner) or self.pace.get(run.experiment_id, {}).get('stall'):return self.stall(run)
            if not self.take_robot(run):return
            with self.lock:
                # Checked apart from the line above: whatever grants slots, no more than N Tries may execute.
                busy = [r.experiment_id for r in self.runs.values() if r is not run and r.executing]
                if len(busy) >= self.sim_slots:self.violations.append(dict(at=time.time(), started=run.experiment_id, while_running=busy, rule='too many simultaneous Tries'))
                run.phase, run.executing = 'waiting on execution', dict(execution_id=eid, number=number, submitted=False, started_at=time.time())
            ran = self.pause(run, self.try_seconds)
            if self.fault.get('kill_holder') in (True, run.owner) and ran:
                # The worker holding the robot is killed mid-Try: it never gives the robot back.
                with self.lock:run.state, run.reason, run.phase, run.executing, run.ended_at = 'failed', 'worker_lost', 'stopped', None, time.time()
                self.fault = {k: v for k, v in self.fault.items() if k != 'kill_holder'}
                return
            run.executing = None;self.give_robot(run)
            if not ran:return
            run.tries.append(dict(execution_id=eid, number=number, submitted=False, ok=False, kind='hold', why='The gripper closed but did not hold the object'))
            if help_wanted and number == 1:
                if not self.ask(run, eid):return
        with self.lock:
            if run.state == 'running':run.state, run.reason, run.phase, run.ended_at = 'failed', 'agent_idle', 'stopped', time.time()

    def ask(self, run, eid):
        seconds = run.selection['human_reply_seconds'];shown = seconds / self.speed
        run.phase = 'help'
        run.wait = dict(execution_id=eid, question='The gripper did not hold the object. What should I try next?', deadline_at=time.time() + shown, seconds=shown, cell=run.key)
        end = run.wait['deadline_at']
        while time.time() < end and run.wait and run.state == 'running':time.sleep(.05)
        if run.state != 'running':return False
        if run.wait:run.helped.append(dict(execution_id=eid, provider='advisor', at=time.time()));run.wait = None
        return True

    # What the harness answers
    def row(self, run):
        row = copy.deepcopy(TEMPLATES['row'])
        row.update(experiment_id=run.experiment_id, key=run.key, session_id='v2-' + run.key, state=run.state, experiment_state=run.state, reason=run.reason, created_at=run.created_at,
                   policy_id=run.selection['policies'][0], seed=run.selection['seeds'][0], task_id=run.selection['tasks'][0], mode=run.selection['mode'], owner=run.owner)
        if run.state == 'running' and run.wait:row['human_wait'] = copy.deepcopy(run.wait)
        robot = self.robot(run) if run.state == 'running' else None
        if robot:row['robot'] = robot
        return row

    def view(self, run):
        view = copy.deepcopy(TEMPLATES['view']);agent, compat = view['agent'], view['dev_v2_compat']
        ended = run.state in ENDED;planned = run.state == 'planned'
        shown = 'created' if planned else run.state
        view.update(key=run.key, experiment_id=run.experiment_id, state=shown, reason=run.reason, policy_id=run.selection['policies'][0], seed=run.selection['seeds'][0],
                    task_id=run.selection['tasks'][0], mode=run.selection['mode'])
        robot = None if ended else self.robot(run)
        asked = run.asked_at;waiting = run.waited + (time.time() - asked if asked else 0)
        agent.update(phase=run.phase, reason=run.reason, tries=copy.deepcopy(run.tries), executing=None if ended else run.executing, human_wait=None if ended else copy.deepcopy(run.wait),
                     # Active time only: waiting for the robot is not counted, as on the real host. No time limit.
                     wall_seconds=int(max(0, time.time() - run.started_at - waiting)) if run.started_at else 0, wall_limit=None, wall_unlimited=True,
                     sim_wait_seconds=round(waiting), robot=robot, stop_detail=run.stop_detail)
        compat.update(key=run.key, experiment_id=run.experiment_id, state=shown, reason=run.reason, policy_id=view['policy_id'], seed=view['seed'], task_id=view['task_id'], mode=view['mode'])
        if planned:
            compat.update(status='not started', lifecycle=dict(phase='prepared', can_start=True, can_stop=False, start_label='Start run', experiment_id=run.experiment_id,
                                                               scope=[dict(task_id=view['task_id'], seed=view['seed'], state=shown)], scope_count=1, scheduler_active=False))
            compat['run_controls'] = dict(compat['run_controls'], state='created', can_start=True, can_pause=False)
        elif run.state == 'paused':
            # 11-22: as the real host lists a paused run: Resume offered, Stop still allowed.
            compat.update(lifecycle=dict(phase='paused', can_stop=True))
            compat['run_controls'] = dict(compat['run_controls'], state='paused', can_start=False, can_pause=False, can_resume=True, can_keep_running=False, current_step=None)
        elif not ended:
            phase = {'waiting on execution': 'sdk', 'waiting for robot': 'robot_wait', 'help': 'advisor'}.get(run.phase, 'model')
            compat.update(lifecycle=dict(phase=phase, can_stop=True, **({'robot_ahead': (robot or {}).get('ahead')} if phase == 'robot_wait' else {})))
            compat['run_controls'] = dict(compat['run_controls'], state='running', can_start=False, can_pause=True, current_step='on the robot' if run.executing else 'thinking')
        return view

    def experiment(self, run):
        value = copy.deepcopy(TEMPLATES['experiment']);cell = dict(value['cells'][0], key=run.key, experiment_id=run.experiment_id, state=run.state) if value.get('cells') else dict(key=run.key)
        value.update(experiment_id=run.experiment_id, state='created' if run.state == 'planned' else run.state, reason=run.reason, created_at=run.created_at, cancelled=run.state == 'cancelled', cells=[cell])
        return value

    def live_state(self, run, view):
        row = dict(state='waiting_first_frame', monitor_state='waiting_first_frame', age_seconds=None, server_time=time.time(), sequence=None, version=None, episode_id=None, frame_sha256=None,
                   stale_after_s=5, phase='unknown', cell_state=run.state, waiting_since=None)
        if run.state in ENDED:return dict(row, state='terminal_saved', monitor_state='terminal_saved')
        executing = run.executing  # The run's own thread clears this at any moment.
        if not executing:return row
        sequence = int((time.time() - executing['started_at']) * 4)
        if self.fault.get('frames_stalled'):sequence = 0
        raw = self.frame(run, view, sequence, executing)
        return dict(row, state='live', monitor_state='live', age_seconds=.1, sequence=sequence, version=executing['number'], episode_id=executing['execution_id'], frame_sha256=hashlib.sha256(raw).hexdigest())

    def frame(self, run, view, sequence, executing):
        return jpeg(f'{run.experiment_id[-6:]} {VIEWS.get(view, view)} try {executing["number"]} #{sequence}', sequence)

    def summary(self):
        with self.lock:
            return dict(tries=self.tries, on_robot=[r.experiment_id for r in self.on_robot()], open=[r.experiment_id for r in self.open_runs()], robot_line=[t['run'].experiment_id for t in self.line], slots=self.slots, sim_slots=self.sim_slots, sim_per_run=self.sim_per_run, peak_executing=self.peak_executing, peak_open=self.peak_open,
                        grants=self.grants[-50:], turns=self.turns[-200:], violations=self.violations[-20:], calls=self.calls, frames=self.frames, fault=self.fault,
                        runs={r.experiment_id: dict(state=r.state, reason=r.reason, owner=r.owner, phase=r.phase, tries=len(r.tries), helped=r.helped, waiting=bool(r.wait), dev_model=r.selection.get('dev_model'),
                                            waited_seconds=round(r.waited, 2), stop_detail=r.stop_detail, started_at=r.started_at, ended_at=r.ended_at,
                                                                     quota_stop_percent=r.selection.get('quota_stop_percent'), eval_provider=r.selection['agent_provider']['roles']['eval']['provider'],
                                                                     advisor_provider=r.selection['agent_provider']['roles']['advisor']['provider'], dev_reasoning_effort=r.selection.get('dev_reasoning_effort')) for r in self.runs.values()})


class Handler(BaseHTTPRequestHandler):
    server_version = 'fake-harness'
    def log_message(self, *args):pass

    @property
    def world(self):return self.server.world

    def answer(self, value, status=200, kind='application/json', headers=None):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status);self.send_header('Content-Type', kind);self.send_header('Content-Length', str(len(raw)))
        for name, text in (headers or {}).items():self.send_header(name, text)
        self.end_headers();self.wfile.write(raw)

    def signed(self, body):
        owner, auth = self.headers.get('X-Attention-Owner'), self.headers.get('X-Attention-Gateway-Auth', '')
        match = re.fullmatch(r'v1\.(\d+)\.([a-f0-9]{64})', auth)
        if not owner or not match or abs(time.time() - int(match[1])) > 30:return False
        expected = hmac.new(self.world.secret, '\n'.join((owner, match[1], self.command, self.path, hashlib.sha256(body).hexdigest())).encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, match[2]) and self.headers.get('X-Attention-Token') == control_token(self.world.secret)

    def serve(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0) or 0));world = self.world
        parts = urlsplit(self.path);path = parts.path
        if path == '/sim/state':return self.answer(world.summary())
        if path == '/sim/pace' and self.command == 'POST':
            with world.lock:
                for experiment_id, pace in json.loads(body or b'{}').items():world.pace.setdefault(experiment_id, {}).update(pace)
            return self.answer(world.pace)
        if path == '/sim/fault' and self.command == 'POST':
            world.fault = json.loads(body or b'{}')
            return self.answer(world.fault)
        if not self.signed(body):return self.answer(dict(error='unsigned'), 401)
        world.calls += 1
        delay = world.fault.get('slow_ms')
        if delay:time.sleep(delay / 1000)
        if world.fault.get('down'):return self.answer(dict(error='harness is down'), 503)
        owner = self.headers['X-Attention-Owner']
        if path == '/api/run-options':return self.answer(TEMPLATES['options'])
        if path == '/api/runs':
            with world.lock:return self.answer(dict(runs=[], launches=[], sim=dict(slots=world.sim_slots,per_run=world.sim_per_run), dev_sessions=[world.row(r) for r in world.runs.values()]))
        if path == '/api/home/status':return self.answer(dict(running=[], today=dict(runs=0, solved=0, attempts=0), scenes=[], recent=[], readiness=dict(glm=dict(state='ready'), qwen=dict(state='ready'))))
        if path == '/api/provider/credentials':return self.answer([])
        if path == '/api/provider/presets':return self.answer([])
        if path == '/api/dev-v2/experiments' and self.command == 'POST':return self.create(owner, json.loads(body))
        match = ROUTE.fullmatch(path)
        if match:return self.run_route(owner, match[1], match[2] or '', parse_qs(parts.query), body)
        self.answer(dict(error='not found'), 404)
    do_GET = do_POST = do_PUT = do_DELETE = serve

    def create(self, owner, value):
        world = self.world;selection = value['selection']
        with world.lock:
            identity = hashlib.sha256(f'{selection["request_key"]}'.encode()).hexdigest()
            experiment_id = 'devexp-' + identity[:24]
            run = world.runs.setdefault(experiment_id, Run(experiment_id, identity, owner, selection, time.time()))
        # The real answer lists its fields in order, so the run's id comes after several hundred characters of hashes.
        self.answer(dict(cancelled=False, created_at=run.created_at, dev_sdk_description='base enabled', dev_sdk_metadata_sha256=identity * 2, dev_sdk_prompt_sha256=identity * 2,
                         experiment_id=run.experiment_id, cells=[dict(key=run.key)], worker_started=False))

    def run_route(self, owner, experiment_id, suffix, query, body):
        world = self.world;run = world.runs.get(experiment_id)
        if run is None:return self.answer(dict(error='not found'), 404)
        if self.command == 'POST':return self.command_route(owner, run, suffix, body)
        if not suffix:return self.answer(world.experiment(run))
        if suffix == 'report':return self.answer(dict(experiment_id=experiment_id, state=run.state))
        if suffix == 'export.json':return self.answer(dict(experiment_id=experiment_id))
        tail = suffix.split('/', 2)[-1]
        view = query.get('view', [None])[0]
        if tail == 'view':return self.answer(world.view(run))
        if tail == 'live':return self.answer(world.live_state(run, view))
        if tail == 'live/frame':
            state = world.live_state(run, view)
            if state['sequence'] is None:return self.answer(dict(state, error='No published frame', code='no_frame'), 404)
            raw = world.frame(run, view, state['sequence'], dict(number=state['version']));world.frames += 1
            return self.answer(raw, 200, 'image/jpeg', {'X-Frame-Sequence': str(state['sequence']), 'X-Preview-State': 'live', 'X-Episode-Id': state['episode_id'], 'X-Frame-Version': str(state['version']),
                                                        'X-Frame-Sha256': state['frame_sha256'], 'X-Frame-Age': '0.1'})
        return self.answer(dict(error='not found'), 404)

    def command_route(self, owner, run, suffix, body):
        world = self.world
        if run.owner != owner:return self.answer(dict(error='not owner'), 403)  # The gateway must stop this first.
        if suffix == 'run':
            if world.fault.get('start_fails') in (True, owner):return self.answer(dict(error='cannot start at /home/someone/x: simulated start failure'), 500)
            # 11-22: a paused run resumes here too: start() opens it again (or it stays paused when no slot is free).
            if not world.start(run):return self.answer(dict(error=f'All {world.slots} run slots are in use; this run keeps its place'), 409)
            return self.answer(dict(worker_started=True))
        if suffix == 'cancel':
            with world.lock:
                if run.state in ('running', 'planned', 'paused'):run.state, run.reason, run.phase, run.executing, run.wait, run.ended_at = 'cancelled', 'operator_cancel', 'stopped', None, None, time.time()
            return self.answer(dict(ok=True))
        if suffix == 'pause':
            # 11-22: the worker stops at once (the real one finishes its step first); its Try in progress gives the robot back.
            with world.lock:
                if run.state != 'running':return self.answer(dict(error='This run is not running.'), 409)
                run.state, run.phase, run.wait = 'paused', 'paused', None
            return self.answer(dict(ok=True, state='paused'))
        if suffix == 'help-reply':
            value = json.loads(body)
            with world.lock:
                if not run.wait or value.get('execution_id') != run.wait['execution_id']:return self.answer(dict(error='This request is no longer waiting for a reply.'), 409)
                run.helped.append(dict(execution_id=run.wait['execution_id'], provider='skip' if value.get('skip') else 'human', content=value.get('content'), at=time.time()))
                run.wait = None
            return self.answer(dict(status='received', kind='skip' if value.get('skip') else 'reply'))
        return self.answer(dict(error='not found'), 404)


def create_server(port, world):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler);server.daemon_threads = True;server.world = world
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--secret-file', type=Path, required=True)
    parser.add_argument('--speed', type=float, default=4)
    parser.add_argument('--tries', type=int, default=3)
    parser.add_argument('--try-seconds', type=float, default=40)
    parser.add_argument('--think-seconds', type=float, default=10)
    parser.add_argument('--sim-slots', type=int, default=4)
    parser.add_argument('--sim-per-run', type=int, default=2)
    parser.add_argument('--slots', type=int, default=3)
    parser.add_argument('--no-progress-seconds', type=float, default=7200)
    args = parser.parse_args()
    world = World(speed=args.speed, secret=args.secret_file.read_bytes(), tries=args.tries, try_seconds=args.try_seconds, think_seconds=args.think_seconds,
                  slots=args.slots, sim_slots=args.sim_slots, sim_per_run=args.sim_per_run, no_progress_seconds=args.no_progress_seconds)
    create_server(args.port, world).serve_forever()


if __name__ == '__main__':
    main()
