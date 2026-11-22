# 02 · System map

## Machines

| Machine | What it is | What runs there |
|---|---|---|
| **truares** | The owner's workstation (RTX 5070 Ti 16 GB) | **8769**: the owner's operator UI and harness (systemd user unit `attentionbench-8769`). **8878**: the Memory service (unit `attention-memory-8878`). Preview servers on other ports (89xx). The hub Claude session and most development worktrees. |
| **qifei** | Shared lab machine (RTX 5090 32 GB), one shared `qifei` account. Ask the owner for SSH access; it needs Penn VPN. | **Remote**, the public site. Gateway on 8871 (`ab-gateway-campus`); harnesses on 8870 (`ab-harness-campus`, used by the public site) and 8860 (`ab-harness-test`; since 11-22 the **staging** harness, behind its own private gateway 8862 `ab-gateway-stage`, code from `repos/attentionbench-stage`, data `~/ab-remote-data`, off unless someone is testing; its runs are real runs too, treat them the same); Cloudflare quick tunnel (`ab-tunnel-campus`, so the URL changes when it restarts); autodeploy timer `ab-autodeploy`. |

Both machines must stay usable when the other is down. Remote must not depend on truares.

## Code (this repository)

| Path | What it is |
|---|---|
| `benchmarks/attention_harness/` | The harness: run loop, Dev/Eval/Advisor wiring (`dev_agent_*.py`), help routing, quota, Memory client, cross-seed (`dev_agent_cross_seed.py`), Advisor scene overview (`dev_advisor_overview.py`). |
| `benchmarks/attention_harness/ui/` | Operator UI, plain JS and HTML: `index.html` + `live.js` (run page), `lite_model.js` (chat text), `home.*` (cover page), `shell.css` (shared header, tokens, light and dark). Front-end tests are `benchmarks/attention_harness/tests/*.cjs`. |
| `openarm365_dev_v2/` | Dev v2 runtime: the sandbox Dev's code runs in (`agent_sandbox.py`, bwrap + `/usr/bin/python3`), robot SDK (`agent_sdk.py`), oracle perception (`oracle_perception.py`), fixture task success checks (`fixture_success.py`), scene contracts, formal freezes. |
| `openarm365/`, `openarm_mobile/`, `openarm_bimanual/` | Robot models and launch configs. Some model files are machine-local and deliberately not committed. |
| `curobo_v2/` | cuRobo planner integration and its locked deployments. |
| `robosuite_sim/`, `openarm_robocasa/` | Simulator side. |
| `remote_gateway/` | The Remote site: `server.py`, `pages.py` (login, gallery, run pages), `store.py` (sqlite), `policy.py` (limits), `simtest/` (multi-user browser tests), `deploy/abctl.py` (deploy tool) and `deploy/README-abctl.md` (how to deploy). |
| `scripts/attentionbench/` | Installer (`setup.sh` here, **not** the root `setup.sh`), `doctor.sh`, planner proof, publish tools. |
| `config/attentionbench/` | Locked environments, AppArmor profile for bwrap, wheels. |
| `docs/` | Plans (`PLAN-…`), reports (`REPORT-…`), the collaborator install guide `attentionbench_collaborator_setup.md`. |

The **Memory service** is a separate repository, `attention_memory_service`, served on 8878.

## How a run flows

1. Someone starts a run from 8769 or Remote by picking a task. The run freezes its 3 scenes and an identity lock: SHA-256 hashes of the harness files.
2. Dev works in a loop: read the task (instruction per scene, object names), write a program, **Try** it on one scene, look at cameras and logs, and ask for help if stuck.
3. Help goes to a real person (run page, waiting 120 s in interactive mode) or to the Advisor.
4. Dev hands in an **Attempt**. It runs on all 3 scenes and Eval judges each scene. Only 3/3 counts as solved.
5. The run ends solved, out of budget, stopped by a person, or stopped for no progress. It is compacted: frames deleted, logs compressed, receipt `run-compact.json`.

Only one simulator execution runs at a time per machine (a host-wide sim token, `sim_timeshare.py`). Other runs wait for the token, and waiting time is not charged to them.

## Where data lives

| Data | truares | qifei |
|---|---|---|
| Run directories | under the 8769 store (see the unit's `--store`) | `~/ab-live-data/harness/runs/` (live), `~/ab-stage-data/` (staging). Before 11-22 these were `ab-campus-data` / `ab-remote-data`; the old names are symlinks because old runs record them |
| Releases | — | `~/ab-remote-20261107/releases/<sha12>/`; live = the symlink `repos/attentionbench` |
| Gateway database | — | `~/ab-live-data/gateway-state/gateway.sqlite3`, backed up on every deploy to `~/ab-live-data/gateway-backups/` |
| Gateway settings | — | in git: `remote_gateway/deploy/host/gateway.json.in`; deploys write it to `~/ab-live-data/gateway.json` (do not edit that file) |
| qifei services (systemd --user) | — | live: `ab-harness-live` (8870), `ab-gateway-live` (8871), `ab-tunnel-live` (public URL); staging: `ab-harness-stage` (8860), `ab-gateway-stage` (8862), off unless testing; `ab-autodeploy.timer`. Units come from `remote_gateway/deploy/host/*.in` via `abctl install`; no hand-made drop-ins |
| Owner's standards | `~/桌面/AttentionBench-Workspace/standards/` (the master, owner's decision 11-23; the hub syncs it into `notes/standards/` regularly) | — |
| Owner's plans and reports | `~/桌面/AttentionBench-Workspace/docs/` (many are not in this repository) | — |

Old paths under `~/桌面/<name>` and `Documents/Codex/2026-10-xx/...` still appear in frozen records and service units. **Do not delete a `Documents/Codex` folder** without checking the service units first: the services run from some of them.
