# log/

One file per day, `YYYY-MM-DD.md`. Write each entry's time in your local time with the zone (`14:24 CST`, `01:13 EST`), and file it under your local date. Entries go in time order and are never rewritten later; if something turns out wrong, add a new entry that corrects it.

What counts as one entry, and the fields each entry needs, are in [../README.md](../README.md#granularity-what-one-log-entry-is).

## Example: a good entry

```markdown
## 14:40 CST · Page load: compaction receipt used for file sizes
- who: truares via Claude (perf session) on truares; code by Codex
- what: run pages read file sizes from run-compact.json instead of decompressing each file; finished-run view cache now survives restarts
- where: branch page-perf-20261122 → main c720ff5
- evidence: qifei, largest run, cold first screen 20.8 s → 2.2 s; 238 URLs byte-identical before/after; test_run_view_cache.py 14 passed
- not done: perf gate in abctl autodeploy (next entry)
- needs owner: none
```

## Too fine (keep it on your branch)

> 14:05 tried caching in memory, too slow; 14:12 switched to sqlite; 14:20 ran test_x, 2 failures, fixed typo

## Too coarse (a reader learns nothing)

> worked on performance, mostly done
