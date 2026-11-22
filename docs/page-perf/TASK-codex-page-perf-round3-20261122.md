# Codex round 3: terminal-run evidence responses reuse the terminal signature (11-22)

Same worktree and rules as `TASK-codex-page-perf-20261122.md` (no commit, no services/qifei/run dirs/sim.lock,
never relax a safety/provenance/identity/seal/success check, never change bytes a reader returns or the readers
list). Round 2 was correctly stopped; drop both round-2 ideas (do NOT skip `attempt_plan`, do NOT skip hashing
for camera_views).

## Problem (unchanged)
qifei warm first screen of `devexp-238af89a…` is 1.113 s (budget 1 s): 131 requests, ~117 of them
`.../agent/files/compat/...` JSON (15 versions × bundle/trace/frames/camera_views + 54 try/scene replay.json),
each recomputing `_version_evidence`/`try_replay`/`scene_replay`, hashing every video byte and trims again.

## Design (follow it; stop and report if impossible)
The terminal view projection is already reused (memory + disk) under `dev_agent_view.terminal_signature`
(ledger stat + WAL, cell JSON, all evidence directory mtimes, replay trims, code digest). Its cached value already
contains video digests that are not re-hashed per call. Apply the SAME key and trust level to the terminal
cell's compat JSON responses:
1. In the Dev v2 agent path (`daily_dev_v2.DailyDevV2.get`, where `s` and `c` are known), for a cell whose state
   is terminal (same TERMINAL set as `projection`) and an agent name that starts with `compat/` and ends with
   `.json` (formal packets, camera_views, state-log, eval/help/request-view, try `eNNNNNN/replay.json`, scene
   `xVVVV-K/replay.json`), memoize the successful result in process memory keyed by
   `(terminal_signature(s, c, api), agent_name, wire_json)`. Return exactly the bytes (wire) or an independent
   deep copy (structured) the uncached path returns.
2. Never cache: live/non-terminal cells, exceptions (each call recomputes and raises as now), `replays/...` video
   paths (those return a Path and must keep `file_digest` verification on every serve), `.py` text, `free-view/`,
   frames/state-log under `executions/` (already handled), anything outside `compat/`.
3. Bounded (entries and bytes, e.g. 2048 entries / 128 MiB, LRU), thread-safe. No disk persistence needed.
4. The signature is computed on every request (no TTL). Measure its cost on the largest local runs; if it costs
   more than ~5 ms per request, make the directory walk cheaper WITHOUT dropping any input of the key.

## Verify
- Byte parity: every compat JSON URL from the local first-screen batches (all runs from round 1, finished and
  paused) — cold and warm — identical sha256/length BEFORE (current worktree) vs AFTER. Give the count.
- Tests in `test_page_performance.py`: a second call does not rerun `_version_evidence`/`recording`; changing a
  directory mtime under the evidence roots, the ledger, or the cell invalidates; a non-terminal cell is never
  cached; an exception is not cached; a `replays/` mp4 still calls `file_digest` every time; returned
  structured values are independent copies.
- Run `test_page_performance.py`, `test_daily_bridge_compatibility.py`, `test_dev_agent_replay_ui.py`,
  `scripts/attentionbench/tests/test_perf_check.py` with the command from the first task.
- Re-run `perf_check.py` locally like your round-1 AFTER; give new cold/warm first-screen per run and signature
  cost. Append a "Round 3" section to `REPORT-codex-page-perf-20261122.md`.
