"""11-26 (user): GLM names the parts of a policy; code checks its answer and matches recorded lines by range."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from benchmarks.attention_harness import code_steps
from benchmarks.attention_harness.code_outline import outline

SOURCE = '\n'.join(['from robot_sdk import arm, gripper', 'x = 1'] + ['arm.move_delta(dz=0.01)'] * 4
                   + ['gripper.close()'] + ['y = 2'] * 3) + '\n'   # robot calls on lines 3-7


class CheckTest(unittest.TestCase):
    robot = [3, 4, 5, 6, 7]

    def test_good_answer_is_kept(self):
        tree = code_steps.check({'steps': [{'title': ' Reach  down ', 'lines': [2, 6],
                                            'children': [{'title': 'Small moves', 'lines': [3, 6]}]},
                                           {'title': 'Grip', 'lines': [7, 10]}]}, 10, self.robot)
        self.assertEqual(tree, [dict(title='Reach down', line=2, end=6, children=[dict(title='Small moves', line=3, end=6)]),
                                dict(title='Grip', line=7, end=10)])

    def test_small_slips_are_trimmed(self):
        tree = code_steps.check({'steps': [{'title': 'B', 'lines': [5, 12]}, {'title': 'A', 'lines': [1, 6],
                                 'children': [{'title': 'helper', 'lines': [8, 9]}, {'title': 'in', 'lines': [2, 3],
                                                                                    'children': [{'title': 'deep', 'lines': [2, 2]}]}]}]},
                                10, self.robot)
        self.assertEqual(tree, [dict(title='A', line=1, end=6, children=[dict(title='in', line=2, end=3)]),
                                dict(title='B', line=7, end=10)])

    def test_uncovered_robot_call_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'lines 7 are outside'):
            code_steps.check({'steps': [{'title': 'A', 'lines': [1, 6]}]}, 10, self.robot)

    def test_bad_shapes_are_refused(self):
        for value in ({}, {'steps': []}, {'steps': [{'title': '', 'lines': [1, 2]}]},
                      {'steps': [{'title': 'A', 'lines': [1]}]}, {'steps': [{'title': 'A', 'lines': [20, 30]}]}):
            with self.assertRaises(ValueError, msg=value):
                code_steps.check(value, 10, self.robot)


class AskTest(unittest.TestCase):
    def test_one_retry_with_the_problem(self):
        answers = iter(['```json\n{"steps":[{"title":"A","lines":[1,4]}]}\n```',
                        '{"steps":[{"title":"A","lines":[1,10]}]}'])
        seen = []

        def chat(messages):
            seen.append(messages[-1]['content'])
            return next(answers)
        tree = code_steps._ask(SOURCE, outline(SOURCE), chat)
        self.assertEqual(tree, [dict(title='A', line=1, end=10)])
        self.assertIn('outside every step', seen[1])
        self.assertIn('   3| arm.move_delta(dz=0.01)', seen[0])


class StepsTest(unittest.TestCase):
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
            return '{"steps":[{"title":"All","lines":[1,10]}]}'
        self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows, chat=chat, wait=True),
                         ('ready', [dict(title='All', line=1, end=10)]))
        self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows, chat=chat)[0], 'ready')
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(list((Path(self.tmp.name) / 'code-steps').glob('*.json'))), 1)

    def test_background_answer_is_pending_first(self):
        def chat(messages):
            time.sleep(0.3)
            return '{"steps":[{"title":"All","lines":[1,10]}]}'
        self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows, chat=chat), ('pending', None))
        self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows, chat=chat), ('pending', None))
        for _ in range(50):
            state, tree = code_steps.steps(self.cell, SOURCE, self.rows, chat=chat)
            if state == 'ready':
                break
            time.sleep(0.05)
        self.assertEqual(state, 'ready')

    def test_failure_is_remembered_for_an_hour(self):
        def chat(messages):
            raise RuntimeError('down')
        self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows, chat=chat, wait=True), ('unavailable', None))
        stored = json.loads(next((Path(self.tmp.name) / 'code-steps').glob('*.json')).read_text())
        self.assertIn('down', stored['failed'])

    def test_no_key_means_unavailable(self):
        with mock.patch.dict(os.environ, {'PARCC_API_KEY': '', 'LITELLM_KEY': ''}):
            self.assertEqual(code_steps.steps(self.cell, SOURCE, self.rows), ('unavailable', None))

    def test_run_folder_is_the_outermost_devexp(self):
        with mock.patch.dict(os.environ, {'ATTENTIONBENCH_VIEW_CACHE': ''}):
            os.environ.pop('ATTENTIONBENCH_VIEW_CACHE')
            folder = code_steps.cache_dir({'artifact_dir': '/r/runs/devexp-a/artifacts/devexp-a/cells/k'})
        self.assertEqual(folder, Path('/r/runs/.view-cache/code-steps'))


if __name__ == '__main__':
    unittest.main()
