# Local 8769 release controller

Acceptance complete for the plan's offline engineering scope. Not installed or deployed; no real-service or formal-experiment acceptance is claimed.

Worktree: `development/wt-local-release`, branch `local-release`, HEAD `b239d9216da2b2d10a0588c59c3deb90c1c78160`. The local `hail/main` ref is the same commit. No fetch, merge, project commit, service command, port listener, simulator, or Memory operation was executed. Pre-existing untracked plan/model files were preserved.

## Fixed acceptance package

Scope is [PLAN-local-release-8769.md](PLAN-local-release-8769.md), pieces 1–5 and Rules for Codex. Required validation is targeted offline tests only. Real installation/adoption, a spare-port instance and real old-run/performance gates are outside this turn's authorized execution scope. Data directories and existing Remote files must remain unchanged. M1–M6 and formal eligibility remain unchanged.

| Requirement | Implemented evidence / passing test coverage |
| --- | --- |
| All current flags, env paths and owner decision dates; serial service | `remote_gateway/deploy/local/attentionbench-8769.service.in`; render test checks every flag/env and absence of simulator slots/lock |
| Unresolved live link, same argv, in-process SIGUSR1 dumps; no key/env reads | `remote_gateway/deploy/run_local_harness.py`; launcher tests stub runpy/faulthandler and reject file reads |
| Remote byte identity and host-only rendering | Pinned SHA256 in `remote_gateway/tests/test_localctl.py` for abctl, host launcher and every host template; renders every host template, checks complete output names and no local launcher inclusion |
| Detached releases plus verified machine inputs | `localctl.release_for`, `copy_plan`, `copy_changes`; real Git worktrees under pytest's `/tmp` directory; checks hashes, modes, symlink targets, corrupt-copy refusal and refusal to overwrite changed snapshots |
| Same Remote release checks, redirected local paths, plus worker inputs | `localctl.release_checks` calls Remote's dispatcher with a private globals dictionary containing the three local path adapters, then worker-input pytest; test stubs verify order and interpreter/runs/store/cwd/env |
| Update fetch/drop guard/checks/idle/atomic link/restart/health/rollback/history/lock | Offline Git fixtures and stubs cover refusal, no switch after gate failure, skip when live, switch order, overlapping locks, both restart and health failures, actual 120-second health loop and rollback restart |
| Idle while no worker/cleanup/import/running ledger; paused excluded | Fake `/proc`, SQLite ledgers, run cleanup receipts; malformed/missing ledgers and malformed receipts block rather than declaring idle |
| Release pruning | Keeps live, previous, frozen unfinished runs and newest three; real temporary Git worktrees, Unicode release directory and outside-root symlink; verifies main checkout survives |
| Install/dry-run/status/releases/adopt/rollback/instance overrides | Install stubs verify diff/redaction, untouched dry-run targets, moved drop-ins, no restart and restoration after reload failure; adopt uses current main commit/baseline; rollback uses named or history release; separate-instance config requires separate data and disabled auto-import/compaction |

## Implementation details relevant to review

The local controller copies `test_tree`, `perf_tree` and `old_run_tree` because Remote hardcodes its interpreter and harness data layout. It calls the existing `abctl.release_checks` code with those adapters in a private namespace, without changing Remote's module globals. `abctl.cleanup_workers` is similarly called with local runs roots and local fallback keys: its `dict.get` default expression eagerly references Remote keys even when `runs_roots` is supplied. Cleanup processes and receipts retain Remote's existing interpretation.

The machine-file filter mirrors `/home/truares/bin/new_worktree_copy.py`, including its exclusions, size threshold and model allowlist from `new-worktree.sh`. Every copied file is hashed and compared to its source; regular file modes and symlink targets are checked too. The per-release manifest is in `state/overlay-<commit12>.json`. Existing releases are immutable: changed source overlays or altered release inputs are refused. Unsupported Git status categories retain the helper's skip behavior. A failed copy leaves an unreceipted release and is refused on reuse rather than silently reused.

No harness Python code references the repository-root `AGENTS.md` (searched `benchmarks/attention_harness`, `benchmarks` and `openarm365_dev_v2`); agents use isolated workspaces. It is not copied as a runtime input. The user's main checkout is never renamed or removed.

The executing-run signal is `v2_experiments.payload.state == "running"` with `cancelled` false. `dev_agent_loop.run_agent` keeps that state across the agent's work between robot executions, so worker-process absence alone cannot authorize a switch. Paused experiments do not block. Importer signature is `-m benchmarks.attention_harness.memory_auto_import`, matching `memory_auto_import._launch_after_run`.

No dedicated Memory status endpoint was found. Health checks use `/api/dev-memories` through the harness, in addition to the listening port, `/ui/`, and `/api/runs`; that read-only catalogue returns 502 when the service is unavailable. All HTTP response bodies are discarded, never logged. Health requests have timeouts bounded by the remaining 120-second health budget.

Before first adoption, the current main checkout is the UI/performance/old-run baseline. Subsequent checks use the live release. `adopt` selects the main checkout's current HEAD, including the helper's supported local overlays. Like any first deployment it has no previous controller release: failure removes the new live link and stops the failed service, with an explicit log; subsequent updates restore/restart the previous release on failure. Installation never restarts, enables or starts a service. The old drop-in directory is moved intact and installation restores it if daemon-reload fails.

## Tests and errors

Exact command, with `PYTHONDONTWRITEBYTECODE=1`:

```sh
/home/truares/.cache/tidybot-attention/venv/bin/python -B -m pytest -q -p no:cacheprovider \
  remote_gateway/tests/test_abctl.py \
  remote_gateway/tests/test_run_host_harness_alias.py \
  remote_gateway/tests/test_localctl.py \
  remote_gateway/tests/test_run_local_harness.py
```

All tests use temporary data/Git repositories and stubs for local service/HTTP operations. No real systemctl was called, no service directory in the user's home was written, and nothing was started on 8769 or 8878.

| Run | Result | Errors and disposition |
| --- | --- | --- |
| 1 | 125 passed, 11 failed (4.06 s) | Ten new tests hit `KeyError: data` in Remote cleanup's eager default expression; supplied local fallback keys. One new template assertion treated shell `$@` as an unexpanded placeholder; restricted it to placeholder syntax. |
| 2 | 136 passed (3.72 s) | All passing; then added first-adopt baseline and full health-loop coverage. |
| 3 | 140 passed, 1 failed (4.31 s) | This host's Git rejects `worktree list -z` with `unknown switch z`; replaced it with compatible porcelain output and `core.quotePath=false`. |
| Final | **141 passed (3.89 s)** | Zero failures, including Unicode-path pruning and real control-flow health timeout/rollback with stubs. |

Full output, including every failed traceback, is retained in `outputs/local-release-8769/tests-{1,2,3}.log` and `tests-final.log`. Read-only exploratory lookups also reported missing guessed module paths (`ledger*`, `memory_ui.py`, `dev_experiments.py`, `dev_v2_experiments.py`, `dev_agent_codex.py`, root/scripts `workspace_paths.py`) and absent worktree `paths.json`; these were lookup errors, corrected by inspecting `dev_experiment.py`, `dev_agent_loop.py`, `memory_view.py` and the workspace layout. An initial no-match `rg --files` prevented the chained abctl read; the file was read separately. Oversized historical status output was truncated by the tool; subsequent reads were scoped. None of these errors caused source or service changes.

## Remote preservation and remaining verification

All **62 pre-existing files** under `remote_gateway/` match their pre-edit SHA256. The initial manifest is `outputs/local-release-8769/remote-before.json`; the final comparison is `remote-preservation.json`. This read-only command also exits zero:

```sh
git diff --quiet hail/main -- remote_gateway/deploy/host remote_gateway/deploy/abctl.py remote_gateway/deploy/run_host_harness.py
```

New code is limited to the two new deploy Python files, one local `.in` and two new test files. Status/report/evidence changes are outside `remote_gateway/`. No existing Remote file was modified, even during failed tests.

Open implementation questions: none. Real unit installation/adoption, real gateway/UI/performance/old-run/worker-input checks of a built release, and a spare-port service validation remain unexecuted, as required by Rules for Codex. Passing offline tests does not establish any of those outcomes.

For a later spare-port verification, use a separate config with independent `store`, `artifact_root`, `dev_v2_root` and `environment_root`; set `environment.ATTENTION_MEMORY_AUTO_IMPORT_KEYS` to null and `environment.ATTENTIONBENCH_RUN_COMPACT` to `"0"`, then pass `--config <file> --unit attentionbench-8780 --port 8780` before the subcommand. `environment_file` can be null, and all three Memory settings can be null together. No example command that installs or operates a service was executed in this turn.
