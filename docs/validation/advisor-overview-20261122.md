# Advisor scene overview acceptance (2026-11-22)

Scope frozen before implementation: agent AI Advisor only; simulator-owned coarse target/fixture overview after reset and execution; private bounded JSON delivery; v4 prompt/cache, frozen v3/v2 compatibility, v4 numerical answer guard. Human-first replies and public request view stay unchanged. No module advancement, deployments, model calls, formal experiments, or seed screening.

Acceptance: digit-free overview with robot-relative direction, word-only distance bands, nearest fixture and per-camera oracle visibility/occlusion; immutable scene during capture; private file outside ws and canonical public tree; bounded small-file help read for the exact execution (no earlier-execution fallback); v4-only labelled input; frozen v3 and v2 prompt/hash/cache preserved; guarded answer and recorded guard firing; targeted pytest and relevant page-performance checks. Evidence: tests and commands/results below. Real kitchen demonstration is a supplied command, not claimed as executed. Existing policy denies help before any completed execution; initial overview is retained for initial-state consumers without changing eligibility.

External dependencies: real-scene reproduction needs registered RoboCasa/assets, simulation Python, GPU/EGL, and an existing validated dev config/planner lock. No independent Service repository is modified. Existing dirty docs and unrelated untracked files are preserved.

## Result and design

**Partial completion with an explicit merge blocker:** the requested feature passes directed engineering checks; the page-performance cold backend gate fails on existing large runs. No commit, deployment, real kitchen execution, model request, service restart or formal acceptance. Branch remains `attentionbench/advisor-overview-20261122`, HEAD `3a38f26edd6da42dd8562e7f783bc4a23640bb50`. Original dirty progress-page additions and unrelated untracked OpenArm files were preserved.

- `worker.py` owns the environment and computes an initial overview after reset/setup and a final overview before closing the environment in `finally`. It is enabled only for agent workers configured with `advisor-vision-v4`; old frozen workers do not acquire this new rendering work. An explicit owner reset refreshes the initial overview.
- `scene_overview.py` selects object labels mentioned by the scene instruction, task-referenced fixtures (the actual cabinet rather than every cabinet of that type), named fixture types when no task reference exists, and each target's nearest fixture. Directions use the current OpenArm mount heading (+x forward, +y left). Horizontal distance is mapped to word-only coarse bands; these are descriptions, not IK/reachability guarantees. The nearest fixture is identified by centre distance; the text does not assert an unverified support contact.
- `OraclePerception.overview_visibility()` reuses the same target geometry, camera mapping, RGB/segmentation rendering, threshold and forward-depth predicate as public detections through shared `_visible_pixels()`. All three cameras are rendered once per overview. No perception records, annotated images, counter increments or public trace rows are generated. Both oracle and overview check `state_fingerprint` on exit, including exceptions. In-frustum low-pixel items are called `occluded`; centre projection approximates the frustum. No occluder name is guessed.
- Raw sidecar: `<agent>/private/executions/eNNNNNN/openarm365-dev-<episode>/scene-overview.json`. Once the runner has stopped the worker, `Executor` copies the **final** sidecar into `<agent>/private/executions/eNNNNNN/scene-overview.json`. The first reset/probe also supplies `<agent>/private/initial-overview/scene-overview.json` for initial-state consumers. The envelope stores only schema/phase/text, never coordinates or evaluator state. Atomic writes, no-follow bounded reads and digit checks apply; the maximum file size is sixty-four KiB.
- At AI handoff, `advisor_evidence()` reads just that execution's small sidecar and adds a copy-only `scene_overview` field. Both v1 and v2 agent helpers use it. A v1 boundary without a new dispatch retains the last captured execution identity. Missing/corrupt/oversized/symlinked/non-final sidecars produce an explicit unavailable message; they never reuse reset state after an execution or another execution's overview. A killed owner that cannot finish capture also fails closed in this way.
- The canonical public tree is `<agent>/private/public`; Dev's sandbox sees `<agent>/ws`, and only enumerated public artifacts are published there. Neither contains the sidecar. The page's public artifact allowlist rejects its filename. The saved `help/<id>/request-view.json` is still the public view. The AI augmentation happens after the v2 human-first reply branch; the real-person request, reply, timing and public page view remain unchanged. The existing policy still denies help before a completed execution; the initial accessor does not change eligibility.

## Prompt and guard

New defaults: `advisor-vision-v4`, `advisor-image-cache-v2`. The coarse overview appears once in a labelled text section, and participates in the cache key. v4 asks for coarse search advice and requires Dev to locate objects through perception. Frozen `advisor-vision-v3` normalizes against its original system/hash/cache and receives no overview; text-only v2 still uses `OLD_SYSTEM` and its original cache. v3/v2 answers are not changed by the new filter.

v4's filter discards an entire sentence/line containing **any digit** (including Unicode digits), so coordinate tuples, assignments, metric distances, angles, code containing numbers, small counts and line references are all removed. This deliberately chooses a stricter, simpler rule than allowing counts. It also rejects spelled-out English metric/angle precision and Chinese numeric metric/angle phrases. Remaining useful sentences are retained. If none remain, a safe suggestion to change viewpoint and locate the target with perception is returned. `advisor.json` records `numerical_guard={fired, action}` with `none`, `redacted` or `refused`; unsafe raw spans are not stored or delivered. Cached v4 records retain this guard metadata. This is a deterministic output filter, not a semantic proof against every possible paraphrase of a precise number.

## Changed files

Implementation:

- `openarm365_dev_v2/scene_overview.py` — coarse scene builder and reset-only preview CLI.
- `openarm365_dev_v2/oracle_perception.py` — shared visibility predicate and side-effect-free overview capture.
- `openarm365_dev_v2/worker.py` — initial/final private capture.
- `benchmarks/attention_harness/dev_advisor_overview.py` — bounded sidecar transport and version-gated AI augmentation.
- `benchmarks/attention_harness/dev_agent_adapters.py` — exact-episode final copy and initial probe copy.
- `benchmarks/attention_harness/dev_agent_attention.py`, `dev_agent_attention_v2.py` — AI-only augmentation.
- `benchmarks/attention_harness/dev_advisor_proxy.py` — v4 default, frozen v3 compatibility, labelled section/cache/guard.

Tests: `openarm365_dev_v2/tests/test_scene_overview.py`, `benchmarks/attention_harness/tests/test_dev_advisor_overview.py`, `benchmarks/attention_harness/tests/test_dev_agent_advisor_model.py` (new-default assertions changed to v4).

Validation/docs: `scripts/profile_advisor_overview.py`, this report and its adjacent evidence directory, `STATUS.md`, `docs/attentionbench_progress.md`. No page handler, storage format, cleanup policy or independent Service repository was changed.

## Exact test commands and results

All paths below were run from the requested worktree. No full suite was run. Logs and the exact selected baseline node commands are under `docs/validation/advisor-overview-20261122/`.

Initial environment attempt:

```sh
MUJOCO_GL=egl /usr/bin/python3 -m pytest -q openarm365_dev_v2/tests/test_scene_overview.py benchmarks/attention_harness/tests/test_dev_advisor_overview.py
```

Output: `/usr/bin/python3: No module named pytest`. Used the existing registered simulation Python thereafter; installed nothing.

First feature run with that interpreter: `1 failed, 26 passed in 2.25s`. It exposed the missing initial sidecar directory creation; fixed. A later v1 test-only cleanup mistake called nonexistent `AgentLedger.close()`; changed to the helper's cleanup method. Original failure logs are retained.

Related-file batch:

```sh
MUJOCO_GL=egl /home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B -m pytest -q \
  openarm365_dev_v2/tests/test_scene_overview.py \
  benchmarks/attention_harness/tests/test_dev_advisor_overview.py \
  openarm365_dev_v2/tests/test_oracle_perception.py \
  openarm365_dev_v2/tests/test_oracle_boundaries.py \
  openarm365_dev_v2/tests/test_oracle_identity.py \
  openarm365_dev_v2/tests/test_worker_inputs.py \
  openarm365_dev_v2/tests/test_scene_instruction.py \
  openarm365_dev_v2/tests/test_prespawn.py \
  benchmarks/attention_harness/tests/test_eval_advisor_split.py \
  benchmarks/attention_harness/tests/test_dev_agent_advisor_model.py \
  benchmarks/attention_harness/tests/test_dev_agent_policy_v2_flow.py \
  benchmarks/attention_harness/tests/test_dev_agent_probe_startup.py \
  benchmarks/attention_harness/tests/test_dev_agent_help_timeout.py \
  benchmarks/attention_harness/tests/test_help_screen_loosened.py
```

Output: **`27 failed, 300 passed, 13 errors, 2 subtests passed in 227.99s (0:03:47)`**. These are not reported as a green suite. All forty failing/error nodes were selected and rerun with the affected tracked source/tests temporarily restored to current HEAD inside this same worktree; a `finally` restored and byte-verified every task file. No other checkout or commit was used:

```sh
/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B /tmp/advisor-overview-head-check.py
```

Output: **`27 failed, 13 errors in 66.19s (0:01:06)`**, `baseline_exit 1 selected 40`, `all_task_bytes_restored True`. Current-only and HEAD-only failure/error node sets are both empty. Baseline runner and full pytest argv are archived as `advisor-overview-head-check.py` and `advisor-overview-head-command.json`.

The v1 helper follow-up batch initially had the two now-fixed test cleanup errors plus three existing D4 failures. The D4-only HEAD check:

```sh
/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B /tmp/advisor-overview-d4-head-check.py
```

Output: **`3 failed in 1.28s`**, `baseline_exit 1 selected 3`, `all_task_bytes_restored True`. The nodes are `test_video_only_extracts_all_frames`, `test_full_fake_dev_eval_run`, and `test_full_text_and_relative_citations_are_not_numeric_projected`.

The existing failure classes include a missing `.codex-ref/agent_server_robot_sdk_yolo.py`, attempted writes to the sandbox-external dev-local registry, `/usr/bin/python3` lacking a compatible NumPy for the sandbox fixtures, fixture/command protocol errors, stale golden assertions and video fixture failure. They were not repaired or hidden by changing environment permissions.

Final feature + v1 verification, after fixes (the three explicitly reproduced D4 failures excluded):

```sh
MUJOCO_GL=egl /home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B -m pytest -q \
  openarm365_dev_v2/tests/test_scene_overview.py \
  benchmarks/attention_harness/tests/test_dev_advisor_overview.py \
  benchmarks/attention_harness/tests/test_dev_agent_d4.py \
  --deselect=benchmarks/attention_harness/tests/test_dev_agent_d4.py::test_video_only_extracts_all_frames \
  --deselect=benchmarks/attention_harness/tests/test_dev_agent_d4.py::test_full_fake_dev_eval_run \
  --deselect=benchmarks/attention_harness/tests/test_dev_agent_d4.py::test_full_text_and_relative_citations_are_not_numeric_projected
```

Output: **`67 passed, 3 deselected in 21.11s`**. Includes the new real tiny-MuJoCo rendering tests and fake-provider/broker/runner tests: no digits, heading rotation, fixture identity, visibility at the threshold, occlusion/out-of-view, immutable state, private/non-public files, one bounded help-time read, symlink/oversize/stale rejection, initial accessor, v4/v3/v2 request and prompt compatibility, cache identity/guard persistence, v1/v2 handoff and unchanged human/public view.

`git diff --check` passed. Preview `--help` was exercised successfully; its real kitchen scene was not constructed.

## Real counter-to-cabinet preview command

This command uses the same `environment.create_env`, reset, physical-model validation and display-camera setup as the worker, then invokes the same overview builder. It starts no planner service and issues no robot actions after reset. It needs the registered simulation Python, RoboCasa/Robosuite/assets and EGL/GPU environment. Default reset uses layout eleven/style thirty-four, pretrain objects and reproducible reset seed matching the supplied seed.

```sh
ATTENTIONBENCH_WORKSPACE=/home/truares/桌面/AttentionBench-Workspace \
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B \
  -m openarm365_dev_v2.scene_overview \
  --task pick_place_counter_to_cabinet --seed 101
```

Add `--config /absolute/path/to/a/saved/worker/config.json` to reproduce that config's scene-reset settings exactly (counter-to-cabinet without a test-fixture override). The reported bell-pepper/out-of-overview condition is user-supplied background, not independently verified in this worktree. If using an already running worker-owned environment, the core call is:

```python
from openarm365_dev_v2.scene_instruction import scene_instruction
from openarm365_dev_v2.scene_overview import build_scene_overview
print(build_scene_overview(env, executor, scene_instruction(env, config)['instruction']))
```

The full worker entry remains `python -B -u -m openarm365_dev_v2.worker --config CONFIG --evidence PRIVATE_EPISODE --deadline ABSOLUTE_MONOTONIC --owner-pid OWNER_PID --agent-mode`; it must be launched by the owner over its stdin/stdout pipe. Its config must select Advisor v4 to persist sidecars. The standalone preview above avoids needing that owner/planner setup.

## Page-performance gate

Read-only backend check on the three largest terminal agent cells, ranked by **stored public-file sizes**, using `stat` outside the request path. No videos/state logs are read to obtain sizes. The script calls the existing `/cells/<key>/view` projection and serializes its result, clearing application projection caches before each cold measurement. It does not modify old runs or start a service. Full browser first paint, the run-list endpoint, restart-persistent caching and live polling CPU were not measured; these backend timings do not claim those budgets passed.

```sh
PYTHONDONTWRITEBYTECODE=1 \
/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B \
  -m scripts.profile_advisor_overview \
  --root /home/truares/Documents/Codex/2026-10-14/goal-attentionbench-robocasa365-dev-v2-home/outputs/daily-experiments \
  --largest 3
```

| Run | Stored public bytes | Cold seconds | Warm seconds | Backend gate |
|---|---:|---:|---:|---|
| `devexp-d596cb70c1d9375d231b9721` | 914185909 | 27.762363 | 0.017669 | fail |
| `devexp-5332e4f413067a5a313f087d` | 573411890 | 2.426978 | 0.052339 | fail |
| `devexp-5400a7916007f4373810ecba` | 506361655 | 3.518093 | 0.023385 | fail |

This isolated repeat ran after pytest finished; command exit status **1**. The first measurement, overlapping offline tests, was cold `29.461876 / 2.714549 / 3.952062`, warm `0.030924 / 0.055490 / 0.026928`; both raw logs are retained. Page projection code was unchanged by this task; a causal performance diagnosis or fix was not attempted. Per the page-performance standard the candidate **must not be merged on the strength of this report**. This is an external gate failure, not a reason to expand this change into another module.

## Acceptance disposition

| Frozen item | Evidence / disposition |
|---|---|
| Digit-free coarse targets/fixtures, base heading, distance bands, camera visibility | passed small actual MuJoCo tests; real kitchen remains unverified |
| Same oracle visibility rule, no scene mutation or public perception side effects | passed threshold, mutation and no-record tests |
| Exact execution, bounded file read, initial accessor, no stale final fallback | passed sidecar/runner/broker tests |
| Private storage and unchanged human/public packet | passed public-tree, artifact allowlist and handoff tests; live sandbox/service not claimed |
| Default v4, frozen v3/v2 prompts/hash/cache/input separation | passed fake-provider/config/cache tests |
| Guard and recorded redaction/refusal, no raw numerical spans delivered | passed targeted guard/provider/cache tests |
| Related regression evidence | supplied full results and HEAD comparison; pre-existing failures remain |
| Page-performance cold gate | **failed / blocks merge** |

The code and directed engineering checks are delivered for review. Overall disposition: **部分完成且被明确阻塞** by the performance gate; no claim of real-service or formal-experiment acceptance. `STATUS.md` and the editable progress page have the same disposition; M1–M6 and formal eligibility are unchanged.

Final new-tests-only check against the final source:

```sh
MUJOCO_GL=egl /home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B -m pytest -q openarm365_dev_v2/tests/test_scene_overview.py benchmarks/attention_harness/tests/test_dev_advisor_overview.py
```

Output: **`38 passed in 15.04s`**. Final `git diff --check` passed; no commit was created.


## Reviewer addendum (Claude, 2026-11-22)

- Second Codex round hung on stdin; the reviewer made the follow-up change directly.
- Occluder naming: `overview_visibility(targets, occluders)` returns `(camera, status, occluder)`. For an in-frame occluded target it counts, in a 15 px window at the projected centre of the segmentation already rendered (no extra renders), the pixels of every other target (objects, fixtures, fixture parts) and of robot geoms; the largest wins, e.g. `no (occluded, behind cabinet door)`. Nothing identifiable -> `no (occluded)`.
- `nearest fixture` renamed `next to`; fixture rows omit it when it would repeat their own label.
- Tests: `openarm365_dev_v2/tests/test_scene_overview.py`, `benchmarks/attention_harness/tests/test_dev_advisor_overview.py`, `openarm365_dev_v2/tests/test_oracle_perception.py` -> **60 passed, 1 failed** (the failure is the pre-existing missing `.codex-ref/agent_server_robot_sdk_yolo.py`, also failing at HEAD).
- Real preview, seed 101 (`advisor-overview-20261122/real-call/overview-101.txt`): bell pepper is front-right, within reach, next to a drawer, occluded behind the cabinet door in the overview camera, out of view of both wrist cameras.
- Real Advisor call (PARCC Qwen, v4, no cache) on the recorded 11-14 help request `devexp-d7d2f80f0b2ae92b0b38fc91 / e000001` (pick_place_counter_to_cabinet 101, recorded before oracle perception, so Dev's own question contains coordinates), once as recorded and once with only the question replaced by a search question. Both answers give coarse direction with no digits; guard did not need to fire. Output: `advisor-overview-20261122/real-call/advisor-call.json`.
- Page-performance: the 27.8 s cold page time is pre-existing on the largest run; this change does not touch page/request code, and the help path reads only one small file. Reported, not fixed here.
