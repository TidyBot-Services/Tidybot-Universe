"""Cross-seed confirmation (11-20): a native success on the run's own seed is re-run, with the SAME policy.py,
on 2 extra seeds drawn at random from a screened per-task pool. 3/3 solves the run. Anything less sends Dev the
failure reason and step only. Extra runs are not charged (no version, execution, wall or no-progress time)."""
import hashlib
import json
from pathlib import Path
import random
import re
import time

EXTRA = 2
REDRAWS = 2
# Passes needed out of 1 + EXTRA scenes (the run's own scene counts) for the run to END. Frozen into each run's
# cross_seed block at creation. 11-20 (user): 3. The first native success on the run's own scene is recorded
# separately (first_success_record) and counts the run as solved; the run goes on until this many scenes pass.
REQUIRED = 3
POOL_SEEDS = range(101, 126)          # development seeds only; held-out 1001+ never enter a pool
POOL_FILE = Path(__file__).resolve().parents[2] / 'openarm365_dev_v2/scene_contracts/cross-seed-pool-20261120.json'
POOL_SCHEMA = 'attentionbench.cross-seed-pool.v1'
# Written into task.json of runs that really run extra scenes (11-20, user).
SCENES_TEXT = ('This task is checked on this scene and on 2 other scenes with different objects and positions that you cannot see. '
               'Your code must work on all of them: do not hard-code coordinates or joint angles; '
               'locate the target (object, handle or button) with the sensors each time.')
ENV_STATUSES = frozenset({'condition_invalid', 'cancelled'})
EXTRA_SECONDS = 1920.

SAFE_REASON = {'timeout': 'the run ran out of time', 'failed': 'the policy or the robot stopped with an error',
               'completed': 'the task was not completed', 'cancelled': 'the run was cancelled'}


def scenes_for(manifest, validation=False):
    """The task.json sentence, only for runs that really run extra scenes (a frozen block)."""
    return SCENES_TEXT if manifest.get('cross_seed') and not validation else None


def load_pool(path=POOL_FILE):
    data = Path(path).read_bytes()
    pool = json.loads(data)
    if pool.get('schema') != POOL_SCHEMA:
        raise ValueError('cross_seed_pool_schema')
    for task, row in pool['tasks'].items():
        if any(type(s) is not int or s not in POOL_SEEDS for s in row['seeds']):
            raise ValueError('cross_seed_pool_seed_outside_dev_range: ' + task)
    return pool, hashlib.sha256(data).hexdigest()


def eligible(pool, task, dev_seed):
    row = pool['tasks'].get(task)
    return [s for s in (row['seeds'] if row else []) if s != dev_seed]


def draw(pool, task, dev_seed, request_key):
    """Random candidates, recorded in the run so it can be reproduced: EXTRA seeds plus REDRAWS spares.
    None when the task has too few reachable seeds (the run then goes single-seed and says so)."""
    seeds = eligible(pool, task, dev_seed)
    if len(seeds) < EXTRA:
        return None
    rng = random.Random(hashlib.sha256(f'cross-seed|{request_key}|{task}|{dev_seed}'.encode()).digest())
    rng.shuffle(seeds)
    return seeds[:EXTRA + REDRAWS]


def failure_text(trace, status):
    """The reason and the step, nothing else: no seed, coordinates, paths, images or log lines."""
    events = [e for e in (trace or []) if isinstance(e, dict)]
    bad = next((e for e in events if e.get('error') or e.get('status') not in (None, 'completed')), None)
    step = bad or (events[-1] if events else None)
    where = ('at step %d (%s)' % (int(step.get('sequence', events.index(step))) + 1, re.sub(r'[^A-Za-z0-9_.]', '', str(step.get('operation', 'unknown')))[:40])
             if step else 'before any robot step')
    reason = ('a robot step was rejected' if bad else SAFE_REASON.get(status, 'the task was not completed'))
    return f'{reason}, {where}'


def feedback(result):
    """What Dev reads. Failed scenes only, as text."""
    failures = [r for r in result['runs'] if r['outcome'] == 'fail']
    lines = [f"Your code solved the task here but did not work on {len(failures)} of {EXTRA} other scenes, so the run goes on."]
    lines += [f"- Other scene {i}: {r['reason']}." for i, r in enumerate(failures, 1)]
    return '\n'.join(lines)


class Confirm:
    """block: the manifest's cross_seed record (candidates + one frozen config per candidate seed).
    run_one(config, source, directory) -> dict(outcome='pass'|'fail'|'env_error', status, trace, seconds)"""

    def __init__(self, block, root, run_one, *, ledger=None, clock=time.monotonic):
        self.block, self.root, self.run_one, self.ledger, self.clock = block, Path(root), run_one, ledger, clock

    def confirm(self, vid, source):
        results, redraws, errors = [], 0, []
        started = self.clock()
        if self.ledger:
            self.ledger.side_begin()
        try:
            for seed in self.block['candidates']:
                if len(results) >= EXTRA:
                    break
                directory = self.root / vid / str(seed)
                try:
                    row = self.run_one(self.block['configs'][str(seed)], source, directory)
                except Exception as exc:                    # simulator crash and the like: environment, not the code
                    row = dict(outcome='env_error', status='exception', trace=[], error=type(exc).__name__ + ': ' + str(exc))
                row = dict(row, seed=seed)
                if row['outcome'] == 'env_error':
                    errors.append(row)
                    redraws += 1
                    if redraws > REDRAWS:
                        break
                    continue
                row['reason'] = None if row['outcome'] == 'pass' else failure_text(row.get('trace'), row.get('status'))
                results.append(row)
        finally:
            if self.ledger:
                self.ledger.side_end()
        failed = sum(r['outcome'] == 'fail' for r in results)
        passed = sum(r['outcome'] == 'pass' for r in results)
        required = self.block.get('required', EXTRA + 1)           # runs frozen before the threshold existed keep the 3/3 rule
        if 1 + passed >= required:
            # Enough passes. With a full-pass rule an extra that could not run leaves it unverified; below it the extras are information.
            state = 'unverified' if (required > EXTRA and not failed and len(results) < EXTRA) else 'solved'
        elif failed:
            state = 'failed'
        else:
            state = 'unverified'
        return dict(state=state, version_id=vid, runs=results, env_errors=errors, redraws=redraws, extra=EXTRA, required=required,
                    passed=passed, failed=failed,
                    seconds=self.clock() - started, pool_sha256=self.block.get('pool_sha256'))


def public_summary(result):
    """What goes to versions/<vid>/cross_seed.json (Dev-visible): counts only, and the failure texts."""
    base = dict(state=result['state'], extra=result['extra'], failed=result['failed'], passed=result['passed'], required=result.get('required', result['extra'] + 1))
    if result['state'] == 'failed':
        base['failures'] = [r['reason'] for r in result['runs'] if r['outcome'] == 'fail']
    return base


def make_run_one(*, sim_python, runner_factory=None, sim_token=None, cancelled=lambda: False, seconds=EXTRA_SECONDS):
    """One confirmation execution on its own seed: own config, own executor, artifacts under private/cross-seed.
    Remote takes the host's simulator token for each one, like any execution."""
    from contextlib import nullcontext
    from .dev_agent_adapters import Executor
    from .dev_agent_loop import trusted_completion

    def run_one(config, source, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        executor = Executor(config, sim_python=sim_python, runner_factory=runner_factory)
        hold = sim_token.hold(cancelled=cancelled) if sim_token is not None else nullcontext()
        started = time.monotonic()
        with hold:
            public = executor.execute(source, directory, deadline=time.monotonic() + seconds)
        result = executor.result or {}
        episode = getattr(executor, 'episode', None)
        if episode:                                    # short replay for the operator page; a failure only goes to the log
            import logging
            try:
                from . import replay_trim
                replay_trim.build_safe(episode, logging.getLogger(__name__).warning)
            except Exception as exc:
                logging.getLogger(__name__).warning('replay_trim failed: %s', exc)
        row = dict(status=public['status'], trace=public.get('trace', []), seconds=time.monotonic() - started)
        if public['status'] in ENV_STATUSES or result.get('infrastructure_failure'):
            return dict(row, outcome='env_error', error=str(result.get('error') or public['status']))
        try:
            ok = trusted_completion(executor, directory, result)
        except Exception as exc:                       # no readable native result: the environment, not the code
            return dict(row, outcome='env_error', error=type(exc).__name__ + ': ' + str(exc))
        return dict(row, outcome='pass' if ok else 'fail')
    return run_one


def contract_ref(pool, directory=None):
    """The scene contract that registers every pool seed (P2). Pinned by digest in the pool file."""
    spec = pool.get('scene_contract')
    if not spec:
        return None
    path = (directory or POOL_FILE.parent) / spec['file']
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != spec['sha256']:
        raise ValueError('cross_seed_scene_contract_digest_drift')
    return {'uri': str(path), 'sha256': digest}


def build_block(configs, task, dev_seed, request_key, *, pool_path=None):
    """Frozen at run creation: the pool digest, the random candidates and one config per candidate seed.
    Returns None when the task has no pool of at least EXTRA other seeds (that run stays single-seed)."""
    import copy
    try:
        pool, digest = load_pool(pool_path or POOL_FILE)
    except FileNotFoundError:           # no screened pool shipped: the run stays single-seed
        return None
    candidates = draw(pool, task, dev_seed, request_key)
    if candidates is None:
        return None
    primary = configs[f'{task}:{dev_seed}']
    ref = contract_ref(pool, Path(pool_path).parent if pool_path else None)
    out = {}
    for seed in candidates:
        c = copy.deepcopy(primary)
        c['seed'] = seed
        c['global_random_seed'] = seed
        if 'scene_reset_seed' in c:
            c['scene_reset_seed'] = seed
        if 'scene_contract' in c:
            if ref is None:
                return None
            c['scene_contract'] = ref
        out[str(seed)] = c
    return dict(extra=EXTRA, redraws=REDRAWS, required=REQUIRED, pool_sha256=digest, candidates=candidates, configs=out)


def first_success_record(vid, snapshot, now):
    """The run's first native success on its own scene: which version, when, and the human attention used up to then,
    so the existing attention metrics still read the same moment. Written once."""
    return dict(version_id=vid, at=now, attention=snapshot.get('attention'), used=snapshot.get('used'),
                active_seconds=snapshot.get('active_seconds'), help_count=(snapshot.get('used') or {}).get('help'))


def best_scene(rows):
    """Best k out of 1 + EXTRA reached by any attempt that succeeded on its own scene, and the version that reached it."""
    best = None
    for row in sorted(rows, key=lambda r: r.get('version', 0)):
        if row.get('native_success') is not True:
            continue
        c = row.get('cross_seed')
        k = 1 + c['passed'] if c else EXTRA + 1
        if best is None or k > best['passed_of']:
            best = dict(version_id=row['version_id'], passed_of=k, total=EXTRA + 1)
    return best
