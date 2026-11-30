"""Private pipe-owned native Franka process; policy code never enters it."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import sys
import threading
import time
import traceback
import uuid


def held_base_motion_enabled(config):
    from ..dev_capability_switches import enabled
    return enabled(config, 'held_base_motion')


def native_evaluation(env, config=None):
    return dict(evaluated=True, native_success=bool(env._check_success()))


def load_scene(config):
    """Resolve a frozen scene reference before creating any simulator resources."""
    if 'scene_ref' not in config:
        return config['scene']
    ref = config['scene_ref']
    if not isinstance(ref, dict) or set(ref) != {'uri', 'sha256'}:
        raise ValueError('Invalid Franka scene_ref')
    raw = Path(ref['uri']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('Franka scene_ref sha256 mismatch')
    record = json.loads(raw)
    if not isinstance(record, dict):
        raise ValueError('Franka scene record must be a mapping')
    return record


def recording_context(evidence, config):
    from .environment import CAMERAS
    context = dict(run_id=config.get('run_id', 'run:franka-robot'),
                   attempt_id=config.get('attempt_id', 'attempt:robot:0'),
                   camera_name=CAMERAS[2], started_monotonic=time.monotonic(), frame_stride=4)
    path = Path(evidence) / 'recording_context.json'
    if path.is_file():
        context.update(json.loads(path.read_bytes()))
    if context['camera_name'] not in CAMERAS:
        raise ValueError('Unknown PandaOmron recording camera')
    if type(context['frame_stride']) is not int or not 1 <= context['frame_stride'] <= 8:
        raise ValueError('recording frame_stride must be an integer 1..8')
    return context


def recording_capture(env, evidence, context, episode):
    """Native display recording and full reset/recorded scene state, never policy input."""
    import numpy as np
    from benchmarks.attention_harness.robocasa365.human_camera import capture_human_view
    from benchmarks.attention_harness.robocasa365.recording import StepRecorder
    from openarm365_dev_v2.extra_views import publish_recorded_frame, LIVE_KEEP
    from .extra_views import ExtraViews

    evidence = Path(evidence)
    # The model env.sim runs (the scene record's, environment.create_env), not env.model's pre-replay template.
    (evidence / 'scene.xml').write_text(getattr(env, 'scene_xml', None) or env.model.get_xml())
    recorder = StepRecorder(evidence, context)
    extra = None
    try:
        extra = ExtraViews(env, evidence, context, episode)
    except Exception:
        pass  # Display-only wrist faults must never fail execution.

    def capture(sequence, boundary=False):
        if not boundary and sequence % context['frame_stride']:
            return
        try:
            row = dict(sequence=sequence, qpos=np.asarray(env.sim.data.qpos).round(6).tolist())
            with (evidence / 'scene-qpos.jsonl').open('a') as stream:
                stream.write(json.dumps(row, separators=(',', ':'), allow_nan=False) + '\n')
        except Exception:
            pass  # A scene-state logging fault must never fail execution.
        capture_human_view(recorder, env, episode, sequence)
        # Same strided capture and monitor contract as OpenArm; reuse the HD
        # JPEG already encoded by StepRecorder, never render/encode for polling.
        try:
            publish_recorded_frame(recorder, evidence, context, episode, sequence, keep=LIVE_KEEP)
        except Exception:
            pass  # A live display fault must not fail the recording or execution.
        if extra is not None:
            try:
                extra.capture(sequence)
            except Exception:
                pass
        if recorder.error:
            raise RuntimeError(recorder.error)

    return capture


def observe(env, executor, episode, instruction=None):
    from .sensors import robot_observation
    value = dict(embodiment='franka', episode_id=episode, sequence=executor.sequence,
                 robot=robot_observation(env, executor))
    if getattr(executor, 'perception', None) is not None:
        from .perception_boundary import vision_record
        value['perception'] = vision_record(executor.perception._provider.snapshot())
    if getattr(executor, 'fixture_state_public', False):
        # 11-30 (owner, dev_capabilities.fixture_state): the task fixtures' state, so Dev and Eval get feedback.
        from .fixture_state import fixture_state
        value['fixture_state'] = fixture_state(env)
    if instruction is not None:
        value.update(instruction=instruction, instruction_source='scene')
    return value


from ..dev_capability_switches import enabled as capability_enabled_early
# 11-28 (dev_capabilities.contact_force_stop, default OFF): a new arm contact stops a move only above this force.
CONTACT_STOP_FORCE_N = 10.0


def _public_motion_result(value):
    """A motion's public result: the stopped/dropped dict (it carries 'ok'), else None (public {ok: true})."""
    if isinstance(value, dict) and 'ok' in value:
        return {k: value[k] for k in ('ok', 'rejected', 'status', 'reason', 'contact') if k in value}
    return None


def dispatch(env, executor, request, episode, *, agent_mode=False, instruction=None, config=None):
    from . import sensors
    from .sdk import operations
    # 11-25: switched-on motion tools (dev_capabilities) extend the frozen table; no config = frozen table.
    OPERATIONS = operations(config)
    group, operation = request['group'], request['operation']
    args, kwargs = request.get('args', []), request.get('kwargs', {})
    rid = request['request_id']
    if group == 'yolo' or group == 'owner' and operation.startswith('yolo_'):
        op = operation[5:] if group == 'owner' else operation
        if op not in OPERATIONS['yolo']:
            raise ValueError('Unauthorized public SDK operation')
        if op == 'measure':
            return executor.measure(*args, **kwargs)
        from openarm365_dev_v2.worker import perception_call
        return perception_call(executor.perception, op, args, kwargs)
    if group == 'owner':
        if operation == 'agent_probe' and agent_mode:
            if args or not {'op','payload'}<=set(kwargs) or set(kwargs)-{'op','payload','vision'}:
                raise ValueError('Invalid agent probe arguments')
            from .agent_probe import probe
            return probe(env, executor, lambda: observe(env, executor, episode, instruction), **kwargs, config=config)
        if args or kwargs:
            raise ValueError('Owner reads take no arguments')
        if operation == 'evaluate':
            return native_evaluation(env)
        if operation == 'observe':
            return observe(env, executor, episode, instruction)
        raise ValueError('Unauthorized owner operation')
    if operation not in OPERATIONS.get(group, ()):
        raise ValueError('Unauthorized native SDK operation')
    if group == 'sensors':
        return sensors.call(env, executor, operation, *args, **kwargs)
    # Light primitives answer {ok, status, reason}; base.placements is a read (ranked poses).
    if (group, operation) == ('base', 'placements'):
        return executor.placements(*args, **kwargs)
    if (group, operation) in (('arm', 'move_to'), ('base', 'navigate_to'), ('gripper', 'grasp')):
        value = getattr(executor, operation)(*args, **kwargs, request_id=rid)
        return {k: value[k] for k in ('ok', 'rejected', 'status', 'reason', 'heading_used_rad', 'contact') if k in value}
    if group == 'arm' and getattr(executor, 'no_curobo', False):
        # no_curobo: move_delta / move_to_pose / move_joints run as move_to, so a contact stop is reported, not hidden.
        value = getattr(executor, operation)(*args, **kwargs, request_id=rid)
        return {k: value[k] for k in ('ok', 'rejected', 'status', 'reason', 'contact') if k in value} if isinstance(value, dict) else None
    # 11-27: a motion that ends without failing the practice can still say how it ended ("stopped": endpoint not
    # reached or velocity overshoot; "dropped": held object lost). This branch discarded the result, so the program
    # saw {ok: true}. A plain completion still returns None (the public result is then {ok: true}).
    # 11-27 fix: pass a result through only when it carries 'ok' (the stopped/dropped results). A plain completion
    # returns the private receipt, which also has status 'completed' but no 'ok'; passing it made base.move_delta
    # (and cuRobo-layer arm calls) return {"status": "completed"}, so result["ok"] raised KeyError (26 practices).
    if group == 'arm':
        value = getattr(executor, operation)(*args, **kwargs, request_id=rid)
        return _public_motion_result(value)
    elif group == 'base':
        value = executor.base_move(*args, **kwargs, request_id=rid)
        return _public_motion_result(value)
    elif group == 'gripper':
        if operation == 'move_to':
            executor.gripper_move_to(*args, **kwargs, request_id=rid)
        else:
            if args or kwargs:
                raise ValueError('Gripper open/close takes no arguments')
            executor.gripper_move_to(.08 if operation == 'open' else 0., request_id=rid)
    # Like OpenArm, completed motion calls expose None; receipts remain private.
    return None


def serve_requests(stream, send, env, executor, episode, evidence, stop, deadline, capture,
                   *, agent_mode=False, instruction=None, config=None):
    import numpy as np
    from openarm365_dev_v2.agent_rejection import RecoverablePlanRejection
    cache = {}
    while not stop.is_set() and time.monotonic() < deadline:
        if not select.select([stream], [], [], .1)[0]:
            continue
        line = stream.readline()
        if not line:
            break
        request = json.loads(line)
        rid = request['request_id']
        canonical = json.dumps(request, sort_keys=True, allow_nan=False)
        if rid in cache:
            old, response = cache[rid]
            if old != canonical:
                raise RuntimeError('Request ID reused with a different payload')
            send(response)
            continue
        if request['group'] == 'owner' and request['operation'] == 'stop':
            break
        before = executor.sequence
        state = env.sim.get_state().flatten().copy()
        try:
            executor.active_request_id = rid
            value = dispatch(env, executor, request, episode, agent_mode=agent_mode, instruction=instruction, config=config)
            response = dict(kind='response', request_id=rid, ok=True, value=value)
        except Exception as exc:
            response = dict(kind='response', request_id=rid, ok=False,
                            error=f'{type(exc).__name__}: {exc}'[:1200])
            if (isinstance(exc, RecoverablePlanRejection) and not executor.failed
                    and before == executor.sequence and np.array_equal(state, env.sim.get_state().flatten())):
                response = dict(kind='response', request_id=rid, ok=True, value=exc.public())
            with (evidence / 'native-errors.jsonl').open('a') as output:
                output.write(json.dumps(dict(request_id=rid, traceback=traceback.format_exc())) + '\n')
        finally:
            executor.active_request_id = None
        response.update(sequence=executor.sequence, start_sequence=before)
        from curobo_v2.execution_settings import receipt_fields
        response.update(receipt_fields(executor.execution_settings))
        if executor.sequence > before:
            capture(executor.sequence, boundary=True)
        with (evidence / 'rpc-receipts.jsonl').open('a') as output:
            output.write(json.dumps(dict(request=request, response=response), allow_nan=False) + '\n')
            output.flush()
            os.fsync(output.fileno())
        cache[rid] = canonical, response
        send(response)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--deadline', required=True, type=float)
    parser.add_argument('--owner-pid', required=True, type=int)
    parser.add_argument('--agent-mode', action='store_true')  # Same RPC mode; always typed refusals.
    parser.add_argument('--prespawn', action='store_true')
    args = parser.parse_args(argv)
    if args.prespawn and not args.agent_mode:
        raise ValueError('prespawn requires agent mode')
    output = os.fdopen(os.dup(sys.stdout.fileno()), 'w', buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr

    def send(value):
        output.write(json.dumps(value, allow_nan=False) + '\n')
        output.flush()

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, 9, 0, 0, 0) != 0 or os.getppid() != args.owner_pid:
        raise RuntimeError('Cannot bind native owner lifetime')
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    args.evidence.mkdir(parents=True, exist_ok=True)
    env = planner = executor = None
    overview_enabled = False
    failed = False
    cleanup = {}
    try:
        from .environment import create_env, CAMERAS
        from .planner import FrankaPlanner
        from .executor import FrankaExecutor
        config = json.loads(args.config.read_bytes())
        overview_enabled = (config.get('embodiment') == 'franka' and args.agent_mode
                            and config.get('advisor_proxy', {}).get('prompt_version') == 'advisor-vision-v4')
        record = load_scene(config)
        env = create_env(record, camera_width=config.get('camera_width', 640),
                         camera_height=config.get('camera_height', 480))
        from ..dev_capability_switches import enabled as capability_enabled
        no_curobo = capability_enabled(config, 'no_curobo')
        if no_curobo:
            # 11-25 owner A/B: no cuRobo service process, warmup or planner at all; move_to's IK drives the arm.
            from .no_curobo import NoCuroboPlanner
            planner = NoCuroboPlanner(env, **config['planner'], evidence=args.evidence / 'planner',
                                      deadline=args.deadline, cancel_check=stop.is_set)
        else:
            planner = FrankaPlanner(env, **config['planner'], evidence=args.evidence / 'planner',
                                   deadline=args.deadline, cancel_check=stop.is_set)
            send(dict(kind='spawn', pid=planner.owner.process.pid))
        planner.prepare()
        if args.prespawn:
            # Same one-use bind protocol as OpenArm: the frozen scene is prepared now,
            # but recording identity and the execution deadline arrive only at adoption.
            from openarm365_dev_v2.prespawn import wait_for_bind, tighten
            waited = time.monotonic()
            send(dict(kind='prespawned'))
            args.deadline = wait_for_bind(sys.stdin, args.deadline, stop)
            tighten(planner, args.deadline)
            (args.evidence / 'prespawn.json').write_text(json.dumps(dict(
                waited_for_bind_seconds=round(time.monotonic() - waited, 3),
                bound_deadline=args.deadline), indent=2) + '\n')
        episode = uuid.uuid4().hex
        context = recording_context(args.evidence, config)
        capture = recording_capture(env, args.evidence, context, episode)

        executor = FrankaExecutor(env, planner, evidence=args.evidence, deadline=args.deadline,
                                  arm_motion=config.get('arm_motion', 'short'),
                                  cancel_check=stop.is_set, frame_callback=capture,
                                  held_base_motion=held_base_motion_enabled(config), no_curobo=no_curobo,
                                  contact_details=capability_enabled_early(config, 'contact_details'),
                                  contact_stop_force_n=CONTACT_STOP_FORCE_N
                                  if capability_enabled_early(config, 'contact_force_stop') else None)
        from ..dev_capability_switches import enabled as capability_enabled
        executor.fixture_state_public = capability_enabled(config, 'fixture_state')
        if capability_enabled(config, 'uncapped_moves'):
            # 11-25 (owner, item 13): no per-call delta size cap; every physical check still applies.
            from openarm365_dev.base_motion import uncap
            uncap(executor)
        from tidybot_sdk.perception import ModeBoundPerceptionBackend
        from .oracle_perception import FrankaPerception
        executor.perception = ModeBoundPerceptionBackend(executor, mode='vision', target='robocasa_sim',
            provider=FrankaPerception(env, executor, args.evidence))
        capture(0)
        initial = observe(env, executor, episode, record['instruction'])
        if overview_enabled:
            from .scene_overview import save_scene_overview
            save_scene_overview(env, executor, record['instruction'], args.evidence,
                                'initial', oracle=executor.perception._provider)
        ready = dict(kind='ready', episode_id=episode, initial_observation=initial,
                     instruction=record['instruction'], instruction_source='scene', capabilities=dict(
                         robot='PandaOmron', execution_arm='single', base_mode='commanded_motion',
                         arm_frame='world', quaternion='xyzw', camera_names=list(CAMERAS),
                         controller='HYBRID_MOBILE_BASE / authenticated V2 joint trajectories', formal_eligible=False))
        (args.evidence / 'reset_receipt.json').write_text(json.dumps(ready, indent=2) + '\n')
        send(ready)
        serve_requests(sys.stdin, send, env, executor, episode, args.evidence,
                       stop, args.deadline, capture, agent_mode=args.agent_mode, instruction=record['instruction'],
                       config=config)
    except BaseException as exc:
        failed = True
        send(dict(kind='fatal', error=f'{type(exc).__name__}: {exc}'[:1200]))
        (args.evidence / 'startup-error.txt').write_text(traceback.format_exc())
    finally:
        if overview_enabled and env is not None and executor is not None:
            from .scene_overview import save_scene_overview
            save_scene_overview(env, executor, record['instruction'], args.evidence,
                                'final', oracle=getattr(getattr(executor, 'perception', None), '_provider', None))
        for name, resource in (('executor', executor), ('planner', planner), ('env', env)):
            if resource is None:
                continue
            try:
                cleanup[name] = resource.close()
            except BaseException as exc:
                failed = True
                cleanup[name] = dict(error=f'{type(exc).__name__}: {exc}')
        (args.evidence / 'native_cleanup.json').write_text(json.dumps(cleanup, indent=2) + '\n')
        output.close()
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
