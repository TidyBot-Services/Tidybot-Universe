# Switch 8769 to per-commit releases, and roll back (branch `local-release`)

Status: verified on spare port 8780 (11-22 EST); **8769 not touched**. Needs the owner's OK to merge and to switch.

## Verified on 8780 (separate unit, config, store snapshot, 5 real finished runs copied; removed afterwards)

| Check | Result |
|---|---|
| `localctl adopt local-release` (real gates) | gateway tests 512 passed (140 s); UI tests no new failures vs. main checkout baseline; perf gate passed (cold 1.73 / 0.67 / 0.66 s, warm 0.13 / 0.06 / 0.09 s; budget cold ≤ 3 s, warm ≤ 1 s); old-run gate 78/78 requests, 5 runs; worker-input tests 19 passed. Whole adopt 5 min 35 s |
| Instance after adopt | unit `attentionbench-8780` active, `/ui/` 200, `/api/runs` 200 |
| Old runs opened through 8780 | run page 5/5, cell view 5/5, frame manifests 8/8 (200), replay packets 52/52 (200), replay videos 8/8 (206 Range) |
| `localctl update <new commit>` | same gates passed again; switched to the new release and restarted |
| `localctl rollback` | back to the previous release, `/ui/` 200 |
| Switch while a worker runs | refused: "still busy after 0.005 h: worker pid …; not switched"; live link unchanged |
| Remote | `git diff hail/main -- remote_gateway/deploy/host abctl.py run_host_harness.py` empty; 62 existing remote_gateway files unchanged; sha pin test + abctl-function drift test pass; 142 targeted tests pass |

Not verified (cannot be on a spare port): a real run executing through the new unit; Memory 8878 calls (the spare had no Memory flags); `install` against the real 8769 unit (only `--dry-run`-style rendering was checked on 8780).

## Things the owner should know before switching

1. **A paused run resumes on the code it was frozen on, not on the new release.** Run `devexp-f42200…` froze `source_root` = the main checkout (`development/Tidybot-Universe-attention-native`). That path keeps existing, so it still resumes, but with whatever the main checkout then contains. New runs freeze their release folder (`environments/8769/releases/<commit>`); pruning keeps releases that unfinished runs are frozen on. So: do not edit or move the main checkout while that run is paused.
2. The first release must be a commit that contains `run_local_harness.py`, i.e. main **after** this branch is merged. The current main checkout (e2ce171) cannot be adopted as is. `localctl adopt hail/main` is the command (it takes a ref).
3. Merging to main autodeploys Remote. This branch only adds files (`localctl.py`, `run_local_harness.py`, `deploy/local/`, tests, docs). The gateway test directory on qifei will run the new tests too; they passed locally inside the 512-test gate. Remote's own files are byte-identical.
4. The perf gate writes a view cache to `daily-experiments/.view-cache` (same as Remote does in its runs dir).
5. After the switch the main checkout is no longer what 8769 runs. Editing it is safe for runs (except the frozen paused run above).
6. `localctl update` waits up to 6 h for idle (no worker, no cleanup, no Memory import, no ledger in state `running`); paused runs do not block.

## Switch-over (only after the owner says yes; 8769 idle or paused)

```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus
PY=~/.cache/tidybot-attention/venv/bin/python
# 1. merge local-release into main (--no-ff), push; hub fast-forwards its checkouts as usual. Remote autodeploys.
# 2. from a worktree/checkout of main:
cd remote_gateway/deploy
$PY -B localctl.py install --dry-run     # read the diff: flags/env must equal today's; secrets are redacted
$PY -B localctl.py install               # writes the unit; moves the 5 drop-ins and keeps the old unit text in
                                         #   environments/8769/state/{dropins-backup-*,unit-backup-*.service}; NO restart
$PY -B localctl.py adopt hail/main       # gates (~5.5 min) -> wait idle -> live link -> restart -> health check
$PY -B localctl.py status
```
Then open 8769, open an old run (page, replay), open the Memory page. Day to day after that: `localctl update` (fetch hail/main, gates, wait idle, switch, health check, auto-switch-back on failure).

## Rollback

* After any later update: `localctl rollback` (previous release; also `rollback <release-name>`).
* If the first `adopt` fails: it removes the live link and stops the unit (there was no previous release). Restore the old setup, data untouched:
```bash
S=~/桌面/AttentionBench-Workspace/environments/8769/state
U=~/.config/systemd/user
cp $(ls -t $S/unit-backup-*.service | tail -1) $U/attentionbench-8769.service   # the oldest backup = the hand-made unit
mv $(ls -dt $S/dropins-backup-* | tail -1) $U/attentionbench-8769.service.d
systemctl --user daemon-reload && systemctl --user restart attentionbench-8769
```
The old unit runs the main checkout and `serve_daily.py` again, exactly as before.
