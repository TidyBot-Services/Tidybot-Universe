# Franka365 (job 1)

`tasks.py` loads the installed RoboCasa `TARGET_TASKS` (18 atomic seen, 16
composite seen, 16 composite unseen), validates every exported/registered env
class, and gets horizons from `get_task_horizon`. `TASKS` contains immutable
`Task(id, env_name, group, horizon)` records, with ID/env/group lookup tables.
Import fails loudly on missing classes, duplicates, invalid horizons, or counts.

`sample_scenes(env_name, n, base_seed=7)` creates one official PandaOmron
pretrain environment and resets it n times. It keeps **every** scene, without
screening. Records contain zero-based index, task, seed, layout/style, full
`ep_meta`, instruction, model XML, and flattened initial state. Legacy RNG state
is scoped/restored and redundant mesh MIME attributes/XML ordering normalized
for deterministic records. Sampling is synchronous; use separate processes for
concurrent sampling. `attempt_scenes(records)` selects indices 0, 1, 2.
`rebuild_scene(record)` uses upstream dataset `reset_to` (metadata + XML + state);
the caller owns `env.close()`. Camera observations are disabled during sampling.

```python
from benchmarks.attention_harness.franka365.scenes import sample_scenes, attempt_scenes, rebuild_scene
records = attempt_scenes(sample_scenes("OpenCabinet", 3))
env = rebuild_scene(records[0])
try:
    pass  # scene is restored; these helpers do not execute policy actions
finally:
    env.close()
```

`assets/franka_omron.yml` under `curobo_v2/service/curobo_service/` uses the
stock cuRobo `franka_panda.urdf` chain, vendored referenced meshes, and unchanged
Tidyverse sphere data/collision tuning. Its root is `panda_link0`; only
`panda_joint1..7` are planned, with both finger joints locked at 0.04. All arm
limits match robosuite, including joint 6 lower = -0.0175. The stock chain is
corrected to robosuite's 0.1065 m wrist-to-hand offset, exact rounded
`right_hand` quaternion, 0.0524 m finger origins, and a tool 0.097 m from the
hand with the gripper's additional -90 degree rotation. All asset paths are
relative; the Tidyverse absolute `exact_geometry` block is omitted.

`names.py` supplies joint/body/site bindings, the right-finger sign conversion,
base joint names, yaw pivot (-0.21 m along base x), and **measured**
`arm_mount_pose(sim)`. In this installed robosuite, `add_mobile_base` relocates
`robot0_link0` under `manipulator_mount`: **`robot0_base` is a container, not
panda_link0**. FK therefore measures relative to `robot0_link0` and also prints
its pose relative to `robot0_base`. The seed-7 verification measured a mount
translation of approximately (0, 0, 0.700000022) m in `mobilebase0_base`, with
identity rotation. This measurement is not hardcoded; remeasure after base or
torso changes. Hold base and torso still for arm planning/execution; base
motion remains separate dx/dy/dyaw. No policy SDK or OSC/whole-body IK execution
is introduced by this package.

Run from the repository root with a simulation Python containing RoboCasa,
robosuite, MuJoCo, NumPy, PyYAML, and pytest:

```bash
SIM_PY=/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python
export MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=/tmp/franka365-numba
"$SIM_PY" -m pytest benchmarks/attention_harness/franka365/tests -q
"$SIM_PY" -m benchmarks.attention_harness.franka365.verify_kinematics --samples 20 --seed 7
```

For a read-only upstream install (as in the Codex sandbox), first run this
**test-only** helper without an existing overlay on `PYTHONPATH`, then use that
prefix for the commands above:

```bash
"$SIM_PY" benchmarks/attention_harness/franka365/tests/prepare_sim_overlay.py /tmp/franka365-readonly-assets
export PYTHONPATH=/tmp/franka365-readonly-assets${PYTHONPATH:+:$PYTHONPATH}
```

The overlay copies source, links original assets, and redirects RoboCasa's
transient object XML to `/tmp`, resolving its mesh/texture references against
the original folder. It does not change sampling, controllers, or physics.
Simulation tests carry the `sim` marker and skip automatically when simulation
packages are absent; `-m 'not sim'` runs only asset/math checks.

Validation: **8 targeted tests passed**. The missing-dependency check produced
2 passed / 6 skipped.

Measured over 20 random configurations throughout all seven joint limits:
**max position error 5.304e-9 mm; max orientation error 1.025e-9 degrees**, using
NumPy URDF FK against MuJoCo. The verifier asserts <1 mm / <0.1 degree, exact
joint-limit agreement, and unchanged base/torso joint positions. It uses public
cuRobo v2 FK when installed in the current Python; `--curobo-python /path/to/python`
uses another interpreter. A local cuRobo interpreter imported successfully but
its FK failed with `RuntimeError: No CUDA GPUs are available` in this sandbox.
CUDA FK, collision planning, policy execution, and full run integration remain
unverified. No server or existing service is needed by these checks.

## Robot layer (job 2a)

`environment.create_env(record)` replays the job-1 scene XML/state/metadata on
an official PandaOmron. Its hybrid composite has one absolute `JOINT_POSITION`
arm controller, the official torso position controller (absolute hold),
`JOINT_VELOCITY_LEGACY` base control, and the unchanged official Panda gripper
and actuators. As in OpenArm, reset settles in delta mode, then switches the
arm and torso to absolute targets at the restored joint positions. No model,
joint limits, task success predicates, or upstream installations are patched.
The four cameras are `robot0_agentview_left`, `robot0_agentview_right`,
`robot0_agentview_center`, and `robot0_eye_in_hand`; RGB is rendered on demand.

`FrankaPlanner` inherits the OpenArm Dev planner's authenticated service
requests, goal-margin checks, rejection handling, and one-use trajectory ledger.
Only deployment, joint binding, FK alignment, tool pose conversion and world
snapshot are embodiment-specific. It maps `robot0_joint1..7` to
`panda_joint1..7`, measures `mobilebase0_base @ arm_mount_pose(sim)` on every
snapshot/pose request, and plans for `panda_grip_site`. The measured finger
positions (including the negative native second-finger sign) are locked for
planning. All kitchen collision geoms are uploaded as conservative boxes;
only the named robot's verified body subtree is excluded. The target-only movable-object exemption is described under "Planner settings changed". CUDA/cuRobo are never imported into the
simulator: all IK, planning, and FK checks use `curobo_v2.V2Service`/`V2Client`.

`FrankaExecutor` supplies single-arm execution rather than copying the
OpenArm executor's dual-arm grasp/handoff state machine. It shares the certified
C2 trajectory sampler, original cuRobo timing, joint-limit/velocity bounds,
endpoint tracking bound, and durable action/physics receipt shapes. Its
absolute joint targets drive the native controller; it never writes motion to
qpos. Arm motion holds the base and torso; base motion holds the arm and torso.
The complete robot base path uses OpenArm's exact copied-MuJoCo-data geom
sweep, support rule, clearance checks, and settling test. The small shared
extension accepts an alternate robot root and coordinate conversion; the
OpenArm defaults are unchanged. Franka's conversion compensates the Omron
`(-0.21, 0, 0)` yaw pivot so `dx/dy` describe base-origin displacement in the
current base frame. Pure rotation keeps that origin fixed at the endpoint.
The checked path interpolates the corresponding native slide/yaw coordinates.
The base velocity command compensates the measured model's Coulomb-friction
dead zone using `dof_frictionloss / actuator_gain`, then normalizes through
the original actuator ranges; no friction, mass, actuator, or controller gains
are changed.

`gripper.move_to(width)` means **total aperture** in metres, `0..0.08`;
each finger travels `0..0.04` (native finger 2 is negative). The executor ramps
the official gripper's normalized target and uses its original GRIP position
actuators. A close can stop on an object. Measured bilateral grasps now use the shared OpenArm carried-object model;
grasp-search, fixture-contact and handoff profiles remain outside this layer.
See "Planner settings changed" for the target/contact scope and GPU checks.

`sdk.py` contains the Franka `OPERATIONS`, `SDK`, and short `SDK_PROMPT`.
`policy_validation.py` reuses the existing Dev AST boundary with that table;
`agent_sdk.build_sdk` uses the same event, completed-`None`, rejection-value,
and error-object shapes. Proprioception includes a seven-element
`robot0_joint_pos`, world `robot0_eef_pos`, xyzw `robot0_eef_quat`, two-element
`robot0_gripper_qpos`, total `gripper_width`, and world `base_pose`.
Camera RPCs return lossless PNG in `data_base64`, with camera name and dimensions.

`worker.py` is a private JSON-lines stdin/stdout process. It supports the same
`spawn`, `ready`, `response`, and `fatal` envelopes, request IDs, duplicate
receipt replay, durable RPC journal, sequence tracking, recorder frames, owner
lifetime binding, cancellation/deadline, and owned-service cleanup. Configuration
is `{ "scene": <scene record>, "planner": { "lock_path": <absolute lock>,
"robot_config": <absolute frozen franka_omron.yml> } }`. Owner RPCs are
`observe`, `evaluate`, and `stop`; a new episode uses a new worker. `evaluate`
uses **only** the official task's `env._check_success()` and is not exposed in
the policy SDK. UI, launch/config routing, Dev-agent and Eval embodiment routing
are deliberately left to job 2b.

The other small shared extension is
`curobo_v2.dev_local.materialize(source_root, robot_config=FRANKA_CONFIG)`.
It freezes the Franka YAML, sphere file, URDF, and every referenced mesh into
the existing content-addressed dev-only planner snapshot and explicitly adds
that configuration to the lock. The registered parent, official runtime,
identity verification, and formal exclusion stay in force. Calling without
`robot_config` retains the OpenArm snapshot behavior.

### GPU smoke

On the supervisor's CUDA host, from this worktree root (with its authenticated
cuRobo dev deployment installed), use a fresh output directory:

```bash
SIM_PY=/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python
export MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=/tmp/franka365-numba
"$SIM_PY" -B -m benchmarks.attention_harness.franka365.smoke_robot \
  --task OpenCabinet --seed 7 --out /tmp/franka365-robot-smoke
```

If the installed RoboCasa assets are read-only, prepare/use the `/tmp` overlay
from the earlier instructions before this command. No existing server is
used: like the OpenArm fixture pilot, the smoke freezes a dev-local service,
starts a pipe-owned simulator worker, and lets `V2Service` reserve a fresh
loopback socket and own/reap its planner child. Only those new processes are
stopped. It reads sensors, saves `before.png`, moves the TCP up with
`arm.move_delta`, requests a nearby reachable world pose with
`arm.move_to_pose`, opens/closes the gripper, moves the base backward 5 cm with
0.1 rad yaw, saves `after.png`, and prints/writes `summary.json`. Forward motion
in the default kitchen is correctly clearance-rejected; backing away avoids
that furniture. Every exception or rejected command produces a nonzero exit.
Native task success is recorded but is **not** an acceptance condition.
`worker.log`, `planner/service.log`, `native-actions.jsonl`, `rpc-receipts.jsonl`,
and the recorder frames retain diagnostics.

### Targeted validation

The new offline tests cover the SDK table/prompt and event shapes, joint/tool
binding, world-to-mount requests, finger signs, pivot math, observation shapes,
upstream-only success, and the frozen robot asset inventory. One simulation
test builds/replays the official scene, checks controllers and cameras, compares
pivot compensation against native FK, renders an RGB frame, and exercises the
native gripper and checked base controls with a state-only planner test double
(no arm trajectory or IK substitute). Simulation tests skip when the active
Python lacks simulation dependencies. Use the simulation Python above when it
is present; a regular Python can run `-m 'not sim'`.

```bash
"$SIM_PY" -B -m pytest benchmarks/attention_harness/franka365/tests/test_robot_layer.py -q
"$SIM_PY" -B -m pytest openarm365_dev_v2/tests/test_base_motion.py \
  openarm365_dev_v2/tests/test_exact_base_motion.py \
  benchmarks/attention_harness/tests/test_dev_local_deployment.py \
  benchmarks/attention_harness/tests/test_local_snapshot_official.py -q
```

CUDA service startup, service FK alignment, collision-free arm planning, arm
trajectory tracking, and the complete pipe/service GPU smoke remain unverified
in the CUDA-less sandbox. No task completion, UI, or full Dev run is claimed.

Job-2a validation in this sandbox: **92 passed / 3 deselected** across the new
robot-layer test file and the four shared-code regression files above. The
three deselections are pre-existing failures in
`test_dev_local_deployment.py`: both variants of
`test_registered_serialization_unchanged` expect an old file inventory without
`perception_synonyms.json`, and `test_memory_context_and_metadata` expects the
old memory-context serialization. All three failures were reproduced with
`HEAD:curobo_v2/dev_local.py` loaded in place of the edited module; those
unrelated memory/config sources were left unchanged. The default OpenArm
snapshot byte-comparison test and the exact base-motion regression tests pass.
The only warnings are upstream RoboCasa string-escape / deprecated logging
warnings. The new real-simulator check opens/closes the gripper and completes
the backward base move plus yaw; it also confirms the unsafe forward move is
rejected without changing simulator state. This is robot-layer evidence only.

### Eval success-condition parity (item 5)

Reference: OpenArm `openarm365_dev_v2/native_criteria.py`,
`dev_native_criteria.py`, `dev_experiment.py`, `dev_agent_loop.py`, and
`dev_agent_eval.py`. The comparison and resulting Franka behavior are:

| OpenArm reference | Previous Franka gap | Franka implementation |
| --- | --- | --- |
| AST walk of native success paths, assignments, negations, alternatives, loops | Criteria freeze skipped Franka | Reuses the same AST walker/requirement decomposition and renderer, with an opt-in source adapter. |
| Inherited success methods and helper signature defaults | No extraction | Source index follows C3 inheritance and RoboCasa's exported classes; binds official helper defaults, retains source and hashes. |
| Per-condition object/fixture instances and instructions | No scene-bound criteria | Ordinary sampling captures configuration/model identities after each reset and freezes a document inside each of the three digest-bound scene records. |
| Own seed plus every extra candidate | All three Franka scenes use the same base seed | Manifest keys are `task:base_seed:scene:index`; both extra Eval factories select their own index. |
| `native_criteria` / `eval_native_criteria_rule` manifest fields | Missing | Uses the same fields and the existing `EVAL_RULE` append to Eval input. |
| Private `native_criteria.md` and `.json` in Eval workspace | Missing | Uses the existing Eval workspace writer; no criteria file/block is published to Dev. |
| OpenArm `success_conditions` container geometry / rule-v2 additions | Inapplicable embodiment rules | Franka advice describes official native checks; it does not introduce those OpenArm geometry rules or publish `docs/success_condition.json` to Dev. |
| Native simulator is the final judge | Already native | Unchanged: the adapter never calls `_check_success`, returns a verdict, screens, or redraws scenes. |

`DEV_PROMPT` and `EVAL_PROMPT` are unchanged. Default OpenArm extraction follows
its existing branch; the new hooks activate only for the Franka source context.
Literal list/count accumulators, comprehensions, and scene-configured ternaries
are lowered into that same AST walker. Runtime/history values are not frozen
as reset-time facts. Contact, internal-state, history, and exact numeric checks
are conservatively hidden and require public log evidence.

Source-only audit (no simulator or server):

```bash
SIM_PY=/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python
"$SIM_PY" -m benchmarks.attention_harness.franka365.native_criteria \
  > /tmp/franka-source-criteria.json
"$SIM_PY" -m pytest -q \
  benchmarks/attention_harness/franka365/tests/test_eval_native_criteria.py \
  benchmarks/attention_harness/franka365/tests/test_dev_integration.py \
  benchmarks/attention_harness/tests/test_native_criteria.py
```

`--robocasa-root /path/to/robocasa/robocasa` works even when the audit Python
cannot import RoboCasa. With no scene supplied, missing scene bindings are
explicitly `not extractable`; they are not inferred from task names. The tests
supply synthetic scene receipts for all 50 tasks and require actual official
success source, populated criteria, and an honest marker for every incomplete
item. The registry snapshot is separately checked against installed `tasks.TASKS`.

With those synthetic receipts, 44/50 documents are complete. These six are
partial; every success path includes `not extractable` / `未能自动提取` and the
official success/helper source, so Eval must treat the unextracted part as
unconfirmed:

| Task | Reason |
| --- | --- |
| `navigate_kitchen` | Simulator body-name lookup in the pose expressions is not a scene-configuration binding. Target pose and exact 0.2 / 0.98 comparisons remain available. |
| `pick_place_sink_to_counter` | `check_contact` is inherited from robosuite outside the RoboCasa source index. Receptacle and gripper requirements are extracted. |
| `get_toasted_bread` | `_check_success` mutates the historical `self.toaster_on` latch. Placement/release and the latch implementation remain available. |
| `kettle_boiling` | Simulator site lookup and symbolic `(location, site)` loop bindings cannot be resolved by the configuration-only adapter. Contact, burner helpers, 0.15 distance and release remain in the extracted/source conditions. |
| `rinse_sink_basin` | `_check_success` mutates the three historical `washed_loc` entries. Water/spout conditions and all three updates are preserved as source. |
| `recycle_bottles_by_type` | Nested `cluster_okay` closure is not expanded into success paths. Both clusters' code, the 0.3 threshold, table contact and release remain available. |

Real scenes can additionally report missing model radii, unavailable fixture
methods/configuration, or upstream source drift. Each document's
`not_extractable` list is authoritative; synthetic receipts are not GPU evidence.
Old/forked records without criteria are extracted where local source/bindings
exist, otherwise receive an explicit incomplete document. Existing frozen runs
are not rewritten.

On the GPU host, validate ordinary sampling/replay (the existing assets/overlay
requirements above still apply):

```bash
MUJOCO_GL=egl "$SIM_PY" -m pytest -q \
  benchmarks/attention_harness/franka365/tests/test_registry_scenes.py \
  -k deterministic_sampling_and_exact_replay
```

For each of a real run's `scenes/scene-{0,1,2}.json`, this helper replays that
exact scene, reads fresh configuration/model bindings, and prints the criteria;
it does not step the environment or evaluate native success:

```bash
MUJOCO_GL=egl "$SIM_PY" -m benchmarks.attention_harness.franka365.native_criteria \
  --scene-file /absolute/run/scenes/scene-0.json --rebuild \
  > /tmp/franka-real-scene-0-criteria.json
```

Compare its instruction, fixture/model names, thresholds, `scene_index`, and
`not_extractable` list against the sampled document. Then submit one real
Franka version and inspect all three private Eval workspaces under
`agent/private/eval/vNNNN/scene-{1,2,3}/ws/` (legacy own-scene Eval uses
`eval/vNNNN/ws/`). Each must contain that scene's `native_criteria.md/json` and
the unchanged base prompt plus the frozen criteria rule. Dev must have neither
criteria file, and the final result must still come from official native
success, including the native 3/3 aggregation. These real GPU checks were not
run in the socket/GPU-free editor sandbox.

Local verification: 61 targeted tests pass across `test_eval_native_criteria.py`,
`test_dev_integration.py`, and the existing shared `test_native_criteria.py`.
The shared AST default output was also compared byte-for-byte with `HEAD`'s
original extractor for all 50 official classes under six configuration values
(300 cases), without constructing environments.

A broader targeted run of existing `test_dev_agent_d4.py` and
`test_dev_agent_configuration.py` had 48 passes and four failures, each
reproduced while loading the original `HEAD` versions of every modified shared
Python module: `test_video_only_extracts_all_frames`,
`test_full_fake_dev_eval_run`,
`test_full_text_and_relative_citations_are_not_numeric_projected`, and
`test_agent_memory_admission_refused`. They were left unchanged.
`test_cross_seed_v3_e2e.py` could not collect in the service environment because
`attention_memory_service` is not installed. No JavaScript changed or Node
suite was needed. No simulator/server was started and no git state was written.


## Planner settings changed

Comparison against the actual OpenArm code path (owner-approved long motion /
10-24 grasp relaxation):

| Item | Franka old value -> new value | OpenArm path reused |
|---|---|---|
| Launch / arm motion | `arm_motion` forbidden / omitted -> `long` for new runs; arm delta per coordinate **0.05 -> 0.30 m**, rotation unchanged **0.5 rad** | Shared launch builder and pose/IK request builder; OpenArm defaults unchanged |
| Base motion | **0.20 m / 0.30 rad -> 0.60 m / 0.60 rad** per call | `base_limits`, `validate_delta`, complete exact base sweep, including held-object geometry; enough native control steps for the longer move |
| Grasp contact | `none` -> `movable_objects`, narrowed to **robot versus one target** | Shared registered-free-joint validation and collision-world exporter; full before/after inventories and contact-exemption receipt |
| IK pose planning | `plan`, candidates/jump unset -> **`ik_path`, 8 candidates, maximum joint jump 1.0** | OpenArm `DEFAULT_*` constants and `plan_pose`/`plan` pipeline, `/plan/ik_path` request fields |
| Grasp attachment | provider always empty -> measured **force-bearing bilateral Panda finger contacts**, held object pose relative to TCP | Shared contact detector, `planner_context`, complete actual collision boxes / 256-sphere conservative cover, service attachment / continuous sweep; only Panda finger links exempt from carried-object self-contact |
| Service attachment admission | OpenArm-only TCP / fingers, Panda exact-mesh validator disabled -> fixed `panda_grip_site` / `panda_leftfinger,panda_rightfinger` binding and **locked Panda URDF exact geometry at 0.005 m clearance** | Existing attachment schema / `SingleArmAttachment` / exact and continuous geometry validators, guarded for Panda |
| Dev tool budgets | static 40 executions / 300 probes -> **unlimited** for new runs; static 320 SDK calls / 1920 s -> values from the frozen config, including official task horizon | Existing workspace run-budget substitution and broker-enforced `sdk_call_limit`, `horizon`, `attempt_wall_seconds` (normally 320 calls / 1920 s; unchanged enforcement) |

**Target semantics:** inspection found that OpenArm actually exempts *every*
registered free-joint task object; it does not choose a task-named or nearest
object. Franka follows the owner's stricter target-only rule: choose the
registered movable object nearest the requested world TCP goal (nearest current
TCP for joint moves; body ID breaks ties), and freeze that selection through
trajectory claim. A held object takes precedence and stays in the uploaded
world under `entity:<body>:shape:<geom>` names for the shared attachment path.
Other objects, articulated fixtures, counters and all non-target shapes remain
checked. Base sweeps always use the complete unfiltered world. No collision
check or continuous path certificate is disabled.

New configs freeze `arm_motion=long`; explicit short runs remain supported.
Saved pre-long configs keep their absent key / short SDK bytes, and forks keep
the source's frozen motion setting. DEV_PROMPT and EVAL_PROMPT are unchanged.

**Identity:** there is no fixed planner snapshot key to edit. The existing
content-addressed dev-local manifest hashes the changed service Python and
Franka YAML/assets, so a fresh deployment gets a new key automatically. Franka
identity locks also hash all `franka365/*.py` sources; rebuild them from this
worktree rather than reusing an earlier lock. No registered deployment pin,
formal freeze or existing run lock was rewritten.

**Caller GPU verification:** run the existing smoke from this worktree with a
fresh output directory:

```bash
/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -B \
  -m benchmarks.attention_harness.franka365.smoke_robot \
  --task OpenCabinet --seed 7 --out /tmp/franka365-planner-smoke
```

Then start a new Run (Franka) and exercise a reachable 0.30 m arm delta and a
clear 0.60 m / 0.60 rad base command. The stock smoke only uses small motions;
it does not verify these endpoints or grasp transport. On a movable-object
task, approach, close, lift, carry, and open; inspect `planner/trajectory-*.json`
and the corresponding world/service request evidence for `/plan/ik_path`,
`ik_candidates: 8`, `max_joint_jump: 1.0`, `contact_exemption` naming one target,
and a non-null attachment containing **all** held shapes. Confirm other objects
and fixtures remain in the collision world, rejected obstacle-crossing motions
never execute, releasing clears the attachment, and contact loss stops transport.
Check `alignment.json`, physical tracking/settling receipts and continuous
geometry PASS certificates. The UI POST must contain `arm_motion: long`;
Dev `docs/tools.md`, `docs/sdk.md` and `docs/safety.json` must agree with the run
limits and show unlimited executions/probes. Verify a complete three-scene
submit plus an old-run fork on the GPU host. Task success is not required by
this smoke acceptance. No simulator or service was started in the sandbox.
