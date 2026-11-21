#!/usr/bin/env python3
"""Eval/native precision of existing Agent runs, from their records only (standard eval-vs-native-success v1, section 3):
of the versions Eval passed, how many the simulator also scored as success on the run's own seed.

Reads <root>/**/cells/<cell>/agent/private/versions/v*.json (one row per version, written by dev_agent_loop) and the
experiment manifest for the task and seed. Read-only; safe next to a running experiment.

    python scripts/attentionbench/eval_native_precision.py --label 8920 /home/.../cross-seed-8920/daily [--json out.json]
"""
import argparse
import collections
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def runs(root):
    for versions in sorted(Path(root).glob('**/cells/*/agent/private/versions')):
        cell = versions.parents[2]
        exp_dir = cell.parents[1]
        manifest = {}
        for m in (exp_dir/'manifest.json',):
            if m.is_file():
                try:
                    manifest = json.loads(m.read_bytes())
                except ValueError:
                    pass
        meta = next((c for c in manifest.get('cells', []) if c.get('key') == cell.name), {})
        rows = []
        for p in sorted(versions.glob('v*.json')):
            try:
                rows.append(json.loads(p.read_bytes()))
            except ValueError:
                pass
        yield dict(experiment=exp_dir.name, cell=cell.name, task=meta.get('task_id'), seed=meta.get('seed'),
                   eval_model=manifest.get('eval_model'), created=manifest.get('created_at'), rows=rows)


def main():
    from benchmarks.attention_harness.dev_native_criteria import precision
    a = argparse.ArgumentParser()
    a.add_argument('roots', nargs='+')
    a.add_argument('--label', default='')
    a.add_argument('--json', type=Path)
    args = a.parse_args()
    out, by_task = [], collections.defaultdict(lambda: [0, 0])
    for root in args.roots:
        for r in runs(root):
            p = precision(r['rows'])
            row = dict({k: v for k, v in r.items() if k != 'rows'}, **p, host=args.label)
            out.append(row)
            by_task[r['task']][0] += p['eval_pass']; by_task[r['task']][1] += p['eval_pass_native_success']
    total_pass = sum(r['eval_pass'] for r in out); total_both = sum(r['eval_pass_native_success'] for r in out)
    summary = dict(host=args.label, runs=len(out), versions=sum(r['versions'] for r in out), eval_pass=total_pass,
                   eval_pass_native_success=total_both, ratio=(total_both/total_pass) if total_pass else None,
                   by_task={t: dict(eval_pass=v[0], eval_pass_native_success=v[1], ratio=(v[1]/v[0]) if v[0] else None)
                            for t, v in sorted(by_task.items(), key=lambda x: str(x[0]))})
    if args.json:
        args.json.write_text(json.dumps(dict(summary=summary, runs=out), ensure_ascii=False, indent=1))
    for r in out:
        if r['eval_pass']:
            print(f"{r['host']} {r['experiment']} {r['task']}:{r['seed']} versions={r['versions']} eval_pass={r['eval_pass']} "
                  f"also_native={r['eval_pass_native_success']} ratio={r['ratio']:.2f} pass_but_native_fail={r['eval_pass_native_fail']}")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
