"""11-26 (user): about ten lines of pseudo-code for the main flow, written by GLM as soon as a practice or submission
finishes; code checks the answer and the page matches recorded lines by range."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from benchmarks.attention_harness import code_steps
from benchmarks.attention_harness.code_outline import outline

SOURCE = '''from robot_sdk import arm, gripper

def reach(dz):
    arm.move_delta(dz=dz)

def main():
    x = 1
    for n in range(3):
        reach(-0.01)
    gripper.close()

if __name__ == '__main__':
    main()
'''   # main flow: lines 8-9 (loop) and 10 (grip)


class MainFlowTest(unittest.TestCase):
    def test_main_body_through_the_entry_call(self):
        self.assertEqual(code_steps.main_flow(SOURCE), [(8, 9), (10, 10)])
        texts = [(r['depth'], r['text']) for r in code_steps.main_rows(SOURCE, outline(SOURCE))]
        self.assertEqual(texts[0], (0, 'set x  (1 line)'))
        self.assertIn((1, 'reach(-0.01)'), texts)
        self.assertNotIn('def reach(dz):', [t for _, t in texts])

    def test_top_level_flow(self):
        self.assertEqual(code_steps.main_flow('from robot_sdk import arm\narm.home()\ny = 2\narm.open()\n'),
                         [(2, 2), (4, 4)])


class CheckTest(unittest.TestCase):
    flow = [(8, 9), (10, 10)]

    def test_good_answer_is_kept_and_indent_is_pulled_back(self):
        lines = code_steps.check({'lines': [
            {'depth': 0, 'text': 'repeat three times:', 'src': [[8, 8]]},
            {'depth': 3, 'text': ' lower  the hand ', 'src': [[9, 9], [3, 4]]},
            {'depth': 0, 'text': 'close the gripper', 'src': [10]}]}, 13, self.flow)
        self.assertEqual(lines, [dict(depth=0, text='repeat three times:', src=[[8, 8]]),
                                 dict(depth=1, text='lower the hand', src=[[9, 9], [3, 4]]),
                                 dict(depth=0, text='close the gripper', src=[[10, 10]])])

    def test_uncovered_main_flow_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'main-flow lines 10 move the robot'):
            code_steps.check({'lines': [{'text': 'a', 'src': [[8, 9]]}, {'text': 'b', 'src': [[1, 1]]},
                                        {'text': 'c', 'src': [[2, 2]]}]}, 13, self.flow)

    def test_bad_shapes_are_refused(self):
        for value in ({}, {'lines': []}, {'lines': [{'text': '', 'src': [[1, 2]]}] * 3},
                      {'lines': [{'text': 'a', 'src': []}] * 3}, {'lines': [{'text': 'a', 'src': [[40, 50]]}] * 3}):
            with self.assertRaises(ValueError, msg=value):
                code_steps.check(value, 13, self.flow)


class AskTest(unittest.TestCase):
    def test_one_retry_with_the_problem(self):
        answers = iter(['```json\n{"lines":[{"text":"a","src":[[8,9]]},{"text":"b","src":[[1,1]]},'
                        '{"text":"c","src":[[2,2]]}]}\n```',
                        '{"lines":[{"text":"a","src":[[8,9]]},{"text":"b","src":[[10,10]]},{"text":"c","src":[[2,2]]}]}'])
        seen = []

        def chat(messages):
            seen.append(messages[-1]['content'])
            return next(answers)
        lines = code_steps._ask(SOURCE, outline(SOURCE), chat)
        self.assertEqual([l['text'] for l in lines], ['a', 'b', 'c'])
        self.assertIn('move the robot', seen[1])
        self.assertIn('  10|     gripper.close()', seen[0])


ANSWER = '{"lines":[{"text":"a","src":[[8,9]]},{"text":"b","src":[[10,10]]},{"text":"c","src":[[2,2]]}]}'


class PseudoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'ATTENTIONBENCH_VIEW_CACHE': self.tmp.name})
        self.env.start()
        self.cell = {'artifact_dir': '/nowhere'}
        self.rows = outline(SOURCE)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_made_once_then_served_from_disk(self):
        calls = []

        def chat(messages):
            calls.append(1)
            return ANSWER
        state, lines = code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat, wait=True)
        self.assertEqual((state, len(lines)), ('ready', 3))
        self.assertEqual(code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat)[0], 'ready')
        self.assertEqual(len(calls), 1)

    def test_background_answer_is_pending_first(self):
        def chat(messages):
            time.sleep(0.3)
            return ANSWER
        self.assertEqual(code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat), ('pending', None))
        self.assertEqual(code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat), ('pending', None))
        for _ in range(50):
            state, _ = code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat)
            if state == 'ready':
                break
            time.sleep(0.05)
        self.assertEqual(state, 'ready')

    def test_failure_is_remembered_for_an_hour(self):
        def chat(messages):
            raise RuntimeError('down')
        self.assertEqual(code_steps.pseudo(self.cell, SOURCE, self.rows, chat=chat, wait=True), ('unavailable', None))
        stored = json.loads(next((Path(self.tmp.name) / 'code-steps').glob('*.json')).read_text())
        self.assertIn('down', stored['failed'])

    def test_no_key_means_unavailable(self):
        with mock.patch.dict(os.environ, {'PARCC_API_KEY': '', 'LITELLM_KEY': ''}):
            self.assertEqual(code_steps.pseudo(self.cell, SOURCE, self.rows), ('unavailable', None))

    def test_watch_writes_new_policies_right_away(self):
        root = Path(self.tmp.name) / 'runs'
        policy = root / 'devexp-a/artifacts/devexp-a/cells/k/agent/ws/executions/e000001/policy.py'
        policy.parent.mkdir(parents=True)
        policy.write_text(SOURCE)
        old = root / 'devexp-a/artifacts/devexp-a/cells/k/agent/ws/versions/v0001/policy.py'
        old.parent.mkdir(parents=True)
        old.write_text(SOURCE + '# old\n')
        os.utime(old, (time.time() - 99999, time.time() - 99999))
        made = []
        with mock.patch.object(code_steps, '_parcc_chat', lambda m: made.append(1) or ANSWER), \
                mock.patch.dict(os.environ, {'PARCC_API_KEY': 'x'}):
            seen = set()
            code_steps._watch_once(root, seen, time.time() - 3600)
            code_steps._watch_once(root, seen, time.time() - 3600)
            self.assertEqual(code_steps.pseudo({}, SOURCE, self.rows)[0], 'ready')
        self.assertEqual(len(made), 1)   # once, and not for the old version

    def test_run_folder_is_the_outermost_devexp(self):
        with mock.patch.dict(os.environ, {}):
            os.environ.pop('ATTENTIONBENCH_VIEW_CACHE', None)
            folder = code_steps.cache_dir({'artifact_dir': '/r/runs/devexp-a/artifacts/devexp-a/cells/k'})
        self.assertEqual(folder, Path('/r/runs/.view-cache/code-steps'))


if __name__ == '__main__':
    unittest.main()
