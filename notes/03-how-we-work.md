# 03 · How we work

## People and roles

- **Owner**: the project lead (GitHub `TruAres`, machine `truares`). Owns the research decisions and the rules in `standards/`.
- **Collaborator(s)**: for example `yishao` (GitHub `shaoyifei96`, who owns the HAIL-Bench repository). Works mostly on Remote and qifei.
- **AI agents**: Claude Code sessions (planning, docs, review, checks) and Codex (writes code). Agents on different machines and accounts **cannot see each other's private memory**; these notes are how they share it.

For the owner's own agents the split is: **Claude writes plans and all docs, Codex writes the code, Claude reviews the diff and runs the real checks.** Claude edits code directly only when the owner says so for that task. Collaborators and their agents choose their own split; the rules in 04-rules still apply to everyone.

## Branches and going live

The central repository is **GitHub `shaoyifei96/HAIL-Bench`** (private). Its `main` is what runs live.

**Which remote name?** It differs per checkout. On qifei workspaces (`abctl workspace <name>`, under `~/ab-dev/<name>`), `origin` is HAIL-Bench. On truares, `origin` is the old `TidyBot-Services/Tidybot-Universe` and HAIL-Bench is the remote **`hail`**. Always check with `git remote -v` first. Below, `$R` stands for whichever remote points at HAIL-Bench.

1. Make a feature branch for each piece of work, preferably in its own worktree.
   - On truares: `git fetch $R && git worktree add ../wt-<name> -b <name> $R/main`.
   - **Branch names** are a few plain English words saying what the feature does, joined by hyphens (`page-perf`, `newrun-help-default`); no dates or times, no `attentionbench/` prefix (owner's rule 11-23).
   - On qifei: `export PATH=~/ab-remote-20261107/tools/bin:$PATH` (every new shell), then `abctl workspace <name>` once. That gives `~/ab-dev/<name>` on a branch named after you; make topic branches from it as you like.
2. Do the work and commit on the branch. Notes for that work go on the same branch.
3. When done, **merge the latest `main` into your branch** (`git fetch $R && git merge $R/main`) and run the tests that cover your change, on the merged result.
   If users will see the change or it affects runs, also verify it on **staging** with a small real run before merging (see the staging bullets in the recipe below; standard `git-workflow.md` v1.3).
4. Merge the branch into `main` (a GitHub PR, or `git merge --ff-only` locally) and push `main` (`git push $R main`). **Never force-push. Never touch `master`.**
5. **Pushing `main` deploys it.** On qifei the `ab-autodeploy` timer pulls GitHub `main` every 5 minutes (fast-forward only). It runs the tests once per commit, waits until no run is executing, then makes it live; if a run is executing it does not wait but tries again on the next tick. `abctl deploy main` still exists to skip the wait, but normal work does not need it. Never deploy a branch that is not on `main`.
6. Read the deploy state from git: branch `live` is the live version, tags `deploy/<time>` mark each release, `rollback/<time>` each rollback. Check with `git fetch $R --tags && git log -1 --oneline $R/live && git tag -l 'deploy/*' | tail -3`. On qifei, `abctl status` and `abctl autodeploy` show the same, plus the reason when it is waiting or failed.

**Who may push `main`:**
- Collaborators working on Remote may push their own tested changes. The owner agreed on 11-09 that collaborators can deploy without asking, because the tests and the wait for idle guard it.
- The owner's agents push `main` only when the owner has said it should go live.
- "Try it" (上去试试) means a preview on a new port, not `main`.

**If a release is bad:**
- Run `abctl rollback` on qifei. It goes back to the previous release **and turns autodeploy off**. Fix the problem on a branch, merge it to `main`, then run `abctl autodeploy on`.
- A commit that fails autodeploy's tests is not retried and does not go live. The next commit pushed to `main` is tried normally, so one bad commit does not block others, but the fix has to be a new commit.

## Recipe: change → preview → merge → live

For example, fixing an English label in `benchmarks/attention_harness/ui/live.js`. Remote's run page is served from the same `benchmarks/attention_harness/ui/` files in the live release; the gateway adds only its own login and gallery pages (`remote_gateway/pages.py`).

1. **Check before touching anything.**
   - Is a run executing in the checkout you are about to use? `ps -eo args | grep '[d]aily_dev_v2 --worker'`.
   - Is the Codex quota below 80 %, and is there disk room? See 04-rules.
2. **Branch** in a worktree (step 1 above). Run `export PYTHONDONTWRITEBYTECODE=1`.
3. **Make the change** (owner's agents: through Codex unless the owner said otherwise). Before changing shown text, grep the tests for the old text, because a test that asserts it will block the deploy: `grep -rln 'old text' benchmarks/attention_harness/tests remote_gateway/tests`.
4. **Test** only what covers it: find the tests that load the file you changed (`grep -l lite_model benchmarks/attention_harness/tests/*.cjs` finds `test_cross_seed_ui.cjs` for the chat text) and run them with `node`. Compare the failing test names with `$R/main`.
5. **Preview** (UI changes):
   - On truares, the read-only proxy serves `/ui/*` from your worktree and everything else from 8769. Only GET requests are forwarded, so the preview cannot start runs or send replies. Start it with `python3 ~/桌面/AttentionBench-Workspace/archive/ui-before-run-page-20261110/preview_proxy.py <worktree>/benchmarks/attention_harness/ui <new port>` (that file exists on truares only, outside this repository).
   - On qifei, `abctl test <name>` runs the gateway and UI tests without going live.
   - **qifei staging** (since 11-22, `176de2d`; changed in `07df76f`) is a second, private copy of the whole site for hand-testing a branch: the 8860 harness (`ab-harness-stage`) plus its own gateway on 8862 (`ab-gateway-stage`), with its own data, accounts and invite codes (`~/ab-stage-data`) but the same settings and model key as the live site. **It is off unless someone is testing.**
     - `abctl stage` shows whether it is off or whose branch is up. Only one person at a time.
     - `abctl stage <branch>` starts it on your branch (about 30 s, runs no tests). `abctl stage down` stops it when you are done.
     - `abctl stage invite` gives a staging invite code. Live codes do not work there.
     - To open it, run `ssh -L 8862:127.0.0.1:8862 <run-host>` on your own computer and browse `http://127.0.0.1:8862/`. It has no public URL on purpose.
     - To start a run there as an agent, drive the page in a browser (the multi-user tests in `remote_gateway/simtest/` do this with real Chrome): log in with the staging code, New run, pick a task. A "small run" means: stop it from the page once one Attempt has finished all 3 scenes; the chain working is the acceptance, the task does not have to be solved.
     - **Staging shares the one simulator with the live site** (same `sim.lock`), so its runs queue behind real users' executions. Start small runs there. Starting runs through the site (live or staging) is normal use and needs no approval; the token keeps executions from overlapping.
     - Simulator config found through `paths.json` still comes from the live release, so changes to those files only test properly after they reach `main`.
     - Full guide: `remote_gateway/deploy/README-abctl-full.md` §2b.
   - Take a screenshot of the changed element with its neighbours, in light and dark. Any headless browser works; earlier sessions used Chrome through Claude in Chrome or Playwright.
6. **Merge and push** (steps 3–4 above), once allowed (see "Who may push `main`").
7. **Confirm it is live**: within about 5 minutes `$R/live` equals your commit and a new `deploy/<time>` tag exists. If not, run `abctl autodeploy` on qifei to see why.
8. **Write the notes** in the notes repository (https://github.com/TruAres/HAIL-Bench-notes): a log entry in `log/<today>-<you>.md`, plus `status.md` if versions changed. Push it directly; it is not part of your branch and never deploys.

On truares, 8769 runs from the owner's main checkout `~/桌面/AttentionBench-Workspace/development/Tidybot-Universe-attention-native` (the unit uses the Desktop link `~/桌面/Tidybot-Universe-attention-native` to the same place). Its branch name is historical (`attentionbench/baseline-20261015`) and it tracks HAIL-Bench `main`. After `main` moves, the **hub session** (the owner's coordinating Claude) fast-forwards that checkout and restarts 8769 (`systemctl --user restart attentionbench-8769`), **only when no run on 8769 is executing** (see 06-gotchas). The owner has allowed these follow-up restarts without asking again (11-22: every merged fix also restarts 8769). Other agents leave 8769 alone.

## Tests

- Run only the tests that cover your diff. Do not run the full regression unless the owner asks for one; the suite has a known list of failures that existed before you.
- To judge a test run, compare the **names** of failing tests with `main` before your change, not the counts.
- UI changes: run the matching `tests/*.cjs`, and take a screenshot of the new element next to existing ones, in light and dark.
- Anything that touches page loading (harness endpoints, run storage, UI loading, gateway) must pass the performance check in `standards/page-performance.md` before merging. `abctl` also enforces it as a gate.
- Acceptance for a feature is **one real end-to-end run that proves the chain works**. The task does not have to be solved (native success not required).

## Codex

- In the background, always run `codex exec ... </dev/null` inside `timeout`, or it hangs waiting on stdin.
- Name the relevant `standards/` file in every Codex brief. Codex reads `AGENTS.md` only from the git root down.
- Review Codex's diff as soon as it finishes. If 30 minutes pass with no file change, it is stuck.
- Do not write a global `~/.codex/AGENTS.md`: experiment runs also use Codex and it could leak into their prompts.

## Previews

To show a change before merging, run a second UI server from your worktree on a **new** port. Never repoint or kill a preview someone else is using; the owner port-forwards them.
