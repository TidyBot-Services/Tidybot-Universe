"""Base-path check for the seeds seed_ik.py found endpoint-feasible (standard v1.3, section 4.6).

For every step of a seed the chosen base pose (dx, dy, yaw in the start base frame) must be reachable by the executor's own base
motion check (openarm365_dev.base_motion.check_chassis_path, same collision detection and clearance) driving a straight line from
the start, split into the executor's per-call limits; the end pose must be clear too. A seed whose chosen poses all pass is
feasible (path_checked). A blocked pose only means this straight route fails: the seed stays pending (another pose or a
multi-segment route might work), it is never judged infeasible from this check.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs', required=True, type=Path)
    p.add_argument('--ik', required=True, type=Path, nargs='+', help='folders with seed-<task>.json; files are updated in place')
    p.add_argument('--robot-config', required=True, type=Path)
    args = p.parse_args(argv)
    import yaml
    from . import reachability_map as reach
    binding = yaml.safe_load(args.robot_config.read_text())['service']['native_chassis']
    for folder in args.ik:
        for path in sorted(Path(folder).glob('seed-*.json')):
            data = json.loads(path.read_text())
            for row in data['rows']:
                if row['verdict'] != 'feasible':
                    continue
                job = json.loads((args.jobs/f"{row['task']}-{row['seed']}.json").read_text())
                world = job['world']['cuboids']
                checks = {}
                for step in row['steps']:
                    delta = tuple(step['delta'])
                    if delta not in checks:
                        checks[delta] = (dict(path_clear=True, endpoint_clear=True, steps_required=0) if delta == (0., 0., 0.)
                                         else reach.chassis_check(world, binding, delta))
                bad = {str(d): c for d, c in checks.items() if not (c['path_clear'] and c['endpoint_clear'])}
                row['base_path'] = dict(checked=True, poses=[list(d) for d in checks], blocked=bad)
                row['path_verdict'] = 'path_clear' if not bad else 'path_blocked'
                print(json.dumps(dict(task=row['task'], seed=row['seed'], path=row['path_verdict'], poses=len(checks),
                                      reasons=[(c.get('path_reason') or c.get('endpoint_reason') or '')[:90] for c in bad.values()]),
                                 ensure_ascii=False), flush=True)
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
            tmp.replace(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
