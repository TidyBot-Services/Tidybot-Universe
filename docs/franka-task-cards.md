Franka task cards and scene seeds
================================

Comparison against the OpenArm reference (items 4 and 9)

| Feature | OpenArm reference | Franka gap and change |
| --- | --- | --- |
| Short titles and descriptions | `ui/tasks/manifest.json`: `title`, marked `sentence`, `rule` | Added 50 handwritten titles and descriptions in `franka365/task_text.json`; the existing generator copies them into the separate Franka manifest, including text-only failures. Copy is generalized across scenes; the run's own scene instructions name the exact objects and fixtures. |
| Start/goal card layout | `taskPickerCards`, `taskCardHtml`, `taskPreviewHtml` in `ui/live.js` | Reuses those functions, family tabs, search, hover previews, image decoding/cache, and existing theme styles. Starts stay at seed 7; image-coordinate marks stay empty because none were measured. |
| Goal evidence | OpenArm's picture script constructs and checks its task goals | Franka now does the same: `scripts/attentionbench/franka_goals/` teleports the rebuilt scene-0 world into a goal state (objects placed, fixture joints set, appliances switched on through their own state), settles it with hold actions, checks the official `env._check_success()` and renders from the same Overview camera. Official demonstration playback stays only as a fallback (no demos exist locally). 46 of 50 tasks have a goal picture; the other 4 keep "Goal picture not available" (`franka_goals/unavailable.py`). |
| Missing images | Existing text-card / unavailable-goal slots | Same renderer and “Goal picture not available”; no substitute or generated goals. `goal_reason` explains missing local data or failed native checks. |
| Continuation card | OpenArm fork panel loads task pictures | Franka now loads its own manifest and uses the shared card renderer's pictures-only option. Continuations retain all three frozen source scenes and the source seed. |
| Picture serving | Strict `TASK_PICTURE` allowlists | Added only `franka/<lowercase_id>-done.jpg` alongside the existing `-start.jpg` and manifest shapes. Both allowlists still use full matches; traversal, extensions, suffixes and arbitrary files remain refused. |
| Seed choice | OpenArm's existing seed select/chips and request builder | Franka gets a visible integer input, default 7, plus Random (1..9999). Manual values use the existing unsigned 32-bit selection range. OpenArm defaults and restrictions are unchanged. |
| Creation and scene sampling | Shared selection → daily/direct creation → configs → run/Details | Remote now accepts the same Franka seed range as direct creation. Existing creation passes the chosen seed to `scene_files.generate` and `sample_scenes(task, 3, base_seed)`, without screening; no new sampler. Tests cover daily/direct creation, primary/extra configs, and subprocess forwarding with nondefault seeds. |
| Seed pictures and repeated runs | Existing launch request and Run again paths | Seed-7 start pictures remain available for every chosen seed, with “Example scene (seed 7). Your run draws its 3 scenes from seed N.” Run again accepts and copies a nondefault Franka seed. The launch summary includes it; run pages and Details already read `run.seed` from the config. |

Goal pictures (2026-11-23, `franka-goal-pictures`)

- 46/50 pictured. No picture, with the reason stored as `goal_reason`: `close_blender_lid` (the rebuilt scene puts the check's closed-lid position 15-30 cm off the jar in all three seed-7 scenes, so no resting lid pose passes), `recycle_bottles_by_type` (the official check reads `self.choice`, which the rebuilt scene never sets, so the check itself raises), `scrub_cutting_board` and `stir_vegetables` (the official checks only count while the robot holds the sponge/spatula over several steps).
- Appliance state that the simulator only sets from a button press (microwave, coffee machine) is set through the fixture's own flag; the toaster, kettle, sink and stove use their own setters. The start pictures are unchanged and photographed before any manipulation.
- Numbered steps and marks (same manifest fields as OpenArm's `marks`): `franka_goals/steps.py` lists each task's steps in plain words and what they mark; `franka_goals/marks.py` projects the objects, targets, doors, knobs and buttons through the real `robot0_agentview_center` camera into the 960x540 picture. 48 of 50 tasks have marks (navigate_kitchen and close_blender_lid have none); 28 have 2-4 numbered steps with the "① … ②" sentence and a `step_texts` list under the description. Steps behind the Overview camera or outside the picture keep their number and text but are not drawn (17 of 96 steps; searing_meat and steam_in_microwave are fully hidden). The page uses a Franka row's own `step_texts`, never OpenArm's step table (the task ids overlap).
- Rebuild: `python -B scripts/attentionbench/franka_task_pictures.py --all --keep-start` (keeps the existing start JPEGs byte-for-byte).

Local demonstration inventory (2026-11-23)

`find /home/truares -name '*.hdf5' -o -iname '*lerobot*'` found no HDF5 files and no official RoboCasa LeRobot episodes. The LeRobot hits were source/test directories. The two RoboCasa checkouts inspected were `~/Documents/Codex/2026-10-09/new-chat/work/upstream/robocasa` and `~/文档/Tidybot-Universe/sim/robocasa`; neither has its default datasets directory. An import-only check of official `get_ds_path` for all 50 tasks × human/mg × pretrain/target returned 101 registered paths, zero present. No simulator was created and no dataset downloaded. All 50 checked-in goals are therefore unavailable; every existing start JPEG is retained.

Caller validation on the GPU host

1. With the simulation Python and repo on its import path, run `python -B scripts/attentionbench/franka_task_pictures.py --task close_toaster_oven_door` for a JSON-only dry run; use `--write` to save it, or `--all` to rebuild all 50 entries. The generator checks the installed official registry and local datasets; it does not download anything. Inspect `goal_reason`, and, if a goal is available, its `goal_source` and the visible official-demonstration caption. Tasks whose native success needs history may conservatively have no verified final-state goal.
2. Open `/ui/franka`, verify all 50 plain-English cards, select seed 19, change tasks, and confirm the seed stays 19 and the seed-7 example caption is visible. Click Random and verify 1..9999. Take light/dark screenshots including adjacent existing controls, at desktop and phone widths.
3. Start a seed-19 run. Check selection/config `seed` and `base_seed` are 19; all three scene JSON records must say `split=pretrain`, `base_seed=19`, indices 0,1,2. Check the run heading/Details, then Run again (19 copied) and Continue from an attempt (source seed/scenes locked). Submit once and check the three original sampled scenes are used without screening/redraws.
4. Check `/ui/` retains OpenArm's existing task/seed controls and card behavior. No browser, server or simulator was run in this sandbox; browser fixture tests skip without Playwright.

Checks performed

- `/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python -m pytest -q remote_gateway/tests/test_policy.py benchmarks/attention_harness/franka365/tests/test_task_cards.py benchmarks/attention_harness/franka365/tests/test_dev_integration.py`: 168 passed; three upstream macro deprecation warnings. Covers local/Remote seed validation, daily/direct propagation, official HDF5/LeRobot final-state readers, native-success gating, metadata completeness, size budgets, and serving-pattern parity without starting a server.
- `node --test benchmarks/attention_harness/tests/test_task_picker.cjs`: passed.
- `node --test benchmarks/attention_harness/tests/test_franka_tab.cjs`: passed; Playwright browser cases skipped because Playwright is unavailable on the default module path.
- `node --test benchmarks/attention_harness/tests/test_task_picker_flicker.cjs`: passed.
- `node --check benchmarks/attention_harness/ui/live.js` and `git diff --check`: passed.
- Compared all 39 OpenArm manifest task/seed combinations against the worktree's original HEAD: selected/unselected card HTML and preview HTML are byte-identical. The existing OpenArm launch-request byte fixtures also pass unchanged.
- All 50 start JPEGs are unchanged. Checked-in manifest: 45,759 bytes; handwritten copy: 18,874 bytes. The test also assembles a hypothetical 50-goal manifest and checks it stays <=80,000 bytes.

Card text vs RoboCasa's own instruction (2026-11-24, `task-text-robocasa`)

- Each card in `franka365/task_text.json` now stores `robocasa_lang`: RoboCasa's default `ep_meta["lang"]` template(s) for the task, parsed from the installed source by `scripts/attentionbench/robocasa_lang.py` (`--write` refreshes, no flag checks). `franka365/tests/test_task_text_robocasa.py` fails when a card lacks it, when the installed RoboCasa wording differs from the stored one (re-read the card, then `--write`), or when RoboCasa names a place (cabinet, fridge, drawer, sink, plate, toaster, ice bowl, dining counter) that the card never mentions.
- The ①②③ steps for multi-step tasks come from `franka_goals/steps.py`; `task_text.json` and `ui/tasks/franka/manifest.json` carry the same sentence and `step_texts`. Fix `steps.py` first, then sync the two JSON files.
- Where this text goes: only the task picker / New run cards (manifest, via `ui/live.js`). The Dev agent never reads `task_text.json`; its `task.json` points to `context['instruction']`, which is the scene's real RoboCasa instruction (`scenes.py` → `resolve_instruction_from_ep_meta`), also written to `docs/scenes/scene-K/instruction.txt`.
- Marks in the manifest were edited by hand for the changed tasks (dropped, reordered, renumbered). Steps with no known geometry have no circle until the pictures are rebuilt: `waffle_reheat`, `arrange_bread_basket`, `wash_fruit_colander`, `stack_bowls_cabinet` (and `franka_goals/composite_b.py` now puts the smaller bowl on top, so its goal picture should be rebuilt too): `python -B scripts/attentionbench/franka_task_pictures.py --task <id> --write --keep-start`.
