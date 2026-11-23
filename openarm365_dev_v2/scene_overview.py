"""Owner-only coarse language. Never exposes positions, scene roles or task state."""
import re
import numpy as np
from .oracle_perception import OraclePerception, _id, _data, _descendant, _fixture_class, normalize


def _name(label):
    # Semantic labels only, including unusual assets whose names contain digits.
    return re.sub(r'\s+', ' ', ''.join(c if c.isalpha() or c in ' -' else ' ' for c in label))[:100].strip() or 'object'


def _mentioned(label, instruction):
    return re.search(r'(?<!\w)' + re.escape(normalize(label)) + r'(?!\w)', normalize(instruction)) is not None


def _relative(centre, origin, heading):
    delta = np.asarray(centre)[:2] - origin[:2]
    forward = float(delta @ heading)
    left = float(delta @ np.array([-heading[1], heading[0]]))
    scale = max(abs(forward), abs(left), 1e-9)
    words = []
    if abs(forward) >= scale * .4: words.append('front' if forward >= 0 else 'behind')
    if abs(left) >= scale * .4: words.append('left' if left >= 0 else 'right')
    distance = np.linalg.norm(delta)
    band = 'within reach' if distance < .85 else 'a step away' if distance < 1.8 else 'across the room'
    return '-'.join(words) if words else 'at the base', band


def build_scene_overview(env, executor, instruction, *, oracle=None,
                         robot_body='robot0_openarm_body_link0', camera_labels=None):
    """No logs, no perception call counter, no evaluator or fixture state reads.

    Frustum is approximated by target centre; low-pixel in-frustum items are
    called occluded without speculating about an occluder or hidden contents.
    """
    from .agent_probe import state_fingerprint
    before = state_fingerprint(env, executor)
    try:
        oracle = oracle or OraclePerception(env, executor, '.')
        objects = [t for t in oracle._targets(fixtures=False) if _mentioned(t.label, instruction)]
        fixture_labels = {_fixture_class(f) for f in getattr(env, 'fixtures', {}).values()}
        fixture_labels.update({'cabinet', 'sink', 'counter', 'drawer', 'microwave', 'stove', 'fridge',
                               'oven', 'dishwasher', 'coffee machine', 'toaster oven', 'toaster',
                               'kettle', 'blender', 'stand mixer'})
        fixtures = [t for t in oracle._targets(objects=False) if t.label in fixture_labels]
        # Prefer the task's actual fixture references to every cabinet/sink of the
        # same type in the room. Never infer which cabinet is the destination.
        roots = set()
        for value in [*vars(env).values(), *getattr(env, 'fixture_refs', {}).values()]:
            if isinstance(value, (tuple, list)): value = value[0] if value else None
            if _fixture_class(value) and hasattr(value, 'root_body'):
                roots.add(_id(env.sim.model, 'body', value.root_body))
        referenced = [f for f in fixtures if f.geoms and any(
            _descendant(env.sim.model, int(env.sim.model.geom_bodyid[f.geoms[0]]), root) for root in roots)]
        bound_labels = {f.label for f in referenced}
        nearest = [min(fixtures, key=lambda f: np.linalg.norm(f.centre - obj.centre)) for obj in objects] if fixtures else []
        relevant = [f for f in fixtures if any(f is r for r in referenced) or any(f is n for n in nearest)
                    or (f.label not in bound_labels and _mentioned(f.label, instruction))]
        def label(target):
            return ('task ' if any(target is r for r in referenced) else '') + _name(target.label)
        targets = objects + relevant
        root = _id(env.sim.model, 'body', robot_body)
        if root < 0: raise ValueError('robot mount unavailable')
        origin = np.asarray(_data(env.sim.data, 'body_xpos')[root])
        # OpenArm mount +x is forward; +y is left, transformed by current base heading.
        rotation = np.asarray(_data(env.sim.data, 'body_xmat')[root]).reshape(3, 3)
        heading = rotation[:2, 0]; heading = heading / np.linalg.norm(heading)
        rows = []
        occluders = [t for t in oracle._targets()]
        for target, visibility in zip(targets, oracle.overview_visibility(targets, occluders)):
            direction, band = _relative(target.centre, origin, heading)
            other = [f for f in fixtures if f is not target]
            nearby = min(other, key=lambda f: np.linalg.norm(f.centre - target.centre)) if other else None
            if nearby is None:
                relation = 'next to: no fixture identified'
            elif any(target is o for o in objects) or _name(nearby.label) != _name(target.label):
                relation = 'next to: ' + label(nearby)
            else:
                relation = ''
            def status_text(status, occluder):
                if status == 'visible': return 'yes'
                if status == 'occluded' and occluder: return 'no (occluded, behind ' + _name(occluder) + ')'
                return 'no (' + status + ')'
            cameras = '; '.join((camera_labels[camera] if camera_labels is not None else camera.replace('_', ' ')) + ': visible now ' + status_text(status, occluder)
                                for camera, status, occluder in visibility)
            parts = [direction, band] + ([relation] if relation else []) + [cameras]
            rows.append(f'- {label(target)}: ' + '; '.join(parts) + '.')
        text = '\n'.join(rows) or 'No named target or relevant fixture identified in the scene instruction.'
        if any(c.isdigit() for c in text): raise ValueError('overview contains digits')
        return text
    finally:
        if state_fingerprint(env, executor) != before: raise RuntimeError('overview_mutated_scene')


def save_scene_overview(env, executor, instruction, directory, phase, *, oracle=None):
    from benchmarks.attention_harness.dev_advisor_overview import write_overview
    write_overview(directory, build_scene_overview(env, executor, instruction, oracle=oracle), phase)


def main():
    """Reset-only operator preview using worker's environment setup; no planner."""
    import argparse
    import contextlib
    import json
    import sys
    from types import SimpleNamespace
    from pathlib import Path
    from benchmarks.attention_harness.workspace_paths import get_str
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument('--task', default='pick_place_counter_to_cabinet')
    parser.add_argument('--seed', type=int, default=101)
    parser.add_argument('--config', type=Path, help='Use an existing worker config for exact scene-reset settings')
    args = parser.parse_args()
    sys.path[:0] = [get_str('sim.robocasa_root'), get_str('sim.robosuite_root')]
    with contextlib.redirect_stdout(sys.stderr):
        from benchmarks.attention_harness.dev_tasks import get_task
        from benchmarks.attention_harness.robocasa365.config import EXPECTED
        from .environment import create_env
        from .scene_instruction import scene_instruction
        from openarm365.environment import validate_physical_model, configure_display_camera
        task = get_task(args.task)
        c = json.loads(args.config.read_text()) if args.config else dict(EXPECTED, task_id=task.task_id,
            task_prompt=task.task_prompt, official_env=task.official_env, seed=args.seed,
            scene_reset_seed=args.seed, layout_id=11, style_id=34, horizon=9600)
        # Fixture profiles need their own camera setup/validation in worker.main.
        if c.get('task_id') != 'pick_place_counter_to_cabinet' or c.get('test_fixture'):
            raise ValueError('preview supports unmodified counter-to-cabinet scenes only')
        env = create_env(c['official_env'], robots='OpenArm365', seed=c['seed'],
            obj_instance_split=c['obj_instance_split'], layout_and_style_ids=[(c['layout_id'],c['style_id'])],
            camera_widths=128, camera_heights=128, randomize_cameras=False, generative_textures=None,
            control_freq=c['control_freq'], horizon=c['horizon'],
            **({'scene_reset_seed':c['scene_reset_seed']} if 'scene_reset_seed' in c else {}))
        try:
            env.reset(); validate_physical_model(env); configure_display_camera(env)
            # Oracle's state fingerprint only needs these executor counters; preview issues no actions.
            text = build_scene_overview(env, SimpleNamespace(sequence=0,physics_steps=0,held=None),
                                        scene_instruction(env,c)['instruction'])
        finally: env.close()
    print(text)


if __name__ == '__main__':main()
