# 06 · Gotchas

Each of these has already cost real time. Add new ones at the bottom, with the date.

## Runs and checkouts

- **Editing harness or UI files in a checkout that a running run uses kills that run** ("resource source drift"). Before touching the main checkout, check for running workers with `ps -eo args | grep 'daily_dev_v2 --worker'`. If there are any, work in a worktree. Committing is safe; writing `__pycache__` is not, so set `PYTHONDONTWRITEBYTECODE=1`.
- **Restarting 8769 or Remote while a run executes** interrupts it. Wait until it is idle; `abctl` and autodeploy wait by themselves.
- **Runs created on a broken release stay broken**: the release is frozen into the run. After fixing the release, start a new run.

## qifei and the sandbox

- **The qifei harness Python is 3.10, but the sandbox runs `/usr/bin/python3`, which is 3.12.** Mounting the harness's numpy into the sandbox breaks `import numpy`. The fix is `sandbox_numpy_root()` in `openarm365_dev_v2/agent_sandbox.py`. A repro from a 3.12 parent hides this bug; reproduce with the real harness Python.
- The Cloudflare quick tunnel URL changes whenever the tunnel restarts. Get the current one with `abctl url`.
- Before 11-18, the release clean-up that every deploy runs could delete the release a paused run was frozen on, and that run could never resume ("frozen experiment runtime missing"). It now keeps any release an unfinished run (on 8870 or the 8860 test harness) is frozen on. Do not delete releases by hand.
- `abctl deploy` refuses a commit whose UI tests fail. A test that still asserts old UI behaviour blocks deploys until it is updated.

- **Old runs record absolute data paths (11-22).** Renaming qifei's data dir (`ab-campus-data` → `ab-live-data`) broke three things in turn: the deploy health check (`key_loaded` looked for the old spelling), finished-run pages (409: `frame_cleanup.safe()` refuses symlinked paths), and, after the units were renamed to start through the new path, those pages again, because the launcher had derived the alias from the old name on its command line. The alias is now declared in `ab-harness-live.service.in`. Do not rewrite paths inside run data: manifests carry sha256 digests that the harness checks. After any rename, run a deploy and open an old finished run page.
- **Renaming or restarting the tunnel unit changes the public URL** (11-22: now https://float-blank-employers-capabilities.trycloudflare.com). Tell users; `abctl url` shows it.
- **Do not edit `~/ab-live-data/gateway.json` or add drop-ins under `~/.config/systemd/user/*.d/`.** Deploys overwrite the config from `gateway.json.in`, and `abctl install` does not know drop-ins. Change the templates.

## Repository

- **Never commit directly on `main`, least of all on qifei's bare repository.** On 11-22 a commit made on qifei's `main` while another was pushed to GitHub `main` made the two diverge; autodeploy stopped ("diverged; merge them by hand") until the qifei commit was rebased onto GitHub's `main` (07df76f). Commit on a branch, push to GitHub, merge there.
- The **root `setup.sh` treats `--help` as an environment name and starts cloning.** The installer is `scripts/attentionbench/setup.sh`. Read a script before running it with `--help`.
- `~/bin/new-worktree.sh` on truares copies machine-local untracked model files into the new worktree, so **do not `git add -A`** in truares worktrees. Add files by name. (`README-abctl.md` says `git add -A` for qifei workspaces, which do not have those files. Still check `git status` before committing.)
- Plans and reports are written in two places. Older ones, and those cited by `standards/`, live in the owner's workspace on truares (`~/桌面/AttentionBench-Workspace/docs/`), not in this repository, so links like `../docs/REPORT-…` from `notes/standards/` may not resolve here. New reports that others need go in this repository's `docs/`.
- The root `CLAUDE.md` used to be a symlink to a missing file, and `AGENTS.md` is gitignored. Do not rely on either for instructions; these notes are the source.
- Some `openarm365/model/*` and `openarm_mobile/model/*` files differ from `HEAD` on purpose: they were path-rewritten for each machine. Do not commit them.

## Text the agent and humans see

- Chinese labels have leaked into the English UI when a brief was written in Chinese. **Write UI strings in English in the brief.**
- Coordinates such as `(0.535, -2.397, 0.958)` showed up in the chat. Human-facing text must not contain them (see 04-rules).

## Codex

- `codex exec` in the background without `</dev/null` prints "Reading additional input from stdin..." and hangs forever. This has happened at least four times.

## Machine

- truares has had RAM bit flips: one bit flipped in the page cache (11-01) and in a git object (11-07). If a file or git object is corrupt but the disk is fine, evict it from the cache and reread it before assuming the code is wrong.
