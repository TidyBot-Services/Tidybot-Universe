Franka task cards and scene seeds
================================

Comparison against the OpenArm reference (items 4 and 9)

| Feature | OpenArm reference | Franka gap and change |
| --- | --- | --- |
| Short titles and descriptions | `ui/tasks/manifest.json`: `title`, marked `sentence`, `rule` | Added 50 handwritten titles and descriptions in `franka365/task_text.json`; the existing generator copies them into the separate Franka manifest, including text-only failures. Copy is generalized across scenes; the run's own scene instructions name the exact objects and fixtures. |
| Start/goal card layout | `taskPickerCards`, `taskCardHtml`, `taskPreviewHtml` in `ui/live.js` | Reuses those functions, family tabs, search, hover previews, image decoding/cache, and existing theme styles. Starts stay at seed 7; image-coordinate marks stay empty because none were measured. |
| Goal evidence | OpenArm's picture script constructs and checks its task goals | Franka uses upstream official dataset playback instead of arranging a scene. Only registry-listed local human/MimicGen datasets are considered, in pretrain then target; a final frame is published only if native `_check_success()` passes. Same Overview camera, 960×540, and <=80,000-byte JPEG encoder as its start. Caption: “Example from an official demonstration (not this scene).” |
| Missing images | Existing text-card / unavailable-goal slots | Same renderer and “Goal picture not available”; no substitute or generated goals. `goal_reason` explains missing local data or failed native checks. |
| Continuation card | OpenArm fork panel loads task pictures | Franka now loads its own manifest and uses the shared card renderer's pictures-only option. Continuations retain all three frozen source scenes and the source seed. |
| Picture serving | Strict `TASK_PICTURE` allowlists | Added only `franka/<lowercase_id>-done.jpg` alongside the existing `-start.jpg` and manifest shapes. Both allowlists still use full matches; traversal, extensions, suffixes and arbitrary files remain refused. |
| Seed choice | OpenArm's existing seed select/chips and request builder | Franka gets a visible integer input, default 7, plus Random (1..9999). Manual values use the existing unsigned 32-bit selection range. OpenArm defaults and restrictions are unchanged. |
| Creation and scene sampling | Shared selection → daily/direct creation → configs → run/Details | Remote now accepts the same Franka seed range as direct creation. Existing creation passes the chosen seed to `scene_files.generate` and `sample_scenes(task, 3, base_seed)`, without screening; no new sampler. Tests cover daily/direct creation, primary/extra configs, and subprocess forwarding with nondefault seeds. |
| Seed pictures and repeated runs | Existing launch request and Run again paths | Seed-7 start pictures remain available for every chosen seed, with “Example scene (seed 7). Your run draws its 3 scenes from seed N.” Run again accepts and copies a nondefault Franka seed. The launch summary includes it; run pages and Details already read `run.seed` from the config. |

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
