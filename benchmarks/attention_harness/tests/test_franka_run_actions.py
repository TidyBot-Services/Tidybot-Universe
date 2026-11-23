"""The backend uses the same Franka chapter scenarios as the JS seek bar."""
import json
from pathlib import Path

import pytest

from benchmarks.attention_harness.dev_agent_ui_projection import replay_stages

CASES = json.loads((Path(__file__).parent/'fixtures/franka_replay_stages.json').read_text())


@pytest.mark.parametrize('row', CASES, ids=lambda row:row['name'])
@pytest.mark.parametrize('qualified', [False, True])
def test_franka_projected_stages(row, qualified):
    events = [dict(event, embodiment='franka', operation=(
        event['source']+'.'+event['operation'] if qualified else event['operation'])) for event in row['events']]
    stages = replay_stages(events, {})
    states = {index:stage['state'] for stage in stages for index in stage['stages']}
    assert states == {index:'failed' if index in row['failed'] else
                     'completed' if index in row['completed'] else 'unreached' for index in range(7)}


def test_openarm_projected_stages_stay_identical():
    row = CASES[0]
    events = []
    for event in row['events']:
        event = dict(event)
        if event['source'] == 'arm':event['source'] = 'right_arm'
        if event['source'] == 'gripper':
            event['source'] = 'right_gripper'
            event['operation'] = 'close' if event['arguments'].get('args') == [.02] else 'open'
        events.append(event)
    assert replay_stages(events, {}) == replay_stages(row['events'], {})
