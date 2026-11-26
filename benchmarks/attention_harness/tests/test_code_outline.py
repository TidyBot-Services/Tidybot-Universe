"""11-26 (user): the replay panel reads like the code that ran. code_outline keeps structure, robot calls, the agent's
comments and prints, folds maths and robot-free helpers, and keeps line ranges so a recorded policy_line finds its row."""
import unittest

from benchmarks.attention_harness.code_outline import outline

SOURCE = '''from robot_sdk import sensors, arm, gripper, yolo

def fmt(p):
    return tuple(round(v, 3) for v in p)

def approach(goal, label):
    # Move in two short steps so the planner stays close.
    for n in range(2):
        result = arm.move_delta(dz=-0.02)
        if result is not None and not result["ok"]:
            print("Rejected during", label, result["reason"])
            return False
    return True

print("Looking for the bowl")
found = yolo.segment_camera_3d("bowl", "overview")
x = 1
y = x * 2
z = y + 3
for stage, height in (("Pre-grasp", 0.1), ("Descent", 0.02)):
    approach(height, stage)
if not gripper.close():
    print(f"Grip failed at {fmt([x, y, z])}")
elif z > 3:
    pass
else:
    sensors.get_observation()
'''


class CodeOutlineTest(unittest.TestCase):
    def setUp(self):
        self.rows = outline(SOURCE)
        self.by_text = {r['text']: r for r in self.rows}

    def test_structure_and_indentation(self):
        texts = [(r['depth'], r['kind'], r['text']) for r in self.rows]
        self.assertIn((0, 'fold', 'def fmt(p):  helper, 2 lines'), texts)       # no robot call: one row
        self.assertIn((0, 'def', 'def approach(goal, label):'), texts)
        self.assertIn((1, 'comment', 'Move in two short steps so the planner stays close.'), texts)
        self.assertIn((1, 'loop', 'for n in range(2):'), texts)
        self.assertIn((2, 'robot', 'result = arm.move_delta(dz=-0.02)'), texts)
        self.assertIn((3, 'say', 'Rejected during {label} {result[\'reason\']}'), texts)
        self.assertIn((0, 'loop', 'for (stage, height) in: Pre-grasp → Descent'), texts)
        self.assertIn((1, 'call', 'approach(height, stage)'), texts)
        self.assertIn((0, 'if', 'if not gripper.close():'), texts)
        self.assertIn((0, 'if', 'elif z > 3:'), texts)
        self.assertIn((0, 'if', 'else:'), texts)
        self.assertNotIn('from robot_sdk import', ' '.join(t for _, _, t in texts))

    def test_maths_folds_into_one_row(self):
        fold = next(r for r in self.rows if r['kind'] == 'fold' and r['text'].startswith('set x'))
        self.assertEqual((fold['line'], fold['end'], fold['text']), (17, 19, 'set x, y, z  (3 lines)'))

    def test_rows_carry_their_robot_calls_and_lines(self):
        row = self.by_text['if not gripper.close():']
        self.assertEqual(row['calls'], ['gripper.close'])
        self.assertEqual(self.by_text['found = yolo.segment_camera_3d(\'bowl\', \'overview\')']['line'], 16)

    def test_unparseable_source_gives_none(self):
        self.assertIsNone(outline('def broken(:\n'))

    def test_route_names(self):
        import re
        from benchmarks.attention_harness import dev_agent_view
        source = open(dev_agent_view.__file__).read()
        pattern = re.search(r"m=re\.fullmatch\(r'(code-outline/[^']+)',name\)", source).group(1)
        for name, ok in (('code-outline/e000019.json', True), ('code-outline/x0001-2.json', True),
                         ('code-outline/v0003.json', True), ('code-outline/v0001-2.json', False),
                         ('code-outline/x0001.json', False), ('code-outline/../e1.json', False)):
            self.assertEqual(bool(re.fullmatch(pattern, name)), ok, name)


if __name__ == '__main__':
    unittest.main()
