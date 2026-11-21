#!/usr/bin/env python3
"""Build the cross-seed pool file and the screening report from seed_ik.py results (standards/seed-screening.md v1).

Three tiers per (task, seed): feasible, pending (timeout, no solution found but not exhausted, tool error, or endpoint IK only)
and infeasible (hard physical reason only: reset physics error, object wider than the gripper with no narrow slice and no rim
grasp). Standard v1.3: a seed is usable unless it is proven impossible, so the pool is feasible + pending; "feasible" also needs
the executor's own base-path check (section 4.6), which this screen does not do, so no seed is "feasible" yet. The seeds whose
endpoint IK worked are listed as endpoint_ik_ok for a later path check. Sink is screened from the reset stage plus its 11-20 IK.
The pool is refused unless the 15 hard regression pairs are not infeasible.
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


def sink_rows(path, old):
    """Sink (11-20 IK with carry for 6 seeds) by the v1.3 tiers. Only a reset physics error is proven impossible: an object wider than
    the opening may still be grasped at its rim (mug, teapot, jug, jar) and the start-clearance rule was a screening choice, not physics."""
    ik_ok = set(old['tasks'][SINK]['seeds'])
    out = {}
    for r in json.loads(Path(path).read_text())['rows']:
        seed, verdict = r['seed'], r['verdict']
        if r.get('error') and 'FatalError' in r['error']:
            tier = 'infeasible:reset_error'
        elif seed in ik_ok:
            tier = 'pending:endpoint_ik_ok_no_path_check'
        elif verdict == 'infeasible:width_over_opening':
            tier = 'pending:wider_than_opening_rim_grasp_not_evaluated'
        elif verdict.startswith('infeasible:start_clearance'):
            tier = 'pending:start_clearance_under_3mm'
        else:
            tier = 'pending:endpoint_ik_not_found_11-20'
        out[seed] = dict(task=SINK, seed=seed, verdict=tier, host='local', endpoint_ik_ok=seed in ik_ok, error=r.get('error'))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ik', type=Path, nargs='+', required=True, help='folders with seed-<task>.json (local, qifei)')
    p.add_argument('--jobs', type=Path, required=True)
    p.add_argument('--old-pool', type=Path, required=True)
    p.add_argument('--regression', type=Path, required=True)
    p.add_argument('--out-pool', type=Path, required=True)
    p.add_argument('--out-report', type=Path, required=True)
    p.add_argument('--determinism', type=Path, required=True)
    p.add_argument('--sink-reset', type=Path, required=True, help='task_screen reset-stage file of the sink task (11-21)')
    p.add_argument('--date', default='2026-11-22')
    args = p.parse_args(argv)
    if args.out_pool.exists() or args.out_report.exists():
        p.error('refusing to overwrite')
    old = json.loads(args.old_pool.read_text())
    rows = load(args.ik)
    rows[SINK] = sink_rows(args.sink_reset, old)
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
            if ok and verdict != 'feasible':                       # no endpoint-IK success (timeout, tool error, not reached)
                soft.append(dict(task=item['task'], seed=item['seed'], verdict=verdict))
        if not ok:
            failed.append(dict(task=item['task'], seed=item['seed'], verdict=verdict))
    determinism = json.loads(args.determinism.read_text())
    cfg = settings()
    tasks, lines = {}, []
    for task in sorted(rows):
        tiers = collections.defaultdict(list)
        for seed, r in sorted(rows[task].items()):
            # v1.3: 'feasible' needs endpoint IK for every step AND a clear base path (seed_path.py) to the chosen poses
            tier = ('infeasible' if r['verdict'].startswith('infeasible') else
                    'feasible' if r['verdict'] == 'feasible' and r.get('path_verdict') == 'path_clear' else 'pending')
            tiers[tier].append(seed)
            if r['verdict'] == 'feasible' or r.get('endpoint_ik_ok'):    # incl. the path-checked ones
                tiers['endpoint_ik_ok'].append(seed)
        pool = sorted(tiers['feasible'] + tiers['pending'])
        unregistered = []
        if task == SINK:        # a sink seed can only run with its scene fingerprint in the contract (both machines): the 11-20 six
            registered = set(old['tasks'][SINK]['seeds'])
            unregistered = [x for x in pool if x not in registered]
            pool = [x for x in pool if x in registered]
            tiers['pending'] = [x for x in tiers['pending'] if x in registered]
        tasks[task] = dict(seeds=pool, feasible=tiers['feasible'], pending=tiers['pending'], infeasible=tiers['infeasible'],
                           endpoint_ik_ok=sorted(tiers['endpoint_ik_ok']),
                           **(dict(unregistered=unregistered, unregistered_note='pending seeds with no scene fingerprint in the contract: not usable until built on both machines') if unregistered else {}),
                           **({} if len(pool) >= 2 else dict(note='fewer than 2 usable seeds: no cross-seed confirmation')))
        lay = layouts(args.jobs, task)
        lines += [f'## {task}', '', f'可行 {len(tiers["feasible"])}（端点 IK 通过且底座直线路径通畅）、待定 {len(tiers["pending"])}（也进池子；其中端点 IK 通过 {len(tiers["endpoint_ik_ok"])} 个：{sorted(tiers["endpoint_ik_ok"])}）、确定不可行 {len(tiers["infeasible"])}。池子 {pool}'
                  + ('' if len(pool) >= 2 else '（不足 2 个：不开多场景确认）'),
                  *([f'待定但没有场景指纹、暂不能用（要先在两台机器上建指纹）：{unregistered}'] if unregistered else []),
                  f'同一厨房检查（世界坐标，{lay[0]} 个 seed）：固定装置位置与多数 seed 一致的比例，平均 {lay[1]:.0%}，最低 {lay[2]:.0%}。', '',
                  '| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |', '| ---: | --- | --- | --- | --- |']
        for seed, r in sorted(rows[task].items()):
            fail = next((s for s in r.get('steps', []) if not s['passed']), None)
            why = ((r.get('error') or '')[:70] if not fail else f"step{fail['index']} {fail['step']['type']}: {fail.get('reason') or fail.get('note')}")
            tier = '可行' if r['verdict'] == 'feasible' else '不可行' if r['verdict'].startswith('infeasible') else '待定'
            lines.append(f"| {seed} | {tier} | {r['verdict']} | {r.get('host', '')} | {why} |")
        lines.append('')
    pool_doc = dict(schema=old['schema'], screened=args.date, scene_contract=old['scene_contract'],
                    screen=dict(note='endpoint IK only; a feasible seed is physically usable, not a promise the task succeeds',
                                standard='standards/seed-screening.md v1.3', base_path_checked='straight route only, for seeds whose endpoint IK passed (seed_path.py, executor check_chassis_path, 20 mm clearance)', seeds='101-125', settings_sha256=cfg['sha256'], settings=cfg),
                    regression=dict(total=len(regression), failed=failed, pending_without_endpoint_ik=soft, all_pass=not failed,
                                    file_sha256=hashlib.sha256(args.regression.read_bytes()).hexdigest()),
                    determinism=dict(checked=len(determinism), identical=sum(1 for r in determinism if r['same']), different=[r for r in determinism if r['same'] is False]),
                    tasks=tasks)
    if failed:
        print(json.dumps(dict(regression_failed=failed), ensure_ascii=False, indent=1))
        return 2
    args.out_pool.write_text(json.dumps(pool_doc, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    summary = '\n'.join(f"| {t} | {len(v['seeds'])} | {len(v['feasible'])} | {len(v['pending'])} | {len(v['endpoint_ik_ok'])} | {len(v['infeasible'])} | {v['seeds']} |"
                        for t, v in sorted(tasks.items()))
    header = (f'# Cross-seed 池子筛查报告（{args.date}）\n\n依据 `standards/seed-screening.md` v1.3（“可行”= 端点 IK 通过且底座直线路径通畅；路径被挡的仍是待定，不是不可行）。筛查设置哈希 `{cfg["sha256"]}`。仅 dev seed 101–125。'
              f'硬回归 {len(regression)} 对全部在池子里、没有一对确定不可行（端点 IK 通过 {len(regression)-len(soft)} 对；其余 {len(soft)} 对没有 IK 结果：{soft}。按 v1.3 都是待定，因为没查底座路径）。确定性复查 {len(determinism)} 个 seed，{sum(1 for r in determinism if r["same"])} 个一致。池子 = 可行 + 待定；只排除确定不可行。\n\n'
              '| 任务 | 池子大小 | 可行 | 待定 | 其中端点 IK 通过 | 确定不可行 | 池子 |\n| --- | ---: | ---: | ---: | ---: | ---: | --- |\n' + summary + '\n\n')
    args.out_report.write_text(header + '\n'.join(lines))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
