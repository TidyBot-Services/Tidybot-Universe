# PLAN: 8769 starts and updates like Remote (branch `local-release`)

Owner (11-22): "这个需要专门修复". Written by Claude (plan/review); Codex writes the code.

## Today (outside git, hand-made)

- Unit `~/.config/systemd/user/attentionbench-8769.service` + 5 drop-ins in `attentionbench-8769.service.d/`
  (override.conf = ExecStart + `EnvironmentFile=%h/.config/attentionbench-8769/memory-online.env`; auto-import.conf;
  prespawn.conf; run-compact.conf; validation-state.conf). `zz-lobby.conf.disabled-20261114` is disabled; ignore it.
- ExecStart = `~/bin/with-litellm.sh ~/.cache/tidybot-attention/venv/bin/python -B -u <Codex/2026-10-14/.../outputs/serve_daily.py> <flags>`,
  `serve_daily.py` = faulthandler on SIGUSR1 + `runpy.run_module('benchmarks.attention_harness.ui_server')`.
- WorkingDirectory/PYTHONPATH = `~/桌面/Tidybot-Universe-attention-native` (Desktop link to the owner's main checkout).
- No checks before restart, no rollback; editing the checkout kills a running run.

Exact current flags (must all be kept):
```
--store /home/truares/Documents/Codex/2026-10-06/docs-live-human-ui-validation-plan/work/mac-ui-debug-20261006-154731/attention.sqlite3
--artifact-root /home/truares/Documents/Codex/2026-10-06/docs-live-human-ui-validation-plan/work/mac-ui-debug-20261006-154731/artifacts
--run-catalog /home/truares/Documents/Codex/2026-10-12/new-chat-2/outputs/daily-v2-33/catalog.json
--host 127.0.0.1 --port 8769 --robosuite-url http://127.0.0.1:8082 --camera-name agentview
--dev-v2-root /home/truares/Documents/Codex/2026-10-14/goal-attentionbench-robocasa365-dev-v2-home/outputs/daily-experiments
--dev-v2-per-run-budget --memory-service-url http://127.0.0.1:8878
--dev-v2-memory-store-id 6c7295f2-1fb9-446a-a5e8-cb4e193ebf5f --dev-v2-memory-namespace attentionbench-dev-v2-c
```
Exact current env:
```
EnvironmentFile=%h/.config/attentionbench-8769/memory-online.env      (secrets; never print or copy it)
ATTENTION_MEMORY_AUTO_IMPORT_KEYS=/home/truares/桌面/AttentionBench-Workspace/development/memory-m3/keys.env
ATTENTIONBENCH_PRESPAWN=local
ATTENTIONBENCH_RUN_COMPACT=1
ATTENTIONBENCH_MEMORY_STORES=/home/truares/桌面/AttentionBench-Workspace/development/memory-m3/store.sqlite3
ATTENTION_MEMORY_VALIDATION_STATE=/home/truares/桌面/AttentionBench-Workspace/development/memory-m3/validation-state
```

## Target (mirror Remote)

| Remote (qifei) | 8769 (new) |
|---|---|
| `remote_gateway/deploy/host/ab-harness-live.service.in` | `remote_gateway/deploy/local/attentionbench-8769.service.in` |
| `remote_gateway/deploy/run_host_harness.py` | `remote_gateway/deploy/run_local_harness.py` |
| `abctl` releases `WS/releases/<commit12>` + `WS/repos/attentionbench` link | `~/桌面/AttentionBench-Workspace/environments/8769/releases/<commit12>` + link `environments/8769/live` |
| `abctl deploy / rollback / releases / test / install` | `localctl update / rollback / releases / test / install / status` (`remote_gateway/deploy/localctl.py`) |
| `release_checks` = gateway+UI tests, perf gate, old-run gate | the **same functions** (imported from abctl), pointed at 8769's runs root/store/python, plus `openarm365_dev_v2/tests/test_worker_inputs.py` in the release |

Data does **not** move (store, artifacts, daily-experiments, catalog stay where they are). Serial: no `--sim-lock`, no `--run-slots/--sim-slots`.
Out of scope: multi-run/multi-sim, 8878, qifei (nothing there may change), qifei units, autodeploy timer (optional template only, not installed).

## Pieces

1. **Unit template** `remote_gateway/deploy/local/attentionbench-8769.service.in`: all env lines above folded in (one comment line each saying the
   owner decision and date from the old drop-in), `EnvironmentFile=%h/.config/attentionbench-8769/memory-online.env`, `WorkingDirectory=@LIVE@`,
   `ExecStart=@WITH_LITELLM@ @PYTHON@ -B -u @LIVE@/remote_gateway/deploy/run_local_harness.py --code @LIVE@ <flags from placeholders>`,
   `Restart=on-failure`, `WantedBy=default.target`. Placeholders filled from `localctl` config (`~/.config/localctl.json` overrides; defaults = the
   truares values above, like abctl DEFAULTS).
2. **Launcher** `run_local_harness.py`: argparse for every flag above (no defaults hidden in code that differ from the unit); `--code` not resolved
   (a link, like Remote); sets `PYTHONPATH=<code>`, `PYTHONDONTWRITEBYTECODE=1`, chdir code; registers faulthandler SIGUSR1 (as serve_daily.py) then
   runs `benchmarks.attention_harness.ui_server` with the same argv (runpy in-process, or execve with a tiny `-c` that does the faulthandler; pick one,
   keep SIGUSR1 thread dumps working). Never reads or prints the key/env files.
3. **Remote must stay byte-identical (owner 11-22 "确保 remote 端保持不动")**. Do NOT edit `abctl.py`, `run_host_harness.py`, anything under
   `remote_gateway/deploy/host/`, or any file Remote's deploy renders/tests (a merge to main autodeploys Remote). New code lives only in new files:
   `remote_gateway/deploy/localctl.py`, `run_local_harness.py`, `remote_gateway/deploy/local/*.in`. `localctl` may `import abctl` and call its
   functions with a cfg dict it builds; where abctl hardcodes qifei paths (`test_tree` python/gateway tests, `perf_tree`/`old_run_tree` paths,
   `cleanup_workers` roots) and a cfg key cannot redirect it, **copy the small function into localctl** instead of changing abctl. Note abctl's
   `render_units` globs `deploy/host/*.in` only, so `deploy/local/` must not be picked up by Remote's `abctl install`. Add a test that renders
   all `deploy/host/*.in` units and checks `git diff hail/main -- remote_gateway/deploy/host remote_gateway/deploy/abctl.py remote_gateway/deploy/run_host_harness.py`
   is empty (use `git diff --quiet origin-of-truth` style via a pinned list of sha256 of those files).
4. **localctl.py** (stdlib only, like abctl):
   - `releases` dir creation: `git -C <repo> worktree add --detach <releases>/<commit12> <commit>` where repo = the main checkout's git dir; then copy
     machine-local files the same way `~/bin/new_worktree_copy.py` does (modified tracked files + allowlisted model dirs from the main checkout's
     `git status`, byte-compare every copy; refuse on mismatch). Copy `AGENTS.md` only if the harness needs it (check; say what you found).
   - `test <ref>`: build release, run `abctl.release_checks` with the local cfg + `test_worker_inputs.py` in the release.
   - `update [ref]` (default `hail/main`; remote name from config, truares = `hail`): `git fetch`, refuse if ref does not contain the live commit
     (same rule as abctl `--allow-drop`), skip if already live, run checks, **wait idle**, switch `live` link atomically (`os.replace`), restart unit
     (`systemctl --user` with XDG_RUNTIME_DIR + DBUS_SESSION_BUS_ADDRESS set), health check ≤120 s (port 8769 listening, `/ui/` 200, run list API 200,
     Memory reachable through 8769 if there is a status endpoint), on failure point back + restart + report. History JSON + log JSONL in
     `environments/8769/state/`. Lock file so two updates never overlap.
   - `rollback [release]`: previous release from history (or named), waits idle, same switch path.
   - **idle** = no `daily_dev_v2 --worker` process, no frame-cleanup/run-compact in progress (`abctl.cleanup_workers` on daily-experiments), no
     Memory auto-import process running (find its process signature in `memory_auto_import.py`), **and no run in daily-experiments whose ledger says
     it is executing** (find the right state; an agent run between executions may have no worker but a live Codex agent — say what signal you used).
     Paused runs do not block. `--now` asks a person to type yes; default wait up to 6 h, checking every 2 min.
   - `prune`: keep live, previous, any release an unfinished run is frozen on (identity-lock `source_root`, as abctl `releases_in_use` but on
     daily-experiments), newest 3. Never touches the main checkout or any path outside `releases/`.
   - `install [--dry-run]`: render the unit to `~/.config/systemd/user/attentionbench-8769.service`; the old drop-in dir is **moved** (not deleted) to
     `environments/8769/state/dropins-backup-<time>/` because `override.conf` would override ExecStart. `--dry-run` prints a diff and the effective
     ExecStart/env (secrets redacted) next to `systemctl --user show attentionbench-8769 -p ExecStart -p Environment` of today. Does not restart.
   - `adopt`: first release = the commit the main checkout is on now, so the first switch changes the code path only, not the code.
   - `status`: live release + commit, unit state, idle detail, last history row.
   - `--unit/--port/--config` overrides so the whole thing can run as a second instance on a spare port (`attentionbench-8780` with its own data
     copy, no auto-import, no run-compact) for verification.
5. **Tests** (new, targeted): `remote_gateway/tests/test_localctl.py` and `test_run_local_harness.py`: unit render contains every flag/env above;
   launcher argv/env; idle logic (fake /proc + fake ledgers); release prune keeps live/previous/frozen; update refuses non-descendant; switch rolls back
   on failed health (systemctl + http stubbed); install moves drop-ins to backup. No real systemctl, no real port 8769.

## Rules for Codex

- Work only in `~/桌面/AttentionBench-Workspace/development/wt-local-release` (branch `local-release`). Never edit the main checkout
  `development/Tidybot-Universe-attention-native` or `~/桌面/Tidybot-Universe-attention-native`. Never touch `~/.config/systemd/user/*`, never
  run `systemctl` for real, never start anything on 8769 or 8878. Run `devexp-f42200084f9b8c182e98c7d2` is executing on 8769 right now.
- `PYTHONDONTWRITEBYTECODE=1`. Targeted tests only: `remote_gateway/tests/test_abctl.py`, `test_run_host_harness_alias.py`, the new tests.
  Python: `~/.cache/tidybot-attention/venv/bin/python -B -m pytest -q -p no:cacheprovider ...`.
- Do not commit; do not `git add -A`. Leave changes in the worktree; Claude reviews and commits.
- Show every error. English in code/comments. No secrets anywhere.
- At the end print: files changed, tests run with results, open questions.
