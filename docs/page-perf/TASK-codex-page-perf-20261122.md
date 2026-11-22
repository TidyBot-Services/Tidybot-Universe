# Codex: page performance — make slow loading the last time (11-22, user-approved)

Worktree: `/home/truares/桌面/AttentionBench-Workspace/development/wt-page-perf` (branch
`attentionbench/page-perf-20261122`, main 3a38f26 + 1639a83 "compacted file sizes from the compaction receipt").
Work only here; do not commit. Read `AGENTS.md`, `~/桌面/AttentionBench-Workspace/standards/README.md`, and the
binding standards `page-performance.md` (budgets + rules) and `run-storage.md`. Do NOT touch the running 8769 service,
qifei, run directories, `/tmp/claude-1000/shared/sim.lock`. No simulation. **Never relax a safety, provenance, identity,
seal or success check**, never change what bytes a reader returns, never change the readers list. All data access below
is READ-ONLY: open SQLite ledgers only from a copy in a temp dir (or `mode=ro` URIs); never write into run dirs.

## Budgets (page-performance.md v1)
Run page first screen (all first-screen requests together): cold ≤3 s, warm ≤1 s on the LARGEST existing run.
`/cells/<key>/view` cold ≤2 s. Run list `/api/runs` ≤1 s. Polling while one run is live: server CPU avg ≤50%.
Cold = fresh server process, empty in-process caches (page cache may be warm; say so).

## Local data (8769, read-only)
- dev-v2 root: `/home/truares/Documents/Codex/2026-10-14/goal-attentionbench-robocasa365-dev-v2-home/outputs/daily-experiments`
- 8769 also uses `--store /home/truares/Documents/Codex/2026-10-06/docs-live-human-ui-validation-plan/work/mac-ui-debug-20261006-154731/attention.sqlite3`
  and `--run-catalog /home/truares/Documents/Codex/2026-10-12/new-chat-2/outputs/daily-v2-33/catalog.json` (`serve_daily.py`).
- Large compacted runs: devexp-9069d854f365540290f8678a (16 versions), devexp-498524e86a2744a32b8f69a0,
  devexp-5400a7916007f4373810ecba, devexp-e014aca92759d52307878ebd. Pick the 3 largest by your own measure too.
- Python: `/home/truares/.cache/tidybot-attention/venv/bin/python`. A working fresh-process measurement of the view
  projection is in `/tmp/claude-1000/-home-truares----AttentionBench-Workspace-development-Tidybot-Universe-attention-native/88f1db1e-86bd-496f-a19a-a478a9f8a828/scratchpad/viewmeasure/measure.py`
  (copies the ledger, calls `dev_agent_view.projection`). Known result (page cache warm, fresh process):
  9069d854 ≈8.8 s, 498524e8 ≈11.2 s, e014aca9 ≈7.9 s, 5400a791 ≈2.7 s. cProfile: ~9 s in `dev_agent_view.artifact()`
  (76 calls from `dev_agent_ui_projection.public/version_evidence`), of which ~7 s is the recursive `clean()` (8.7 M calls,
  1.4 M `re.sub`) over public JSON, plus ~1.8 s json loads/dumps. Item 1 (stat via receipt) is already done.

## Work, in order
1. **Inventory.** From `ui/live.js`, `ui/lite_model.js`, `ui/lobby.js`, `ui/home.js`/`home.html`, `ui/index.html`, the
   login page and `remote_gateway` (which proxies Remote), list EVERY request made on first open and while polling, for
   home, run list, run page, login: URL, which handler serves it (harness `serve_daily.py`/`daily_dev_v2.py`/… and/or
   gateway), whether requests are chained serially (a request that waits on another before starting), poll interval and
   whether hidden tabs keep polling.
2. **`scripts/attentionbench/perf_check.py`** (guard 5a): for the N largest runs (finished and, if present, live), measure
   every first-screen request and each poll request, cold (fresh process / fresh handler, empty caches) and warm (second
   call in the same process), in-process through the real handler/route code (no network needed; also support
   `--url` to hit a running server). Print one table: request, run, cold s, warm s, bytes, and counters for whole-file
   reads and decompressions done during the request (instrument `run_storage._decompress`, `_derive`, full-file reads).
   Exit non-zero over budget; `--json` output. Must work on both local data and qifei's layout
   (`~/ab-remote-20261107/paths.json` via `ATTENTIONBENCH_WORKSPACE`; harness data under `~/ab-campus-data/harness`), with
   the code root given as an argument so a candidate release can be measured before it is live. Run it now: this is
   the BEFORE table.
3. **Fix everything over budget**, not only `/view`. Look specifically for: whole-file reads/decompression done for
   metadata (sizes, existence, digests that already exist in a receipt/manifest), the `clean()` hot path (e.g. don't
   re-clean the same large value per version, clean once per file, skip values that are provably clean, faster
   scrub) — the cleaned OUTPUT must stay byte-identical; serial request chains in the page JS; cache invalidation on
   restart; per-request rglob/stat storms; SQLite `BEGIN IMMEDIATE` on reads.
4. **Finished runs survive restarts** (item 3): implement a persistent on-disk cache of the terminal-run view projection,
   in a cache directory OUTSIDE run dirs (configurable, default under the harness state/dev-v2 root, e.g.
   `.view-cache/`), keyed by run id, cell key, and a content signature = everything the in-memory key in
   `dev_agent_view.projection` already uses (ledger stat, cell JSON, directory mtimes, replay trims) PLUS a digest of the
   projection code (the modules that build it) so a deploy with changed code never serves a stale shape. Atomic writes,
   bounded size, corrupt/unreadable entry = miss. Explain in the report why on-disk instead of post-deploy warm-up (or the
   reverse if you find a reason). The signature computation itself must be cheap — measure it.
5. **The 11-11 plan's three open steps** — do each, or show with numbers why it is no longer needed:
   (a) hidden tabs stop polling (Page Visibility; resume + immediate refresh on visible);
   (b) read-only reads stop using `BEGIN IMMEDIATE` (find every read path that takes the write lock);
   (c) the boot screen stops waiting on the first `/view` (render the shell/known parts first, fill in when it arrives).
6. **Guards**: (5b) a unit test that fails if building a view for a compacted run calls the decompress/derive path at
   all for metadata (count calls; content reads that the page really displays must be listed and justified);
   (5c) `remote_gateway/deploy/abctl.py deploy`: run `perf_check.py` on qifei against the NEW release (before the switch),
   on the largest finished runs, same place as the UI-test gate; over budget → refuse the deploy with a clear message.
   Add abctl tests for pass / refuse / check-crash-refuses.
7. **Tests**: only those covering the change, plus the gateway suite `remote_gateway/tests` because abctl changes:
   ```bash
   cd /home/truares/桌面/AttentionBench-Workspace/development/wt-page-perf
   MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
   PYTHONPATH=/tmp/run-storage-test-deps:/home/truares/桌面/AttentionBench-Workspace/development/attention_memory_service \
   /home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider <files>
   ```
   Note which failures also fail on 3a38f26 (run the same files in the main checkout
   `/home/truares/桌面/AttentionBench-Workspace/development/Tidybot-Universe-attention-native`, read-only).
8. Write `REPORT-codex-page-perf-20261122.md` here: inventory table, BEFORE and AFTER perf_check tables (local),
   every fix with the measured gain, the persistent-cache design and choice, the three 11-11 steps, the guards, test
   results, and what remains over budget (if anything) with the reason. Bytes on disk for the cache.
