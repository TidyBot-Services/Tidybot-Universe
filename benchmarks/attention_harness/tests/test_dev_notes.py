"""11-27 (user: "is there a reasoning of its own mistakes on the ui?"): Dev's own messages, grouped by the submission
they led to (a submit is matched to its version through its request id and the broker's response)."""
import json

from benchmarks.attention_harness import dev_agent_view as view


def write_turn(private, name, events):
    folder = private / 'turns' / name
    folder.mkdir(parents=True)
    (folder / 'events.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in events))


def say(text):
    return {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}}


def run(command, done=True):
    return {'type': 'item.completed' if done else 'item.started', 'item': {'id': command[-9:], 'type': 'command_execution', 'command': command}}


def test_messages_are_grouped_by_the_submission_they_led_to(tmp_path):
    private, ws = tmp_path / 'private', tmp_path / 'ws'
    (ws / 'rpc' / 'responses').mkdir(parents=True)
    for rid, vid in (('formal-v1', 'v0001'), ('formal-v2', 'v0002')):
        (ws / 'rpc' / 'responses' / f'{rid}.json').write_text(json.dumps({'op': 'submit', 'version_id': vid}))
    (ws / 'rpc' / 'responses' / 'refused.json').write_text(json.dumps({'op': 'submit', 'status': 'rejected'}))
    write_turn(private, 't000001', [say('Read the task.'), say('Grasp  slipped\nduring lift.'),
                                    run('/bin/bash -lc "python3 docs/devtool.py submit --entry work/main.py --request-id formal-v1"'),
                                    say('Waiting on version 1.')])
    write_turn(private, 't000002', [say('Try a deeper pinch.'),
                                    run('python3 docs/devtool.py submit --request-id refused --summary x'),
                                    run('python3 docs/devtool.py submit --summary \\"y\\" --request-id formal-v2', done=False),
                                    say('Version 2 is running.')])
    notes = view.dev_notes(private, ws)
    assert notes == [dict(version=1, texts=['Read the task.', 'Grasp slipped during lift.']),
                     dict(version=2, texts=['Waiting on version 1.', 'Try a deeper pinch.']),
                     dict(version=None, texts=['Version 2 is running.'])]
    assert view.dev_notes(private, ws) is notes   # cached while the turn files do not change


def test_no_turns_no_notes(tmp_path):
    assert view.dev_notes(tmp_path / 'private', tmp_path / 'ws') == []
