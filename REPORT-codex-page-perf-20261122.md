# Page performance — 2026-11-22

验收完成（本地 handler 工程范围）。Nine served histories meet the applicable measured budgets; live CPU is unverified because no running cell is available in the measured accessible data. No commit, deployment, simulation or service restart.

## Fixed acceptance package

Scope is exactly TASK-codex-page-perf-20261122.md steps 1–8: request inventory; read-only real-route performance gate (local + candidate-release/qifei layout + URL mode); all measured page/poll bottlenecks; durable terminal projections outside run directories with content/code invalidation and bounded atomic storage; the three 11-11 steps; metadata-I/O regression test; fail-closed abctl candidate gate; targeted harness/UI tests and the complete gateway suite; BEFORE/AFTER evidence and remaining failures. Budgets and storage rules are linked below, unchanged.

Excluded: changes to readers' bytes/list, checks for safety/provenance/identity/seals/success, run data mutation, 8769/qifei/sim.lock access or operations, simulation, commit/deploy, M1–M6 advancement and formal admission. All measurement ledgers are disposable copies. Tests use synthetic temporary artifacts only. Local OS page cache may be warm. Cold means fresh process/in-process caches; persistent-cache presence must be reported separately from an empty disk-cache build.

Dependencies: existing read-only data and catalog paths; installed Python; workspace paths registry; sandbox socket support for network-based tests. A failure to bind a test socket is an environment failure, never an HTTP or real-service pass.

Evidence directory: `outputs/page-perf-20261122/`. Acceptance requires the task budgets, metadata guard and deployment pass/refuse/crash tests, byte parity and cache invalidation tests. New findings remain package defects or explicit external blockers; scope does not silently expand.

Binding standards: [page-performance](../../standards/page-performance.md), [run-storage](../../standards/run-storage.md). Initial HEAD `1639a83`, branch `attentionbench/page-perf-20261122`; main checkout verified at `3a38f26`. Pre-existing dirty progress page and untracked task/OpenArm files retained.

## Request inventory (default first open and automatic refresh)

`serve_daily.py` only delegates to `benchmarks.attention_harness.ui_server`; it adds no route. “Harness” below means `ui_server.py::Handler.do_GET`, with the listed bridge/helper. Remote HTML/assets/login are served by `remote_gateway/server.py`; Remote API calls use its policy/filter/relay and then the same harness routes. `lite_model.js` is a pure transformation and makes **no requests**. `index.html` itself has no API poller. All conditional branches below are part of the inventory; a deployment without that integration does not send its conditional requests.

| Page / trigger | URL(s) | Actual handler / downstream | Ordering and automatic cadence BEFORE → AFTER |
|---|---|---|---|
| Home navigation | `/` or `/ui` → `/ui/home.html` | Harness redirect/static; Remote `route/page` | Redirect precedes document. |
| Home assets | `/ui/shell.css`, `/ui/home.css`, `/ui/shell.js`, `/ui/notices.js`, `/ui/home.js` | Harness static / Remote `asset` | Browser loads stylesheet/script resources; deferred scripts execute in document order. |
| Home status | `/api/home/status?refresh=1`, then `/api/home/status` | `home_status.status`, `DailyDevV2.list`; Remote `filter_home` forwards status (without the refresh flag) | Initial request; every 10 s. Hidden: continued → stopped; visible: immediate refresh. Overlapping loads now share the existing in-flight work. Readiness provider probe is background work, not a prerequisite for the response. |
| Home recorded backdrop | `/api/home/scene?run=<experiment>&view=<view>` | `home_status.scene_for` / Remote `home_scene` relay | Depends on status's scene list; first image immediately, subsequent images every **14 s**, unless reduced motion. Hidden: carousel could request images → no requests; status refresh resumes on visible. |
| Home notices | `/api/notices[?exp=<running experiment>]` | `NoticeReader.read`; Remote returns empty notices locally | Initial + every 10 s; hidden previously every 30 s → stopped; visible immediate. |
| Run/list document | `/ui/` | Harness static with control capability; Remote `page` embeds session/guest/admin marks | Same page contains list and selected run; a list-only/empty state does not make a run-data request. No initial `/api/session` fetch: session identity is embedded in HTML. |
| Run/list assets | `/ui/shell.css`, `/ui/shell.js`, `/ui/notices.js`, `/ui/human_reply.js`, `/ui/lobby.js`, `/ui/lite_model.js`, `/ui/chat02.js`, `/ui/live.js` | Harness static / Remote `asset` | Deferred scripts execute in document order. |
| Shared external typography | `https://fonts.googleapis.com/css2?...Barlow+Condensed...DM+Sans...IBM+Plex+Mono...` and font files returned by that CSS (`fonts.gstatic.com`) | External CDN, not harness/gateway | Home/login CSS blocks the browser stylesheet load; local Run uses `media=print` + onload, but Remote's existing page transformation removes that attribute and therefore keeps the font CSS blocking. Exact font-file URLs/transport latency were **not verified** offline. No remote/CDN requests were sent by this task. |
| Run/list orchestration | `/api/orchestrator/snapshot`; conditionally `/api/orchestrator/sessions?graph=<graph>` | Harness orchestrator proxy (503 when absent); Remote does not expose the integration | Snapshot each 3 s, disabled after expected 503; sessions wait for snapshot and refresh on graph change or ≥10 s. BEFORE the list waited for this chain; AFTER the list overlaps it. Integration absent in local measurement. |
| Launch choices | `/api/run-options` | Harness `public_options`, `DailyDevV2.options`; Remote `options/filter_options` | Once in background, retried after failure. Browsing does not wait for launch admission. |
| Run list | `/api/runs` | Harness history/list projections, `DailyDevV2.list/sessions`; Remote `runs/listing/board/filter_runs` | Every 3 s, also on navigation/state changes. Hidden: continued → stopped; visible immediate; existing in-flight/queued dedup remains. |
| Selected Dev v2 run | `/api/dev-v2/experiments/<id>/cells/<key>/view`, `/api/dev-v2/experiments/<id>` | `DailyDevV2.get`, `DevV2Store`, `dev_agent_view.projection` (agent), legacy `view` otherwise; Remote checks known experiment/readable suffix/query then relays | BEFORE list → view → experiment. AFTER list → view + experiment in parallel. Running: every refresh (normally 3 s); terminal agent: at most once per 30 s, though list continues at 3 s. No requests while hidden; immediate visible refresh. |
| Dev session fallback / legacy session | `/api/dev/sessions/<session>` | Harness `_dev_get`; legacy session bridge | When the selected session is absent from the list, fetch session before projecting it. An ordinary legacy Dev session fetches its session/receipts instead of the v2 view. |
| Formal agent evidence, each executed version | `/api/dev-v2/experiments/<id>/cells/<key>/agent/files/compat/vNNNN/{bundle,trace,camera_views,frames}.json` | `DailyDevV2.get` → `artifact` → `dev_agent_ui_projection.evidence/_version_evidence` | All attempts start in up to 6 lanes. Bundle and an explicit trace overlap; camera manifest waits for bundle; absent explicit trace waits for bundle. Frame manifests are launched together and subsequently awaited when attaching still-image fallbacks. Cached evidence is not repeatedly fetched on ordinary polls; digest and run/attempt/config/policy bindings remain checked before display. |
| Try and extra-scene evidence | `.../agent/files/compat/eNNNNNN/replay.json`, `.../agent/files/compat/xVVVV-K/replay.json` | `evidence/try_replay/scene_replay` | Depends on view's tries/scenes. `addAgentTries` and `addAgentScenes` overlap; per-packet in-flight caches persist. Not requested again on an unchanged poll. |
| Legacy execution evidence | `/api/dev/sessions/<sid>/files/<relative>` or `/api/dev-v2/experiments/<id>/cells/<key>/files/<relative>` for bundle, trace, camera manifest, and help-associated model input | Harness `_dev_get` or `DailyDevV2.get`; identity-bound public file transport | Same 6-lane packet loading. Optional model inputs are launched together, then checked for help association. Agent compat rows have no model-input ref; source/eval/help text is already inline in view. No new reader or weaker digest path was introduced. |
| Selected recording / retained still | `.../agent/files/replays/<execution>/<digest>/<video>.mp4` (or trim), public `executions/<execution>/frames/<file>`; legacy locked recording URLs | `evidence/episode_path/file_digest`, Range-capable `ui_server` transport; gateway streams binary unchanged | Depends on selected packet and selected camera. Browser video uses `preload=metadata` (and restores playback with auto preload); stills only when no video. Not a periodic JSON poll. The gate includes the default last formal overview video's open-ended Range response, conservatively reading its full response rather than aborting after browser metadata. Other saved history/camera choices are conditional on selection. |
| Current camera state | Agent `.../cells/<key>/live[?view=<camera>]`; legacy `/api/station/preview-state?...` | `dev_live_monitor.agent_response/response` or station preview | Every 1 s; frame receiver also obtains fresh authoritative identity before downloading a v2 frame. Hidden: throttled reads → no requests; visible immediate. |
| Current camera frame | `.../live/frame?{view,episode,version,seq,sha}` or legacy `/api/station/preview-frame?...&after=<sequence>` | Same live monitor / station preview transport; gateway relay | State request precedes identity-bound frame. Roughly 200 ms between successful frames; error backoff to 5 s, 5 s transfer timeout. Hidden: 5 s loop → stopped/aborted; visible resumes transfer. Never install an unbound frame. No live cell exists in the measured accessible data, so these paths cannot receive a real-live CPU acceptance result this turn. |
| Reuse/automatic-check panel on Run | `/api/dev-v2/automatic-checks` | Harness `memory_monitor.automatic_checks`; Remote's existing policy route controls availability | On first eligible render, then when rerendered ≥30 s later; no independent interval. Guest pages skip it. Read-only; formal Memory channels untouched. |
| Remote shared lobby | `/api/lobby` | Gateway `board`, cached `listing` → harness `/api/runs`; local demo uses `lobby_http`/`Lobby.snapshot` | Remote tab only: initial + completion-relative 1.5 s; hidden 5 s → stopped; visible immediate. Snapshot changes may enqueue main refresh, retaining one in-flight refresh. Local Run/Replay `Lobby` stays inert. |
| Remote availability overlay on Home/Run | `/api/lobby` | Same gateway route | Separate injected `AVAILABILITY_SCRIPT`: first at 15 s, then every 15 s. Hidden continued → stopped; visible immediate. No dependency on view. |
| Login | `/login`, `/login?mode=admin` | Gateway `login` → `LOGIN_PAGE` + invite/admin form | One document + external typography only. No JS, `/api/session`, lobby request, or polling on login. Submission is user-initiated POST, outside read-only performance checks. |

User-triggered dialogs/controls are outside **default first-open/polling**: task/fork picker `./tasks/manifest.json` + task JPEGs; provider credentials/presets/model listings; fork preview; quota reading in the model dialog; code/state-log downloads; free-view assets; rename, launch, help reply, pause/resume/stop, and login/logout writes. Their existing readers, identities, seals and authorization checks were not changed. Font/CDN, media seeking, and optional orchestrator/live integrations remain explicitly distinguished from the in-process local route measurements.

## Implementation and unchanged evidence contracts

- `dev_agent_view.py`: terminal view persistence; directory-only signature traversal; necessary-condition fast string scrub and a provably clean ASCII-JSON fast path. Escaped/Unicode input takes the original recursive scrub. Parsed frames/state-log/trace lists are memoized by **SHA-256 of bytes just read**, logical filename and frame-cleanup receipt identity. Both safe workspace and canonical copies are read and compared on every call before lookup. External artifact results are independent copies. Internal pure consumers may borrow the immutable list; canonical encoded bytes can then be reused for hashes and HTTP transport. Source plus encoded payload accounting is capped at 64 MiB / 128 entries. No raw identity/seal/authorization rule changes.
- `dev_agent_ui_projection.py`: snapshot-note entry parsing is memoized by full manifest SHA (16 MiB source-byte accounting / 128 entries). Every manifest and note object is still safely read and its length/digest checked on each call. Virtual JSON HTTP transport returns the exact canonical bytes directly rather than decode → encode again; ordinary Python readers still return structured values. Byte-parity tests cover nested escaped/Unicode traces, frames, bundles, camera manifests and source text. Every camera video is still safely streamed and SHA-256 hashed on every `recording()` call; streaming avoids allocating a full MP4 buffer.
- `codex_quota.py`: irrelevant JSONL lines are filtered before JSON decoding, only when neither literal `rate_limits` nor a Unicode escape exists. Escaped keys still parse. Reset-window selection, observation times, conservative maximum and admission behavior are unchanged. Local quota reads remain real in the benchmark.
- `dev_ledger.py`, `dev_experiment.py`, `daily_dev_v2.py`, `dev_agent_ledger.py`, `dev_planner.py`, `dev_ui_server.py`, `core/dev_store.py`, `lobby.py`: pure reads use deferred snapshots / mode=ro instead of write transactions or schema initialization. Missing legacy default goals can be projected without an INSERT. Planner reads retain expiry and orphan-work recovery: only when those original checks require a write does the operation retry under the existing writer transaction. Active recovery, reservations, settlements, approvals and demo-clock advancement keep their writer locks.
- `ui/live.js`: known shell/sidebar finishes boot before awaiting view; experiment and view overlap; orchestrator is single-flight background work. `home.js`, `notices.js`, `lobby.js`, live camera loops and Remote availability polling stop while hidden and refresh immediately when visible. In-flight camera transport aborts; existing episode/version/sequence/SHA bindings are retained. Pending refreshes resume after in-flight work without restarting hidden-tab requests.

A video-digest memoization experiment was **rejected and removed**: same-size writes in this filesystem could retain observed timestamps. The final code uses full-byte verification, not a new stat-based digest cache. Diagnostic failure logs are retained separately and are not acceptance evidence. `dev_agent_workspace.py`, the raw run-storage readers/list, evaluator, success rules, formal eligibility and trust registration are unchanged.

## Persistent terminal projection cache

`view_cache.py` stores disposable JSON under `ATTENTIONBENCH_VIEW_CACHE`, default `<dev-v2-root>/.view-cache/`, rejects placement inside the individual run directory, and never writes to run artifacts. Key inputs are the original in-memory signature (cell JSON, ledger size/mtime, relevant recursive directory mtimes, replay-trim receipts and API prefix), source ledger path, run/cell identities, WAL size/mtime, and SHA-256 of all non-test/non-protocol harness Python modules. Adding the code digest deliberately invalidates changed projection shapes; unchanged restarts reuse disk entries.

Each entry includes a key digest and SHA-256 over its serialized value. Oversized, malformed, deeply corrupt or unreadable entries miss; cache I/O failures do not prevent rebuilding from verified evidence. New entries use a 0600 temporary file, fsync and atomic replace; new cache directories use 0700. Storage is bounded to 128 entries / 256 MiB. A changed signature during construction prevents publishing that build. Live views keep their existing 3 s single-flight TTL and control-state invalidation.

Disk persistence was chosen because warming only RAM repeats the expensive work after every restart. For a **new code digest or empty disk**, building long histories can still exceed the interactive budget. `--prepare-cache` therefore fills all accessible terminal agent cells offline, records that cost separately, then measures in genuinely fresh processes. `abctl deploy` performs this preparation with the candidate code **before the switch**, using the same default runtime cache directory. It does not label preparation as cold request latency. The measured AFTER cold case is an empty process cache with populated disk cache; empty-disk rebuild/fallback costs are reported separately. Cache corruption remains a correctness-preserving slow miss.

## The three 11-11 steps and guards

All three steps were implemented: hidden polling stops/resumes immediately; pure reads no longer enter `BEGIN IMMEDIATE`; the boot shell no longer waits for `/view`. `BEGIN IMMEDIATE` remains in actual writer APIs, planner transitions and the local demo snapshot that advances its simulation clock. Those are state transitions, not pure reads, and were not executed against real data.

5a is `scripts/attentionbench/perf_check.py`: fresh-process per-request cold/warm measurements plus a separate same-server first-screen dependency-graph batch, real HTTP handler code without binding sockets, JSON/table output, per-request full-file/decompress/derive counters, metadata-expansion counters and strict budgets. Run sizes sum regular-file logical path sizes (hardlinks count once per path; not allocated disk blocks). Only served roots with `authorization.json` are eligible; terminal, live and operator-paused populations are ranked separately. `--include-run` covers the mandated compacted histories. Empty measurements, unexpected HTTP status, metadata expansion or budget violations fail the gate.

SQLite snapshot/setup work is outside request timers, and every route still constructs its real stores and runs real SELECTs. Shared UI store and per-run ledgers are disposable copies. Artifact roots keep their real paths; no artifact tree is copied or mutated. Snapshot fallback is stat-fenced and retried, refuses unstable sources, and respects the 130 GiB preview-copy free-space floor. Worker startup recovery/spawning/cleanup and external provider/health probes are disabled because they are not GET work and could mutate state or contact services. Local quota parsing is **not** stubbed. The temporary Remote lobby uses its real board/registry logic with an empty disposable registry and forwards through the real harness routes; it is not an authenticated production Remote measurement.

The batch follows list → selected data → up to six formal packet lanes (trace overlaps bundle, camera manifest follows bundle) → non-submitted video tries/video scenes → frame manifests → default recording. It measures actual wall time rather than adding parallel request durations. Browser JS execution, DOM paint, external font/CDN latency and real proxy/network overhead are not measured by in-process handlers. URL mode supports an actual server without resetting its caches; these are explicitly “first observed” timings. Live CPU in URL mode requires a same-host `--server-pid`; client CPU is never substituted for server CPU.

5b is `test_compacted_view_metadata_never_expands`: builds a real view against a compacted synthetic state log with the actual receipt/safety logic and fails on **any** decompress/derive call. State logs are linked/downloadable and need no expansion for size/existence. Real displayed content may expand: cleaned public frame manifests, SDK traces, execution results and actually requested replay/state content. Their calls remain counted in the full tables; no metadata expansion is allowed. The original receipt-size fix at HEAD is retained.

5c is `abctl.perf_tree`, immediately after the UI-test gate and before waiting/switching/restarting services. It invokes the new release with installed workspace/data/catalog paths, largest three finished runs, fresh processes and shared candidate-prepared disk cache. Nonzero exit, exception, timeout, missing script, bad JSON, missing/empty/wrong-shaped measurements or violations refuse with a clear message. It saves successful JSON under the existing abctl state. Pass/refuse/check-crash/schema tests assert that the live symlink remains the old release while checking. No deployment or qifei operation was performed here.

## Test evidence and baseline comparison

All Python checks use the requested venv and invocation environment:

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/tmp/run-storage-test-deps:/home/truares/桌面/AttentionBench-Workspace/development/attention_memory_service \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider <files>
```

Exact file groups and outputs are preserved under [tests](outputs/page-perf-20261122/tests/):

| Run | Files / result | Interpretation |
|---|---|---|
| Main `3a38f26` baseline | `test_dev_agent_workspace.py`, `test_run_storage.py`, `test_lobby.py`, `test_home_status.py`, `test_daily_bridge_compatibility.py`, **all `remote_gateway/tests`**: **521 passed, 21 skipped, 10 errors** | Every error is the same `test_simtest.py` fixture attempting `socket.socket` and receiving EPERM. No real service/simulator was run. |
| Candidate broad regression | Above, plus `test_page_performance.py`, `test_dev_agent_replay_ui.py`, `test_codex_quota.py`, `test_quota_latest_reading.py`, `scripts/attentionbench/tests/test_perf_check.py`: **614 passed, 21 skipped, 10 errors, 2 failed** | The two new failures exposed a `DailyDevV2` factory override interaction in fast transport. Fixed by binding to the lexical class, then rechecked below. The ten socket errors match baseline. |
| Candidate final affected recheck | `test_page_performance.py`, `test_daily_bridge_compatibility.py`, `test_dev_planner_memory_timeout.py`, `test_dev_experiment_planner_config.py`, `test_dev_v2_history.py`, script tests, `remote_gateway/tests/test_abctl.py`: **128 passed, 17 failed** | Bridge correction, new guards, cache/byte checks, planner and deploy checks pass. All 17 failures are pre-existing fixed digest expectations in `test_dev_v2_history.py`. |
| Final contract recheck after the camera resume/config-path corrections | page-performance, daily-bridge, script and abctl files: **110 passed** | All final contract tests pass, including byte transport, disk cache, relative registry paths and every deploy refusal branch. |
| Main extra baseline | quota, quota-latest, replay UI, planner-timeout, experiment-planner-config, history: **76 passed, 17 failed** | All 17 failure names and observed digest values match candidate. Comparison JSON retained. |
| New visibility/loading UI + affected passing UI | `node --test` page-performance, notices, remote-timeshare, remote-new-run: **4 files passed** (9 + 4 + 9 + 8 internal checks) | Hidden/resume behavior, pending refresh, shell-before-view, parallel selected requests and nonblocking single-flight orchestrator covered. |
| Existing UI baseline comparison | Direct Node: operator-ui-fixes **3 failures**, dev-workspace **19**, dev-agent-workspace **7**, on both candidate and main | The 29 failing subtest names match exactly; no new failure. Existing fixtures include missing Lobby support and stale renderer expectations. |

New core regression tests include a real new Python process loading the terminal disk cache with rebuilding forbidden; corruption/write failure/bounds/signature invalidation; 10,000-string scrub parity plus Unicode/escaped keys; real compacted-view metadata guard; query-only read lock and planner expiry persistence; full-byte video rechecks even when stamps repeat; trace/list mutation isolation and exact HTTP bytes; note-object checks on every cache hit. The deployment tests include pass, over-budget, crash, malformed JSON, empty/wrong-shaped reports, missing violations and missing script. Script tests exercise budget boundary/refusal, served-run selection, real login/batch transport without sockets, disk-floor refusal and server CPU identity accounting.

The full gateway suite was executed, but **cannot be called completely passing** because of the ten sandbox socket errors. No baseline failures were suppressed or rewritten as passes. JS syntax/diff checks and final source review are separate from real browser/service acceptance.

The separate real-route SQL audit ([JSON](outputs/page-perf-20261122/sql-read-audit.json)) found **791 → 0** `BEGIN IMMEDIATE` statements on `/api/runs`, and **3 → 0** on the largest run's `/view`; both versions made zero INSERT/UPDATE/DELETE statements in those audited GETs. New deferred BEGIN counts were 625 and 2 respectively. Thus the read-lock change removes unnecessary writer acquisition without suppressing transitions that actually need persistence.

<!-- final-perf-results -->
## Final measurements and acceptance

**验收完成（任务范围内的本地 handler 工程验收）**。The final tables cover **nine served histories**, including the two larger operator-paused histories, all three largest served finished runs, a fourth large finished run, and every mandated compacted history. The finished AFTER run and paused supplement both have **zero budget violations**. This is not real-service/browser or formal-experiment acceptance. There was no running cell available for a real-live CPU test.

Cold is a fresh Python process with empty in-process caches; the OS page cache may be warm. Terminal AFTER views use the prepared durable cache; paused views retain the original live TTL and have no persistent projection cache. Each standalone request gets its own cold worker and a second warm call. Whole-screen totals come from separate same-server dependency-graph batches, not sums of these independently cold rows. Snapshots/imports/server setup are outside request timers.

The late paused audit is a package coverage correction: normal script selection now ranks finished, running and operator-paused cohorts separately. `--finished-only` still does exactly what the deploy task requires. The paused snapshot mapping defect was fixed by copying all potentially consulted ledgers before timing. Per-run notice polls were measured separately and are marked `poll_only`; they are excluded from initial screen totals. Paused batch rechecks include one conservative metadata probe even between active tries. Active-camera state → bound-frame requests now follow selected view/evidence in the graph; real live data remains unavailable.

### Complete screen and view budgets

| Run (full id) | Size, bytes | Category | Screen BEFORE C/W s | Screen AFTER C/W s | View BEFORE cold s | View AFTER cold s |
|---|---:|---|---:|---:|---:|---:|
| `devexp-5400a7916007f4373810ecba` | 3,803,587,601 | finished | 6.120/2.984 | **2.163/0.833** | 2.685 | **0.062** |
| `devexp-d596cb70c1d9375d231b9721` | 2,887,620,766 | finished | 1.564/0.517 | **0.903/0.349** | 0.506 | **0.044** |
| `devexp-5332e4f413067a5a313f087d` | 2,623,400,618 | finished | 3.301/0.447 | **0.832/0.291** | 2.325 | **0.046** |
| `devexp-ab02f2877cc469d9de10ce0f` | 1,511,693,029 | finished | 18.528/1.491 | **1.037/0.392** | 16.912 | **0.046** |
| `devexp-9069d854f365540290f8678a` | 1,374,272,743 | finished | 11.326/2.137 | **1.346/0.655** | 8.907 | **0.052** |
| `devexp-498524e86a2744a32b8f69a0` | 1,404,404,404 | finished | 13.459/2.223 | **1.254/0.462** | 10.951 | **0.053** |
| `devexp-e014aca92759d52307878ebd` | 1,241,402,664 | finished | 9.669/1.318 | **1.261/0.409** | 7.750 | **0.050** |
| `devexp-bc29f0111688ebe3a71d05d3` | 4,584,569,196 | operator-paused | 4.013/0.561 | **2.826/0.384** | 2.709 | **1.922** |
| `devexp-d7d2f80f0b2ae92b0b38fc91` | 3,164,718,430 | operator-paused | 3.643/0.477 | **2.612/0.299** | 3.941 | **1.743** |

Largest served existing history is paused `bc29f011…` (4,584,569,196 bytes): final screen **2.826 / 0.384 s**, view cold **1.922 s**. The largest finished history `5400a791…` is **2.163 / 0.833 s**, versus 6.120 / 2.984 s before. `/api/runs` is **0.158 / 0.146 s**. Every measured metadata-expansion count is zero.

Raw size inventory is retained in [run-size-inventory.json](outputs/page-perf-20261122/run-size-inventory.json). Four larger historical roots (9dd83103, ce38b842, 8b47de24, 58c8a6cc; 7.344, 5.816, 5.347, 5.003 GB) have no authorization.json and are rejected by the existing DailyDevV2.store check. They were not made readable or relabelled as passing page measurements. Size is regular-path st_size, including each hardlinked path, not allocated blocks.

### Gains and remaining limits

| Change | Actual evidence / gain |
|---|---|
| Durable terminal projection + directory signature | Across seven finished histories, cold views fall from multi-second rebuilding to the values above; the worst full-screen cold case falls from 18.528 s to 1.037 s. |
| Exact scrub, content-addressed parsed lists/canonical bytes, snapshot-note lookup, direct virtual JSON transport | Combined evidence-processing improvement is measured in every request row below; paused histories pass without adding a paused disk cache. Individual sub-optimizations were not given fictitious isolated wall-time attribution. Full raw/canonical reads and all recording hashes remain. |
| Writer-lock removal | Real route audit: 791 → 0 BEGIN IMMEDIATE on run list, 3 → 0 on largest finished view; zero data writes in both audited releases. |
| Hidden visibility | Tests count zero hidden HTTP polls; immediate visible resume, including an in-flight camera abort. Existing active intervals are retained. |
| Boot/parallel graph | Tests prove shell/rail/boot are rendered while view is pending, experiment and view start together, and slow orchestrator neither blocks the list nor overlaps itself. Actual batch wall-time gains are above; DOM paint was not measured. |
| Streaming videos | The full MP4 buffer is replaced by the existing safe chunked digest reader. Every byte is still hashed per recording() call; no timestamp-based digest memo was added. Peak RSS was not separately measured. |

**Empty disk / changed-code build is still expensive:** first population timed 50 terminal view GETs, sum **63.276 s**, maximum **11.037 s**. This sum excludes worker/snapshot/startup overhead. It is offline preparation, not interactive cold latency. The candidate gate performs it before switch; a cache miss/corruption can still rebuild slowly. Those empty-disk rebuilds remain over the interactive budget and are explicitly not presented as passing cold requests. Unchanged restarts reuse disk entries; changed code is prepared again. See [cache-preparation.json](outputs/page-perf-20261122/cache-preparation.json).

Cache footprint: **50 entries, 6,421,816 file bytes, 6,516,736 allocated bytes** at `/tmp/page-perf-final-accepted-cache`. [Full footprint/hash manifest](outputs/page-perf-20261122/cache-footprint.json).

| Terminal signature | First call s (includes code digest) | Repeated mean s |
|---|---:|---:|
| 5400a791 | 0.031499 | 0.003535 |
| d596cb70 | 0.029858 | 0.002382 |
| 5332e4f4 | 0.033623 | 0.005536 |
| ab02f287 | 0.029748 | 0.002429 |
| 9069d854 | 0.030227 | 0.002245 |
| 498524e8 | 0.031567 | 0.003012 |
| e014aca9 | 0.032076 | 0.002368 |

All **246 artifact/replay URLs** have equal SHA-256 and length BEFORE/AFTER in both cold and warm phases; unit tests additionally compare literal transport bytes. [Parity evidence](outputs/page-perf-20261122/byte-parity.json).

Formal state-log instrument references retain their original cleaned-canonical JSON SHA, which is not the raw-byte SHA in a compaction receipt. Building that reference can require content expansion; it is distinct from file-size/existence metadata. The new positive formal-log test counts that content expansion while proving no expansion occurs inside metadata links; the metadata-only trial-log guard counts zero expansions at all. No instrument ref or reader was removed to get a faster number.

The paused 9 s polling diagnostics are **not live-run acceptance**: CPU averages were 30.64% and 26.88% AFTER (39.01% and 37.34% BEFORE), including conservative metadata polling. Real live CPU, actual production Remote registry/proxy latency, external font loading and browser paint remain unverified; no simulation or service operation was authorized/performed. The gateway socket test failures and existing fixture failures are recorded above.

### Reproduction and complete per-request tables

Exact commands and exits: [main commands](outputs/page-perf-20261122/commands.json), [paused commands](outputs/page-perf-20261122/paused-commands.json). Main BEFORE exits 1; main AFTER exits 0. Paused BEFORE fails; paused AFTER and final dependency-graph rechecks pass. Data: [combined BEFORE](outputs/page-perf-20261122/combined-before.json), [combined AFTER](outputs/page-perf-20261122/combined-after.json), [paused final batches](outputs/page-perf-20261122/paused-final-batches.json), [notice polls](outputs/page-perf-20261122/notice-poll-requests.json). Prior diagnostics remain under iterations and are not substituted for final results.

The table uses @E for the run experiment URL and @C for its cell URL; run labels are unique first eight hex characters. Media rows include their Range header. Full reads count logical expanded reads and completed safe/raw/Path reads (including source/cache files), not SQLite page I/O. Bytes are C/W because dynamic status bodies can differ.

<details><summary>Exact URL prefixes</summary>

| Run label | @E | @C |
|---|---|---|
| 5400a791 | `/api/dev-v2/experiments/devexp-5400a7916007f4373810ecba` | `/api/dev-v2/experiments/devexp-5400a7916007f4373810ecba/cells/0a3679adda922746b781264099a02e3d290ac9830e016d3c31b3ca9157bce9c0` |
| d596cb70 | `/api/dev-v2/experiments/devexp-d596cb70c1d9375d231b9721` | `/api/dev-v2/experiments/devexp-d596cb70c1d9375d231b9721/cells/7604ca9188628616dde4b8ca2e195cea66a7734dcf6ed177572fe78e385d96b8` |
| 5332e4f4 | `/api/dev-v2/experiments/devexp-5332e4f413067a5a313f087d` | `/api/dev-v2/experiments/devexp-5332e4f413067a5a313f087d/cells/7a95cb74261fb45be16816d998f6a2ee03a5f44dce89644073d8b96e3fcea9f0` |
| ab02f287 | `/api/dev-v2/experiments/devexp-ab02f2877cc469d9de10ce0f` | `/api/dev-v2/experiments/devexp-ab02f2877cc469d9de10ce0f/cells/f2c6d6a0575ea45a80255bd86235faa0fdc341662d18ea4b8ab2ba2a45bd894c` |
| 9069d854 | `/api/dev-v2/experiments/devexp-9069d854f365540290f8678a` | `/api/dev-v2/experiments/devexp-9069d854f365540290f8678a/cells/cc082e24a5dfada94077b347d77ac8383a785c629d079093c0ad7c29d71ec34d` |
| 498524e8 | `/api/dev-v2/experiments/devexp-498524e86a2744a32b8f69a0` | `/api/dev-v2/experiments/devexp-498524e86a2744a32b8f69a0/cells/c66f4e3653c9071dca6be337c96acc2be2248f368ae02e417beb5b4906e8ad23` |
| e014aca9 | `/api/dev-v2/experiments/devexp-e014aca92759d52307878ebd` | `/api/dev-v2/experiments/devexp-e014aca92759d52307878ebd/cells/085f616b0f1cf4f963b30f53ff83d6bbb18c4fc1ee9a6640253af7c0001e4226` |
| bc29f011 | `/api/dev-v2/experiments/devexp-bc29f0111688ebe3a71d05d3` | `/api/dev-v2/experiments/devexp-bc29f0111688ebe3a71d05d3/cells/73513f8e0bad632ac15cecf3fb278abf88dc47c03ef6fbb9e265310f070840ee` |
| d7d2f80f | `/api/dev-v2/experiments/devexp-d7d2f80f0b2ae92b0b38fc91` | `/api/dev-v2/experiments/devexp-d7d2f80f0b2ae92b0b38fc91/cells/15fffcbc3eccaa1a7f056116d499266a35f95abe76e2808f319ecaaf7e705f12` |

</details>

<details><summary>BEFORE: all 298 unique request/run rows</summary>

| Request | Run | Cold s | Warm s | Bytes C/W | Full reads C/W | Decompress C/W | Derive C/W | Metadata expansion C/W |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `/login` | - | 0.0117 | 0.0000 | 6708/6708 | 1/0 | 0/0 | 0/0 | 0/0 |
| `/login?mode=admin` | - | 0.0104 | 0.0000 | 6262/6262 | 1/0 | 0/0 | 0/0 | 0/0 |
| `gateway:/api/lobby` | - | 0.2510 | 0.0065 | 290/290 | 64/0 | 0/0 | 0/0 | 0/0 |
| `/ui/` | - | 0.0013 | 0.0007 | 585786/585786 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/live.js` | - | 0.0002 | 0.0001 | 788788/788788 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/lite_model.js` | - | 0.0001 | 0.0000 | 23131/23131 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/lobby.js` | - | 0.0001 | 0.0000 | 33911/33911 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/chat02.js` | - | 0.0001 | 0.0000 | 14303/14303 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/human_reply.js` | - | 0.0001 | 0.0000 | 2259/2259 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/notices.js` | - | 0.0001 | 0.0000 | 8025/8025 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/shell.js` | - | 0.0001 | 0.0000 | 12110/12110 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/shell.css` | - | 0.0001 | 0.0000 | 175139/175139 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.html` | - | 0.0001 | 0.0000 | 2452/2452 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.js` | - | 0.0002 | 0.0000 | 6564/6564 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.css` | - | 0.0001 | 0.0000 | 6442/6442 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/api/orchestrator/snapshot` | - | 0.0001 | 0.0000 | 40/40 | 0/0 | 0/0 | 0/0 | 0/0 |
| `/api/run-options` | - | 0.1310 | 0.0029 | 89131/89131 | 45/42 | 0/0 | 0/0 | 0/0 |
| `/api/runs` | - | 0.1708 | 0.1740 | 2100963/2100963 | 63/63 | 0/0 | 0/0 | 0/0 |
| `/api/home/status` | - | 0.4502 | 0.1405 | 7318/7318 | 115/63 | 0/0 | 0/0 | 0/0 |
| `/api/notices` | - | 0.3351 | 0.0000 | 580/580 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/home/status?refresh=1` | - | 0.4410 | 0.1386 | 7318/7318 | 115/63 | 0/0 | 0/0 | 0/0 |
| `/api/home/scene?run=devexp-800a3ddfd6f8a20e5b79bb75&view=side` | - | 0.1471 | 0.1446 | 69215/69215 | 64/64 | 0/0 | 0/0 | 0/0 |
| `/api/dev-v2/automatic-checks` | - | 0.0124 | 0.0000 | 428/428 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@E` | 5400a791 | 0.0075 | 0.0025 | 26897/26897 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 5400a791 | 2.6849 | 0.0276 | 711307/711307 | 756/0 | 14/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 5400a791 | 0.0178 | 0.0039 | 11348/11348 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 5400a791 | 0.0223 | 0.0085 | 43870/43870 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | 5400a791 | 0.0214 | 0.0077 | 44322/44322 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 5400a791 | 0.0203 | 0.0059 | 33175/33175 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 5400a791 | 0.0216 | 0.0082 | 52572/52572 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | 5400a791 | 0.0209 | 0.0067 | 39997/39997 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | 5400a791 | 0.0241 | 0.0102 | 64917/64917 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 5400a791 | 0.0248 | 0.0104 | 64925/64925 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 5400a791 | 0.0279 | 0.0164 | 67162/67162 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 5400a791 | 0.0267 | 0.0125 | 67951/67951 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | 5400a791 | 0.0428 | 0.0270 | 131174/131174 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | 5400a791 | 0.0626 | 0.0491 | 200622/200622 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 5400a791 | 0.0210 | 0.0075 | 43903/43903 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | 5400a791 | 0.0203 | 0.0065 | 29556/29556 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000016/replay.json` | 5400a791 | 0.0308 | 0.0161 | 84707/84707 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | 5400a791 | 0.0659 | 0.0538 | 244048/244048 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 5400a791 | 0.1388 | 0.0149 | 7248/7248 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 5400a791 | 0.1383 | 0.0149 | 2087/2087 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 5400a791 | 0.1282 | 0.0116 | 83644/83644 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 5400a791 | 0.1330 | 0.0121 | 44464/44464 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 5400a791 | 0.2836 | 0.1337 | 55055/55055 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 5400a791 | 0.2869 | 0.1329 | 20975/20975 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 5400a791 | 0.2509 | 0.0987 | 1316633/1316633 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 5400a791 | 0.2328 | 0.0884 | 189339/189339 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 5400a791 | 0.3098 | 0.1769 | 60463/60463 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 5400a791 | 0.3050 | 0.1747 | 22991/22991 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 5400a791 | 0.2561 | 0.1156 | 1443080/1443080 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 5400a791 | 0.2491 | 0.1287 | 208991/208991 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 5400a791 | 0.3042 | 0.1513 | 54327/54327 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 5400a791 | 0.2969 | 0.1511 | 20903/20903 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 5400a791 | 0.2600 | 0.1167 | 1312115/1312115 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 5400a791 | 0.2625 | 0.1090 | 171200/171200 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 5400a791 | 0.3739 | 0.2418 | 85069/85069 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 5400a791 | 0.3662 | 0.2371 | 32715/32715 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 5400a791 | 0.4805 | 0.2222 | 2054610/2054610 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 5400a791 | 0.2969 | 0.1815 | 318251/318251 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000021/398a3be0056a1d11a296e410fcae64645cdee4e9c89922f11f44e0a7a021ae4e/advisor_replay.mp4 #Range: bytes=0-` | 5400a791 | 0.0167 | 0.0036 | 6397573/6397573 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | d596cb70 | 0.0061 | 0.0010 | 8385/8386 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | d596cb70 | 0.5055 | 0.0215 | 286178/286178 | 491/0 | 7/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | d596cb70 | 0.0225 | 0.0083 | 20443/20443 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | d596cb70 | 0.0430 | 0.0269 | 157698/157698 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | d596cb70 | 0.0299 | 0.0162 | 138201/138201 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | d596cb70 | 0.0423 | 0.0272 | 113856/113856 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | d596cb70 | 0.0423 | 0.0247 | 99000/99000 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | d596cb70 | 0.0472 | 0.0298 | 170150/170150 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | d596cb70 | 0.0520 | 0.0345 | 231118/231118 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | d596cb70 | 0.0664 | 0.0538 | 370051/370051 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | d596cb70 | 0.0734 | 0.0636 | 563527/563527 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | d596cb70 | 0.0634 | 0.0573 | 412894/412894 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | d596cb70 | 0.0958 | 0.0682 | 749487/749487 | 19/19 | 2/2 | 0/0 | 0/0 |
| `@E` | 5332e4f4 | 0.0072 | 0.0018 | 17852/17852 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 5332e4f4 | 2.3254 | 0.0620 | 260364/260364 | 425/0 | 4/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 5332e4f4 | 0.0170 | 0.0032 | 13132/13132 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 5332e4f4 | 0.0172 | 0.0040 | 11216/11216 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 5332e4f4 | 0.0172 | 0.0034 | 9941/9941 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | 5332e4f4 | 0.0176 | 0.0035 | 12341/12341 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 5332e4f4 | 0.0192 | 0.0054 | 25779/25779 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | 5332e4f4 | 0.0254 | 0.0049 | 17502/17502 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 5332e4f4 | 0.0199 | 0.0056 | 28871/28871 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 5332e4f4 | 0.0198 | 0.0060 | 29978/29978 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 5332e4f4 | 0.0183 | 0.0033 | 19014/19014 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | 5332e4f4 | 0.0192 | 0.0055 | 23287/23287 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | 5332e4f4 | 0.0193 | 0.0054 | 23170/23170 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 5332e4f4 | 0.0198 | 0.0058 | 25537/25537 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 5332e4f4 | 0.0263 | 0.0096 | 3801/3801 | 25/25 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 5332e4f4 | 0.0390 | 0.0186 | 2011/2011 | 25/25 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 5332e4f4 | 0.0217 | 0.0086 | 63154/63154 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 5332e4f4 | 0.0221 | 0.0086 | 10545/10545 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 5332e4f4 | 0.0364 | 0.0281 | 11732/11732 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 5332e4f4 | 0.0356 | 0.0262 | 3515/3515 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 5332e4f4 | 0.0299 | 0.0229 | 153721/153721 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 5332e4f4 | 0.0285 | 0.0208 | 15495/15495 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000015/b9fb7972c02ee844ec7b1de418b68cabe12c1740e134efd0915ed51b75b805fe/advisor_replay.mp4 #Range: bytes=0-` | 5332e4f4 | 0.0115 | 0.0008 | 358860/358860 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | ab02f287 | 0.0075 | 0.0019 | 19733/19733 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | ab02f287 | 16.9119 | 0.0137 | 329118/329118 | 382/0 | 6/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | ab02f287 | 0.0180 | 0.0041 | 25874/25874 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | ab02f287 | 0.0175 | 0.0043 | 22517/22517 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | ab02f287 | 0.0192 | 0.0062 | 22065/22065 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | ab02f287 | 0.0224 | 0.0086 | 53318/53318 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | ab02f287 | 0.0224 | 0.0085 | 48724/48724 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | ab02f287 | 0.0412 | 0.0254 | 140626/140626 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | ab02f287 | 0.0466 | 0.0372 | 160954/160954 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | ab02f287 | 0.1167 | 0.0547 | 24689/24689 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | ab02f287 | 0.1189 | 0.0502 | 7587/7587 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | ab02f287 | 0.1000 | 0.0382 | 477271/477271 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | ab02f287 | 0.0981 | 0.0370 | 124819/124819 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | ab02f287 | 0.1286 | 0.0608 | 29686/29686 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | ab02f287 | 0.1258 | 0.0631 | 9531/9531 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | ab02f287 | 0.1115 | 0.0467 | 598402/598402 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | ab02f287 | 0.1092 | 0.0437 | 121971/121971 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | ab02f287 | 0.1716 | 0.1065 | 51307/51307 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | ab02f287 | 0.1737 | 0.1075 | 17139/17139 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | ab02f287 | 0.1445 | 0.0825 | 1074330/1074330 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | ab02f287 | 0.1356 | 0.0762 | 239491/239491 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000010/ee3e419e2df5e6f4c480bbccd0c6676020b0c3e743906d2b8b32073b12ae720c/advisor_replay.mp4 #Range: bytes=0-` | ab02f287 | 0.0155 | 0.0017 | 4100471/4100471 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | 9069d854 | 0.0082 | 0.0028 | 33378/33379 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 9069d854 | 8.9074 | 0.0152 | 385143/385143 | 466/0 | 16/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 9069d854 | 0.0739 | 0.0423 | 14457/14457 | 37/36 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 9069d854 | 0.0690 | 0.0435 | 979/979 | 37/36 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 9069d854 | 0.0641 | 0.0396 | 356702/356702 | 22/21 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 9069d854 | 0.0596 | 0.0346 | 8462/8462 | 22/21 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 9069d854 | 0.0989 | 0.0486 | 22364/22364 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 9069d854 | 0.0988 | 0.0464 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 9069d854 | 0.0887 | 0.0391 | 585077/585077 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 9069d854 | 0.0852 | 0.0339 | 9166/9166 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 9069d854 | 0.0956 | 0.0468 | 21481/21481 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 9069d854 | 0.1027 | 0.0512 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 9069d854 | 0.0861 | 0.0432 | 570146/570146 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 9069d854 | 0.0809 | 0.0366 | 10084/10084 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 9069d854 | 0.1036 | 0.0561 | 21735/21735 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 9069d854 | 0.0971 | 0.0538 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 9069d854 | 0.0888 | 0.0482 | 570187/570187 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 9069d854 | 0.0814 | 0.0424 | 10085/10085 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 9069d854 | 0.1043 | 0.0530 | 21504/21504 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 9069d854 | 0.1099 | 0.0548 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 9069d854 | 0.0968 | 0.0483 | 570166/570166 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 9069d854 | 0.0875 | 0.0423 | 10081/10081 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/bundle.json` | 9069d854 | 0.1055 | 0.0567 | 21666/21666 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/camera_views.json` | 9069d854 | 0.1080 | 0.0561 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/frames.json` | 9069d854 | 0.0983 | 0.0553 | 570223/570223 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/trace.json` | 9069d854 | 0.0909 | 0.0476 | 10085/10085 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/bundle.json` | 9069d854 | 0.1089 | 0.0681 | 21669/21669 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/camera_views.json` | 9069d854 | 0.1090 | 0.0681 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/frames.json` | 9069d854 | 0.0981 | 0.0597 | 570269/570269 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/trace.json` | 9069d854 | 0.0927 | 0.0590 | 10090/10090 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/bundle.json` | 9069d854 | 0.0906 | 0.0436 | 21673/21673 | 35/34 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/camera_views.json` | 9069d854 | 0.0852 | 0.0440 | 979/979 | 35/34 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/frames.json` | 9069d854 | 0.0720 | 0.0334 | 2/2 | 20/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/trace.json` | 9069d854 | 0.0712 | 0.0357 | 10085/10085 | 20/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000010/78dfad6d660536e8b54c2472d6e93a3baeb1ed6d9c511d4bef9ffbc3da3925d3/advisor_replay.mp4 #Range: bytes=0-` | 9069d854 | 0.0128 | 0.0010 | 1370227/1370227 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | 498524e8 | 0.0085 | 0.0028 | 34290/34290 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 498524e8 | 10.9513 | 0.0207 | 540483/540483 | 580/0 | 12/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 498524e8 | 0.0210 | 0.0074 | 20225/20225 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 498524e8 | 0.0200 | 0.0059 | 18491/18491 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | 498524e8 | 0.0198 | 0.0052 | 13196/13196 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 498524e8 | 0.0189 | 0.0038 | 8370/8370 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | 498524e8 | 0.0186 | 0.0048 | 10988/10988 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 498524e8 | 0.0212 | 0.0068 | 18518/18518 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | 498524e8 | 0.0166 | 0.0028 | 6021/6021 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 498524e8 | 0.0191 | 0.0048 | 15773/15773 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 498524e8 | 0.0237 | 0.0106 | 30901/30901 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 498524e8 | 0.0195 | 0.0059 | 20670/20670 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 498524e8 | 0.0179 | 0.0047 | 12781/12781 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | 498524e8 | 0.0308 | 0.0168 | 60370/60370 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 498524e8 | 0.1182 | 0.0645 | 21477/21477 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 498524e8 | 0.1217 | 0.0628 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 498524e8 | 0.1295 | 0.0544 | 540085/540085 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 498524e8 | 0.1108 | 0.0556 | 14259/14259 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 498524e8 | 0.1647 | 0.0618 | 31871/31871 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 498524e8 | 0.1652 | 0.0610 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 498524e8 | 0.1589 | 0.0582 | 852100/852100 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 498524e8 | 0.1454 | 0.0481 | 18513/18513 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 498524e8 | 0.1738 | 0.0660 | 29825/29825 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 498524e8 | 0.1613 | 0.0690 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 498524e8 | 0.1589 | 0.0604 | 802840/802840 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 498524e8 | 0.1533 | 0.0521 | 16038/16038 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 498524e8 | 0.2033 | 0.0855 | 42276/42276 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 498524e8 | 0.2047 | 0.0888 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 498524e8 | 0.1819 | 0.0835 | 1075998/1075998 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 498524e8 | 0.1786 | 0.0720 | 31950/31950 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 498524e8 | 0.2082 | 0.1019 | 46194/46194 | 38/37 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 498524e8 | 0.2075 | 0.1019 | 979/979 | 38/37 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 498524e8 | 0.2082 | 0.1028 | 1193964/1193964 | 23/22 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 498524e8 | 0.1884 | 0.0877 | 47385/47385 | 23/22 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000017/53da5c170093228f4e89d25ddf73293ddc1fd33b8fe9ee4ef5cfa1db74e8cf47/advisor_replay.mp4 #Range: bytes=0-` | 498524e8 | 0.0125 | 0.0010 | 1747594/1747594 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | e014aca9 | 0.0079 | 0.0024 | 27081/27080 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | e014aca9 | 7.7505 | 0.0161 | 439653/439653 | 505/0 | 8/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | e014aca9 | 0.0226 | 0.0086 | 45309/45309 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | e014aca9 | 0.0170 | 0.0038 | 8860/8860 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | e014aca9 | 0.0186 | 0.0049 | 13862/13862 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | e014aca9 | 0.0215 | 0.0070 | 37885/37885 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | e014aca9 | 0.0212 | 0.0078 | 37538/37538 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | e014aca9 | 0.0217 | 0.0120 | 39405/39405 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | e014aca9 | 0.0273 | 0.0121 | 47174/47174 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | e014aca9 | 0.0236 | 0.0100 | 51375/51375 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | e014aca9 | 0.0265 | 0.0129 | 53788/53788 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | e014aca9 | 0.1236 | 0.0688 | 26298/26298 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | e014aca9 | 0.1295 | 0.0668 | 979/979 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | e014aca9 | 0.1473 | 0.0435 | 689347/689347 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | e014aca9 | 0.1188 | 0.0614 | 14655/14655 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | e014aca9 | 0.1553 | 0.0478 | 26621/26621 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | e014aca9 | 0.1548 | 0.0473 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | e014aca9 | 0.1533 | 0.0471 | 713237/713237 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | e014aca9 | 0.1450 | 0.0388 | 16700/16700 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | e014aca9 | 0.1908 | 0.0682 | 30893/30893 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | e014aca9 | 0.2501 | 0.0752 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | e014aca9 | 0.1663 | 0.0645 | 823705/823705 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | e014aca9 | 0.1571 | 0.0563 | 20680/20680 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | e014aca9 | 0.1767 | 0.0810 | 32394/32394 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | e014aca9 | 0.1884 | 0.0816 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | e014aca9 | 0.1831 | 0.0844 | 883417/883417 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | e014aca9 | 0.1656 | 0.0704 | 24465/24465 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000013/0942f228770870965b30e9a715a6b499848cea20b5e563cacffe232fd2faca38/advisor_replay.mp4 #Range: bytes=0-` | e014aca9 | 0.0127 | 0.0010 | 1175761/1175761 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | bc29f011 | 0.0078 | 0.0023 | 27989/27990 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | bc29f011 | 2.7086 | 0.0061 | 397139/397139 | 747/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | bc29f011 | 0.0645 | 0.0033 | 7743/7743 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | bc29f011 | 0.0749 | 0.0037 | 9674/9674 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | bc29f011 | 0.0791 | 0.0042 | 14391/14391 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | bc29f011 | 0.0246 | 0.0043 | 14344/14344 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | bc29f011 | 0.0192 | 0.0023 | 9285/9285 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | bc29f011 | 0.0681 | 0.0038 | 9862/9862 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | bc29f011 | 0.0837 | 0.0043 | 12034/12034 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | bc29f011 | 0.0514 | 0.0025 | 9121/9121 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | bc29f011 | 0.0284 | 0.0040 | 15060/15060 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | bc29f011 | 0.0252 | 0.0041 | 10861/10861 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | bc29f011 | 0.0805 | 0.0048 | 14038/14038 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | bc29f011 | 0.0976 | 0.0040 | 8801/8801 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | bc29f011 | 0.0283 | 0.0050 | 13776/13776 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000016/replay.json` | bc29f011 | 0.0243 | 0.0037 | 7996/7996 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | bc29f011 | 0.0340 | 0.0042 | 8764/8764 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000018/replay.json` | bc29f011 | 0.0780 | 0.0043 | 11059/11059 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000019/replay.json` | bc29f011 | 0.0709 | 0.0042 | 8778/8778 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000020/replay.json` | bc29f011 | 0.0264 | 0.0041 | 8708/8708 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000021/replay.json` | bc29f011 | 0.0261 | 0.0042 | 12878/12878 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000022/replay.json` | bc29f011 | 0.0246 | 0.0037 | 8783/8783 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000023/replay.json` | bc29f011 | 0.0669 | 0.0043 | 9628/9628 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | bc29f011 | 0.0282 | 0.0122 | 6611/6611 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | bc29f011 | 0.0280 | 0.0123 | 1955/1955 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | bc29f011 | 0.0228 | 0.0095 | 59585/59585 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | bc29f011 | 0.0240 | 0.0102 | 18383/18383 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | bc29f011 | 0.0299 | 0.0199 | 7312/7312 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | bc29f011 | 0.0301 | 0.0197 | 2135/2135 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | bc29f011 | 0.0240 | 0.0188 | 70407/70407 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | bc29f011 | 0.0244 | 0.0183 | 8251/8251 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | bc29f011 | 0.0307 | 0.0204 | 6347/6347 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | bc29f011 | 0.0312 | 0.0222 | 1855/1855 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | bc29f011 | 0.0263 | 0.0188 | 53620/53620 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | bc29f011 | 0.0262 | 0.0175 | 12672/12672 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | bc29f011 | 0.0394 | 0.0161 | 7194/7194 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | bc29f011 | 0.0383 | 0.0165 | 2095/2095 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | bc29f011 | 0.0335 | 0.0128 | 67993/67993 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | bc29f011 | 0.0330 | 0.0123 | 8252/8252 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000025/947d9e65cda2ad5109cbdc3fe6caff533e9fe4cb8fc166fbbdd368c716fb6444/advisor_replay.mp4 #Range: bytes=0-` | bc29f011 | 0.0108 | 0.0008 | 309178/309178 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@C/live` | bc29f011 | 0.0087 | 0.0009 | 293/295 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@E` | d7d2f80f | 0.0078 | 0.0021 | 23534/23534 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | d7d2f80f | 3.9408 | 0.0040 | 247883/247883 | 510/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | d7d2f80f | 0.0222 | 0.0032 | 13686/13686 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | d7d2f80f | 0.0247 | 0.0037 | 7494/7494 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | d7d2f80f | 0.0290 | 0.0036 | 11052/11052 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | d7d2f80f | 0.0713 | 0.0037 | 7534/7534 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | d7d2f80f | 0.0258 | 0.0043 | 14152/14152 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | d7d2f80f | 0.0317 | 0.0034 | 10782/10782 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | d7d2f80f | 0.0248 | 0.0040 | 12252/12252 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | d7d2f80f | 0.0189 | 0.0025 | 11574/11574 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | d7d2f80f | 0.0754 | 0.0041 | 12625/12625 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | d7d2f80f | 0.0782 | 0.0074 | 19804/19804 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | d7d2f80f | 0.0772 | 0.0050 | 13600/13600 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | d7d2f80f | 0.0286 | 0.0052 | 20037/20037 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | d7d2f80f | 0.0349 | 0.0055 | 14991/14991 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | d7d2f80f | 0.0862 | 0.0057 | 23608/23608 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | d7d2f80f | 0.0256 | 0.0090 | 6014/6014 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | d7d2f80f | 0.0240 | 0.0090 | 1735/1735 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | d7d2f80f | 0.0196 | 0.0064 | 46431/46431 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | d7d2f80f | 0.0200 | 0.0063 | 7105/7105 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | d7d2f80f | 0.0285 | 0.0123 | 6633/6633 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | d7d2f80f | 0.0288 | 0.0125 | 1971/1971 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | d7d2f80f | 0.0233 | 0.0096 | 60778/60778 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | d7d2f80f | 0.0230 | 0.0095 | 11869/11869 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | d7d2f80f | 0.0348 | 0.0257 | 10251/10251 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | d7d2f80f | 0.0350 | 0.0246 | 3075/3075 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | d7d2f80f | 0.0277 | 0.0205 | 127072/127072 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | d7d2f80f | 0.0280 | 0.0240 | 11498/11498 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000018/ae59415a01e80f2b8545fdd16bc1f840c49ea8c526077cb29d01df7fb38b74a1/advisor_replay.mp4 #Range: bytes=0-` | d7d2f80f | 0.0107 | 0.0008 | 368736/368736 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@C/live` | d7d2f80f | 0.0086 | 0.0008 | 295/295 | 0/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-bc29f0111688ebe3a71d05d3` | bc29f011 | 0.3230 | 0.0000 | 370/370 | 52/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-d7d2f80f0b2ae92b0b38fc91` | d7d2f80f | 0.3277 | 0.0000 | 370/370 | 52/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-5400a7916007f4373810ecba` | 5400a791 | 0.4061 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-d596cb70c1d9375d231b9721` | d596cb70 | 0.3507 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-5332e4f413067a5a313f087d` | 5332e4f4 | 0.3286 | 0.0001 | 701/701 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-ab02f2877cc469d9de10ce0f` | ab02f287 | 0.3817 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-9069d854f365540290f8678a` | 9069d854 | 0.3396 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-498524e86a2744a32b8f69a0` | 498524e8 | 0.4262 | 0.0000 | 581/581 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-e014aca92759d52307878ebd` | e014aca9 | 0.3805 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |

</details>

<details><summary>AFTER: all 298 unique request/run rows</summary>

| Request | Run | Cold s | Warm s | Bytes C/W | Full reads C/W | Decompress C/W | Derive C/W | Metadata expansion C/W |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `/login` | - | 0.0111 | 0.0000 | 6708/6708 | 1/0 | 0/0 | 0/0 | 0/0 |
| `/login?mode=admin` | - | 0.0104 | 0.0000 | 6262/6262 | 1/0 | 0/0 | 0/0 | 0/0 |
| `gateway:/api/lobby` | - | 0.2357 | 0.0062 | 290/290 | 64/0 | 0/0 | 0/0 | 0/0 |
| `/ui/` | - | 0.0013 | 0.0005 | 585786/585786 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/live.js` | - | 0.0002 | 0.0001 | 789987/789987 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/lite_model.js` | - | 0.0001 | 0.0000 | 23131/23131 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/lobby.js` | - | 0.0001 | 0.0000 | 34048/34048 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/chat02.js` | - | 0.0001 | 0.0000 | 14303/14303 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/human_reply.js` | - | 0.0001 | 0.0000 | 2259/2259 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/notices.js` | - | 0.0001 | 0.0000 | 8381/8381 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/shell.js` | - | 0.0001 | 0.0000 | 12110/12110 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/shell.css` | - | 0.0001 | 0.0000 | 175139/175139 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.html` | - | 0.0001 | 0.0000 | 2452/2452 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.js` | - | 0.0001 | 0.0000 | 6931/6931 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/ui/home.css` | - | 0.0001 | 0.0000 | 6442/6442 | 1/1 | 0/0 | 0/0 | 0/0 |
| `/api/orchestrator/snapshot` | - | 0.0001 | 0.0000 | 40/40 | 0/0 | 0/0 | 0/0 | 0/0 |
| `/api/run-options` | - | 0.1530 | 0.0028 | 89131/89131 | 45/42 | 0/0 | 0/0 | 0/0 |
| `/api/runs` | - | 0.1583 | 0.1464 | 2100963/2100963 | 63/63 | 0/0 | 0/0 | 0/0 |
| `/api/home/status` | - | 0.3453 | 0.1169 | 7319/7319 | 115/63 | 0/0 | 0/0 | 0/0 |
| `/api/notices` | - | 0.2559 | 0.0000 | 580/580 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/home/status?refresh=1` | - | 0.3466 | 0.1177 | 7318/7318 | 115/63 | 0/0 | 0/0 | 0/0 |
| `/api/home/scene?run=devexp-800a3ddfd6f8a20e5b79bb75&view=side` | - | 0.1243 | 0.1208 | 69215/69215 | 64/64 | 0/0 | 0/0 | 0/0 |
| `/api/dev-v2/automatic-checks` | - | 0.0124 | 0.0000 | 428/428 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@E` | 5400a791 | 0.0077 | 0.0015 | 26897/26897 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 5400a791 | 0.0618 | 0.0193 | 711307/711307 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 5400a791 | 0.0189 | 0.0032 | 11348/11348 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 5400a791 | 0.0727 | 0.0064 | 43870/43870 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | 5400a791 | 0.0869 | 0.0058 | 44322/44322 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 5400a791 | 0.0199 | 0.0048 | 33175/33175 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 5400a791 | 0.0223 | 0.0076 | 52572/52572 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | 5400a791 | 0.0210 | 0.0057 | 39997/39997 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | 5400a791 | 0.0253 | 0.0081 | 64917/64917 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 5400a791 | 0.0235 | 0.0080 | 64925/64925 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 5400a791 | 0.0247 | 0.0087 | 67162/67162 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 5400a791 | 0.0258 | 0.0098 | 67951/67951 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | 5400a791 | 0.0360 | 0.0194 | 131174/131174 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | 5400a791 | 0.0523 | 0.0374 | 200622/200622 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 5400a791 | 0.0210 | 0.0063 | 43903/43903 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | 5400a791 | 0.0199 | 0.0069 | 29556/29556 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000016/replay.json` | 5400a791 | 0.0283 | 0.0126 | 84707/84707 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | 5400a791 | 0.0529 | 0.0351 | 244048/244048 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 5400a791 | 0.1360 | 0.0083 | 7248/7248 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 5400a791 | 0.1328 | 0.0077 | 2087/2087 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 5400a791 | 0.1258 | 0.0045 | 83644/83644 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 5400a791 | 0.1257 | 0.0043 | 44464/44464 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 5400a791 | 0.2526 | 0.0530 | 55055/55055 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 5400a791 | 0.2667 | 0.0529 | 20975/20975 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 5400a791 | 0.2129 | 0.0122 | 1316633/1316633 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 5400a791 | 0.2185 | 0.0125 | 189339/189339 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 5400a791 | 0.2767 | 0.0586 | 60463/60463 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 5400a791 | 0.2714 | 0.0593 | 22991/22991 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 5400a791 | 0.2376 | 0.0186 | 1443080/1443080 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 5400a791 | 0.2230 | 0.0163 | 208991/208991 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 5400a791 | 0.2670 | 0.0570 | 54327/54327 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 5400a791 | 0.2723 | 0.0584 | 20903/20903 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 5400a791 | 0.2619 | 0.0178 | 1312115/1312115 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 5400a791 | 0.2306 | 0.0174 | 171200/171200 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 5400a791 | 0.3396 | 0.0818 | 85069/85069 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 5400a791 | 0.3296 | 0.0788 | 32715/32715 | 36/35 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 5400a791 | 0.2762 | 0.0241 | 2054610/2054610 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 5400a791 | 0.2758 | 0.0230 | 318251/318251 | 21/20 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000021/398a3be0056a1d11a296e410fcae64645cdee4e9c89922f11f44e0a7a021ae4e/advisor_replay.mp4 #Range: bytes=0-` | 5400a791 | 0.0181 | 0.0027 | 6397573/6397573 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | d596cb70 | 0.0064 | 0.0008 | 8385/8386 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | d596cb70 | 0.0436 | 0.0087 | 286178/286178 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | d596cb70 | 0.0221 | 0.0073 | 20443/20443 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | d596cb70 | 0.0361 | 0.0209 | 157698/157698 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | d596cb70 | 0.0279 | 0.0108 | 138201/138201 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | d596cb70 | 0.0368 | 0.0198 | 113856/113856 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | d596cb70 | 0.0342 | 0.0181 | 99000/99000 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | d596cb70 | 0.0385 | 0.0217 | 170150/170150 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | d596cb70 | 0.0501 | 0.0308 | 231118/231118 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | d596cb70 | 0.0620 | 0.0321 | 370051/370051 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | d596cb70 | 0.0578 | 0.0352 | 563527/563527 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | d596cb70 | 0.0501 | 0.0307 | 412894/412894 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | d596cb70 | 0.0670 | 0.0527 | 749487/749487 | 19/19 | 2/2 | 0/0 | 0/0 |
| `@E` | 5332e4f4 | 0.0073 | 0.0013 | 17852/17852 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 5332e4f4 | 0.0465 | 0.0098 | 260364/260364 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 5332e4f4 | 0.0183 | 0.0028 | 13132/13132 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 5332e4f4 | 0.0192 | 0.0037 | 11216/11216 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 5332e4f4 | 0.0177 | 0.0031 | 9941/9941 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | 5332e4f4 | 0.0176 | 0.0031 | 12341/12341 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 5332e4f4 | 0.0192 | 0.0051 | 25779/25779 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | 5332e4f4 | 0.0182 | 0.0040 | 17502/17502 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 5332e4f4 | 0.0198 | 0.0049 | 28871/28871 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 5332e4f4 | 0.0209 | 0.0051 | 29978/29978 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 5332e4f4 | 0.0186 | 0.0026 | 19014/19014 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | 5332e4f4 | 0.0193 | 0.0050 | 23287/23287 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | 5332e4f4 | 0.0209 | 0.0049 | 23170/23170 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 5332e4f4 | 0.0205 | 0.0050 | 25537/25537 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 5332e4f4 | 0.0252 | 0.0046 | 3801/3801 | 25/25 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 5332e4f4 | 0.0262 | 0.0047 | 2011/2011 | 25/25 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 5332e4f4 | 0.0206 | 0.0033 | 63154/63154 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 5332e4f4 | 0.0204 | 0.0033 | 10545/10545 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 5332e4f4 | 0.0348 | 0.0083 | 11732/11732 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 5332e4f4 | 0.0347 | 0.0082 | 3515/3515 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 5332e4f4 | 0.0271 | 0.0042 | 153721/153721 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 5332e4f4 | 0.0272 | 0.0041 | 15495/15495 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000015/b9fb7972c02ee844ec7b1de418b68cabe12c1740e134efd0915ed51b75b805fe/advisor_replay.mp4 #Range: bytes=0-` | 5332e4f4 | 0.0119 | 0.0008 | 358860/358860 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | ab02f287 | 0.0070 | 0.0013 | 19734/19734 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | ab02f287 | 0.0462 | 0.0084 | 329118/329118 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | ab02f287 | 0.0186 | 0.0032 | 25874/25874 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | ab02f287 | 0.0186 | 0.0036 | 22517/22517 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | ab02f287 | 0.0213 | 0.0049 | 22065/22065 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | ab02f287 | 0.0215 | 0.0073 | 53318/53318 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | ab02f287 | 0.0213 | 0.0063 | 48724/48724 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | ab02f287 | 0.0351 | 0.0185 | 140626/140626 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | ab02f287 | 0.0398 | 0.0223 | 160954/160954 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | ab02f287 | 0.0908 | 0.0199 | 24689/24689 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | ab02f287 | 0.0970 | 0.0198 | 7587/7587 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | ab02f287 | 0.0748 | 0.0057 | 477271/477271 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | ab02f287 | 0.0746 | 0.0061 | 124819/124819 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | ab02f287 | 0.1197 | 0.0241 | 29686/29686 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | ab02f287 | 0.1280 | 0.0245 | 9531/9531 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | ab02f287 | 0.0959 | 0.0065 | 598402/598402 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | ab02f287 | 0.1023 | 0.0074 | 121971/121971 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | ab02f287 | 0.1490 | 0.0402 | 51307/51307 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | ab02f287 | 0.1470 | 0.0398 | 17139/17139 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | ab02f287 | 0.1143 | 0.0085 | 1074330/1074330 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | ab02f287 | 0.1158 | 0.0084 | 239491/239491 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000010/ee3e419e2df5e6f4c480bbccd0c6676020b0c3e743906d2b8b32073b12ae720c/advisor_replay.mp4 #Range: bytes=0-` | ab02f287 | 0.0165 | 0.0017 | 4100471/4100471 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | 9069d854 | 0.0081 | 0.0019 | 33379/33378 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 9069d854 | 0.0520 | 0.0112 | 385143/385143 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 9069d854 | 0.0681 | 0.0098 | 14457/14457 | 37/36 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 9069d854 | 0.0665 | 0.0096 | 979/979 | 37/36 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 9069d854 | 0.0583 | 0.0045 | 356702/356702 | 22/21 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 9069d854 | 0.0586 | 0.0044 | 8462/8462 | 22/21 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 9069d854 | 0.1005 | 0.0176 | 22364/22364 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 9069d854 | 0.0896 | 0.0163 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 9069d854 | 0.0764 | 0.0050 | 585077/585077 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 9069d854 | 0.0778 | 0.0051 | 9166/9166 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 9069d854 | 0.0905 | 0.0157 | 21481/21481 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 9069d854 | 0.0892 | 0.0150 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 9069d854 | 0.0730 | 0.0061 | 570146/570146 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 9069d854 | 0.0760 | 0.0064 | 10084/10084 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 9069d854 | 0.0926 | 0.0188 | 21735/21735 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 9069d854 | 0.0925 | 0.0190 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 9069d854 | 0.0774 | 0.0069 | 570187/570187 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 9069d854 | 0.0827 | 0.0082 | 10085/10085 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 9069d854 | 0.0995 | 0.0175 | 21504/21504 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 9069d854 | 0.0981 | 0.0172 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 9069d854 | 0.0830 | 0.0083 | 570166/570166 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 9069d854 | 0.0839 | 0.0079 | 10081/10081 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/bundle.json` | 9069d854 | 0.0998 | 0.0192 | 21666/21666 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/camera_views.json` | 9069d854 | 0.1077 | 0.0230 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/frames.json` | 9069d854 | 0.0853 | 0.0083 | 570223/570223 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0006/trace.json` | 9069d854 | 0.0876 | 0.0090 | 10085/10085 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/bundle.json` | 9069d854 | 0.1085 | 0.0228 | 21669/21669 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/camera_views.json` | 9069d854 | 0.1052 | 0.0203 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/frames.json` | 9069d854 | 0.0927 | 0.0093 | 570269/570269 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0007/trace.json` | 9069d854 | 0.0912 | 0.0106 | 10090/10090 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/bundle.json` | 9069d854 | 0.0887 | 0.0203 | 21673/21673 | 35/34 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/camera_views.json` | 9069d854 | 0.0948 | 0.0190 | 979/979 | 35/34 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/frames.json` | 9069d854 | 0.0746 | 0.0098 | 2/2 | 20/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0008/trace.json` | 9069d854 | 0.0784 | 0.0104 | 10085/10085 | 20/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000010/78dfad6d660536e8b54c2472d6e93a3baeb1ed6d9c511d4bef9ffbc3da3925d3/advisor_replay.mp4 #Range: bytes=0-` | 9069d854 | 0.0128 | 0.0010 | 1370227/1370227 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | 498524e8 | 0.0077 | 0.0017 | 34290/34290 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | 498524e8 | 0.0533 | 0.0132 | 540483/540483 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | 498524e8 | 0.0222 | 0.0065 | 20225/20225 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | 498524e8 | 0.0211 | 0.0057 | 18491/18491 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | 498524e8 | 0.0202 | 0.0044 | 13196/13196 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | 498524e8 | 0.0197 | 0.0034 | 8370/8370 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | 498524e8 | 0.0193 | 0.0040 | 10988/10988 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | 498524e8 | 0.0206 | 0.0060 | 18518/18518 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | 498524e8 | 0.0167 | 0.0025 | 6021/6021 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | 498524e8 | 0.0190 | 0.0042 | 15773/15773 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | 498524e8 | 0.0227 | 0.0076 | 30901/30901 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | 498524e8 | 0.0196 | 0.0048 | 20670/20670 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | 498524e8 | 0.0188 | 0.0039 | 12781/12781 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | 498524e8 | 0.0285 | 0.0131 | 60370/60370 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | 498524e8 | 0.1214 | 0.0123 | 21477/21477 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | 498524e8 | 0.1168 | 0.0125 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | 498524e8 | 0.1031 | 0.0046 | 540085/540085 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | 498524e8 | 0.1043 | 0.0045 | 14259/14259 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | 498524e8 | 0.1518 | 0.0184 | 31871/31871 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | 498524e8 | 0.1510 | 0.0183 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | 498524e8 | 0.1278 | 0.0081 | 852100/852100 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | 498524e8 | 0.1351 | 0.0070 | 18513/18513 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | 498524e8 | 0.1495 | 0.0192 | 29825/29825 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | 498524e8 | 0.1504 | 0.0186 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | 498524e8 | 0.1383 | 0.0081 | 802840/802840 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | 498524e8 | 0.1368 | 0.0085 | 16038/16038 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | 498524e8 | 0.1775 | 0.0257 | 42276/42276 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | 498524e8 | 0.1834 | 0.0249 | 979/979 | 38/37 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | 498524e8 | 0.1676 | 0.0134 | 1075998/1075998 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | 498524e8 | 0.1801 | 0.0113 | 31950/31950 | 23/22 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/bundle.json` | 498524e8 | 0.1903 | 0.0292 | 46194/46194 | 38/37 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/camera_views.json` | 498524e8 | 0.1957 | 0.0287 | 979/979 | 38/37 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/frames.json` | 498524e8 | 0.1798 | 0.0140 | 1193964/1193964 | 23/22 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0005/trace.json` | 498524e8 | 0.1858 | 0.0144 | 47385/47385 | 23/22 | 2/2 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000017/53da5c170093228f4e89d25ddf73293ddc1fd33b8fe9ee4ef5cfa1db74e8cf47/advisor_replay.mp4 #Range: bytes=0-` | 498524e8 | 0.0132 | 0.0015 | 1747594/1747594 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | e014aca9 | 0.0070 | 0.0016 | 27080/27081 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | e014aca9 | 0.0498 | 0.0103 | 439653/439653 | 319/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | e014aca9 | 0.0220 | 0.0074 | 45309/45309 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | e014aca9 | 0.0186 | 0.0039 | 8860/8860 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | e014aca9 | 0.0187 | 0.0040 | 13862/13862 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | e014aca9 | 0.0211 | 0.0059 | 37885/37885 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | e014aca9 | 0.0205 | 0.0062 | 37538/37538 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | e014aca9 | 0.0210 | 0.0062 | 39405/39405 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | e014aca9 | 0.0256 | 0.0100 | 47174/47174 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | e014aca9 | 0.0238 | 0.0087 | 51375/51375 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | e014aca9 | 0.0266 | 0.0105 | 53788/53788 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | e014aca9 | 0.1217 | 0.0112 | 26298/26298 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | e014aca9 | 0.1192 | 0.0113 | 979/979 | 34/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | e014aca9 | 0.1116 | 0.0046 | 689347/689347 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | e014aca9 | 0.1132 | 0.0043 | 14655/14655 | 19/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | e014aca9 | 0.1487 | 0.0124 | 26621/26621 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | e014aca9 | 0.1544 | 0.0126 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | e014aca9 | 0.1402 | 0.0055 | 713237/713237 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | e014aca9 | 0.1405 | 0.0051 | 16700/16700 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | e014aca9 | 0.1511 | 0.0172 | 30893/30893 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | e014aca9 | 0.1750 | 0.0190 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | e014aca9 | 0.1428 | 0.0100 | 823705/823705 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | e014aca9 | 0.1479 | 0.0097 | 20680/20680 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | e014aca9 | 0.1916 | 0.0240 | 32394/32394 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | e014aca9 | 0.1819 | 0.0238 | 979/979 | 36/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | e014aca9 | 0.1675 | 0.0140 | 883417/883417 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | e014aca9 | 0.1689 | 0.0133 | 24465/24465 | 21/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000013/0942f228770870965b30e9a715a6b499848cea20b5e563cacffe232fd2faca38/advisor_replay.mp4 #Range: bytes=0-` | e014aca9 | 0.0133 | 0.0010 | 1175761/1175761 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@E` | bc29f011 | 0.0072 | 0.0015 | 27991/27991 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | bc29f011 | 1.9223 | 0.0063 | 397139/397139 | 747/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | bc29f011 | 0.0169 | 0.0028 | 7743/7743 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000002/replay.json` | bc29f011 | 0.0174 | 0.0031 | 9674/9674 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | bc29f011 | 0.0177 | 0.0034 | 14391/14391 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | bc29f011 | 0.0177 | 0.0036 | 14344/14344 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | bc29f011 | 0.0168 | 0.0020 | 9285/9285 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | bc29f011 | 0.0175 | 0.0034 | 9862/9862 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | bc29f011 | 0.0181 | 0.0038 | 12034/12034 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | bc29f011 | 0.0176 | 0.0020 | 9121/9121 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | bc29f011 | 0.0177 | 0.0037 | 15060/15060 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000010/replay.json` | bc29f011 | 0.0184 | 0.0038 | 10861/10861 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | bc29f011 | 0.0197 | 0.0040 | 14038/14038 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | bc29f011 | 0.0196 | 0.0036 | 8801/8801 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | bc29f011 | 0.0187 | 0.0042 | 13776/13776 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000016/replay.json` | bc29f011 | 0.0178 | 0.0031 | 7996/7996 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | bc29f011 | 0.0178 | 0.0036 | 8764/8764 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000018/replay.json` | bc29f011 | 0.0180 | 0.0038 | 11059/11059 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000019/replay.json` | bc29f011 | 0.0185 | 0.0034 | 8778/8778 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000020/replay.json` | bc29f011 | 0.0180 | 0.0034 | 8708/8708 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000021/replay.json` | bc29f011 | 0.0186 | 0.0039 | 12878/12878 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000022/replay.json` | bc29f011 | 0.0183 | 0.0034 | 8783/8783 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000023/replay.json` | bc29f011 | 0.0180 | 0.0035 | 9628/9628 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | bc29f011 | 0.0288 | 0.0072 | 6611/6611 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | bc29f011 | 0.0291 | 0.0068 | 1955/1955 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | bc29f011 | 0.0223 | 0.0038 | 59585/59585 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | bc29f011 | 0.0225 | 0.0038 | 18383/18383 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | bc29f011 | 0.0300 | 0.0070 | 7312/7312 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | bc29f011 | 0.0298 | 0.0074 | 2135/2135 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | bc29f011 | 0.0231 | 0.0039 | 70407/70407 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | bc29f011 | 0.0231 | 0.0037 | 8251/8251 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | bc29f011 | 0.0314 | 0.0076 | 6347/6347 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | bc29f011 | 0.0304 | 0.0077 | 1855/1855 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | bc29f011 | 0.0253 | 0.0048 | 53620/53620 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | bc29f011 | 0.0255 | 0.0048 | 12672/12672 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/bundle.json` | bc29f011 | 0.0395 | 0.0074 | 7194/7194 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/camera_views.json` | bc29f011 | 0.0392 | 0.0080 | 2095/2095 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/frames.json` | bc29f011 | 0.0279 | 0.0044 | 67993/67993 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0004/trace.json` | bc29f011 | 0.0270 | 0.0044 | 8252/8252 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000025/947d9e65cda2ad5109cbdc3fe6caff533e9fe4cb8fc166fbbdd368c716fb6444/advisor_replay.mp4 #Range: bytes=0-` | bc29f011 | 0.0123 | 0.0008 | 309178/309178 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@C/live` | bc29f011 | 0.0092 | 0.0008 | 295/295 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@E` | d7d2f80f | 0.0074 | 0.0015 | 23534/23534 | 0/0 | 0/0 | 0/0 | 0/0 |
| `@C/view` | d7d2f80f | 1.7431 | 0.0041 | 247883/247883 | 510/0 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000001/replay.json` | d7d2f80f | 0.0172 | 0.0028 | 13686/13686 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000003/replay.json` | d7d2f80f | 0.0176 | 0.0029 | 7494/7494 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000004/replay.json` | d7d2f80f | 0.0180 | 0.0031 | 11052/11052 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000005/replay.json` | d7d2f80f | 0.0175 | 0.0030 | 7534/7534 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000006/replay.json` | d7d2f80f | 0.0185 | 0.0035 | 14152/14152 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000007/replay.json` | d7d2f80f | 0.0178 | 0.0029 | 10782/10782 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000008/replay.json` | d7d2f80f | 0.0173 | 0.0034 | 12252/12252 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000009/replay.json` | d7d2f80f | 0.0172 | 0.0020 | 11574/11574 | 11/11 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000011/replay.json` | d7d2f80f | 0.0190 | 0.0037 | 12625/12625 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000012/replay.json` | d7d2f80f | 0.0190 | 0.0039 | 19804/19804 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000013/replay.json` | d7d2f80f | 0.0186 | 0.0045 | 13600/13600 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000014/replay.json` | d7d2f80f | 0.0186 | 0.0040 | 20037/20037 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000015/replay.json` | d7d2f80f | 0.0186 | 0.0044 | 14991/14991 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/e000017/replay.json` | d7d2f80f | 0.0197 | 0.0042 | 23608/23608 | 19/19 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/bundle.json` | d7d2f80f | 0.0238 | 0.0050 | 6014/6014 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/camera_views.json` | d7d2f80f | 0.0241 | 0.0052 | 1735/1735 | 33/33 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/frames.json` | d7d2f80f | 0.0185 | 0.0024 | 46431/46431 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0001/trace.json` | d7d2f80f | 0.0192 | 0.0025 | 7105/7105 | 18/18 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/bundle.json` | d7d2f80f | 0.0281 | 0.0067 | 6633/6633 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/camera_views.json` | d7d2f80f | 0.0284 | 0.0070 | 1971/1971 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/frames.json` | d7d2f80f | 0.0219 | 0.0038 | 60778/60778 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0002/trace.json` | d7d2f80f | 0.0214 | 0.0037 | 11869/11869 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/bundle.json` | d7d2f80f | 0.0350 | 0.0083 | 10251/10251 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/camera_views.json` | d7d2f80f | 0.0337 | 0.0086 | 3075/3075 | 35/35 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/frames.json` | d7d2f80f | 0.0272 | 0.0040 | 127072/127072 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/compat/v0003/trace.json` | d7d2f80f | 0.0264 | 0.0039 | 11498/11498 | 20/20 | 0/0 | 0/0 | 0/0 |
| `@C/agent/files/replays/e000018/ae59415a01e80f2b8545fdd16bc1f840c49ea8c526077cb29d01df7fb38b74a1/advisor_replay.mp4 #Range: bytes=0-` | d7d2f80f | 0.0119 | 0.0008 | 368736/368736 | 2/1 | 0/0 | 0/0 | 0/0 |
| `@C/live` | d7d2f80f | 0.0088 | 0.0007 | 295/293 | 0/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-bc29f0111688ebe3a71d05d3` | bc29f011 | 0.2379 | 0.0000 | 370/370 | 52/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-d7d2f80f0b2ae92b0b38fc91` | d7d2f80f | 0.2352 | 0.0000 | 370/370 | 52/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-5400a7916007f4373810ecba` | 5400a791 | 0.3225 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-d596cb70c1d9375d231b9721` | d596cb70 | 0.2576 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-5332e4f413067a5a313f087d` | 5332e4f4 | 0.2388 | 0.0000 | 701/701 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-ab02f2877cc469d9de10ce0f` | ab02f287 | 0.2633 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-9069d854f365540290f8678a` | 9069d854 | 0.2533 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-498524e86a2744a32b8f69a0` | 498524e8 | 0.2952 | 0.0001 | 581/581 | 53/0 | 0/0 | 0/0 | 0/0 |
| `/api/notices?exp=devexp-e014aca92759d52307878ebd` | e014aca9 | 0.2795 | 0.0000 | 370/370 | 53/0 | 0/0 | 0/0 | 0/0 |

</details>

No production rollout, real-service run, simulator/robot run, commit, evaluator change, formal admission or M1–M6 advancement is part of this acceptance.
<!-- /final-perf-results -->


## Round 2 — 部分完成且被明确阻塞（前置审计触发任务停止条件）

当前 worktree `attentionbench/page-perf-20261122`，HEAD `1639a8311b0c0cb4415db9cba541ea57a8f14bf2`，保留进入本轮时已有的全部未提交改动。按 `TASK-codex-page-perf-round2-20261122.md` 冻结范围：仅允许投影文件中的两项输出保持优化；前置审计必须证明被跳过部分既不影响目标 asset，也不会传播异常，才能修改；随后才进行全类别字节对比、四个指定测试文件和原 AFTER 性能复测。继续遵守 [page-performance 标准](/home/truares/桌面/AttentionBench-Workspace/standards/page-performance.md) 与 [run-storage 标准](/home/truares/桌面/AttentionBench-Workspace/standards/run-storage.md)。

**停止依据**：任务第一项明确写道：“First confirm by reading that `attempt_plan` and everything it calls feed nothing in `assets` and cannot raise an exception that `evidence()` would previously have propagated; if it can, stop and report.” 代码确实只把 plan 放入 row 的 `reason` / `plan`，没有写入 assets；但异常条件不成立。

实际调用链是 `evidence`（719）→ `_version_evidence`（556）→ `attempt_plan`（389）→ `snapshot_notes`（334）→ `_note_entry`（362），均位于 `benchmarks/attention_harness/dev_agent_ui_projection.py`。`_note_entry` 在 `json.loads(raw)['files'].get('work/notes.md')` 假设 `files` 是 dict；manifest 内容为 `{"files": []}` 时抛出 `AttributeError: 'list' object has no attribute 'get'`。`snapshot_notes`（344）只捕获 `OSError, ValueError, KeyError, TypeError`，调用链外层也不捕获该 AttributeError，所以原 `evidence()` 会传播它。所请求的跳过会使同一请求绕过这个异常，违反本轮前置条件；不能通过新增异常吞掉逻辑来绕开明确的停止规则。

**复现证据**：[脚本](outputs/page-perf-20261122/round2/probe_stop_condition.py) 与 [完整输出](outputs/page-perf-20261122/round2/precondition-probe.txt)。脚本未 monkeypatch 任何函数，调用原始 `evidence()`、原始公共双副本读取和原始 `read_beneath()`；仅在 `/tmp` 自动清理的临时夹具中写 manifest 和相同的两份 policy。控制组 `{"files": {}}` 正常返回 30 字节 policy，SHA-256 `5dc63bc8859f7dd88a0e72fec9f22d787c86a0a8cc04173a8358aaf7ce8e0d59`；改成 `{"files": []}` 后捕获上述完整传播栈，脚本退出码 0。使用任务指定 Python、MUJOCO_GL、PYTHONDONTWRITEBYTECODE 和 PYTHONPATH 环境运行。这证明当前代码可以传播该异常，不表示任何真实历史 run 已有这种 manifest；未检查或改动真实 run 数据。

| 本轮验收项 | 实际结果 |
|---|---|
| 修改摘要 | runtime / 测试实现零修改；仅新增前置条件复现材料、追加报告及同步两份状态索引。既有 `perf_check.py::counters` 评审者改动保留。 |
| 第一项前置审计 | plan 不进入 assets；可传播异常已实际复现，触发停止条件。 |
| 第二项 camera_views flags / trim 优化 | 未实施；第一项触发停止后不继续。第二项的完整异常安全性未核实。 |
| BEFORE == AFTER 全类别字节对比计数 | **0，未执行**；没有改后实现，不能把控制组或第一轮的 246 条记录作为本轮 parity。 |
| 指定四文件测试 / 新增 flag 测试 | 未执行 / 未添加；不能记为通过。仅运行上面的停止条件探针。 |
| 新 cold / warm 首屏性能 | **未测量**；没有 AFTER。任务提供的 qifei 冷 2.158 s / 热 1.113 s 是评审输入，未在本轮独立复测，热预算问题仍未解决。 |

本轮为“部分完成且被明确阻塞”，不是优化验收完成。第一轮本地 handler 验收记录保持历史含义，不代表 qifei 部署闸门已通过。下一步需要任务方明确修订异常行为的保持要求或允许的处理方式后才能继续这两项优化；当前任务不授权自行选择。未触碰 8769、qifei、真实 run 目录、sim.lock 或模拟器；未提交、部署、改变 readers list、哈希路径、缓存、安全／来源／身份／封印／成功检查，M1–M6 和 formal_eligible 不变。


## Round 3 — 验收完成（本地 handler 工程范围；未部署）

按 [Round 3 任务](TASK-codex-page-perf-round3-20261122.md) 与 [固定验收包](outputs/page-perf-20261122/round3/ACCEPTANCE.md)执行。分支 `attentionbench/page-perf-20261122` / HEAD `1639a83`，保留此前 dirty 基线；本轮 runtime 增量只有 `daily_dev_v2.py` 的终态 compat JSON 内存缓存与 `dev_agent_view.py` 的同输入签名遍历优化，另补回归测试、报告和两份状态索引。Round 2 的停止记录保留；本轮使用任务明确给出的新设计，未实施其两项跳过方案。

### 实现和边界

`DailyDevV2.get` 在已核对 experiment/cell 身份、确认 agent 模式后，仅对 `cell.state in dev_agent_view.TERMINAL` 且名称以 `compat/` 开头、以 `.json` 结尾的路径调用 `_terminal_compat`。key 为 `(terminal_signature(s,c,'/api/dev-v2'), agent_name, wire_json)`，每次请求重新计算，没有 TTL。成功 miss 完整运行原 `artifact/evidence`，因此 `attempt_plan`、camera_views 的 recording/视频哈希与 trims 处理不变；构建后再次核对签名才发布。异常直接传播，不入缓存。

LRU 使用进程级锁保护查找、顺序、插入、淘汰和字节计数，上限 **2048 项 / 128 MiB**（响应与完整 key 的编码字节合计；项数同时限制 Python 对象开销）。wire 响应保存原 bytes；structured 响应在 miss 时序列化到不可变 bytes，hit 重新 JSON 解码，首个返回值及所有后续值互不共享可变对象。两种 wire_json 模式分别建 key。超大响应不保留；并发 miss 可各自构建，发布/替换和大小核算在锁内完成。没有新增磁盘缓存。

非终态（含第一轮两个 `planned/operator_paused` 历史）、异常、`replays/` 视频 Path、`.py`、`free-view/`、`executions/` 的帧或 state-log、所有其他非 compat 路径均绕过新缓存。视频端点每次仍调用原 `file_digest`，保留其既有语义；`recording/episode_digest` 的逐字节哈希未改。未修改 `dev_agent_ui_projection.py` 或任何 reader 列表、安全／来源／身份／封印／成功检查。

### 字节与签名一致性

在 runtime 修改前，以当前 worktree 采集第一轮全部九个本地首屏历史；AFTER 使用同一 URL 清单、真实 handler 和独立新进程。**238 个 compat JSON URL × 冷／热 = 476 组 BEFORE/AFTER 响应**，SHA-256、长度、HTTP 状态全部相同，0 mismatch。类别为 bundle / trace / frames / camera_views 各 34、try replay 102；这批历史没有 scene replay 首屏 URL，未虚报该类别实测数。结构化副本隔离另由单元测试覆盖。

证据：[URL 清单](outputs/page-perf-20261122/round3/compat-urls.json)、[BEFORE](outputs/page-perf-20261122/round3/compat-before.json)、[AFTER](outputs/page-perf-20261122/round3/compat-after.json)、[逐项对比](outputs/page-perf-20261122/round3/byte-parity.json)、[采集脚本](outputs/page-perf-20261122/round3/measure_compat.py)。这些仅 compat 的批次用于 parity，首屏性能以以下完整依赖图为准。

签名 BEFORE 的终态 `5332e4f4` 平均 5.073 ms、最大暂停历史 `bc29f011` 平均 6.305 ms，触发任务要求的遍历优化。改用 `os.scandir/DirEntry`，复用类型/stat 信息并避免每个目录再构造 Path；目录 symlink 仍记入且不递归，最终目录元组仍统一排序。保留 ledger/WAL、cell JSON、五棵 evidence 目录的所有目录 mtime、replay trims、API、源码 digest 和源 ledger 身份。将保存的原 `terminal_signature` 函数与新函数在同一进程逐项对照，九个真实历史的**完整 key 全部相等**；合成测试额外覆盖循环／悬空／目录 symlink。

独立成本测量每个历史重复 50 次（单位 ms，首调列是同一进程按表顺序调用，第一行含一次性源码 digest；其他行 digest 已热）：

| run | BEFORE 均值 | AFTER 均值 | AFTER 首调 |
|---|---:|---:|---:|
| `5400a791` | 3.240 | 1.894 | 27.845 |
| `d596cb70` | 2.247 | 1.490 | 1.996 |
| `5332e4f4` | 5.073 | 3.756 | 4.033 |
| `ab02f287` | 1.710 | 0.966 | 1.310 |
| `9069d854` | 2.112 | 1.149 | 1.528 |
| `498524e8` | 2.699 | 1.529 | 2.040 |
| `e014aca9` | 2.169 | 1.265 | 1.705 |
| `bc29f011` | 6.305 | 4.493 | 4.771 |
| `d7d2f80f` | 4.533 | 3.189 | 3.453 |

AFTER 稳态均值 0.966–4.493 ms；`bc29f011` 单次最大 5.493 ms，其余波动见原始结果，没有用 TTL 隐藏遍历。[BEFORE 成本](outputs/page-perf-20261122/round3/signature-before.json)、[AFTER 成本](outputs/page-perf-20261122/round3/signature-after.json)、[完整 key 对照](outputs/page-perf-20261122/round3/signature-equivalence.json)。perf_check 的每 run 新进程 signature 数值另保留于其完整 JSON。

### 完整首屏性能

复用第一轮 AFTER 的本地数据、真实 handler 和客户端依赖图；`-n 4` 加入第一轮全部九个 run。当前脚本对 terminal/running/operator-paused 分组选择最大历史，因此还测量清单以外的暂停历史；这些额外测量不计入上述九历史 238 URL 的 BEFORE/AFTER parity。冷 = 新进程、内存缓存空；OS 页缓存可能热。候选代码改变了原有 terminal view 的 code digest，因此先在 `/tmp/page-perf-round3-prepared-cache` 离线准备原有终态磁盘 view，再开新进程测请求；compat 缓存没有预填或落盘。暂停历史不使用终态磁盘缓存。完整 [命令](outputs/page-perf-20261122/round3/perf-command.json)、[日志](outputs/page-perf-20261122/round3/perf-after.log)、[JSON](outputs/page-perf-20261122/round3/perf-after.json)、[退出码](outputs/page-perf-20261122/round3/perf-exit.json)均保留。

| run | cell state | 新冷首屏 s | 新热首屏 s | 第一轮热首屏 s（历史参考） |
|---|---|---:|---:|---:|
| `5400a791` | completed | 2.238 | 0.443 | 0.833 |
| `d596cb70` | cancelled | 0.971 | 0.245 | 0.349 |
| `5332e4f4` | completed | 1.370 | 0.545 | 0.291 |
| `ab02f287` | completed | 1.058 | 0.237 | 0.392 |
| `bc29f011` | planned | 2.542 | 0.346 | 0.384 |
| `d7d2f80f` | planned | 2.381 | 0.282 | 0.299 |
| `2f2fdf9a` | planned | 0.979 | 0.322 | 额外测量 |
| `e37f3a14` | planned | 0.684 | 0.150 | 额外测量 |
| `9069d854` | cancelled | 1.476 | 0.331 | 0.655 |
| `498524e8` | failed | 1.516 | 0.403 | 0.462 |
| `e014aca9` | completed | 1.292 | 0.285 | 0.409 |

**perf_check exit 0、预算违例 0。** 共 311 条独立请求，11 组完整首屏依赖图；单 view 最大冷耗时 1.804 s，run-list 冷／热 0.148/0.144 s。最大可服务 run `bc29f011` 首屏 2.542/0.346 s；最大终态 run `5400a791` 首屏 2.238/0.443 s。全部独立请求的 metadata 解压／派生计数均为 0。独立 compat 微批次和完整批次存在正常机器负载差异，未将不同阶段或准备耗时相混。

离线磁盘 view 准备 50 项，总和 60.260 s、最大 10.708 s；这是空盘／改代码构建成本，仍可能超过交互预算，不冒充冷请求通过。已有磁盘缓存占用 50 项 / 6,421,816 文件字节 / 6,516,736 分配字节，[footprint](outputs/page-perf-20261122/round3/cache-footprint.json)。

### 回归与验收结论

按第一任务指定 Python、MUJOCO_GL、PYTHONDONTWRITEBYTECODE、PYTHONPATH 与 pytest 参数运行四个指定文件：**113 passed / 111.95 s，exit 0**。新增测试覆盖第二次调用不再运行 `_version_evidence/recording`、五棵根目录 mtime／ledger／cell 失效、完整 TERMINAL 集与非终态绕过、异常不缓存、视频每 serve 调用 file_digest、structured 副本及 wire 分离、构建中变更不发布、项数／字节 LRU、并发核算和目录签名等价。[准确命令](outputs/page-perf-20261122/round3/test-command.txt)、[最终输出](outputs/page-perf-20261122/round3/pytest-final.log)、[结果说明](outputs/page-perf-20261122/round3/test-results.json)。首轮 111 passed / 2 failed 是两个新增测试断言错误，修正后重跑全部四文件；初始日志与单视频诊断日志保留。最终无遗留失败需归因主 checkout。`git diff --check` 通过。

本轮固定本地工程验收包通过。qifei 1.113 s 热首屏属于任务提供的远端评审输入，**未在 qifei 复测，未声明线上问题验收通过**；真实 live CPU 仍未核实，暂停历史的轮询不作为真实 live 证明。未触碰 8769/qifei 服务、run 工件、sim.lock、模拟器，未提交或部署；M1–M6、正式实验准入及 `formal_eligible` 不变。增量 [patch](outputs/page-perf-20261122/round3/round3.patch) 与 [源 SHA](outputs/page-perf-20261122/round3/source-sha256.json)供审阅。

## Round 4 — 验收完成（失败项定向复测通过；初测超限保留）（本地 handler 工程范围；未部署）

按 [Round 4 任务](TASK-codex-page-perf-round4-20261122.md) 与 [固定验收包](outputs/page-perf-20261122/round4/ACCEPTANCE.md)执行。开始时分支 `attentionbench/page-perf-20261122`、HEAD `8e31035`，tracked 文件干净，已有未跟踪 task/openarm/outputs 保留。本轮 runtime 只改 `dev_agent_view.py`，另改该模块的测试、报告与两份状态索引；不改变验收范围或推进 M1–M6。

### 严格新鲜度与调用覆盖

原 `terminal_signature` 的完整计算体原样移到 `_terminal_signature_walk`，AST 比较（仅归一化函数名）相等；[源码审计](outputs/page-perf-20261122/round4/source-audit.json)。公共入口在第一条语句记录 `monotonic_ns` 到达时间，按 resolved 源 ledger、cell key、API、完整 canonical cell JSON 分组。直接用完整 JSON 区分调用快照，避免摘要碰撞；另保留源路径原始写法，因为相同 ledger 的文件 symlink 可能选中不同 `<source>-wal`，不能错误共享它们的 WAL 结果。

每个 key 只保留当前和下一轮两个遍历对象。空闲调用选举自己开始；已开始遍历的 start marker 早于本调用到达时间时，本调用加入尚未开始的下一轮；只有 start marker 不早于到达时间的遍历才可共享。上一轮完成后在 condition 锁内推进等待组并通知，组内一个调用者执行下一轮，目录遍历不持全局锁。第二轮开始后新到的调用继续进入第三轮。无 TTL、无定时聚合延迟，已完成对象立即移出 registry，只有此前已加入的等待者持有它；无后续等待组时整个 key 删除。

计算失败（包括 BaseException）记录到该遍历并唤醒全部已加入等待者，各自收到同一异常；下一轮与随后新调用重新计算。旧 ledger/WAL stat、cell JSON、所有 evidence 目录 mtime、trim stat、API、code digest 与返回 tuple 均保留。view projection 和 `_terminal_compat` 的构建前／构建后四个调用点仍调用公共入口；没有绕过任何检查，也没有改 `daily_dev_v2.py`、reader 清单、安全／来源／身份／封印／成功逻辑或 HTTP 响应构造。源码 digest 随代码变更正常变化；完整 tuple 对照在同一候选 code digest 下运行原／新函数。

### 回归与字节一致性

指定四文件 **122 passed / 95.44 s，exit 0**，[准确命令](outputs/page-perf-20261122/round4/test-command.txt)、[完整日志](outputs/page-perf-20261122/round4/pytest-final.log)。新增 9 个参数展开后的测试覆盖：受控事件阻塞首轮时，稍后请求必须得到第二轮结果；12 个并发等待者恰好共享一轮；第二轮异常传给全部 12 个等待者而随后调用重算；不同 cell JSON／API／ledger／WAL alias 隔离；包含原 ledger、WAL、目录、trim、cell、API、code 的完整 tuple；第二轮中到达者进入第三轮。同步使用 events 和 condition 等待观测，无固定 sleep 猜调度。原 scandir/symlink、cache invalidation、compat 构建后变更等回归仍通过。首批签名单测为 8 passed / 57 deselected，增加 alias 和第三轮测试后完整四文件通过，无遗留失败。

重新采集 Round 3 同一九历史 URL 清单，修改前／后各使用每 run 新进程、真实 handler 与只读源 ledger 的临时快照。**238 compat URL × 冷／热 = 476 组响应，状态、长度和 SHA-256 全相等，0 mismatch**；[清单](outputs/page-perf-20261122/round4/compat-urls.json)、[BEFORE](outputs/page-perf-20261122/round4/compat-before.json)、[AFTER](outputs/page-perf-20261122/round4/compat-after.json)、[逐项对照](outputs/page-perf-20261122/round4/byte-parity.json)。九个真实历史原／新完整签名 tuple 逐项相等，[对照](outputs/page-perf-20261122/round4/signature-equivalence.json)。

### 12 线程完整首屏基准

重新只读盘点确认最大本地终态 run 仍是 `devexp-5400a7916007f4373810ecba`，3,803,587,601 文件字节（[inventory](outputs/page-perf-20261122/round4/inventory.json)）。复用 Round 3 首屏 batch **53 个请求，其中 36 个 compat URL**，通过真实 `perf_check.worker` 执行 12 线程池和 6 条 formal lane；bundle/camera 串行、trace 并行及 frames 等阶段依赖均不变。改前／后各 3 个独立新进程，每个先 cold 再 warm，取 warm 全批次 wall 与 process CPU（不是单请求 CPU 累加）。[脚本](outputs/page-perf-20261122/round4/benchmark.py)、[batch](outputs/page-perf-20261122/round4/benchmark-urls.json)、[BEFORE](outputs/page-perf-20261122/round4/benchmark-before.json)、[AFTER](outputs/page-perf-20261122/round4/benchmark-after.json)、[统计](outputs/page-perf-20261122/round4/benchmark-summary.json)。

| 样本 | BEFORE warm wall s | AFTER warm wall s | BEFORE process CPU s | AFTER process CPU s |
|---|---:|---:|---:|---:|
| 1 | 0.462550 | 0.243981 | 0.792453 | 0.268186 |
| 2 | 0.459109 | 0.273214 | 0.785764 | 0.303380 |
| 3 | 0.598466 | 0.241257 | 0.801409 | 0.270469 |
| 中位数 | **0.462550** | **0.243981** | **0.792453** | **0.270469** |

热 wall 中位数下降 **47.3%**，process CPU 下降 **65.9%**；改后三次均低于 1 s。这里复现相同并发依赖图及遍历竞争的改善；本地历史仅 169 个目录／36 compat URL，不是评审 qifei 的 533 目录／114 URL，不能声称本机重现 1.468 s 或远端已过预算。上述独立基准未准备持久 view，cold 3.755–3.937 s → 3.556–3.650 s，仍超 3 s；这是空盘重建场景，未冒充性能闸门的 prepared-cache 冷请求通过。下一节与 Round 3 一样单列离线准备，再以新进程验证空内存缓存的冷请求。OS 页缓存可能热。

### 完整本地性能闸门

按 Round 3 相同数据与 CLI（`-n 4` 加第一轮九历史）执行完整 `perf_check.py`，先将候选 code digest 的终态 view 离线准备到 `/tmp/page-perf-round4-prepared-cache`，再用新进程测冷／热请求。完整检查 **317 条独立请求、12 组首屏**；所有首屏冷 ≤3 s、热 ≤1 s，run-list 0.147/0.146 s，metadata 解压／派生均为 **0**。本次还发现一个 running 历史 `ea289d86`，纳入本地快照 handler 测量；其 9 s 轮询 CPU 为 7.50%，其余暂停态 8.96–27.81%，不能当作正式线上服务 CPU。完整[命令](outputs/page-perf-20261122/round4/perf-command.json)、[日志](outputs/page-perf-20261122/round4/perf-after.log)、[JSON](outputs/page-perf-20261122/round4/perf-after.json)。

**全量初测 exit 1，唯一违例为暂停态 `bc29f011` 单独 view 冷 2.606315 s >2 s**；该样本 process CPU 为 1.822583 s。没有放宽预算或删除失败。完整首屏表（来自同一次全量初测）：

| run | cold 首屏 s | warm 首屏 s | warm process CPU s |
|---|---:|---:|---:|
| `5400a791` | 1.817 | 0.243 | 0.273 |
| `d596cb70` | 0.861 | 0.187 | 0.199 |
| `5332e4f4` | 0.829 | 0.238 | 0.249 |
| `ab02f287` | 1.041 | 0.204 | 0.219 |
| `ea289d86` | 0.952 | 0.159 | 0.163 |
| `bc29f011` | 2.590 | 0.382 | 0.460 |
| `d7d2f80f` | 2.434 | 0.277 | 0.348 |
| `2f2fdf9a` | 0.954 | 0.178 | 0.189 |
| `e37f3a14` | 0.700 | 0.162 | 0.165 |
| `9069d854` | 1.319 | 0.225 | 0.252 |
| `498524e8` | 1.262 | 0.222 | 0.252 |
| `e014aca9` | 1.067 | 0.197 | 0.216 |

对唯一失败项执行三组交错的新进程 BEFORE/AFTER 归因复测，只替换签名入口为保存的改前函数，保留所有其他候选 handler；两种入口的调用计数均为 **0**，证实该暂停态路径没有调用本轮改动。结果如下，[脚本](outputs/page-perf-20261122/round4/measure_request.py)、[六次原始响应指标](outputs/page-perf-20261122/round4/view-budget-attribution.json)：

| 组 | BEFORE view cold s | AFTER view cold s | 每次 terminal_signature 调用 |
|---|---:|---:|---:|
| 1 | 1.795289 | 1.796200 | 0 |
| 2 | 1.804497 | 1.808581 | 0 |
| 3 | 1.812482 | 1.809474 | 0 |

六次均通过，原超限未复现；首样本 wall 与 CPU 的差额与等待/调度波动相容，但**具体原因未核实**，不把推测写成已证实的根因。未改 runtime，随后只对唯一失败历史重跑完整性能闸门（`-n 0 --include-run devexp-bc29…`，使用同一已准备缓存；保留全局路由、该历史全部 evidence、轮询和原 12 线程／6 lane 首屏图；不重复已通过的 11 个历史）。

**定向闸门 64 条请求，exit 0，0 预算违例**；单 view 冷／热 **1.824760/0.005683 s**，完整首屏 **2.564/0.332 s**，metadata 解压／派生仍为 0。[命令](outputs/page-perf-20261122/round4/perf-focused-command.json)、[日志](outputs/page-perf-20261122/round4/perf-focused.log)、[JSON](outputs/page-perf-20261122/round4/perf-focused.json)、[退出码](outputs/page-perf-20261122/round4/perf-focused-exit.json)。本轮按失败项最终复测判定通过，**没有声称全量初测 exit 0 或所有观测冷样本均达标**；后续合并／部署仍以当次性能闸门实际结果为准。

离线终态准备 **50 项 / 总和 64.146 s / 最大 11.603 s**，未计入请求成绩。缓存 **50 项 / 6,421,816 文件字节 / 6,516,736 分配字节**；[footprint](outputs/page-perf-20261122/round4/cache-footprint.json)。测量盘剩余约 280.6 GiB，高于 130 GiB 预览底线。占用高于存储标准 60% 目标线，当前已盘点的最大三个终态目录为 5400a791（3.80 GB）、d596cb70（2.89 GB）、5332e4f4（2.62 GB）；后续如要清理应另出 dry-run 清单审批，本轮未清理 run。


### 结论与边界

本轮固定工程验收包通过：严格新鲜度/合并/异常/隔离/tuple 单测、指定四文件、476 组字节对比、九历史完整 key、并发首屏 BEFORE/AFTER 均通过；全量性能检查保留一次非终态 view 超限，归因复测及同历史完整定向闸门通过，未调整任何阈值。`git diff --check` 通过。

qifei 的 114 compat 并发首屏未复测，真实在线服务 CPU 与正式实验未验收；单次暂停 view 等待差额原因未核实。没有操作 8769/qifei、写入 run 工件、触碰 sim.lock、运行模拟器、提交或部署；M1–M6、正式准入与 `formal_eligible` 不变。候选保持未提交，增量 [patch](outputs/page-perf-20261122/round4/round4.patch)、[源 SHA](outputs/page-perf-20261122/round4/source-sha256.json) 和[复现说明](outputs/page-perf-20261122/round4/commands.md)供审阅。
