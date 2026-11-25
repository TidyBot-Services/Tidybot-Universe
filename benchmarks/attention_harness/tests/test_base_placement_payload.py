"""11-25 (staging devexp-0bba8797...): every documented `devtool.py base_placement --target JSON [--top N] [--scene K]`
was rejected by the broker as a bare invalid_payload, because the broker's per-op payload table had no base_placement
row. The documented CLI form must reach the prober, and an invalid_payload must name the field and the accepted form."""
import json
import subprocess
import threading

import pytest

from benchmarks.attention_harness import dev_agent_broker as broker_module
from benchmarks.attention_harness.dev_agent_workspace import atomic_write
from benchmarks.attention_harness.franka365 import agent_probe, sdk
from benchmarks.attention_harness.dev_capability_switches import default
from benchmarks.attention_harness.tests.test_dev_agent_d1 import broker, request, settled, workspace  # noqa: F401

ON = dict(embodiment='franka', dev_capabilities=default('franka'))
TARGET = dict(position=[1.2, -0.4, 0.95], quaternion_xyzw=[0, 1, 0, 0])


class PlacementProber:
    """Validates like the Franka prober (switches ON) and answers base_placement with a fixed ranking."""
    def __init__(self):
        self.calls = [];self.steps = 0
    def validate(self, op, payload):
        agent_probe.validate(op, payload, config=ON)
    def probe(self, op, payload, *, deadline):
        self.calls.append((op, payload))
        return dict(state_basis='reset_scene', physics_steps=0,
                    placements=[dict(base_pose=dict(x=0., y=0., yaw=0.), joint_margin_rad=.3)][:payload.get('top', 3)])
    def close(self):pass
    def cancel(self):pass


def cli(ws, *args):
    task = json.loads((ws.ws / 'task.json').read_text())
    task.update(embodiment='franka', probes=list(sdk.probes(ON)))
    atomic_write(ws.ws, 'task.json', json.dumps(task).encode())
    p = subprocess.run(['/usr/bin/python3', str(ws.ws / 'docs/devtool.py'), *args, '--timeout', '10'],
                       cwd=ws.ws, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert p.returncode in (0, 1), p.stderr
    return json.loads(p.stdout)


def test_the_documented_cli_form_reaches_the_prober(workspace):
    prober = PlacementProber()
    b = broker(workspace, prober=prober);stop = threading.Event()
    thread = threading.Thread(target=b.serve, args=(stop,));thread.start()
    try:
        value = cli(workspace, 'base_placement', '--target', json.dumps(TARGET), '--top', '6')
        assert value['status'] == 'completed', value
        assert prober.calls == [('base_placement', dict(target=TARGET, top=6))]
        # The broker accepts exactly the fields the devtool form sends (scene is routed, not forwarded).
        assert broker_module.payload_fields('base_placement') == {'target', 'top', 'scene'}
    finally:
        stop.set();thread.join();b.close()


def test_invalid_payload_names_the_field_and_the_accepted_form(workspace):
    b = broker(workspace, prober=PlacementProber())
    try:
        b.accept(request('bad', 'base_placement', dict(target=TARGET, top=6, radius=2)))
        response = settled(b, 'bad')
        assert response['status'] == 'rejected' and response['error'] == 'invalid_payload'
        detail = response['validation_error']
        assert 'unexpected field(s) radius for base_placement' in detail
        assert 'accepted fields: scene, target, top' in detail
        assert 'devtool.py base_placement --target JSON [--top N] [--scene K]' in detail
        # A field the prober refuses keeps its named reason too.
        b.accept(request('top', 'base_placement', dict(target=TARGET, top=9)))
        response = settled(b, 'top')
        assert response['error'] == 'invalid_request' and 'top must be an integer 1..8' in response['validation_error']
    finally:
        b.close()


@pytest.mark.parametrize('op', ['observe', 'segment_camera_3d', 'ik_check', 'plan_dry_run', 'submit', 'run', 'ask_help', 'find_fixtures'])
def test_other_ops_keep_their_exact_payload_fields(op):
    before = {  # the broker's table before 11-25, written out
        'submit': {'entry', 'reason', 'summary'}, 'run': {'entry', 'reason', 'scene'}, 'ask_help': {'question'},
        'segment_camera_3d': {'text_prompt', 'camera_id', 'scene'}, 'observe': {'scene'}, 'find_fixtures': set(),
        'ik_check': {'target', 'start_joints', 'base_offset', 'held_object', 'attachment', 'scene'},
        'plan_dry_run': {'action', 'start_joints', 'base_offset', 'held_object', 'attachment', 'scene'}}
    assert broker_module.payload_fields(op) == before[op]
