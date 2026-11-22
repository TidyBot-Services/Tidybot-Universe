#!/usr/bin/env python3
"""Old-run check (standards/data-paths.md section 3): can finished runs still open their page, replay video and frames?

Samples the three largest finished runs plus the earliest and the latest, opens each run's page data, replay videos
(a 1-byte Range, like the browser's first request) and frame manifests in-process the way perf_check does, read-only.
  old_run_check.py --code-root TREE [--baseline-code-root LIVE] --runs-root RUNS --store STORE [--run RUN_ID] [--json]
With --baseline-code-root: exit 1 when anything that opens on the baseline (the live release) does not open on TREE.
Without it (patrol): exit 1 when anything does not open. Exit 0 otherwise."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import perf_check as perf  # noqa: E402  (only uses make_handler from the code root put on sys.path by the worker)

TERMINAL = {'completed', 'failed', 'cancelled', 'needs_review', 'stopped', 'condition_invalid', 'budget_exhausted', 'not_started'}
OK = {200, 206}


def inventory(root, only=None):
    """Finished cells per run with the run's disk size and creation time (from a read-only ledger copy)."""
    runs = {}
    for ledger in sorted(Path(root).glob('devexp-*/ledger.sqlite3')):
        eid = ledger.parent.name
        if only and eid not in only or not (ledger.parent/'authorization.json').is_file():continue
        with tempfile.TemporaryDirectory(prefix='ab-oldrun-inventory-') as directory:
            copy = Path(directory)/'ledger.sqlite3'; perf.backup(ledger, copy)
            with sqlite3.connect(copy) as db:
                cells = [json.loads(p) for p, in db.execute('SELECT payload FROM v2_cells')]
                created = [json.loads(p).get('created_at') for p, in db.execute('SELECT payload FROM v2_experiments')]
        done = [c['key'] for c in cells if c.get('state') in TERMINAL and c.get('dev_mode') == 'agent']
        if not done:continue
        size = sum(p.stat().st_size for p in ledger.parent.rglob('*') if p.is_file() and not p.is_symlink())
        runs[eid] = dict(size=size, created=min([c for c in created if c] or [ledger.stat().st_mtime]), cells=done)
    return runs


def sample(runs, largest=3):
    by_size = sorted(runs, key=lambda r: (-runs[r]['size'], r))[:largest]
    by_time = sorted(runs, key=lambda r: (runs[r]['created'], r))
    picked = list(dict.fromkeys([*by_size, *by_time[:1], *by_time[-1:]]))
    return picked


def urls_for(eid, key, view):
    """Everything an old run page needs from disk: page data, per-version frame manifests, replay videos (agent + scenes)."""
    prefix = f'/api/dev-v2/experiments/{eid}'
    files = f'{prefix}/cells/{key}/agent/files/'
    out = [('page', prefix), ('view', f'{prefix}/cells/{key}/view')]
    compat = view.get('dev_v2_compat', {})
    for v in compat.get('versions', []):
        ref = v.get('frames')
        if ref and ref.get('uri', '').startswith('agent-view/'):out.append(('frames', files+ref['uri'][11:]))
        replay = (v.get('replays') or {}).get('advisor_replay.mp4')
        if replay and replay.get('uri', '').startswith('agent-view/'):out.append(('video', files+replay['uri'][11:]+' #Range: bytes=0-0'))
    agent = view.get('agent', {})
    rows = [*agent.get('tries', []), *(r for g in agent.get('scenes', {}).values() for r in g)]
    for row in rows:
        if row.get('video') and row.get('execution_id'):out.append(('replay-packet', files+'compat/'+row['execution_id']+'/replay.json'))
    return list(dict.fromkeys(out))


def worker(args):
    sys.path.insert(0, str(Path(args.code_root).resolve()))
    work = json.loads(args.cells)
    ns = SimpleNamespace(runs_root=args.runs_root, store=args.store, catalog=args.catalog, batch=None, request=f'/api/dev-v2/experiments/{work[0][0]}')   # any /api/ request: snapshots every ledger, read-only
    results = []
    with tempfile.TemporaryDirectory(prefix='ab-oldrun-') as directory, ExitStack() as stack:
        tmp = Path(directory)
        os.environ['ATTENTIONBENCH_VIEW_CACHE'] = str(tmp/'view-cache')
        perf.counters(stack)
        call = perf.make_handler(ns, tmp, stack)   # the app of --code-root; perf_check only wires it up
        try:    # what DailyDevV2.__init__ does in a real server (make_handler skips __init__)
            from benchmarks.attention_harness import run_paths
            run_paths.register_runs_root(args.runs_root)
        except ImportError:pass                     # a release from before run_paths: exactly the live behaviour
        def get(url):
            try:body, code = call(url)
            except Exception as error:body, code = repr(error).encode(), 599
            return body, code
        def record(eid, key, kind, url, body, code):
            results.append(dict(run=eid, cell=key, kind=kind, url=url, status=code, error=None if code in OK else body[:200].decode('utf-8', 'replace')))
        for eid, key in work:
            view_url = f'/api/dev-v2/experiments/{eid}/cells/{key}/view'
            raw, status = get(view_url); record(eid, key, 'view', view_url, raw, status)
            try:view = json.loads(raw) if status == 200 else {}
            except ValueError:view = {}
            for kind, url in urls_for(eid, key, view) if status == 200 else []:
                if kind != 'view':record(eid, key, kind, url, *get(url))
    print(json.dumps(results))


def run_tree(args, code_root, work, alias=''):
    command = [sys.executable, '-B', str(Path(__file__).resolve()), '--worker', '--code-root', str(code_root), '--runs-root', args.runs_root,
               '--cells', json.dumps(work)] + [x for k in ('store', 'catalog') if getattr(args, k) for x in ('--'+k, getattr(args, k))]
    env = {k: v for k, v in os.environ.items() if k != 'ATTENTIONBENCH_DATA_ROOT_ALIAS'}   # the candidate runs with no alias
    if alias:env['ATTENTIONBENCH_DATA_ROOT_ALIAS'] = alias
    done = subprocess.run(command, capture_output=True, text=True, env=env, cwd=code_root)
    if done.returncode:raise RuntimeError(f'old-run check worker failed ({code_root}):\n{done.stderr[-3000:]}')
    return json.loads(done.stdout.strip().splitlines()[-1])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--code-root', required=True); p.add_argument('--baseline-code-root'); p.add_argument('--baseline-alias', default='', help='ATTENTIONBENCH_DATA_ROOT_ALIAS the live service declares; given to the baseline only')
    p.add_argument('--runs-root', required=True); p.add_argument('--store'); p.add_argument('--catalog')
    p.add_argument('--run', action='append', default=[], help='check only these runs (patrol: one old run)')
    p.add_argument('--json', action='store_true'); p.add_argument('--worker', action='store_true'); p.add_argument('--cells')
    args = p.parse_args(argv)
    args.code_root = str(Path(args.code_root).resolve())
    if args.baseline_code_root:args.baseline_code_root = str(Path(args.baseline_code_root).resolve())
    args.runs_root = str(Path(args.runs_root).resolve())
    if args.worker:return worker(args)
    ws = Path(os.environ.get('ATTENTIONBENCH_WORKSPACE', Path.home()/'ab-remote-20261107')).expanduser()
    args.catalog = args.catalog or perf.registry_paths(ws).get('ui.run_catalog')
    runs = inventory(args.runs_root, set(args.run) or None)
    picked = sorted(set(args.run) & set(runs)) if args.run else sample(runs)
    if not picked:
        print('old-run check: no finished runs to sample', file=sys.stderr); return 1
    work = [[eid, key] for eid in picked for key in runs[eid]['cells']]
    candidate = run_tree(args, args.code_root, work)
    baseline = run_tree(args, args.baseline_code_root, work, args.baseline_alias) if args.baseline_code_root else None
    base_ok = {(r['run'], r['url']) for r in baseline if r['status'] in OK} if baseline is not None else None
    problems = []
    for r in candidate:
        if r['status'] in OK:continue
        if base_ok is None or (r['run'], r['url']) in base_ok:problems.append(r)
    both = [r for r in candidate if r['status'] not in OK and base_ok is not None and (r['run'], r['url']) not in base_ok]
    report = dict(picked=picked, checked=len(candidate), opened=sum(r['status'] in OK for r in candidate),
                  regressions=problems, broken_on_both=both, baseline=None if baseline is None else sum(r['status'] in OK for r in baseline))
    if args.json:print(json.dumps(report))
    else:
        print(f"old-run check: {len(picked)} runs, {report['opened']}/{report['checked']} requests open"
              + ('' if baseline is None else f" (live release opens {report['baseline']})"))
        for r in problems:print(f"  CANNOT OPEN {r['run']} {r['kind']} {r['url']} -> HTTP {r['status']} {r['error'] or ''}"[:300])
        for r in both:print(f"  also broken on live: {r['run']} {r['kind']} HTTP {r['status']}")
    return 1 if problems else 0


if __name__ == '__main__':sys.exit(main())
