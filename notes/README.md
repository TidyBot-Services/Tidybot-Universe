# HAIL-Bench notes: start here

These notes are the project's shared memory. Every person and every AI agent (Claude Code, Codex, whoever runs them, on any machine or account) reads them before working and writes to them after working. They exist because each agent's private memory (for example `~/.claude/projects/.../memory/`) lives on one machine under one account, and other agents never see it.

If you are new, read in this order (about 15 minutes):

1. [01-project.md](01-project.md): what HAIL is, why it exists, and the words we use.
2. [02-system-map.md](02-system-map.md): the parts, where their code is, which machine runs what.
3. [03-how-we-work.md](03-how-we-work.md): branches, tests, going live, who does what.
4. [04-rules.md](04-rules.md): the owner's rules and the stop lines. **Read this before changing anything.**
5. [05-status.md](05-status.md): what is true right now, and what is open.
6. [06-gotchas.md](06-gotchas.md): traps that have already cost us hours.
7. [standards/](standards/README.md): the owner's detailed rules, one file per topic (written in Chinese).
8. [log/](log/): what changed, day by day. Read the last two or three days.

## Where things go

| Kind of fact | Goes in | Example |
|---|---|---|
| A rule the project owner set | `standards/<topic>.md`, with a change-log line | "3/3 scenes must pass for a task to count as solved" |
| What is true now (versions, open items) | `05-status.md`, overwritten when it changes | "qifei live = bc524cb" |
| Something that changed | `log/YYYY-MM-DD.md`, one entry per change | "merged perf fix c720ff5; cold load 20.8 s → 2.2 s" |
| A trap and how to avoid it | `06-gotchas.md` | "qifei harness Python is 3.10, the sandbox Python is 3.12" |
| A long plan or report | `docs/PLAN-…md` / `docs/REPORT-…md`, linked from a log entry | |
| Personal preferences, scratch, debug output | your own private memory, **not here** | |

`STATUS.md` in the repository root and `docs/ai-memory/` are older logs from before these notes. Read them for history, but do not add to them.

## Granularity: what one log entry is

The goal is that two agents who never talked write entries of the same size, so a reader can rebuild the state from the log alone.

- **One entry = one change that someone else would need to know about**: a merge into `main`, a release going live, a rule the owner set or changed, a real run whose result matters, a decision that is still waiting, or a breakage.
- **Not an entry**: each commit on a feature branch, each test you ran while working, each idea you tried and dropped, or each patrol where nothing changed. Those stay in your branch or your private notes.
- **Size**: 3 to 8 lines. If it needs more, write a `docs/REPORT-…md` and link it.
- Every entry has these fields. Leave none out; write "none" when a field is empty:

```markdown
## HH:MM <timezone> · <short title>
- who: <person> via <agent> on <machine>   (e.g. "truares via Claude (hub session) on truares")
- what: <what changed, in one or two sentences>
- where: <branch / commit / release / file>
- evidence: <what proves it: test file + result, measurement, run id>
- not done: <what is left, what was not checked>
- needs owner: <decision waiting for the owner, or "none">
```

See [log/README.md](log/README.md) for a worked example.

## After you work

1. Add your entries to today's file in `log/` (create it if it is missing; keep entries in time order).
2. If what is true now changed, update `05-status.md` in the same commit.
3. If the owner set or changed a rule: the owner's own agents update the master copy on truares (`~/桌面/AttentionBench-Workspace/standards/`) and copy it into `notes/standards/`; everyone else writes the change in a log entry under "needs owner" so the hub can do that. (Owner's decision 11-23: the truares copy is the master. The hub syncs it into `notes/standards/` inside every branch it merges to `main`; if rules changed on a day with no merge, it opens a `notes-sync` branch at the day's last patrol. Doc-only syncs need no extra approval. See `standards/git-workflow.md` §4.)
4. These notes ride on your feature branch and reach `main` together with your code (see [03-how-we-work.md](03-how-we-work.md)). A notes-only change is also a normal feature branch.
