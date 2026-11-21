#!/usr/bin/env python3
"""Build openarm365_dev_v2/success_conditions/native-criteria-v1.json: one Eval-only success-criteria document per
(task, seed) for every task in the live cross-seed pool, seeds 101-125 (standard eval-vs-native-success v1).

Each pair runs `python -m openarm365_dev_v2.native_criteria <task> <seed>` in a fresh simulator process (the real-run
scene), a few at a time under nice 19. The same pass records the start-of-episode verdict (seed-screening v1.4: a seed
that is already a success after reset is not a valid task).

    nice -n 19 env MUJOCO_GL=egl PYTHONPATH=$PWD <sim python> scripts/attentionbench/extract_native_criteria.py --jobs 3
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT/'openarm365_dev_v2/success_conditions/native-criteria-v1.json'
SEEDS = range(101, 126)


def pool_tasks():
    from benchmarks.attention_harness.dev_agent_cross_seed import POOL_FILE
    return sorted(json.loads(POOL_FILE.read_bytes())['tasks']), POOL_FILE


def one(task, seed, python, timeout):
    env = dict(os.environ, MUJOCO_GL=os.environ.get('MUJOCO_GL', 'egl'), PYTHONPATH=str(ROOT))
    try:
        p = subprocess.run(['nice', '-n', '19', python, '-m', 'openarm365_dev_v2.native_criteria', task, str(seed)],
                           cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout)
        line = next((l for l in p.stdout.splitlines() if l.startswith('@@CRITERIA@@')), None)
        if line is None:
            return dict(task_id=task, seed=seed, error=f'no output (exit {p.returncode}): {p.stderr[-800:]}')
        return json.loads(line[len('@@CRITERIA@@'):])
    except subprocess.TimeoutExpired:
        return dict(task_id=task, seed=seed, error=f'timeout {timeout}s')


def main():
    from openarm365_dev_v2.native_criteria import SCHEMA, digest, extractor_sha256
    a = argparse.ArgumentParser()
    a.add_argument('--jobs', type=int, default=3)
    a.add_argument('--python', default=sys.executable)
    a.add_argument('--timeout', type=int, default=600)
    a.add_argument('--tasks', nargs='*')
    a.add_argument('--out', type=Path, default=OUT)
    args = a.parse_args()
    tasks, pool_file = pool_tasks()
    tasks = args.tasks or tasks
    pairs = [(t, s) for t in tasks for s in SEEDS]
    entries, errors = {}, {}
    with cf.ThreadPoolExecutor(args.jobs) as ex:
        futures = {ex.submit(one, t, s, args.python, args.timeout): (t, s) for t, s in pairs}
        for n, f in enumerate(cf.as_completed(futures), 1):
            t, s = futures[f]
            d = f.result()
            key = f'{t}:{s}'
            if d.get('error'):
                errors[key] = d['error']
            else:
                d['sha256'] = digest(d)
                entries[key] = d
            print(f'[{n}/{len(pairs)}] {key} ' + ('ERROR ' + d['error'][:120] if d.get('error') else
                  f"complete={d['complete']} initial={d['initial'].get('scored_success')}"), flush=True)
    pool = json.loads(pool_file.read_bytes())
    initial = sorted(k for k, d in entries.items() if d['initial'].get('scored_success'))
    in_pool = {t: set(pool['tasks'][t]['seeds']) for t in pool['tasks']}
    doc = dict(schema=SCHEMA + '.resource', generated=datetime.datetime.now().isoformat(timespec='seconds'),
               extractor_sha256=extractor_sha256(), pool_file=pool_file.name,
               pool_sha256=hashlib.sha256(pool_file.read_bytes()).hexdigest(),
               seeds=[SEEDS.start, SEEDS.stop - 1], tasks=tasks, entries=dict(sorted(entries.items())),
               errors=dict(sorted(errors.items())),
               incomplete=sorted(k for k, d in entries.items() if not d['complete']),
               initial_success=initial,
               initial_success_in_pool=[k for k in initial if int(k.split(':')[1]) in in_pool.get(k.split(':')[0], ())])
    args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + '\n')
    print(json.dumps(dict(entries=len(entries), errors=len(errors), incomplete=doc['incomplete'],
                          initial_success=initial, initial_success_in_pool=doc['initial_success_in_pool']), ensure_ascii=False))


if __name__ == '__main__':
    main()
