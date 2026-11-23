"""Real, unstepped scene-0 Overview pictures for the official Franka target50.

Run --all in the simulation Python to write all pictures and the separate manifest.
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


def task_entry(task, instruction='', *, reason=None):
    """Assemble public metadata, including honest text-only entries on failure."""
    pictured = reason is None
    seed = dict(seed=SEED, pictures=pictured,
                start=f'franka/{task.id}-start.jpg' if pictured else None, done=None,
                alt_start=('Scene 1 of 3 · the first scene of every submission for this task · '
                           + instruction) if instruction else '',
                alt_done='', marks=[], sentence=[dict(text=instruction)] if instruction else [])
    if not pictured:
        seed['reason'] = reason
    return dict(task_id=task.id, env_name=task.env_name, seeds=[seed])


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


def render_task(task, out, write):
    # All simulator / bitmap imports stay in the per-task child, never the module's pure helpers.
    instruction, stage = '', 'sampling'
    try:
        from benchmarks.attention_harness.franka365.scenes import sample_scenes, attempt_scenes
        from benchmarks.attention_harness.franka365.environment import create_env
        import numpy as np
        from PIL import Image

        record = attempt_scenes(sample_scenes(task.env_name, SCENE_COUNT, SEED))[SCENE_INDEX]
        instruction = record['instruction']
        stage = 'rebuild/render'
        env = create_env(record, camera_width=WIDTH, camera_height=HEIGHT)
        try:
            env.sim.forward()  # No step, hold action, settling, or goal-state manipulation.
            raw = np.asarray(env.sim.render(width=WIDTH, height=HEIGHT, camera_name=CAMERA, depth=False))
            if raw.shape != (HEIGHT, WIDTH, 3) or raw.dtype != np.uint8:
                raise ValueError(f'Unexpected Overview RGB: {raw.shape}, {raw.dtype}')
            jpeg = encode_jpeg(Image.fromarray(raw[::-1].copy()))  # MuJoCo is bottom-up.
        finally:
            env.close()
        if write:
            stage = 'write'
            out.mkdir(parents=True, exist_ok=True)
            (out / f'{task.id}-start.jpg').write_bytes(jpeg)
        return task_entry(task, instruction)
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        # Tracebacks go to the caller, never into the public manifest (host paths, etc.).
        return task_entry(task, instruction, reason=f'{stage}: {type(exc).__name__}')


def fresh(task, out, write):
    command = [sys.executable, '-B', str(Path(__file__).resolve()),
               '--render-task', task.id, '--out', str(out)]
    if write:
        command.append('--write')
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
    (out / 'manifest.json').write_text(
        json.dumps(manifest(entries), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def size_report(out):
    files = sorted(out.glob('*-start.jpg')) + ([out / 'manifest.json'] if (out / 'manifest.json').is_file() else [])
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
        print(RESULT_PREFIX + json.dumps(render_task(by_id[wanted], args.out, args.write), ensure_ascii=False))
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
        row = fresh(task, args.out, write)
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
