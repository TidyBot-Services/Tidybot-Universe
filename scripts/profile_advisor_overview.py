"""Read-only cold/warm backend page timings on the largest terminal agent cells.

Enumerates metadata/file sizes outside the request path; never reads videos or
state logs to rank cells, never starts a service or modifies an existing run.
This measures /cells/<key>/view projection, not browser/network rendering.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

from benchmarks.attention_harness import dev_agent_view as view


def connect(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--largest',type=int,default=3)
    args=parser.parse_args()
    candidates=[]
    for path in args.root.glob('devexp-*/ledger.sqlite3'):
        with connect(path) as db:
            for (payload,) in db.execute('SELECT payload FROM v2_cells'):
                cell=json.loads(payload)
                if cell.get('dev_mode')!='agent' or cell.get('state') not in view.TERMINAL or not cell.get('artifact_dir'):continue
                public=Path(cell['artifact_dir'])/'agent/private/public'
                if not public.is_dir():continue
                size=0
                for folder,_,files in os.walk(public):
                    for filename in files:
                        try:size+=(Path(folder)/filename).stat().st_size
                        except FileNotFoundError:pass
                candidates.append((size,path,cell))
    failed=False
    for size,path,cell in sorted(candidates,key=lambda row:row[0],reverse=True)[:args.largest]:
        with connect(path) as db:
            cell['jobs']=[{**json.loads(p),'state':s} for s,p in db.execute('SELECT state,payload FROM v2_jobs WHERE cell=? ORDER BY version,kind',(cell['key'],))]
            cell['versions']=[json.loads(p) for p, in db.execute('SELECT payload FROM v2_versions WHERE cell=? ORDER BY version',(cell['key'],))]
        view._CACHE.clear();view._LIVE.clear()
        timings={}
        for label in ('cold','warm'):
            start=time.perf_counter()
            result=view.projection(SimpleNamespace(path=path),cell)
            # Include serialization, as the endpoint must serialize its projection.
            raw=json.dumps(result,ensure_ascii=False,default=str).encode()
            timings[label]=round(time.perf_counter()-start,6)
        row=dict(run=cell['experiment_id'],cell=cell['key'],stored_public_bytes=size,
                 response_bytes=len(raw),**timings)
        row['within_backend_budget']=timings['cold']<=2 and timings['warm']<=1
        failed |= not row['within_backend_budget']
        print(json.dumps(row),flush=True)
    if not candidates:raise SystemExit('No terminal agent cells found')
    raise SystemExit(int(failed))


if __name__=='__main__':main()
