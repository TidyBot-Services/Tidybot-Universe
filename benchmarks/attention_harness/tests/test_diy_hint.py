# Owner 11-28 ("DIY hint"): a person's reply may point at a moment of the run and carry numbered marks drawn on the scene
# (3D by default, or on a camera picture) plus the marked-up picture. Dev gets the picture and a numbered list that names
# objects, sides and directions; no coordinates reach Dev (open owner decision, default); the record keeps them.
import base64, io, json, re, time

import pytest

from benchmarks.attention_harness import dev_agent_hint as H
from benchmarks.attention_harness import dev_agent_human_reply as human
from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import Rig, reply_when_open


def jpeg():
    from PIL import Image
    out = io.BytesIO();Image.new('RGB', (64, 36), (200, 80, 40)).save(out, format='JPEG');return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


PICK = dict(n=1, kind='pick', object='bowl_main', label='red bowl', side='front', points=[[1.23456, -0.98765, 0.91234]])
PATH = dict(n=2, kind='path3d', from_object='red bowl', over_object='toaster oven', to_object='cabinet shelf', direction=['up', 'toward the robot'],
            points=[[1.23456, -0.98765, 1.1], [1.5, -0.5, 1.3], [1.77777, -0.3333, 1.2]])
DRAW = dict(n=3, kind='draw3d', object='cabinet door', points=[[1.9, -0.2, 0.8], [2.1, 0.1, 1.4]])
ARROW = dict(n=4, kind='arrow', view='side', points=[[0.2, 0.8], [0.7, 0.3]])
CROSS = dict(n=5, kind='cross', label='door edge', view='side', points=[[0.55, 0.12]])
ANCHOR = dict(practice=2, execution_id='e000002', start=38, end=44, mode='3d')


def hint(*marks, image=True):
    return dict(anchor=ANCHOR, marks=list(marks), image=jpeg() if image else None)


def test_dev_reads_names_sides_and_directions_never_the_coordinates():
    record, raw, ext = H.parse(hint(PICK, PATH, DRAW, ARROW, CROSS))
    words = H.describe(record, 'Lift it by the near rim.', 'executions/e000002/human-hint.jpg')
    assert words.startswith('Lift it by the near rim.')
    assert 'Practice 2 (execution e000002), at 38–44 s into its replay' in words and 'executions/e000002/human-hint.jpg' in words
    lines = words.split('Marks:\n', 1)[1].splitlines()
    assert lines == [
        '1. Object: red bowl (bowl_main), at the side facing the robot (picked on the 3D scene).',
        '2. A path through the scene from red bowl over toaster oven to cabinet shelf, going up and toward the robot; the dashed line under it on the picture is its shadow, the gap shows its height.',
        '3. Drawn by hand on the 3D scene, over cabinet door; the line lies on the surfaces it crosses.',
        '4. Arrow on the picture, pointing up and to the right in the picture, side camera.',
        '5. Keep clear (crossed out on the picture): door edge, side camera.']
    # Not one digit of any stored point reaches Dev.
    for digits in ('1.23', '98765', '0.912', '1.777', '0.333', '0.55', '0.12'):assert digits not in words
    assert record['marks'][1]['points'][0] == [1.23456, -0.98765, 1.1] and ext == 'jpg' and raw.startswith(b'\xff\xd8')


def test_a_line_drawn_on_the_3d_scene_reads_as_words():
    # 11-29 (owner: "3d里面能涂涂画画吗"): a freehand stroke on the 3D view; its points are picked on the scene surfaces.
    over = dict(n=1, kind='draw3d', object='drawer', colour='#2f6fd6', points=[[1.11111, 0.2, 0.9], [1.2, 0.25, 0.91], [1.3, 0.3, 0.92]])
    across = dict(n=2, kind='draw3d', from_object='handle', to_object='counter', points=[[1.0, 0.0, 1.0], [1.4, 0.2, 0.9]])
    record, _, _ = H.parse(hint(over, across))
    assert record['marks'][0]['space'] == '3d' and record['marks'][0]['colour'] == '#2f6fd6'
    lines = H.describe(record, '', 'p.jpg').split('Marks:\n', 1)[1].splitlines()
    assert lines == ['1. Drawn by hand on the 3D scene, over drawer; the line lies on the surfaces it crosses.',
                     '2. Drawn by hand on the 3D scene from handle to counter; the line lies on the surfaces it crosses.']
    assert '1.111' not in H.describe(record, '', 'p.jpg')
    with pytest.raises(ValueError, match='3 numbers'):H.parse(hint(dict(n=1, kind='draw3d', points=[[0.2, 0.3]])))


@pytest.mark.parametrize('bad,why', [
    (dict(n=1, kind='laser', points=[[0, 0, 0]]), 'Unknown mark kind'),
    (dict(n=1, kind='box3d', points=[[0, 0, 0], [1, 1, 1]]), 'Unknown mark kind'),  # 11-29: the keep-out box is gone
    (dict(n=2, kind='pick', points=[[0, 0, 0]]), 'numbered'),
    (dict(n=1, kind='pick', points=[[0, 0]]), '3 numbers'),
    (dict(n=1, kind='arrow', points=[[0.2, 1.4]]), 'finite number'),
    (dict(n=1, kind='pick', side='inside', points=[[0, 0, 0]]), 'Unknown side'),
    (dict(n=1, kind='pick', direction=['north'], points=[[0, 0, 0]]), 'Unknown direction'),
    (dict(n=1, kind='pick', words='x', points=[[0, 0, 0]]), 'Unknown mark field'),
    (dict(n=1, kind='pick', object='x' * 81, points=[[0, 0, 0]]), 'at most 80')])
def test_a_bad_mark_is_refused_with_a_reason(bad, why):
    with pytest.raises(ValueError, match=why):H.parse(hint(bad))


def test_the_picture_must_be_a_real_jpeg_or_png():
    with pytest.raises(ValueError, match='PNG or JPEG'):H.parse(dict(anchor=ANCHOR, marks=[], image='data:image/gif;base64,R0lG'))
    with pytest.raises(ValueError, match='could not be read'):H.parse(dict(anchor=ANCHOR, marks=[], image='data:image/jpeg;base64,' + base64.b64encode(b'not a jpeg').decode()))
    with pytest.raises(ValueError, match='Marks need their picture'):H.parse(hint(PICK, image=False))
    with pytest.raises(ValueError, match='moment'):H.parse(dict(marks=[]))


def open_wait(tmp_path, eid='e000002'):
    folder = tmp_path/'help'/eid;folder.mkdir(parents=True)
    (folder/human.WAIT).write_text(json.dumps(dict(execution_id=eid, question='Help?', started_at=time.time(), deadline_at=time.time()+60, seconds=60)))
    return folder


def test_submit_keeps_the_record_privately_and_sends_dev_the_words(tmp_path):
    folder = open_wait(tmp_path)
    assert human.submit(tmp_path, 'e000002', content='Use the hidden handle.', hint=hint(PICK, dict(CROSS, n=2, label='evaluator door')))['kind'] == 'reply'
    outcome = json.loads((folder/human.OUTCOME).read_text())
    # standards/reserved-words.md: a person's reply (mark names too) has reserved words replaced and is still sent.
    assert 'hidden' not in outcome['content'] and 'evaluator' not in outcome['content'] and '[reserved word]' in outcome['content']
    assert outcome['content'].startswith('Use the [reserved word] handle.') and '2. Keep clear (crossed out on the picture): [reserved word] door, side camera.' in outcome['content']
    assert outcome['text'] == 'Use the [reserved word] handle.'
    summary = outcome['hint']
    assert summary['picture'] == 'executions/e000002/human-hint.jpg' and summary['anchor'] == dict(ANCHOR, name='Practice 2')
    assert all('points' not in m for m in summary['marks']), 'the reply row is published to Dev: no points in it'
    record = json.loads((folder/summary['record']).read_text())
    assert record['marks'][0]['points'] == [[1.23456, -0.98765, 0.91234]], 'the coordinates are kept for the record'
    assert (folder/summary['picture_file']).read_bytes().startswith(b'\xff\xd8')


def test_a_drawn_hint_needs_no_typed_words_but_an_empty_hint_is_refused(tmp_path):
    open_wait(tmp_path)
    with pytest.raises(ValueError, match='1 to 2000'):human.submit(tmp_path, 'e000002', content='  ', hint=dict(anchor=ANCHOR, marks=[]))
    assert human.submit(tmp_path, 'e000002', hint=hint(PICK))['kind'] == 'reply'


def test_a_typed_hint_pinned_to_the_moment_needs_no_picture(tmp_path):
    folder = open_wait(tmp_path)
    human.submit(tmp_path, 'e000002', content='Approach from the front.', hint=dict(anchor=ANCHOR, marks=[]))
    outcome = json.loads((folder/human.OUTCOME).read_text())
    assert outcome['content'] == 'Approach from the front.\n\nThis hint is about Practice 2 (execution e000002), at 38–44 s into its replay.'
    assert outcome['hint']['picture'] is None and outcome['hint']['picture_file'] is None


def test_a_reply_that_loses_the_race_leaves_no_hint_files(tmp_path):
    from benchmarks.attention_harness.core.dev_store import DevConflict
    folder = open_wait(tmp_path);human._settle(folder, dict(kind='timed_out', at=time.time()))
    (folder/human.WAIT).write_text(json.dumps(dict(execution_id='e000002', question='Help?', started_at=time.time(), deadline_at=time.time()+60, seconds=60)))
    with pytest.raises(DevConflict):human.submit(tmp_path, 'e000002', content='x', hint=hint(PICK))
    assert not list(folder.glob('hint-*'))


def test_dev_gets_the_picture_in_its_workspace_and_the_numbered_list(tmp_path):
    r = Rig(tmp_path);r.helper.config = dict(r.helper.config, human_reply_seconds=30)
    try:
        r.submit()
        eid = next(iter(r.helper.state['executions']))
        anchor = dict(ANCHOR, execution_id=eid, practice=int(eid[1:]))
        thread = reply_when_open(r, content='Lift it by the near rim.', hint=dict(anchor=anchor, marks=[PICK], image=jpeg()))
        value = r.helper.ask({'question': 'Help?'}, deadline=time.monotonic()+20);thread.join()
        assert value['provider'] == 'human' and not r.advisor.calls
        picture = f'executions/{eid}/human-hint.jpg'
        assert picture in value['content'] and '1. Object: red bowl (bowl_main), at the side facing the robot' in value['content']
        assert (r.ws.ws/picture).read_bytes().startswith(b'\xff\xd8'), 'Dev can open the picture'
        assert value['hint']['picture'] == picture and value['typed'] == 'Lift it by the near rim.'
        assert 'record' not in value['hint'] and not re.search(r'1\.23|0\.98', json.dumps(value)), 'nothing Dev sees carries a point'
    finally:r.close()


def test_a_help_after_a_submission_names_the_submission():
    record, _, _ = H.parse(dict(anchor=dict(ANCHOR, name='Submission 1', execution_id='e000004', practice=4), marks=[]))
    assert H.describe(record, 'Go wider.', None).endswith('This hint is about Submission 1 (execution e000004), at 38–44 s into its replay.')
    with pytest.raises(ValueError, match='moment name'):H.parse(dict(anchor=dict(ANCHOR, name='Drop table'), marks=[]))


def test_the_reply_routes_accept_the_hint():
    from remote_gateway import policy
    body = dict(cell='a'*64, execution_id='e000002', hint=dict(anchor=ANCHOR, marks=[]))
    assert policy.help_reply(body) == dict(cell='a'*64, execution_id='e000002', content='', hint=body['hint'])
    with pytest.raises(policy.Refused):policy.help_reply(dict(body, hint='x'))
    with pytest.raises(policy.Refused):policy.help_reply(dict(cell='a'*64, execution_id='e000002', content=''))
    from benchmarks.attention_harness.dev_agent_view import _public_name
    assert _public_name('executions/e000002/human-hint.jpg') and not _public_name('executions/e000002/human-hint.gif')
