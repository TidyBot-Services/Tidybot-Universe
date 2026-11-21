# Codex: give Dev the target object's name at runtime, per scene (11-22, user-approved)

Worktree: `/home/truares/桌面/AttentionBench-Workspace/development/wt-target-name` (branch
`attentionbench/target-object-name-20261122`, at fa2d1df = the current release). Work only here. Do not commit,
do not touch other checkouts/worktrees, services, run directories, qifei. No simulation runs, no sim.lock.
Read `AGENTS.md` and `~/桌面/AttentionBench-Workspace/standards/README.md` (cross-seed-confirm.md applies).
**Do not relax any check, validator, projection, identity rule or assertion.** Never give coordinates.

## Problem
Real run devexp-2f366d50 (pick_place_counter_to_cabinet seed 101, vision/oracle): `task.json` only says
"Pick the object from the counter and place it in the cabinet." The object is not in the overview camera's view,
and `oracle_perception.matches()` matches only the exact `env.get_obj_lang()` label or a frozen synonym, so Dev
guessed ~50 names, all empty. A real instruction would name the object.

## Design (follow it; if something makes it impossible, stop and describe)
1. **Do NOT change `task_prompt`** (frozen prompt files, identity locks, Memory contracts depend on it).
2. **Runtime instruction from the scene itself.** In `openarm365_dev_v2/worker.py`, after reset, take
   `instruction = (env.get_ep_meta() or {}).get('lang')` (RoboCasa's own per-scene instruction, which is built
   from `get_obj_lang`, the same label the oracle matches on; e.g. "Pick the kettle from the counter and place it
   on the tray. ..."). Require a non-empty str, <=400 chars, no newline/control chars, and no digits (a
   no-coordinates guard); otherwise use the config `task_prompt` and record `instruction_source='task_prompt'`
   (else `'scene'`). Put `instruction` + `instruction_source` in the `ready` message and `reset_receipt.json`.
3. **Policy context.** `openarm365_dev_v2/runner.py::policy_context` adds `'instruction': ready['instruction']`
   (keep `task_prompt` as is). Check every other policy-context builder / fake owner / prespawn path that the
   agent (Dev) execution goes through, so that a prespawned worker gives the same field.
4. **Dev can see it before and after writing code.**
   - The devtool observe probe (`openarm365_dev_v2/agent_probe.py` or wherever the probe response is built) also
     returns `instruction` for its scene.
   - Each execution's public record contains it (pick the existing per-execution public file that already carries
     run metadata, e.g. result.json/trace.json; do not add a new file name unless you also extend the
     `dev_agent_view.py` allowlist regex and its tests). It must survive the public projections
     (`dev_feedback_projection.py`, `dev_agent_cross_seed.strip_seed`, observation filters) for main AND extra
     scenes; check `public_observation`/`screen_text` do not drop it (they withhold punctuation-heavy text).
5. **task.json / docs tell Dev to read it at runtime.** In `dev_agent_workspace.py::prepare` add a fixed
   harness-owned sentence (a frozen constant like `SCENES_TEXT`, not passed through the observation filter), e.g.
   task.json field `instruction`: "The exact instruction for the current scene, naming its objects, is
   context['instruction'] at runtime (also in probe results and each execution record). Read it in code and use
   those names as yolo text prompts; objects differ between scenes, so never hard-code them." Add one sentence
   with the same meaning to the agent SDK doc built in `prepare()` (NOT to the global `dev_sdk_prompt` /
   DEV_PROMPT, so `test_c22_sdk_description.py` goldens should stay unchanged — if they do change, list why).
6. **Cross-seed v2.** Confirm (with a test) that extra scenes (`dev_agent_cross_seed.py`) execute through the same
   worker/runner path so each scene's context carries ITS OWN instruction from its own env, and that the extra
   scene records shown to Dev carry the extra scene's instruction, not the main one. Seeds must still be stripped.
7. Eval: if the Eval prompt receives the task text, make sure it gets the per-scene instruction too (it must not
   be told a different object than the scene has). Report what you found.

## Tests (only those covering the change)
Add focused tests: worker/runner context carries instruction; fallback on bad lang; probe returns it; execution
record + cross-seed extra scene carry their own instruction; task.json sentence present. Run the test files you
touched plus `benchmarks/attention_harness/tests/test_cross_seed_visible_e2e.py`, `test_cross_seed.py`,
`test_c22_sdk_description.py`, `openarm365_dev_v2/tests/test_oracle_{perception,boundaries,identity}.py`, with:
```bash
cd /home/truares/桌面/AttentionBench-Workspace/development/wt-target-name
MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/tmp/run-storage-test-deps:/home/truares/桌面/AttentionBench-Workspace/development/attention_memory_service \
/home/truares/.cache/tidybot-attention/venv/bin/python -m pytest -q --tb=short -p no:cacheprovider <files>
```
Run the same files on a clean `git stash`-free baseline by comparing with `git diff` reverted is NOT needed:
instead report every failure and say whether it is in a file/line you touched. Write
`REPORT-codex-target-name-20261122.md` in this worktree: design as built, every changed file, test results.
