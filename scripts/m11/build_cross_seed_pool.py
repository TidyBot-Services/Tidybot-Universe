#!/usr/bin/env python3
"""Build the cross-seed pool file and the screening report from seed_ik.py results (standards/seed-screening.md v1).

Three tiers per (task, seed): feasible, pending (timeout, no solution found but not exhausted, tool error) and infeasible (hard
physical reason only: reset physics error, object wider than the gripper with no narrow slice). v1.2 of the standard: a seed is
usable unless it is proven impossible, so the pool is feasible + pending; infeasible seeds are listed and excluded. The pool is
refused unless the 15 hard regression pairs (standards/seed-screening.md section 3) are not infeasible. Sink keeps its 11-20 pool.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SINK = 'pick_place_counter_to_sink'
DIAG = ROOT/'benchmarks/attention_harness/diagnostics'
# Hard regression (v1.1/v1.2): every real-run native success, plus the 10-30 seeds whose make_env scene equals the real-run scene.
SCENE_MATCH = {('close_blender_lid', 101), ('close_blender_lid', 102), ('close_blender_lid', 103), ('coffee_setup_mug', 101),
               ('prepare_coffee', 102), ('turn_off_stove', 101)}
SOURCES = ('seed_jobs.py', 'seed_ik.py', 'scene_screen.py', 'reachability_map.py')


def settings():
    """Everything that decides a verdict: the rule version, the constants, and the digest of every source file involved."""
    from benchmarks.attention_harness.diagnostics import seed_ik
    v3 = DIAG/'screen_v3_1030'
    files = {f'screen_v3_1030/{p.name}': hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(v3.iterdir())
             if p.suffix in ('.py', '.npz') and p.name != '__init__.py'}
    files.update({n: hashlib.sha256((DIAG/n).read_bytes()).hexdigest() for n in SOURCES})
    constants = dict(rules='stage2-v3.3-20261030 steps/base poses/orientations (10-30), endpoint IK instead of ik_path planning',
                     scene='worker create_env path: obj_instance_split=pretrain, layout (11,34), fixture profile r5-fixture-20261031 for fixture tasks',
                     base='start-frame shifts -0.2..+0.15 m x +-1.6 m, plus RoboCasa stand-in-front-of-fixture pose +-0.4 m; placed directly, path not checked',
                     arm_long_action_m=0.30, base_step_limit_m=0.60, movable_objects_exempt=True, fixture_interaction_parts_exempt=True,
                     j7_margin_rad='not used', step_seconds=seed_ik.STEP_SECONDS, seed_seconds=seed_ik.SEED_SECONDS,
                     planner='cuRobo v2 official IK (deployment-05 lock)', dev_seeds=[101, 125])
    digest = hashlib.sha256(json.dumps(dict(constants=constants, files=files), sort_keys=True).encode()).hexdigest()
    return dict(constants=constants, files=files, sha256=digest)


def load(folders):
    rows = collections.defaultdict(dict)
    for folder in folders:
        for path in sorted(Path(folder).glob('seed-*.json')):
            data = json.loads(path.read_text())
            for r in data['rows']:
                old = rows[data['task']].get(r['seed'])
                if old is None or (old['verdict'] != 'feasible' and r['verdict'] == 'feasible'):
                    rows[data['task']][r['seed']] = r
    return rows


def layouts(jobs, task):
    """Same-kitchen check: fixture cuboids (not movable objects') in world coordinates, per seed, against the most common position
    of each cuboid across the task's seeds. Returns (seeds checked, mean fraction identical, lowest fraction)."""
    import numpy as np
    per_seed = {}
    for path in sorted(Path(jobs).glob(f'{task}-*.json')):
        job = json.loads(path.read_text())
        if job.get('error'):
            continue
        movable, inverse = set(job['movable_geoms']), np.linalg.inv(np.array(job['world']['planner_from_world']))
        per_seed[path.stem] = {c['name'].split(':', 2)[2]: tuple(np.round((inverse @ np.r_[c['center'], 1.])[:3], 3).tolist())
                               for c in job['world']['cuboids'] if int(c['name'].split(':', 2)[1]) not in movable}
    modal = {}
    for name in {n for v in per_seed.values() for n in v}:
        modal[name] = collections.Counter(v[name] for v in per_seed.values() if name in v).most_common(1)[0][0]
    shares = [sum(1 for n, pos in v.items() if modal.get(n) == pos)/max(len(v), 1) for v in per_seed.values()]
    return len(shares), (sum(shares)/len(shares) if shares else 0.), (min(shares) if shares else 0.)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ik', type=Path, nargs='+', required=True, help='folders with seed-<task>.json (local, qifei)')
    p.add_argument('--jobs', type=Path, required=True)
    p.add_argument('--old-pool', type=Path, required=True)
    p.add_argument('--regression', type=Path, required=True)
    p.add_argument('--out-pool', type=Path, required=True)
    p.add_argument('--out-report', type=Path, required=True)
    p.add_argument('--determinism', type=Path, required=True)
    p.add_argument('--date', default='2026-11-22')
    args = p.parse_args(argv)
    if args.out_pool.exists() or args.out_report.exists():
        p.error('refusing to overwrite')
    old = json.loads(args.old_pool.read_text())
    rows = load(args.ik)
    for path in sorted(args.jobs.glob('*.json')):     # seeds the IK stage did not reach: judged from the job alone
        task, _, seed = path.stem.rpartition('-')
        if int(seed) in rows[task]:
            continue
        job = json.loads(path.read_text())
        hard = next((st['note'] for st in job.get('steps', []) if st.get('hard')), None)
        verdict = ('infeasible:reset_error' if 'FatalError' in job['error'] else 'pending:job_error') if job.get('error') else \
                  'infeasible:too_wide_to_grasp' if hard else 'pending:not_screened_by_ik'
        rows[task][int(seed)] = dict(task=task, seed=int(seed), verdict=verdict, host='local', error=job.get('error') or hard)
    items = json.loads(args.regression.read_text())['items']
    regression = [i for i in items if any(x['kind'] == 'remote_native_success' for x in i['sources']) or (i['task'], i['seed']) in SCENE_MATCH]
    failed, soft = [], []
    for item in regression:
        if item['task'] == SINK:
            ok, verdict = item['seed'] in old['tasks'][SINK]['seeds'], 'in the 11-20 sink pool'
        else:
            row = rows.get(item['task'], {}).get(item['seed'])
            verdict = row['verdict'] if row else 'missing'
            ok = bool(row) and not verdict.startswith('infeasible')
            if ok and verdict != 'feasible':
                soft.append(dict(task=item['task'], seed=item['seed'], verdict=verdict))
        if not ok:
            failed.append(dict(task=item['task'], seed=item['seed'], verdict=verdict))
    determinism = json.loads(args.determinism.read_text())
    cfg = settings()
    tasks, lines = {}, []
    for task in sorted(rows):
        tiers = collections.defaultdict(list)
        for seed, r in sorted(rows[task].items()):
            tier = 'feasible' if r['verdict'] == 'feasible' else 'infeasible' if r['verdict'].startswith('infeasible') else 'pending'
            tiers[tier].append(seed)
        pool = sorted(tiers['feasible'] + tiers['pending'])
        tasks[task] = dict(seeds=pool, feasible=tiers['feasible'], pending=tiers['pending'], infeasible=tiers['infeasible'],
                           **({} if len(pool) >= 2 else dict(note='fewer than 2 usable seeds: no cross-seed confirmation')))
        lay = layouts(args.jobs, task)
        lines += [f'## {task}', '', f'可行 {len(tiers["feasible"])}、待定 {len(tiers["pending"])}（待定也进池子）、确定不可行 {len(tiers["infeasible"])}。池子 {pool}'
                  + ('' if len(pool) >= 2 else '（不足 2 个：不开多场景确认）'),
                  f'同一厨房检查（世界坐标，{lay[0]} 个 seed）：固定装置位置与多数 seed 一致的比例，平均 {lay[1]:.0%}，最低 {lay[2]:.0%}。', '',
                  '| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |', '| ---: | --- | --- | --- | --- |']
        for seed, r in sorted(rows[task].items()):
            fail = next((s for s in r.get('steps', []) if not s['passed']), None)
            why = ((r.get('error') or '')[:70] if not fail else f"step{fail['index']} {fail['step']['type']}: {fail.get('reason') or fail.get('note')}")
            tier = '可行' if r['verdict'] == 'feasible' else '不可行' if r['verdict'].startswith('infeasible') else '待定'
            lines.append(f"| {seed} | {tier} | {r['verdict']} | {r.get('host', '')} | {why} |")
        lines.append('')
    tasks[SINK] = dict(seeds=sorted(old['tasks'][SINK]['seeds']), source='11-20 scene_screen.py (reset + IK with carry), unchanged')
    pool_doc = dict(schema=old['schema'], screened=args.date, scene_contract=old['scene_contract'],
                    screen=dict(note='endpoint IK only; a feasible seed is physically usable, not a promise the task succeeds',
                                standard='standards/seed-screening.md v1', seeds='101-125', settings_sha256=cfg['sha256'], settings=cfg),
                    regression=dict(total=len(regression), failed=failed, pending_but_in_pool=soft, all_pass=not failed,
                                    file_sha256=hashlib.sha256(args.regression.read_bytes()).hexdigest()),
                    determinism=dict(checked=len(determinism), identical=sum(1 for r in determinism if r['same']), different=[r for r in determinism if r['same'] is False]),
                    tasks=tasks)
    if failed:
        print(json.dumps(dict(regression_failed=failed), ensure_ascii=False, indent=1))
        return 2
    args.out_pool.write_text(json.dumps(pool_doc, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    summary = '\n'.join(f"| {t} | {len(v['seeds'])} | {len(v.get('feasible', v['seeds']))} | {len(v.get('pending', []))} | {len(v.get('infeasible', []))} | {v['seeds']} |"
                        for t, v in sorted(tasks.items()))
    header = (f'# Cross-seed 池子筛查报告（{args.date}）\n\n依据 `standards/seed-screening.md` v1.2。筛查设置哈希 `{cfg["sha256"]}`。仅 dev seed 101–125。'
              f'硬回归 {len(regression)} 对全部进池子（其中 {len(soft)} 对是待定：{soft}）。确定性复查 {len(determinism)} 个 seed，{sum(1 for r in determinism if r["same"])} 个一致。池子 = 可行 + 待定；只排除确定不可行。\n\n'
              '| 任务 | 池子大小 | 其中可行 | 其中待定 | 确定不可行 | 池子 |\n| --- | ---: | ---: | ---: | ---: | --- |\n' + summary + '\n\n')
    args.out_report.write_text(header + '\n'.join(lines))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
