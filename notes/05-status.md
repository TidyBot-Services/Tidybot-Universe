# 05 · Status now

Overwrite this file when something here stops being true. Keep the date on each section.

## Versions (2026-11-22 16:40 EST = 11-23 05:40 CST)

| Where | Version |
|---|---|
| GitHub HAIL-Bench `main` | this commit (`yifei`: old-run alias in the live unit, notes), on top of `be7748b` (home-bg-hail) |
| qifei live (Remote) | `be7748b` via autodeploy; this commit goes live the same way. Public URL changed 11-22 16:04 EST to https://float-blank-employers-capabilities.trycloudflare.com (tunnel unit renamed) |
| qifei staging (8860 + 8862) | down (`abctl stage` to check); off unless someone is testing |
| truares 8769 | `2dea8a8`, restarted 00:49 CST 11-23 |

## What is in `main` now (newest first)

- **11-22 EST** `c9d6045` (yishao): qifei data dirs are `~/ab-live-data` / `~/ab-stage-data` (old names kept as symlinks for old runs); services renamed `ab-*-live` / `ab-*-stage`; gateway settings and the former hand-made harness drop-ins live in `remote_gateway/deploy/host/` (`gateway.json.in` is written to the live config on deploy, with a backup and rollback). This commit: the live unit declares the old-data alias so old run pages keep opening.
- **11-23** These notes (`notes/`, `CLAUDE.md`) and a synced copy of the owner's standards (`notes/standards/`).
- **11-23** `2dea8a8` page-perf: run pages read sizes from the compaction receipt, finished-run view cache survives restarts, polling stops in hidden tabs, and a page performance gate runs in `abctl test`, `deploy` and `autodeploy`. On qifei the largest run's first screen went from 21.1 s to 2.0 s cold and from 2.2 s to 0.37 s warm. Also adds `docs/REPORT-qifei-sim-capacity-20261122.md`.
- **11-23** `83a7dec` newrun-help-default: New run's default help choice ("You first, then AI") is no longer refused on 8769.
- **11-22** `07df76f` (yishao): staging is off unless someone is testing; it uses the same settings and model key as the live site.
- **11-22** `4866ea1`: cross-seed v3 smoke fixes (the R5 extra-scene Eval KeyError, and the `--scene K` probe FileExistsError).
- **11-22** `176de2d` / `bc524cb` (yishao): `abctl stage`; only `main` goes live; autodeploy timer; `deploy/` tags and the `live` branch.
- **11-22** `e360294`: cross-seed v3 (3 scenes per run, Try picks a scene, an Attempt runs all 3, 3/3 solves) and Advisor v4 (coarse scene overview, no coordinates).
- Earlier: oracle perception; object names given to Dev per scene; cross-seed for R5 fixture tasks; chat text without coordinates; admin code sign-in on Remote.

## Work in progress

| Work | Where | State |
|---|---|---|
| Several simulator tokens on qifei (default 4) | branch `sim-tokens` (sub-session) | Being built. It will be verified on staging only and **not merged** until the owner decides. |
| Cross-seed v3 smoke run on 8769 | round 3 pending | Round 2 proved the chain: all 3 scenes ran with their own Eval. The `--scene K` probe fix has not been exercised by a real run yet. |

## Waiting on the owner

- **Live outage (found 11-23), fixed:** finished-run pages on qifei returned 409 after the 11-22 data-dir rename. Fixed by the declared data-root alias (`old-run-paths`, `replay-video-paths`); broken again for about 30 minutes on 11-22 16:04–16:35 EST when the units were renamed (the alias had been derived from the old path on the command line), now declared in the unit template. No run data rewritten.

- Simulator token count. Measured on qifei: 1–9 concurrent executions all gave identical results, but throughput hardly grows after 6. The recommendation is 4, or 6 with a free-GPU-memory check. With the screening job running, 2. Report §7–8.
- qifei disk is at about 129 GB free, just under the 130 GB preview-data floor; about 14 GB went missing on 11-22 and its source has not been checked.
- Delete a 272 MB planner snapshot left on qifei by the capacity test?
- Seeds without a scene fingerprint run without a scene contract (`a6aa1ba`): acceptable?
- Seed screening still lacks multi-segment base-path checks and a visibility check.
