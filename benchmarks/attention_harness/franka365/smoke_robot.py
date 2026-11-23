"""GPU robot-layer smoke. Owns one worker and its private cuRobo service only."""
import argparse
import base64
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import traceback
import uuid


class PipeWorker:
    def __init__(self, config, evidence, deadline):
        self.messages = queue.Queue()
        self.deadline = deadline
        self.log = (evidence / 'worker.log').open('w')
        self.process = subprocess.Popen([
            sys.executable, '-B', '-m', 'benchmarks.attention_harness.franka365.worker',
            '--config', str(config), '--evidence', str(evidence), '--deadline', str(deadline),
            '--owner-pid', str(os.getpid()), '--agent-mode'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, bufsize=1)

        def read():
            try:
                for line in self.process.stdout:
                    self.messages.put(json.loads(line))
            except BaseException as exc:
                self.messages.put(exc)
            finally:
                self.messages.put(EOFError('Franka worker pipe closed; inspect worker.log'))
        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()

    def receive(self):
        value = self.messages.get(timeout=max(.01, self.deadline - time.monotonic()))
        if isinstance(value, BaseException):
            raise value
        if value['kind'] == 'fatal':
            raise RuntimeError(value['error'])
        return value

    def ready(self):
        while True:
            value = self.receive()
            if value['kind'] == 'ready':
                return value
            if value['kind'] != 'spawn':
                raise RuntimeError('Unexpected worker startup message: ' + str(value))

    def rpc(self, group, operation, *args, **kwargs):
        rid = uuid.uuid4().hex
        request = dict(request_id=rid, group=group, operation=operation, args=list(args), kwargs=kwargs)
        self.process.stdin.write(json.dumps(request, allow_nan=False) + '\n')
        self.process.stdin.flush()
        value = self.receive()
        if value.get('kind') != 'response' or value.get('request_id') != rid or not value.get('ok'):
            raise RuntimeError('RPC failed: ' + json.dumps(value))
        result = value['value']
        if isinstance(result, dict) and result.get('rejected'):
            raise RuntimeError('RPC rejected: ' + json.dumps(result))
        return result

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
        self.log.close()
        if self.process.returncode:
            raise RuntimeError(f'Franka worker exited {self.process.returncode}; inspect worker.log')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', default='OpenCabinet')
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=900.)
    args = parser.parse_args(argv)
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    worker = None
    summary = dict(status='failed', task=args.task, scene_index=0, steps=[])
    try:
        from .scenes import sample_scenes
        from .planner import deployment
        from .environment import CAMERAS
        # Same dev-local freeze + V2Service ownership chain as fixture_pilot.
        planner = deployment(Path(__file__).resolve().parents[3])
        record = sample_scenes(args.task, 1, base_seed=args.seed)[0]
        config = args.out / 'config.json'
        config.write_text(json.dumps(dict(scene=record, planner=planner), indent=2) + '\n')
        worker = PipeWorker(config, args.out, time.monotonic() + args.timeout)
        worker.ready()

        def call(group, operation, *values, **kwargs):
            result = worker.rpc(group, operation, *values, **kwargs)
            summary['steps'].append(dict(group=group, operation=operation, status='completed'))
            return result

        summary['before'] = call('sensors', 'get_observation')
        frame = call('sensors', 'get_camera_frame', CAMERAS[2])
        (args.out / 'before.png').write_bytes(base64.b64decode(frame['data_base64']))
        # Small reachable offset from the actual initial TCP, in front of the
        # arm. Both public Cartesian APIs must produce a real service plan.
        call('arm', 'move_delta', dz=.01)
        pose = call('sensors', 'get_eef_pose')
        # A nearby pose preserves the official seed's reachable arm posture;
        # choosing an arbitrary absolute XYZ would test task feasibility.
        position = list(pose['position'])
        position[2] += .01
        call('arm', 'move_to_pose', position, pose['quaternion_xyzw'])
        call('gripper', 'open')
        call('gripper', 'close')
        call('base', 'move_delta', -.05, 0., .1)
        summary['after'] = call('sensors', 'get_observation')
        frame = call('sensors', 'get_camera_frame', CAMERAS[2])
        (args.out / 'after.png').write_bytes(base64.b64decode(frame['data_base64']))
        summary.update(status='completed', frames=['before.png', 'after.png'],
                       native_evaluation=call('owner', 'evaluate'))
    except BaseException as exc:
        summary['error'] = f'{type(exc).__name__}: {exc}'
        (args.out / 'smoke-error.txt').write_text(traceback.format_exc())
    finally:
        if worker is not None:
            try:
                worker.close()
            except BaseException as exc:
                summary.update(status='failed', cleanup_error=f'{type(exc).__name__}: {exc}')
        (args.out / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')
        print(json.dumps(summary, allow_nan=False))
    return 0 if summary['status'] == 'completed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
