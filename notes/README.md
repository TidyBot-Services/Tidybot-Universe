# HAIL-Bench notes: start here

These notes are the project's shared memory. Every person and every AI agent (Claude Code, Codex, whoever runs them, on any machine or account) reads them before working and writes to them after working. They exist because each agent's private memory (for example `~/.claude/projects/.../memory/`) lives on one machine under one account, and other agents never see it.

If you are new, read in this order (about 15 minutes):

1. [01-project.md](01-project.md): what HAIL is, why it exists, and the words we use.
2. [02-system-map.md](02-system-map.md): the parts, where their code is, which machine runs what.
3. [03-how-we-work.md](03-how-we-work.md): branches, tests, going live, who does what.
4. [04-rules.md](04-rules.md): the owner's rules and the stop lines. **Read this before changing anything.**
5. **The running notes repository** [TruAres/HAIL-Bench-notes](https://github.com/TruAres/HAIL-Bench-notes): `status.md` (what is true right now, and what is open) and `log/` (what changed, day by day; read the last two or three days). Clone it next to your checkout (truares: `~/桌面/AttentionBench-Workspace/notes`, qifei: `~/ab-notes`) and `git pull` it before you start.
6. [06-gotchas.md](06-gotchas.md): traps that have already cost us hours.
7. [standards/](standards/README.md): the owner's detailed rules, one file per topic (written in Chinese).

## Where things go

| Kind of fact | Goes in | Example |
|---|---|---|
| A rule the project owner set | `standards/<topic>.md`, with a change-log line | "3/3 scenes must pass for a task to count as solved" |
| What is true now (versions, open items) | notes repository `status.md`, overwritten when it changes | "qifei live = bc524cb" |
| Something that changed | notes repository `log/YYYY-MM-DD-<person>.md`, one entry per change | "merged perf fix c720ff5; cold load 20.8 s → 2.2 s" |
| A trap and how to avoid it | `06-gotchas.md` | "qifei harness Python is 3.10, the sandbox Python is 3.12" |
| A long plan or report | `docs/PLAN-…md` / `docs/REPORT-…md`, linked from a log entry | |
| Personal preferences, scratch, debug output | your own private memory, **not here** | |

`STATUS.md` in the repository root and `docs/ai-memory/` are older logs from before these notes. Read them for history, but do not add to them.

## Why logs and status are in a separate repository

Owner's decision 11-23. If they lived here, every note would change code `main` and trigger an autodeploy, and switching to another branch would hide the newest notes. The notes that explain the code (this file, 01–04, 06, `standards/`) stay here because they should follow the code's version. Entry format and granularity rules are in the notes repository's README.

## After you work

1. In the notes repository: add your entries to `log/<today>-<you>.md` (Eastern date), update `status.md` if what is true now changed, then `git pull --rebase && git push`. No branch and no approval needed; it never deploys anything.
2. If the owner set or changed a rule: the owner's own agents update the master copy on truares (`~/桌面/AttentionBench-Workspace/standards/`) and copy it into `notes/standards/` here; everyone else writes the change in a log entry under "needs owner" so the hub can do that. (Owner's decision 11-23: the truares copy is the master. The hub syncs it into `notes/standards/` inside every branch it merges to `main`; if rules changed on a day with no merge, it opens a `notes-sync` branch at the day's last patrol. See `standards/git-workflow.md` §4.)
3. If you changed how the code works, update the matching file here (01–04, 06) on your feature branch, together with the code.
