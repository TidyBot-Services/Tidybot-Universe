"""Real, unstepped scene-0 Overview pictures for the official Franka target50.

Run --all in the simulation Python to write all pictures and the separate manifest.
Goal pictures: the scene is photographed first, then moved into a goal state by franka_goals (objects
placed, fixtures set, appliances switched on) and kept only if native success is True after settling with hold
actions. Where no honest goal state exists the card keeps "Goal picture not available" (franka_goals.unavailable).
Local official demonstrations are only a fallback (none are downloaded). Goal pictures are examples, not the start.
--task ID prints one task's JSON without writing; add --write to save and upsert it.
Every task renders in a fresh subprocess. Importing this module needs no simulator.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'benchmarks/attention_harness/ui/tasks/franka'
SCHEMA = 'attentionbench.task-picker.franka.v1'
SEED, SCENE_INDEX, SCENE_COUNT = 7, 0, 3
WIDTH, HEIGHT = 960, 540
CAMERA = 'robot0_agentview_center'
MAX_JPEG_BYTES = 80_000  # <= 4 MB for 50 JPEGs, plus the small manifest
RESULT_PREFIX = 'FRANKA_PICTURE '
TEXT_PATH = ROOT / 'benchmarks/attention_harness/franka365/task_text.json'


def task_text(task_id):
    return json.loads(TEXT_PATH.read_text(encoding='utf-8'))[task_id]


def task_entry(task, instruction='', *, reason=None):
    """Assemble public metadata, including honest text-only entries on failure."""
    pictured = reason is None
    text = task_text(task.id)
    seed = dict(seed=SEED, pictures=pictured,
                start=f'franka/{task.id}-start.jpg' if pictured else None, done=None,
                alt_start=('Example scene (seed 7), scene 1 of 3 · '
                           + instruction) if instruction else '',
                alt_done='', marks=[], sentence=text['sentence'],
                rule='Success is checked by the official task in each of the three scenes.')
    if not pictured:
        seed['reason'] = reason
    return dict(task_id=task.id, env_name=task.env_name, **text, rule=seed['rule'], seeds=[seed])


def official_datasets(task):
    """Only local paths registered upstream; never download or use arbitrary lookalikes."""
    from robocasa.utils.dataset_registry_utils import get_ds_path
    seen = set()
    for split in ('pretrain', 'target'):
        for source in ('human', 'mg'):
            registered = get_ds_path(task.env_name, source=source, split=split)
            if not registered:
                continue
            path = Path(registered).expanduser()
            candidates = ([path] if (path / 'extras/dataset_meta.json').is_file() else [])
            # Older official downloads use HDF5 beside the registered LeRobot folder.
            if path.parent.is_dir():
                candidates += sorted(path.parent.glob('*.hdf5'))
            for candidate in candidates:
                if candidate.resolve() not in seen:
                    seen.add(candidate.resolve())
                    yield candidate, dict(split=split, source=source)


def demo_final_states(path):
    """Read the official playback metadata and final state, without action replay."""
    if path.is_dir():
        from robocasa.utils import lerobot_utils as lu
        meta = lu.get_env_metadata(path)
        for episode in lu.get_episodes(path):
            index = int(episode.name.split('_')[-1])
            states = lu.get_episode_states(path, index)
            if len(states):
                yield meta, episode.name, dict(model=lu.get_episode_model_xml(path, index),
                    ep_meta=json.dumps(lu.get_episode_meta(path, index)), states=states[-1])
    else:
        import h5py
        with h5py.File(path, 'r') as dataset:
            meta = json.loads(dataset['data'].attrs['env_args'])
            for name, episode in sorted(dataset['data'].items()):
                if 'states' in episode and len(episode['states']):
                    yield meta, name, dict(model=episode.attrs['model_file'],
                        ep_meta=episode.attrs.get('ep_meta', '{}'), states=episode['states'][-1])


def render_goal(task, out, write):
    """Reuse upstream dataset playback and native success; never arrange a goal by hand."""
    import robosuite
    from robocasa.scripts.dataset_scripts.playback_dataset_hdf5 import reset_to
    found = False
    for path, provenance in official_datasets(task):
        found = True
        try:
            for meta, episode, state in demo_final_states(path):
                kwargs = dict(meta['env_kwargs'])
                if meta['env_name'] != task.env_name or kwargs.get('robots') not in ('PandaOmron', ['PandaOmron']):
                    continue
                kwargs.update(env_name=task.env_name, has_renderer=False, has_offscreen_renderer=True,
                    use_camera_obs=False, camera_names=[CAMERA], camera_widths=WIDTH,
                    camera_heights=HEIGHT, randomize_cameras=False)
                env = robosuite.make(**kwargs)
                try:
                    reset_to(env, state)
                    env.sim.forward()
                    if not env._check_success():
                        continue
                    jpeg = overview_jpeg(env)
                finally:
                    env.close()
                if write:
                    (out / f'{task.id}-done.jpg').write_bytes(jpeg)
                return dict(done=f'franka/{task.id}-done.jpg',
                    alt_done='Example from an official demonstration (not this scene).',
                    goal_source=dict(kind='official_demonstration', episode=episode, **provenance))
        except Exception:
            traceback.print_exc(file=sys.stderr)
    return dict(goal_reason=('No local official demonstration final state passed native success.' if found
                             else 'No local official demonstration dataset available.'))


def teleport_goal(task, env):
    """Teleport the already photographed scene into its goal state; a picture only if native success holds.

    The numbered marks are projected from the start state (before) and the goal box (after), so both happen here."""
    result = {}
    try:
        sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None
        from scripts.attentionbench import franka_goals
        from scripts.attentionbench.franka_goals import marks
        try:
            plan = marks.prepare(env, task.id)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            plan = None
        ok, info = franka_goals.run_goal(env, task.id)
        if plan:
            try:
                result['marks'] = marks.finish(env, plan, ok)
                result['step_texts'], result['sentence'] = marks.texts(task.id)
            except Exception:
                traceback.print_exc(file=sys.stderr)
        if not ok:
            result['reason'] = info.get('reason', 'The goal state did not pass native success.')
            return result
        jpeg = overview_jpeg(env)
        if not env._check_success():
            result['reason'] = 'The goal state did not stay successful while rendering.'
            return result
        result['jpeg'] = jpeg
        return result
    except Exception:
        traceback.print_exc(file=sys.stderr)
        result.setdefault('reason', 'The goal-state teleport failed.')
        return result


def overview_jpeg(env):
    import numpy as np
    from PIL import Image
    raw = np.asarray(env.sim.render(width=WIDTH, height=HEIGHT, camera_name=CAMERA, depth=False))
    if raw.shape != (HEIGHT, WIDTH, 3) or raw.dtype != np.uint8:
        raise ValueError(f'Unexpected Overview RGB: {raw.shape}, {raw.dtype}')
    return encode_jpeg(Image.fromarray(raw[::-1].copy()))


def manifest(entries):
    return dict(schema=SCHEMA, seed=SEED, scene_index=SCENE_INDEX, tasks=list(entries))


def encode_jpeg(image):
    """Keep native dimensions, starting at quality 72; never publish an oversize JPEG."""
    for quality in (72, 68, 64, 60, 56, 52, 48, 44, 40, 36, 32, 28, 24):
        out = io.BytesIO()
        image.save(out, format='JPEG', quality=quality, optimize=True, progressive=True)
        raw = out.getvalue()
        if len(raw) <= MAX_JPEG_BYTES:
            return raw
    raise ValueError('JPEG exceeds the 80 KB picture budget')


def render_task(task, out, write, keep_start=False):
    # All simulator / bitmap imports stay in the per-task child, never the module's pure helpers.
    instruction, stage = '', 'sampling'
    try:
        from benchmarks.attention_harness.franka365.scenes import sample_scenes, attempt_scenes
        from benchmarks.attention_harness.franka365.environment import create_env

        record = attempt_scenes(sample_scenes(task.env_name, SCENE_COUNT, SEED))[SCENE_INDEX]
        instruction = record['instruction']
        stage = 'rebuild/render'
        env = create_env(record, camera_width=WIDTH, camera_height=HEIGHT)
        try:
            env.sim.forward()  # The start picture: no step, hold action, settling or manipulation.
            jpeg = overview_jpeg(env)
            goal = teleport_goal(task, env)  # only after the start picture is taken
        finally:
            env.close()
        if write:
            stage = 'write'
            out.mkdir(parents=True, exist_ok=True)
            if not (keep_start and (out / f'{task.id}-start.jpg').is_file()):
                (out / f'{task.id}-start.jpg').write_bytes(jpeg)
        entry = task_entry(task, instruction)
        if goal.get('marks'):
            entry['seeds'][0]['marks'] = goal['marks']
            if len(goal['marks']) > 1 and goal.get('sentence'):
                # Same wording as the marks' numbers: "① ..., ② ..." and the step list under the description.
                entry['sentence'] = entry['seeds'][0]['sentence'] = goal['sentence']
                entry['seeds'][0]['step_texts'] = goal['step_texts']
        # Goal failure must not discard a valid start picture.
        if goal.get('jpeg'):
            if write:
                (out / f'{task.id}-done.jpg').write_bytes(goal['jpeg'])
            entry['seeds'][0].update(done=f'franka/{task.id}-done.jpg', goal_source=dict(kind='goal_teleport'),
                alt_done='Example goal state (seed 7, scene 1 of 3), reached by moving the objects directly; '
                         'the official success check passes.')
        else:
            try:
                entry['seeds'][0].update(render_goal(task, out, write))
            except Exception:
                traceback.print_exc(file=sys.stderr)
            entry['seeds'][0]['goal_reason'] = goal['reason']
        if write and not entry['seeds'][0]['done']:
            (out / f'{task.id}-done.jpg').unlink(missing_ok=True)
        return entry
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        # Tracebacks go to the caller, never into the public manifest (host paths, etc.).
        return task_entry(task, instruction, reason=f'{stage}: {type(exc).__name__}')


def fresh(task, out, write, keep_start=False):
    command = [sys.executable, '-B', str(Path(__file__).resolve()),
               '--render-task', task.id, '--out', str(out)]
    if write:
        command.append('--write')
    if keep_start:
        command.append('--keep-start')
    try:
        result = subprocess.run(command, cwd=ROOT, env=os.environ | {
            'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1', 'OMP_NUM_THREADS': '1',
        }, text=True, capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return task_entry(task, reason='render subprocess timed out')
    if result.stderr:
        print(result.stderr, file=sys.stderr, end='')
    line = next((line for line in reversed(result.stdout.splitlines())
                 if line.startswith(RESULT_PREFIX)), None)
    if result.returncode or line is None:
        return task_entry(task, reason=f'render subprocess exited {result.returncode} without a result')
    return json.loads(line[len(RESULT_PREFIX):])


def write_manifest(out, entries):
    out.mkdir(parents=True, exist_ok=True)
    # Generated metadata stays small even when all 50 tasks have demo provenance.
    (out / 'manifest.json').write_text(
        json.dumps(manifest(entries), separators=(',', ':'), ensure_ascii=False) + '\n', encoding='utf-8')


def size_report(out):
    files = sorted(out.glob('*.jpg')) + ([out / 'manifest.json'] if (out / 'manifest.json').is_file() else [])
    sizes = [(p.name, p.stat().st_size) for p in files]
    biggest = max(sizes, key=lambda row: row[1], default=('none', 0))
    print(f'Size report: {sum(size for _, size in sizes):,} total bytes; '
          f'max file {biggest[0]} ({biggest[1]:,} bytes)', file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--all', action='store_true', help='render and write all 50 tasks sequentially')
    mode.add_argument('--task', metavar='ID', help='print JSON; writes only with --write')
    mode.add_argument('--render-task', metavar='ID', help=argparse.SUPPRESS)
    parser.add_argument('--write', action='store_true', help='save a --task picture and update its manifest entry')
    parser.add_argument('--keep-start', action='store_true',
                        help='keep existing start pictures byte-for-byte; only (re)make goal pictures')
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args(argv)
    args.out = args.out.resolve()
    # Upstream registration may print diagnostics. Keep --task stdout valid JSON.
    with redirect_stdout(sys.stderr):
        from benchmarks.attention_harness.franka365.tasks import TASKS
    by_id = {task.id: task for task in TASKS}
    wanted = args.task or args.render_task
    if wanted and wanted not in by_id:
        parser.error(f'Not an official Franka task: {wanted}')
    if args.render_task:
        print(RESULT_PREFIX + json.dumps(render_task(by_id[wanted], args.out, args.write, args.keep_start), ensure_ascii=False))
        return 0

    selected = TASKS if args.all else [by_id[wanted]]
    write = args.all or args.write
    entries = {}
    if args.task and write and (args.out / 'manifest.json').is_file():
        previous = json.loads((args.out / 'manifest.json').read_text(encoding='utf-8'))
        if previous.get('schema') != SCHEMA:
            parser.error('Refusing to update a non-Franka manifest')
        entries = {row['task_id']: row for row in previous['tasks']}
    failed = 0
    for task in selected:
        row = fresh(task, args.out, write, args.keep_start)
        entries[task.id] = row
        pictured = row['seeds'][0]['pictures']
        if not pictured:
            failed += 1
            if write:
                (args.out / f'{task.id}-start.jpg').unlink(missing_ok=True)
        if args.task:
            print(json.dumps(row, ensure_ascii=False))
        else:
            print(task.id, 'OK' if pictured else row['seeds'][0]['reason'], flush=True)
        if write:
            # Checkpoint each task, so an interrupted all-task build has an honest manifest.
            write_manifest(args.out, [entries[t.id] for t in TASKS if t.id in entries])
    if write:
        size_report(args.out)
    print(f'{len(selected) - failed}/{len(selected)} tasks pictured; {failed} failures', file=sys.stderr)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
