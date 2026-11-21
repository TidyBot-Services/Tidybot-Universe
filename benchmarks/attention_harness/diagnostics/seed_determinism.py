"""Rebuild two seeds per task through the real-run scene path and compare with the job seed_jobs.py wrote (world hash, object
poses, step list). A different answer means the scene is not a function of the seed and the screen says nothing about it."""
import argparse
import json
from pathlib import Path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tasks', required=True)
    p.add_argument('--seeds', default='103,118')
    p.add_argument('--jobs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--robot-config', type=Path, required=True)
    args = p.parse_args(argv)
    from benchmarks.attention_harness.dev_tasks import get_task, FIXTURE_TASKS
    from .seed_jobs import job_for
    rows = []
    for task in args.tasks.split(','):
        official = (FIXTURE_TASKS[task] if task in FIXTURE_TASKS else get_task(task)).official_env
        for seed in (int(s) for s in args.seeds.split(',')):
            first = json.loads((args.jobs/f'{task}-{seed}.json').read_text())
            if first.get('error'):
                rows.append(dict(task=task, seed=seed, same=None, note='job has a reset error'))
                continue
            again = json.loads(json.dumps(job_for(task, official, seed, args.robot_config, args.out.parent/'cache-determinism'), default=str))
            same = dict(world=first['world']['world_sha256'] == again['world']['world_sha256'], q0=first['q0'] == again['q0'],
                        steps=[s['step'] for s in first['steps']] == [s['step'] for s in again['steps']],
                        pairs=[len(s['pairs']) for s in first['steps']] == [len(s['pairs']) for s in again['steps']])
            rows.append(dict(task=task, seed=seed, same=all(same.values()), detail=same))
            print(json.dumps(rows[-1]), flush=True)
    args.out.write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
