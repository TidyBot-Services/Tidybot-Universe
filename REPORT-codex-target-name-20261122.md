# Runtime scene instruction — 2026-11-22

Implemented in this worktree on `attentionbench/target-object-name-20261122`, HEAD
`fa2d1dffb56a6d15d15916b9f5b1ee59b4de63e3`. No commit was made.

**部分完成且被明确阻塞 / partial completion with explicit verification blockers:**
the requested implementation and all 27 new offline tests pass. The complete
requested test batch has **125 passed, 2 failed, 1 skipped** (20.45 s; exit 1).
An additional directly relevant batch has **14 passed, 1 failed** (1.53 s; exit 1).
All three remaining failures are in unmodified test files/lines; their causes
are recorded below. No clean baseline was run, so they are not asserted to be
pre-existing failures. This is engineering evidence, not a real service,
simulation rollout, robot-task, or formal experiment acceptance.

## Fixed acceptance scope

The task file's seven design requirements and its specified tests are the
acceptance package; this report adds no module, held-out, or experiment scope.
Relevant standards were read before editing:
[standards index](../../standards/README.md),
[cross-seed v2.3](../../standards/cross-seed-confirm.md), and, when checking Eval,
[Eval/native-success v1](../../standards/eval-vs-native-success.md).

| Requirement | Result and evidence |
| --- | --- |
| Keep frozen `task_prompt`, global prompts, seals and checks | Preserved; no prompt/config/identity/validator/golden files changed. C22's prompt/seal tests pass; its separate Memory selection test fails as listed below. |
| Scene language after reset; guards and fallback; ready + reset receipt | `worker.py` calls `scene_instruction(env,c)` after reset and publishes the same fields in ready and `reset_receipt.json`. New tests exercise valid language, the 400-character boundary, missing metadata, and invalid language. Worker startup itself was inspected, not run. |
| Context, including prespawn and fake paths | Runner supplies `context['instruction']` from ready. Normal start and prespawn bind use the same context builder. Controlled normal/prespawn tests pass; configurable fake agent adapters carry the field too. |
| Probe and each public execution | Observe probes and the strict probe projection retain language; the existing public `result.json` carries it for main and extra scenes. No new public filename. Tests inspect broker records, the main artifact endpoint, and both extra scene workspaces. |
| Dev-facing runtime lookup guidance | A fixed harness constant is inserted into `task.json` and the SDK doc built by `prepare()`; the global `dev_sdk_prompt` and `DEV_PROMPT` remain unchanged. |
| Cross-seed v2 scene ownership and seed removal | New test runs `Confirm → make_run_one → Executor → OpenArm365DevRunnerV2` with fake native owners. Main kettle, extra mug and extra bowl instructions remain distinct; task prompts are equal. Extra records/Eval tasks use the corresponding instruction; structured seed stripping still passes. |
| Eval receives the same scene instruction | Agent Eval derives its task instruction from that scene's public result. V2 Eval derives it from that episode's public trace. Both are tested. Native success logic is unchanged. |
| Required regression batch | Executed completely; not fully passed: two failures and one sandbox-dependent skip below. |

External verification dependencies are the existing Memory-selection behavior,
the missing local SDK reference file, and host bubblewrap support. No service or
other repository was modified to work around them.

## Design as built

`scene_instruction.py` reads exactly `(env.get_ep_meta() or {}).get('lang')`.
It accepts only a nonblank string of at most 400 characters without digits,
Unicode control/format characters, or line separators. Invalid language falls
back to the config's unchanged `task_prompt`. The provenance is `scene` or
`task_prompt` respectively. The private worker ready message and reset receipt
carry both fields; runner trace/result records carry them too. The existing
owner reset operation refreshes its local language after reset as well.

`public_instruction()` explicitly projects only these two semantic fields,
rechecking the language bounds, provenance, and the existing `screen_text`
guard. It does not change the numeric observation filter or allow arbitrary
text through it. This preserves natural punctuation and longer scene sentences
without weakening path/secret/private-term screening. Public snapshots and SDK
robot observations retain their existing strict schemas. Language travels as
execution/probe metadata alongside those observations.

The runner takes the instruction from `owner.start()` or `owner.bind()` ready,
so a prestarted worker uses its own reset scene. `NativeOwnerV2._await_ready`
already returns the complete ready message; no owner or prespawn protocol
change is necessary. The formal subclass also inherits the same context
builder. The configurable `FakeExecutor` and `FakeProber` expose the same field
for offline agent execution.

The adapter reads language from the public trace. The broker writes it into the
existing `executions/<id>/result.json` and
`versions/<vid>/scenes/scene-N/result.json`, which are already public execution
records. Summaries/history retain it through their existing outcome object.
`dev_feedback_projection` preserves top-level semantic fields while compacting
action traces; `strip_seed` preserves instruction/provenance while still
removing seed keys. Both are tested without modifying either projector.
`dev_agent_view.py` is unchanged: no filename was introduced, and the existing
main `result.json` artifact route was exercised. Extra scene records are read
from Dev's published scene workspace by the new test.

Agent Eval previously copied the generic Dev `task.json`. It now merges the
selected execution's public result instruction into its own task copy, using
the extra scene's `source_prefix` when applicable. Missing legacy results
retain the old behavior. V2 Eval keeps its public file whitelist, obtains the
instruction from `trace.json`, and applies its existing public checks. No
private result file is read by V2 Eval. The additional whitelist test passes.

The new fixture uses actual Executor/runner/context/export/projection code,
with fake metadata environments, native owners and policy sandbox. Replay
trimming is stubbed because it has no real recording. It does not establish
that RoboCasa reset/startup or a real Dev policy succeeds.

## Every file changed by this task

| File | Change |
| --- | --- |
| `openarm365_dev_v2/scene_instruction.py` | New scene language selection, validation, fallback and screened public metadata helper. |
| `openarm365_dev_v2/worker.py` | Select language after reset; ready/reset receipt fields; observe-probe input; refresh after owner reset. |
| `openarm365_dev_v2/runner.py` | Runtime policy context and per-execution trace/result metadata, shared by normal/prespawn paths. |
| `openarm365_dev_v2/agent_probe.py` | Include the scene instruction in observe replies. |
| `openarm365_dev_v2/perception_boundary.py` | Preserve screened semantic fields in feedback and observe-probe projections. |
| `benchmarks/attention_harness/dev_agent_adapters.py` | Carry trace metadata into agent execution results; update fake agent adapters. |
| `benchmarks/attention_harness/dev_agent_broker.py` | Add screened scene instruction/provenance to existing public result records. |
| `benchmarks/attention_harness/dev_agent_workspace.py` | Fixed runtime lookup sentence in task.json and generated agent SDK doc. |
| `benchmarks/attention_harness/dev_agent_eval.py` | Merge the selected scene's instruction into Eval's private task copy. |
| `benchmarks/attention_harness/v2_evaluator.py` | Give Eval the episode instruction from public trace with existing public checks. |
| `openarm365_dev_v2/tests/test_scene_instruction.py` | 27 focused offline tests, including parametrized guards, both Eval paths, real runner/adapter cross-seed path, prespawn, public artifact access and compaction. |
| `openarm365_dev_v2/tests/test_oracle_boundaries.py` | Update one fake ready reply to supply the new required instruction/provenance fields; no assertion changed. |
| `STATUS.md` | Append this scoped result and its remaining verification blockers. |
| `docs/attentionbench_progress.md` | Append the same scoped status; preserve its pre-existing modification. |
| `REPORT-codex-target-name-20261122.md` | This report. |
| `diagnostics/codex-target-name-20261122/` | Seven original test logs, initial Git status, and a verification manifest listing evidence and hashes. |

Initial changes were `docs/attentionbench_progress.md`, the task file, and the
untracked `openarm_phase0/` / `openarm_phase1/` files listed in
[status.before.txt](diagnostics/codex-target-name-20261122/status.before.txt).
They were preserved. No other checkout, service, existing run directory,
qifei, sim.lock, frozen lock, global prompt, validator, identity rule, or
formal eligibility was changed. No commit, stash, deployment, real model call,
simulation run or robot run was performed. The mandated oracle unit tests use
their existing tiny local MuJoCo fixtures; no kitchen episode was launched.

## Reproducible test commands and results

All invocations used this exact requested environment/interpreter, in this
worktree:

```bash
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/tmp/run-storage-test-deps:/home/truares/桌面/AttentionBench-Workspace/development/attention_memory_service \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -rs -p no:cacheprovider \
  openarm365_dev_v2/tests/test_scene_instruction.py \
  benchmarks/attention_harness/tests/test_cross_seed_visible_e2e.py \
  benchmarks/attention_harness/tests/test_cross_seed.py \
  benchmarks/attention_harness/tests/test_c22_sdk_description.py \
  openarm365_dev_v2/tests/test_oracle_perception.py \
  openarm365_dev_v2/tests/test_oracle_boundaries.py \
  openarm365_dev_v2/tests/test_oracle_identity.py
```

Authoritative final log:
[tests-final2.log](diagnostics/codex-target-name-20261122/tests-final2.log):
**125 passed, 2 failed, 1 skipped, 20.45 s, exit 1.** All 27 added tests pass.

| Remaining failure / skip | Reason | File/line touched? |
| --- | --- | --- |
| `test_c22_sdk_description.py::test_r4_memory_implementation_and_interface_changes`, line 171 | Memory selected `['seed-other', 'seed-here']`, expected `['seed-here', 'p-new', 'p-old']`. Exact underlying cause not verified; not a golden mismatch. | Neither file nor line touched. |
| `test_oracle_perception.py::OracleTests::test_reference_sdk_parity_by_ast_without_importing_network_code`, line 164 | `.codex-ref/agent_server_robot_sdk_yolo.py` is absent in this worktree. No replacement was fetched/copied and no assertion was weakened. | Neither file nor line touched. |
| `test_oracle_boundaries.py`, line 343 (skip) | Host sandbox denies bubblewrap NETLINK_ROUTE; the existing test skips before policy/SDK dispatch. | File touched only in fake ready at lines 294–295; skip and condition untouched. |

Additional directly relevant checks used the same environment/options, with
`-rs` omitted and these arguments:

```text
openarm365_dev_v2/tests/test_dev_feedback_projection.py
benchmarks/attention_harness/tests/test_dev_agent_eval_repair.py
benchmarks/attention_harness/tests/test_v2_evaluator.py::test_evidence_explicit_whitelist_no_private_reads
```

[supplemental.log](diagnostics/codex-target-name-20261122/supplemental.log):
**14 passed, 1 failed, 1.53 s, exit 1.** The failure is
`test_dev_feedback_projection.py::test_projection_does_not_add_eval_suggestion_or_private_evidence`,
line 90: it requires `oracle` to be absent from the entire model message, but
the current SDK description names provider `oracle`. Neither this test file,
its failing line, the global SDK prompt, nor `dev_feedback_projection.py` was
changed. This was not baseline-compared and is not labeled baseline-proven.

`git diff --check` passes. The global SDK prompt and C22 goldens were not
changed; there is no changed golden to justify.

### Earlier attempts — all failures retained

These are development attempts, not additional independent passing totals:

| Log | Result and every additional failure | Touched? / resolution |
| --- | --- | --- |
| [tests-attempt1.log](diagnostics/codex-target-name-20261122/tests-attempt1.log) | Collection error: `worker.py:269` SyntaxError, wrong indentation in the existing owner reset branch. | Yes; fixed. |
| [tests-attempt2.log](diagnostics/codex-target-name-20261122/tests-attempt2.log) | 122 passed, 4 failed, 1 skipped. New main/extra and workspace-sentence tests both failed with missing fixture `horizon`; the other two failures are C22 selection and missing SDK reference above. | New test fixture touched; added its required horizon. Existing failures untouched. |
| [focused-attempt3.log](diagnostics/codex-target-name-20261122/focused-attempt3.log) | 25 passed, 1 failed: new main/extra test had not created the Executor's execution directory. | Yes; fixed test setup. |
| [focused-attempt4.log](diagnostics/codex-target-name-20261122/focused-attempt4.log) | 26 passed. | Intermediate focused result before adding fake-path coverage and artifact endpoint assertion. |
| [tests-final.log](diagnostics/codex-target-name-20261122/tests-final.log) | 124 passed, 3 failed, 1 skipped. New main/extra test treated the artifact API's already-decoded dict as JSON text; the other two failures are the same untouched failures above. | Yes; fixed the artifact API assertion. Fake replay trimming was also stubbed to avoid expected warnings about absent synthetic recordings. |

Next step is to resolve the listed external/reference and untouched test
expectations before claiming a fully green regression batch. Real service or
simulation verification needs a separate authorized task. M1–M6 ordering and
`formal_eligible=false` remain unchanged.

## Real check on qifei (Claude, 11-22; temp copy, not a run)

Temp copy of the live release fa2d1dffb56a with this patch at `qifei:~/tmp-target-name-check-20261122/src` (274 MB;
live release, gateway and the running runs untouched). Fresh identity lock for that copy (`make_lock` + `verify_lock`,
no check changed); config = real execution config of devexp-2f366d50 e000009, extra seeds built like
`dev_agent_cross_seed.build_block` (seed / global_random_seed / scene_reset_seed). Harness side `envs/ui` Python,
worker side `sim/runtime/venv` Python, via the real `NativeOwnerV2` → `openarm365_dev_v2.worker --agent-mode`.

| seed | worker `ready.instruction` (source scene) | reset view, 3 cameras | object placed in front of each camera (checker only) |
|---|---|---|---|
| 101 | Pick the bell pepper from the counter and place it in the cabinet. | empty | `segment_camera_3d('bell pepper')` → bell pepper on overview / left_wrist / right_wrist |
| 102 | Pick the squash from the counter and place it in the cabinet. | empty | `'squash'` → squash on all 3 |
| 107 | Pick the cucumber from the counter and place it in the cabinet. | empty | `'cucumber'` → cucumber on all 3 |

The generic query `'object'` returns 0 detections in every case, i.e. the name is what makes the match. At reset no
camera sees the object on any of the 3 seeds (same as the real run); Dev still has to move to bring it into view.
Covering tests after rebase onto e5f3e3f: 177 passed, 3 failed — all 3 also fail on main/fa2d1df
(C22 r4 Memory selection, missing `.codex-ref` SDK reference, feedback-projection 'oracle' text assertion).
