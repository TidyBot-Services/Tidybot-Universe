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
