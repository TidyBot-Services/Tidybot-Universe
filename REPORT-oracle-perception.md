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

## Round 2

Round 2 closes the bootstrap and SDK-parity gaps described above. The supplied reference is now available locally; the Round 1 statements about unavailable upstream source are historical. No commit was attempted in this round. The source changes remain for Claude to review and commit.

### Regression clusters: causes and fixes

| Cluster | Cause | Fix |
|---|---|---|
| Bootstrap / fixture creation / formal-policy validation | The V1 validator rejected `from robot_sdk import yolo`; non-fixture demo freezing also omitted the execution config. | `openarm365_dev/policy_validation.py` selects the exact YOLO operation surface only for `vision` plus provider `oracle`, removes `sensors.find_objects` for that surface, and checks imports against the selected surface. Legacy configs retain their existing surface. `dev_experiment.py` passes each demo its task record and config; Dev `DemoProvider.freeze` uses the V2 validator. No arbitrary imports, aliases, private attributes, forbidden calls, source-size limits, or runtime operation checks were opened. |
| `ask_help` missing `requested`, missing workspace frames, unregistered executions | Old fake executors supplied missing/empty/GT observations. The strict projection rejected them before execution evidence could be registered, leaving help ineligible. | Shared offline fixtures now supply valid empty `vision`/`oracle` overview snapshots. The help state machine and its eligibility rules were not changed. |
| Actual executor-error registration | A launch/motion exception legitimately has no snapshots, but both the broker projection and its summary indexed them unconditionally. | `dev_agent_broker.py` permits absent snapshots only for `execution_error`; summary inputs use explicit absence. Ordinary execution results still require snapshots, and any supplied snapshot must pass the strict projection. Runtime-error evidence and accounting now register before help. No poses or substitute detections are fabricated. |
| Formal runner tests | Their SDK builder mock did not accept the new `config` keyword; fake owner observations and Memory assertions still used the GT contract. | Updated the controlled mocks and assertions. Formal entry locks, request/config digests, source limits, frozen SDK/deadline budgets, cleanup, safety evidence and native success checks remain in force. |
| Perception protocol check | V2's manifest still hashed the pre-extension SDK and described role-based `find_objects` / primary `sim_gt`. | Updated the V2 contract to the visibility-gated vision/oracle API and distinct oracle/deployment score namespaces. Its manifest verifies exact current hashes for the protocol, mode-bound backend, SDK types and oracle implementation. The V1 freeze file/digest and historical smoke evidence remain unchanged; `formal_score_ready` remains false. |
| Interrupted-Eval unit test | It materialized a real configured dev-local snapshot outside the worktree instead of using an offline fixture. | Bound this test to the existing synthetic `offline_dev_identity` fixture, keeping the interrupted-claim and reservation assertions unchanged. |

### Real-SDK parity

Reference: `.codex-ref/agent_server_robot_sdk_yolo.py`, SHA-256 `f9a99924ea8993538c263514509ba6c161465a75075bef9e2f6d7ec217867fc0`.

`test_reference_sdk_parity_by_ast_without_importing_network_code` parses that reference and executes only its four dataclass definitions. It compares ordered fields, dataclass defaults/factories, constructor parameters/defaults, method/property names and helper signatures. It extracts only the signatures of the two reference camera methods, discards their bodies, and compares parameter order/kinds/defaults against both `Yolo` and `OraclePerception`. It does not import or instantiate the remote service implementation, fetch source, or make network calls. This test requires the supplied local reference file.

| Surface | Round 2 contract / verification |
|---|---|
| `Detection` | Exact ordered fields: `class_name, confidence, bbox, area, has_mask, mask, mask_shape`; exact defaults. |
| `Detection3D` | Exact ordered fields: `class_name, confidence, bbox, position_3d, depth_meters, pixel_center, area, has_mask, mask`; exact defaults. Independent dataclass, as upstream. |
| `SegmentationResult` | Exact fields: `detections, image_shape, inference_time, classes, total_masks`; reference helpers `get_by_class`, `class_names`, `get_masks`, `get_mask_for`, `get_combined_mask`. |
| `SegmentationResult3D` | Exact fields: `detections, image_shape, inference_time, intrinsics, total_masks`; the same applicable helpers plus `get_closest`. Closest selection skips NaN depth, matching upstream. |
| `segment_camera` | `(text_prompt, camera_id=None, confidence=0.3, save_visualization=True, mask_format="none")`. |
| `segment_camera_3d` | `(text_prompt, camera_id=None, confidence=0.3, save_visualization=True, depth_region_size=5, mask_format="npz")`. |
| Masks | Only `npz`, `raw`, `none`; polygon/RLE removed and rejected. Both nonempty formats return decoded `(480, 640)` NumPy float32 arrays, just as the real SDK does after decoding. Mask helpers return arrays; the combined binary mask is uint8. |
| Mask transport | Compact base64 NPZ is an internal JSON transport, not a new policy mask format. The worker reconstructs NumPy float32 arrays with pickle disabled and carries all result metadata. Only the trusted NumPy package and its wheel libraries are added as read-only mounts; existing namespace/network isolation, CPU/address-space/output limits and SDK metering remain enabled. |
| Intrinsics | Oracle emits the six keys requested by the Round 2 task: `fx, fy, cx, cy, width, height`; `fx = fy = 480 / (2*tan(fovy/2))`, `cx=320`, `cy=240`. Synthetic-camera tests verify the values and centre projection. The reference passes through the hardware server's intrinsics and its depth helper consumes `ppx`/`ppy`; the oracle's `cx`/`cy` names follow the explicit task contract. |
| Geometry | Oracle keeps the visibility-supported body/part centre in optical metres. `pixel_center` is its integer camera projection, `depth_meters` is optical z, and `area` is the segmented pixel count. The real SDK estimates position from depth, using mask weighting when available and bbox-centre sampling as fallback. This is the intentional oracle difference. |
| Additions / audit behavior | `to_world` remains an addition; hardware extrinsics still raise the documented unimplemented contract. `to_dict` and call-envelope provenance/annotation fields are transport additions, not dataclass fields. `depth_region_size` is accepted but not used to estimate an oracle centre. `save_visualization` is accepted and recorded; the mandatory per-call audit JPEG is retained even when false, per the original task's evidence requirement. |

`perception_boundary.py` now checks the extended detection/result schema, finite intrinsics, dimensions, mask counts and minimum visible area. Public evidence strips mask arrays and resets `has_mask`/`total_masks` consistently, preserving geometry and other metadata. Public 2D `classes` contains visible semantic classes rather than an unmatched query inventory. Live SDK replies retain masks and the reference helpers. Overview snapshots explicitly request `mask_format="none"` to avoid generating unused masks.

### Tests changed, test by test

| File / test or fixture | Change and reason |
|---|---|
| `test_oracle_perception.py::test_pixel_threshold_and_mask_come_from_segmentation` | Replaced removed RLE reconstruction with exact raw float32 array equality; asserts the 40-pixel area and mask availability. The 39-pixel rejection remains. |
| `test_oracle_perception.py::test_2d_and_3d_field_contract_and_helpers` | Replaced the incomplete Round 1 field expectation with full result metadata, 2D defaults, mask presence/counts and shared bbox/area checks. Exact field/default parity is now independently checked against the reference. |
| `test_oracle_perception.py::test_reference_sdk_parity_by_ast_without_importing_network_code` (new) | Independent local-reference structure/signature/default checks described above. |
| `test_oracle_perception.py::test_intrinsics_projection_mask_formats_and_helpers` (new) | Checks fovy-derived intrinsics, projected centre, area, all three mask formats on both APIs, float32/uint8 helper behavior, removed-format rejection and NaN-depth filtering. |
| `test_oracle_boundaries.py::test_entry3_sandbox_sdk_helpers_and_world_vector_survive_rpc` | Extended its real subprocess policy to inspect 2D/3D metadata, float32 masks and uint8 combined masks after RPC; still exactly four metered calls and the same world-vector/forbidden-surface checks. The shared policy also exercises these helpers in the fake runner and negative-control paths. |
| `test_oracle_boundaries.py::test_entry6_eval_rejects_legacy_ground_truth_without_fallback` | Replaced substring `99` with the exact injected coordinate-vector sentinel `[99, 98, 97]`: valid projected pixel centres and digests can contain the digits `99`. Legacy-schema rejection and the recursive forbidden-key scan remain. |
| `test_oracle_identity.py::test_bootstrap_validator_gates_exact_vision_surface` (new) | Checks V1/bootstrap acceptance only with the vision/oracle config, pure mask helpers, and rejection of other configs, extra SDK operations, GT sensor access, submodule imports and aliases. |
| `test_perception_protocol_v2.py::test_v2_tracks_are_disjoint_and_v1_freeze_is_referenced` | Expects vision/oracle, YOLO, supported mask formats and no current sim_gt targets. Still verifies track separation, immutable selection, no fallback, the unchanged V1 digest and every current V2 source hash. The historical partial-GT-smoke test is unchanged. |
| `openarm365_dev_v2/tests/test_formal_runner.py::fake_native` | Fake owner now supplies a proper vision snapshot; SDK builder mock accepts `config`. This restores all formal budget, lock, context and cleanup tests without changing their acceptance criteria. |
| `test_formal_runner.py::test_runner_hands_the_public_attention_input_to_the_policy` | Expects `vision` and provider `oracle` alongside the unchanged public Attention/demo checks. |
| `test_formal_runner.py::test_memory_scope_is_bound_to_the_openarm365_robot_and_controller` | Expects vision/oracle Memory identity; same robot/controller/suite/task and Dev/formal scope equality checks remain. |
| `test_v2_evaluator.py::evidence_dir` and `test_evidence_explicit_whitelist_no_private_reads` | Fake initial/final observations now use the vision schema; the whitelist test explicitly asserts both survive projection. Private-file read traps and contamination checks remain. |
| `test_v2_evaluator.py::test_interrupted_eval_claim_requires_review` | Uses the existing offline identity/deployment fixtures, keeping all interrupted-job and no-artifact assertions. |
| `test_dev_agent_d5.py::Executor` | Supplies proper initial/final vision observations; no test-body assertions changed. This fixture is also used by the requested workspace regression module. |
| `test_dev_agent_d7.py::fixture` / `Executor` | Uses vision/oracle Memory context and initial/final snapshots in both its private fake episode and returned execution value. The episode remains separate from writable workspace copies. |
| `test_dev_agent_d7.py::test_export_projection_import_and_validation_gate` (all four cases) | Expects the new checked vision observation/feedback projection instead of `perception.values`-derived `objects`. Accounting, immutable replay, public-history and Memory import gates remain. |
| `test_dev_agent_d7.py::test_uniform_probe_and_motion_shapes` | Removes the fabricated `cup_pos` probe payload; keeps the proprioceptive SDK shape and unchanged V1 owner-source comparison. |
| `test_dev_agent_policy_v2_flow.py::Executor` | Adds valid initial/final vision snapshots. Its policy/help/crash-recovery tests and all eight supplied baseline-failure test bodies are unchanged. |
| `openarm365_dev_v2/tests/fakes.py::vision_observation` (new helper) | Central empty overview snapshot with complete metadata, without hidden scene values; reused by the above controlled tests. |

The generic legacy `test_perception_v2.py` mode-bound backend tests were retained: they protect the existing SDK's mode/source and hardware-GT prohibitions. They do not enable a GT entry point in the vision/oracle Dev or formal path.

### Final validation

Key implementation locations: `openarm365_dev/policy_validation.py:15`, `benchmarks/attention_harness/dev_help.py:52`, `dev_experiment.py:275`, `dev_agent_broker.py:444`, `tidybot_sdk/yolo.py:29` and `:259`, `openarm365_dev_v2/oracle_perception.py:159` and `:236`, `agent_policy_worker.py:47`, `agent_sandbox.py:15`, `perception_boundary.py:22`, and `worker.py:45`.

(a) The three oracle modules, with final source:

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider \
  openarm365_dev_v2/tests/test_oracle_perception.py \
  openarm365_dev_v2/tests/test_oracle_boundaries.py \
  openarm365_dev_v2/tests/test_oracle_identity.py
```

**31 passed, 1 skipped in 2.03 s** (32 collected). The only skip is the existing real-bubblewrap test: this host refuses its network-namespace setup with `NETLINK_ROUTE socket: Operation not permitted`. The ordinary subprocess RPC test does exercise the complete new mask/metadata/helpers path, using only the tiny synthetic MJCF scene and a fake owner. Production containment was not disabled.

(b) The exact requested regression set, with final source:

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider \
  $(cat .codex-ref/test_files.txt) \
  benchmarks/attention_harness/tests/test_dev_agent_policy_v2_flow.py
```

**223 passed, 8 failed in 146.06 s** (231 collected). The eight failure node IDs were compared as a set against `.codex-ref/main_baseline_failures.txt`: exact match, **zero new failures and zero missing baseline failures**. No baseline test was skipped, marked xfail, or weakened. The remaining failures are:

- `test_v1_public_bytes_and_legacy_decide_golden` for `autonomous`, `demo_first`, `reactive_help`, `retry_k_then_ask`, `budget_matched_random_escalation`, `trace_aware_hint_only`, and `full_trace_aware_attention_planner` (seven existing golden mismatches).
- `test_memory_query_failure_clears_previous_grant` (the existing missing private Memory generation directory).

Final logs are `/tmp/oracle-round2-oracle.log` and `/tmp/oracle-round2-final-regression.log`.

Additional focused coverage for the changed demo provider and export/probe fixtures:

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider \
  benchmarks/attention_harness/tests/test_dev_agent_d7.py::test_export_projection_import_and_validation_gate \
  benchmarks/attention_harness/tests/test_dev_agent_d7.py::test_uniform_probe_and_motion_shapes \
  openarm365_dev_v2/tests/test_help.py
```

**25 passed in 1.10 s**. The repaired executor-error and D7 formal/practice-export cases were also checked independently: **2 passed**; both pass in the complete regression result above. `git diff --check` passed; all **21 changed Python files** parsed with `ast.parse`; all **four V2 protocol source digests** match their manifest.

### Remaining verification and hard-rule compliance

No real simulation, RoboCasa kitchen, `daily_dev_v2`, simulation lease or `sim.lock` was started/acquired. Tests used synthetic data and temporary test directories only; no existing experiment/run directory was accessed. Main, `wt-cross-seed`, the cross-seed cache, and services on ports 8769/8878/8920 were untouched. No staging, commit attempt, branch switch, merge or push occurred. Pre-existing untracked phase/task/reference files were left unchanged.

The local SDK structure/default/mask parity gap is resolved. The remaining deferred checks are actual bubblewrap execution on a host permitting its namespaces, and Claude's later real end-to-end run after the live experiment: real kitchen segmentation/fixture coverage, wrist-camera mapping/extrinsics under motion, and the complete recording/Dev/Eval/Memory lifecycle. No real-task success is claimed here.

## Round 3

### Collision-only fixture parts

`openarm365_dev_v2/oracle_perception.py:114` now marks each target with its segmentation source. Objects and whole fixtures retain exactly their previous geom inventories and use the original visual segmentation. For fixture parts (button, knob, handle, door, spout), named group-1 geoms take precedence; if a part has none, its named geoms from any group are used instead.

`oracle_perception.py:175` renders one additional segmentation for matching collision-only parts, from the same camera and current state, with group 0 enabled in the offscreen context's `vopt.geomgroup`. Other group options are preserved, so all rendered geometry participates in occlusion. The entire saved geomgroup array is restored in `finally`, including on render failure. The existing scene-state fingerprint still surrounds the full operation. Only fallback parts obtain visibility, area, bbox and mask from this second pass; their threshold remains **at least 40 pixels**. RGB and the annotated JPEG continue to use the original visual render.

Geom names containing `start` or `stop` button tokens produce `microwave start button` and `microwave stop button`. The deterministic frozen matching logic at `oracle_perception.py:46` adds a directional rule: `<fixture> button` matches qualified `<fixture> <x> button` classes. Specific start/stop prompts remain distinct; articles, plurals and comma-separated prompts retain their existing normalization. No fuzzy matching or model call was added.

The private target records now carry the segmentation-source flag. `openarm365_dev_v2/worker.py:45` and `:60` read their label attribute when building snapshot and fixture queries; public schemas and visibility projection are unchanged. The V2 contract manifest pins the new oracle source SHA-256; all other pinned hashes, the V1 freeze and safety/identity checks remain unchanged.

### Synthetic tests

`openarm365_dev_v2/tests/test_oracle_perception.py:307` adds six tests using only a tiny synthetic MJCF scene: a fixture with a semantically unnamed group-1 visual mesh, named group-0 start/stop buttons, a visual/collision door pair, a collision-only object, and box occluders. The adapter now exposes the same offscreen `vopt` used by robosuite and passes it to MuJoCo's renderer.

- The visible start button's exact area, bbox and float32 mask come from the second segmentation. The whole-fixture mask still equals the original visual segmentation, the collision-only object stays undetected, the door uses only its group-1 geom, and the recorded RGB equals the visual RGB.
- Either a group-0 or group-1 occluder hides the stop button in the second segmentation.
- Generic button prompts match both start and stop class names, with exact specific-button matching and rejection of unrelated/partial prompts. Both 2D and 3D entry points are exercised.
- Exactly 40 second-pass pixels pass; 39 fail.
- The full geomgroup array is restored after successful calls and a deliberately failed second render.
- A mutation during the second render still triggers `perception_mutated_scene`.

The existing fixture test only changes its private target-label iteration for the extended target record; its visibility assertions are unchanged. No baseline regression assertion was edited.

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider \
  openarm365_dev_v2/tests/test_oracle_perception.py \
  openarm365_dev_v2/tests/test_oracle_boundaries.py \
  openarm365_dev_v2/tests/test_oracle_identity.py
```

**37 passed, 1 skipped in 3.54 s** (38 collected). The skip is the existing bubblewrap test for the host's `NETLINK_ROUTE` permission restriction. Log: `/tmp/oracle-round3-oracle.log`.

### Regression and final checks

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider \
  $(cat .codex-ref/test_files.txt) \
  benchmarks/attention_harness/tests/test_dev_agent_policy_v2_flow.py
```

**223 passed, 8 failed in 143.82 s** (231 collected). Failure node IDs were compared as a set with `.codex-ref/main_baseline_failures.txt`: **exact match; zero new failures, zero missing baseline failures**. These remain the seven `test_v1_public_bytes_and_legacy_decide_golden` variants and `test_memory_query_failure_clears_previous_grant`. No baseline test was weakened, skipped or marked xfail. Log: `/tmp/oracle-round3-regression.log`.

`git diff --check` passed. All **three changed Python files** passed `ast.parse`, and all **four V2 manifest source hashes** match their files. The worktree remains on `attentionbench/oracle-perception-20261120`.

No real simulation, RoboCasa kitchen, `daily_dev_v2`, simulation lease or `sim.lock` was started or acquired. Rendering used only tiny synthetic MJCF unit-test scenes; other tests used offline fixtures and temporary test directories. No existing run directory was accessed, including the optional reference `scene.xml`. Main, `wt-cross-seed`, the cross-seed cache, and ports 8769/8878/8920 were untouched. No staging, commit attempt, branch switch, merge or push occurred. Pre-existing untracked files were left alone. Real-kitchen validation remains for Claude; no live-task success is claimed.
