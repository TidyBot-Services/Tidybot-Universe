# Codex round 2: page performance — qifei warm first screen 1.113 s > 1 s (11-22)

Same worktree, branch and rules as `TASK-codex-page-perf-20261122.md` (read it again; every constraint still
holds: no commit, no services/qifei/run dirs/sim.lock, never relax a safety/provenance/identity/seal/success
check, never change bytes a reader returns or the readers list). I (the reviewer) changed one thing since your
round: `scripts/attentionbench/perf_check.py::counters` skips helpers an older release does not have.

## What failed
`perf_check.py` on qifei (candidate = this worktree, campus data, `-n 3 --prepare-cache`): run
`devexp-238af89a…` (4,961,716,616 bytes, 15 formal versions, 54 try/scene `replay.json`) first screen
cold 2.158 s, **warm 1.113 s** (budget 1 s). The deploy gate would refuse. A cProfile of the warm batch
(131 requests, serial 1.18 s) shows, by own time: video/sha256 hashing ~0.37 s, JSON decode 0.14 s,
`_note_entry` 0.195 s cumulative (116 calls, via `attempt_plan` → `snapshot_notes`), `replay_trim.load_verified`
0.27 s cumulative (84 calls).

## Do exactly these two output-preserving changes in `benchmarks/attention_harness/dev_agent_ui_projection.py`
1. `evidence()` serves only `assets[filename]`; the `row` returned by `_version_evidence` is discarded there.
   `attempt_plan()` feeds only `row` (`plan`, `reason`). Let `_version_evidence` skip `attempt_plan` when called
   from `evidence()` (keyword flag; default = current behaviour, so `version_evidence`/`compat`/the view are
   unchanged). First confirm by reading that `attempt_plan` and everything it calls feed nothing in `assets`
   and cannot raise an exception that `evidence()` would previously have propagated; if it can, stop and report.
2. A `compat/vNNNN/camera_views.json` request needs only `views` from `recording()`; it does not need the video
   digests (`videos`) nor `trim_for`. Add a flag so that for `camera_views.json` only, `recording()` skips the
   per-video `episode_digest` loop and `_version_evidence` skips `trim_for`. bundle.json, `*.mp4` names,
   try/scene `replay.json`, and the view projection keep hashing every video byte on every call exactly as now.
   First confirm that the skipped parts cannot change `assets['camera_views.json']` or raise; else stop.

Do NOT add any stat/mtime-keyed digest memo, TTL, or response cache; do not touch hashing in any other path.

## Verify
- Byte parity: for every compat file name kind (bundle, trace, frames, camera_views, state-log, eval, help,
  request-view, policy.py, sources, mp4 refs, try/scene replay.json) on the local largest runs used in your
  first round (and the paused ones), output bytes BEFORE (current worktree) == AFTER. Show the count.
- Add/extend a test in `test_page_performance.py`: `camera_views.json` and bundle/trace bytes identical with the
  flags vs the full path; the view projection still hashes videos (count `episode_digest` calls > 0 for view and
  bundle, == 0 for camera_views).
- Run `test_page_performance.py`, `test_daily_bridge_compatibility.py`, `test_dev_agent_replay_ui.py`,
  `scripts/attentionbench/tests/test_perf_check.py` with the command from the first task.
- Re-run `perf_check.py` locally (same as your AFTER) and give the new warm/cold first-screen numbers.
Append a "Round 2" section (Chinese is fine) to `REPORT-codex-page-perf-20261122.md` with the diff summary,
parity count, tests and numbers.
