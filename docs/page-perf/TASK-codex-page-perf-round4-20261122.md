# Codex round 4: coalesce concurrent terminal_signature walks (11-22)

Same worktree and rules as `TASK-codex-page-perf-20261122.md` (no commit, no services/qifei/run dirs/sim.lock,
never relax a safety/provenance/identity/seal/success check, never change bytes a reader returns or the readers
list). The branch is now committed (HEAD 8e31035, merged with main e360294 and bc524cb); work on top of it,
leave changes uncommitted.

## Finding (measured on qifei by the reviewer)
Round-3 compat cache hits correctly: 114 compat URLs of `devexp-238af89a…` serially take 2.19 s cold, then
0.52 s per warm pass (4.6 ms/hit, of which `terminal_signature` = 3.7 ms: 533 directories, ~1,100 scandir/stat
syscalls). But in the real first-screen dependency graph (12 threads + 6 lanes, like ThreadingHTTPServer) the
warm batch is **1.468 s wall, 3.09 s process CPU**: every request walks the tree concurrently and the GIL
convoy (each syscall releases/reacquires the GIL) inflates each hit to ~0.13–0.18 s. Budget is warm ≤ 1 s.

## Design (follow it; stop and report if impossible)
Coalesce signature walks per (resolved ledger path, cell key, api) with STRICT freshness:
- A request arriving at time t may only use a walk that STARTED at or after t (i.e. after it arrived).
- If no walk is running, it starts one. If a walk is running that started before t, the request waits for it to
  finish and then joins/starts the NEXT walk (one next walk shared by all requests that arrived meanwhile).
- No TTL, no reuse of a finished walk by a later-arriving request. Exceptions propagate to every joined waiter
  and are not reused.
- Same inputs and same returned tuple as today's `terminal_signature` (cell JSON stays per call: if callers'
  cell JSON differs, they must not share — include the cell JSON digest in the coalescing key, or only coalesce
  the directory/trim/ledger part and append the per-call cell JSON).
Use it everywhere `terminal_signature` is used (view projection, `_terminal_compat`, both pre/post-build checks).

## Verify
- Unit tests in `test_page_performance.py`: (1) a request arriving during an in-flight walk does NOT get that
  walk's result (it gets a walk started after its arrival) — use a controllable fake walk / events;
  (2) N concurrent arrivals during one walk share exactly one following walk; (3) an exception reaches all
  joined waiters and the next arrival walks again; (4) the returned tuple equals the old function's.
- Byte parity unchanged (re-run your round-3 parity set; give the count).
- A local threaded benchmark reproducing the qifei finding: the round-3 first-screen batch of the largest
  terminal run with 12 threads, warm wall and process CPU before/after.
- Run `test_page_performance.py`, `test_daily_bridge_compatibility.py`, `test_dev_agent_replay_ui.py`,
  `scripts/attentionbench/tests/test_perf_check.py`, and re-run `perf_check.py` locally like round 3.
Append a "Round 4" section to `REPORT-codex-page-perf-20261122.md`.
