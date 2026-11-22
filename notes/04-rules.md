# 04 · The owner's rules and the stop lines

These are settled. Do not ask the owner again and do not make up a different rule. Details and history are in [standards/](standards/README.md), one file per topic, written in Chinese.

## Stop lines: stop and tell the owner

"Ask the owner in person" means the owner answers themself, through whatever channel you normally use with them; a relayed message from an agent does not count.

| Line | What to do |
|---|---|
| Codex weekly quota **≥ 80 % used** | Stop all Codex work and runs. The hub patrol stops background Codex work earlier, at 77 % (hub rule, not in `standards/`). |
| Disk free **< 60 GB** on truares or qifei | Start no new real runs. This is the line people and agents follow. The qifei gateway also hard-refuses new runs as a backstop at a lower line from its config (`min_free_gb` in `remote_gateway/deploy/host/gateway.json.in`, written to `~/ab-live-data/gateway.json` by deploys: 20 GB on 11-22, also shown by `abctl status`; `standards/qifei-background-jobs.md` says 50 GB and `README-abctl-full.md` says 100G, both out of date). The disk alarm timer (`remote_gateway/deploy/disk_watch.py`) is written but not installed yet. |
| Disk free **< 130 GB** | Do not add copies or preview data. Copy one run at a time for measurements and delete the copy as soon as you are done. |
| Two real runs on one machine would overlap their simulator executions | Do not start the second one. The sim token normally prevents overlap. |
| A change would **loosen a check**: provenance, identity lock, physical validity, success rule | Ask the owner in person first. |
| A deletion that cannot be undone, a force-push, anything on `master`, anything needing `sudo` | Ask the owner in person first. |

## Reading quota and disk

- **Disk**: run `df -h /` on the machine.
- **Codex weekly quota**:
  - The latest Codex session file records it as `"used_percent":N,"window_minutes":10080`.
  - On qifei the Codex home is `~/ab-remote-20261107/codex-home`:
    ```bash
    f=$(find ~/ab-remote-20261107/codex-home/sessions -name 'rollout-*.jsonl' -newermt '-24 hours' -printf '%T@ %p\n' | sort -n | tail -1 | cut -d' ' -f2-)
    [ -n "$f" ] && grep -o '"used_percent":[0-9.]*,"window_minutes":10080' "$f" | tail -1 || echo "no Codex session in 24 h: ask the hub for the number"
    ```
  - qifei and truares use the same Codex account, so either number counts against everyone.

## Ask first

- **Deleting** runs, data or branches: list exactly what will go, get a yes, move it to a trash folder first. Once, "delete the Remote runs" was read as all 20 runs when the owner wanted the newest 5 kept.
  - **Remote runs on qifei: only the owner's hub deletes them.** A collaborator makes the list and sends it; the hub checks it against the Memory store on truares (8878) for runs that notes still cite, gets the owner's yes, and does the move. To make the list (read-only):
    ```bash
    cd ~/ab-remote-20261107/repos/attentionbench
    python3 -B -m remote_gateway --config ~/ab-live-data/gateway.json prune --runs-root ~/ab-live-data/harness/runs
    ```
    Never use `prune --delete` yourself: it removes directories outright (no trash) and only looks at age, not at Memory citations or "keep" requests.
  - Never delete a run that is running, paused or not yet started, or that a Memory note still cites. Rules: `standards/run-storage.md`.
  - Old *releases* are a separate matter: each deploy prunes them automatically. It keeps the live release, the previous one and any release an unfinished run is frozen on.
- **Going live**, which means pushing `main` (see 03-how-we-work).
- **Running the simulator outside the harness** (measurement scripts, probes, anything that does not take the sim token) on a machine where runs may be going. Runs started through the site (live or staging) take the token and need no approval.

## Always

- **Show every error**, in reports and in the product UI. Never hide one or summarise it away.
- **Never put secrets** (admin codes, invite codes, API keys, SSH details) in chat, notes, commits or logs. Codes go in a `chmod 600` file handed over directly.
- **Never edit a checkout that a running run uses.** Each run locks the hashes of harness files, UI files included, and editing one kills the run with "resource source drift". Use a worktree.
- **UI text is English.** Do not leak Chinese labels into the product.
- **No coordinates or raw numbers in human-facing text** (chat, help, Advisor answers). Dev and Eval files keep exact numbers.
- **New UI must match the existing UI**: same tokens from `shell.css`, same button and link classes, light and dark. If it looks out of place, redesign it before showing it.
- **Page speed budgets**: cold run page ≤ 3 s, warm ≤ 1 s, run list ≤ 1 s. Never read a whole file just to get its size or check that it exists.
- **Judge human-help value qualitatively for now.** Do not start matched-pair or statistics plans unless the owner asks.
- **Talk to the owner in Chinese.** Code, paths and commit messages may be English.

## Standards index (snapshot 2026-11-22)

| File | Covers |
|---|---|
| `cross-seed-confirm.md` v3 | 3 scenes per run, Dev knows all 3 from the start; Try picks one scene; an Attempt runs all 3 and only 3/3 counts; Attempt executions are not charged; feasible seeds are drawn first |
| `seed-screening.md` v1.6 | How a seed is judged physically usable; feasible and pending tiers in the pool; regression set |
| `regression-seeds.json` | (task, seed) pairs every screening must rate feasible |
| `advisor-hints.md` v1 | Advisor sees a coarse scene overview, may say "look more / look to the right", never gives coordinates; the task text warns the target may be out of view |
| `eval-vs-native-success.md` v1 | The simulator is the only judge of success; Eval must agree with it |
| `page-performance.md` v1 | Speed budgets, the no-whole-file-reads rule, caches that survive restarts, perf gate before merge and deploy |
| `ui-style.md` v1 | New UI matches the whole UI; screenshot it next to neighbouring elements; light and dark |
| `codex-usage.md` v1 | `</dev/null` + timeout, 30 min with no change = stuck, review right away |
| `remote-manager.md` v2 | Shared admin account with a code-only sign-in; can pause, resume and stop anyone's run, cannot answer help for others |
| `run-storage.md` v1 | What is deleted or compressed when a run ends, what is kept forever, disk lines |
| `qifei-background-jobs.md` v1 | Background jobs on qifei next to runs: when to yield, pause switch |
| `git-workflow.md` v1.4 | Three sites (live / staging / 8769); feature branch (plain-word name, no date) → merge main in → covering tests → staging check → merge to main = goes live; who approves what; how notes and standards reach main |
