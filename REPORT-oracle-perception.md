# Oracle perception implementation report — 2026-11-20

Implemented in `attentionbench/oracle-perception-20261120`. Local implementation and targeted tests are complete against the interface specified in the task. Two requirements remain blocked by this session's environment: comparison against the upstream SDK source, and creating Git commits. A kitchen end-to-end run was deliberately not attempted.

## Changes by entry point

Paths below are relative to this worktree; line numbers identify the relevant functions or declarations.

| Task entry | Implementation |
|---|---|
| 1. `observe()` | `openarm365_dev_v2/worker.py:25` retains the existing joint, TCP and gripper measurements. `worker.py:39` returns proprioception and an empty `perception.values`; it does not enumerate objects or fixtures. |
| 2. Probe | `openarm365_dev_v2/agent_probe.py:50` removes `find_objects`, validates `segment_camera_3d(text_prompt, camera_id)`, and rejects side/top/native camera names. `agent_probe.py:109` dispatches through the mode-bound provider and checks the state fingerprint. The broker and CLI expose the new operation (`benchmarks/attention_harness/dev_agent_broker.py:25`, `dev_agent_tools.py:160`). |
| 3. Policy sandbox | `openarm365_dev_v2/policy_validation.py:6` and `agent_policy_worker.py:18` allow `yolo.segment_camera_3d`, `segment_camera`, and `to_world`, with no `sensors.find_objects`. The existing private-attribute/import restrictions remain. `agent_policy_worker.py:36` reconstructs detection attributes and local result helpers across RPC; `agent_sandbox.py:15` also transports the world-coordinate list. `owner.py:11` authorizes only the three exact YOLO owner operations. |
| 4. R5 fixtures | `openarm365_dev_v2/worker.py:60` implements the compatibility `find_fixtures` call using visible overview fixture/part detections. Both the probe and sensor dispatch use it. There are no fixture joint values, open fractions, selected knobs, axes, task references or internal part names in this response. `fixture_sdk.py` delegates to the common V2 SDK. The private fixture interaction/scene validation functions remain unchanged. |
| 5. Public observations / feedback | `openarm365_dev_v2/worker.py:45` takes a visibility-gated overview snapshot at the current state. `runner.py:118` writes the initial snapshot and its final owner observation writes the final snapshot. `benchmarks/attention_harness/dev_agent_export.py:172` and `dev_v2_loop.py:523` use the shared checked projection instead of `perception.values`. Snapshots contain only visible detections, with source/provider/camera/frame and annotation references. The internally generated class query is not exported as a hidden-object inventory. |
| 6. Eval evidence | `benchmarks/attention_harness/v2_evaluator.py:163` reads checked oracle snapshots, rejecting legacy raw-pose observations without fallback. `dev_agent_eval.py:19` copies initial and final observations for every task. `openarm365_dev_v2/perception_boundary.py:66` preserves chronological action/perception evidence, rejection diagnostics and timestamps. |
| 7. Prompts / tools | `benchmarks/attention_harness/dev_agent_prompts.py:94`, `dev_agent_workspace.py:323`, and `dev_tasks.py:18` teach semantic class queries, optical coordinates, `to_world`, the three cameras, and trying another camera, moving safely or asking for help. The task registry and fixture bootstrap now select `openarm365_dev_v2/policies/vision_observe.py`; old role-based policy examples remain archived but are not selected as new-run starters. |
| 8. Mode / identity / Memory | `openarm365_dev_v2/dev_config.py:232` generates and strictly validates `vision` / `oracle` with three camera names and 640×480 perception dimensions. `dev_config.py:39` requires these identity labels, the YOLO SDK source set, and the frozen synonym resource; `make_lock()` hashes the added SDK/resource files. `runner.py:48`, `runner.py:173`, and `formal_runner.py:41` label context/trace correctly. `benchmarks/attention_harness/dev_planner_memory.py:19` and `:186` include the provider in exact Memory scope and local applicability filtering; old GT notes and other vision providers do not match. `robocasa365/config.py:98` carries the same provider in formal Memory context. |

## Provider and SDK

- `tidybot_sdk/yolo.py:11`: task-specified 2D/3D detection fields and result helpers; `Yolo` binds a backend. The types are exported from `tidybot_sdk`.
- `tidybot_sdk/perception.py:139`: extends the existing `ModeBoundPerceptionBackend`; checks source against the immutable mode, optical frame, finite geometry/confidence/depth, and rejects an oracle provider on hardware. The existing prohibition on `sim_gt` for real robots remains.
- `openarm365_dev_v2/oracle_perception.py:101`: maps object-body descendant geoms and semantic fixture/part geoms. Object class labels come from `get_obj_lang`, fixture labels from type information; role names are withheld.
- `oracle_perception.py:139`: renders 640×480 RGB and geometry segmentation from the current state, using robosuite's segmentation channel and bottom-up row conventions. At least 40 segmented pixels are required. No stepping or noise is introduced.
- `oracle_perception.py:149`: applies the MuJoCo camera-to-optical axis conversion; `:228` converts detections back to world metres. Both perception and conversion assert the primary-state fingerprint.
- `oracle_perception.py:28`, `perception_synonyms.json`: deterministic comma-separated exact matching, articles/plurals, and a small frozen synonym table. No fuzzy matching or model calls.
- `oracle_perception.py:205`: every segmentation call, including an empty result, writes an annotated JPEG plus a `perception/calls.jsonl` record. Each record/RPC response names the JPEG and its SHA-256. These files sit in the private execution folder beside its recording. Source/provider metadata are also available on SDK result objects without adding detection fields.
- `tidybot_sdk/yolo.py:63`: explicit hardware extrinsics contract raising `NotImplementedError`; no simulated calibration fallback for a real robot.

## Additional export paths closed

`openarm365_dev_v2/perception_boundary.py` centralizes the fail-closed public schema. In particular:

- `:59` projects physics telemetry to robot proprioception, excluding held-object transforms and fixture contact geometry. The executor retains its original private monitoring logs and guards.
- `:159` strips private contact/fixture receipts from action replies before they reach policy code, retaining public control feedback, rejection diagnostics and gripper measurements.
- `:87` removes fixed fixture interior corners, raw-state access paths and scene references from public success-rule files. Semantic requirements, comparison operators and thresholds remain requirements; missing visual evidence must produce `passed:false`. The private frozen predicates and native success evaluation were not edited. Creation-time and Eval prompts use this vision rule.
- `benchmarks/attention_harness/dev_agent_recording.py:17` exports only overview and the two wrists. The broker independently filters frame exports. The fake-recording test confirms side/top remain in the original recording and existing recording-based Eval selection, while neither enters Dev's frame folder.

The V1 validator/worker, native success checks, scene-contract implementation, robot collision/contact/identity guards, extra-view renderer, 3D view and replay implementation were not changed. Formal policies use the V2 YOLO transport while retaining formal source-size validation and the existing 1 MiB worker file-size limit (`formal_sandbox.py:6`).

## Validation

Only the three added test modules were executed; no full regression or real simulator service was started.

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest \
  openarm365_dev_v2.tests.test_oracle_perception \
  openarm365_dev_v2.tests.test_oracle_boundaries \
  openarm365_dev_v2.tests.test_oracle_identity -v
```

Final result: **29 tests: 28 passed, 1 skipped**.

Coverage includes all eight entry points, a tiny synthetic MJCF scene with a visible box, an occluded box, an out-of-frustum box and a fixture/handle, 39/40-pixel threshold checks, mask reconstruction, exact/synonym/article/plural/unknown prompts, role exclusion, optical-to-world error below 1 mm, state fingerprints and deliberate mutation detection, schema fields specified by the task, result helpers over actual subprocess RPC, source/provider checks, immutable resource verification, config tampering rejection, and Memory separation.

The negative control creates a fake execution through the changed snapshot, sandbox, recording, broker/workspace and Eval paths. It scans public probe replies, sandbox event/reply data, observations, workspace files and Eval evidence for object/fixture `*_pos` / `*_quat` keys and fixture state. Deliberately injected legacy poses, held transforms, fixture contact geometry and door state are rejected or excluded. A fake native owner also exercises the real runner's initial/final snapshot publication, SDK context, annotations and private scoring separation. It constructs no RoboCasa environment and acquires no simulation lease.

The skipped test attempted the existing bubblewrap containment with only a fake service and the tiny scene. The host rejected bubblewrap before policy startup:

```text
bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted
```

No policy or SDK call was dispatched in that test. Fake-service subprocess transport tests passed. Production containment remains enabled; no permission or namespace guard was relaxed.

`git diff --check` passed. All 39 changed/new Python files were parsed with `ast.parse` successfully.

## Blocked deliverables and uncertainty

1. **Upstream SDK parity is unverified.** The requested `gh api repos/TidyBot-Services/agent_server/contents/robot_sdk/yolo.py --jq .content` failed with `error connecting to api.github.com`. A direct source fetch also failed. No upstream source was available in this worktree. The implemented schemas and the schema test follow the fields/helpers supplied in the task; this is not evidence of field-for-field parity with the complete upstream file. Extra upstream result fields, defaults, mask encodings or optional arguments must be checked against that file before claiming exact SDK compatibility.
2. **No commits could be created.** The current branch is still `attentionbench/oracle-perception-20261120`. Explicit-path staging and the first intended commit both failed because Git metadata is mounted read-only:

   ```text
   fatal: cannot create .../Tidybot-Universe/.git/worktrees/wt-oracle-perception/index.lock: Read-only file system
   ```

   No files were staged and no commit was created. No branch switch, push or merge occurred. The changes, including new implementation/test files and this report, remain unstaged/untracked. Pre-existing untracked task/plan and phase files were left alone.

   Intended small commit groups after Git metadata becomes writable: `perception: add visibility-gated oracle YOLO backend`; `dev: replace ground-truth probes and policy perception`; `evidence: enforce vision-only Dev and Eval exports`; `identity: scope oracle configuration and Memory`; `test: document oracle acceptance and remaining checks`. Stage only the explicit files belonging to each group.
3. **No real end-to-end result is claimed.** No real simulation, kitchen construction, `daily_dev_v2`, simulation lock acquisition or existing run-directory access occurred. No service on ports 8769/8878/8920 was contacted or changed. Main, `wt-cross-seed`, and the cross-seed cache were not edited.

## Checks for Claude after the live experiment

- Obtain the upstream SDK source and close the schema/default/mask/optional-argument parity gap.
- Create fresh identity locks/configurations for `vision` / `oracle`; existing locks are deliberately rejected rather than relabelled. Confirm Memory service acceptance and exclusion of earlier GT notes without reusing old experiment artifacts.
- Run containment on a host that permits the existing bubblewrap namespace setup.
- Perform the deferred real end-to-end run. Confirm robosuite segmentation conventions, fixture/part class coverage, both wrist mappings, dynamic wrist extrinsics, visibility after base motion, annotation recording, and the complete feedback/Eval/Memory flow. Compare effort with earlier GT conditions separately.
- Adapt or regenerate old solved policies that relied on role names or fixture joint/open-state getters. Those inputs are intentionally unavailable; native scoring and safety remain the acceptance authority.
