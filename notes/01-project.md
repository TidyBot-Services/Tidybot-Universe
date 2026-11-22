# 01 · What HAIL is

**HAIL** stands for Human Attention In the Loop; to "hail" someone is to call them over. The project was called AttentionBench until 2026-11-19, so code, paths and older documents still use `attentionbench` and `attention_harness`. Both names mean the same project.

## The idea in four sentences

A coding agent ("Dev") writes Python programs that control a simulated two-armed mobile robot (OpenArm) in RoboCasa kitchens, for example to open a cabinet or press a microwave button. Even strong models get stuck on some tasks, so Dev can **ask for help**; a real person or a simulated one (the "Advisor") answers. HAIL measures how much human attention a task needed and what that attention bought: whether help unlocked a task the agent could not do alone, and whether it made the agent faster or cheaper. The system itself is the main contribution: the same UI and SDK should later drive the real TidyBot robot. The research finding is when it pays to call a human.

- **Paper target:** RSS 2027, two-stage. The 6-page extended abstract is due 2026-12-04 AoE. It is double-blind, so no GitHub links in the paper.
- **"Attention"** means helper time and interventions, **not gaze**.

## Words we use

| Word | Meaning |
|---|---|
| **Run** | One task worked on by Dev from start to end. It has an id like `devexp-<24 hex>` and a 6-hour wall budget. Time while a run is paused does not count. |
| **Agent run** | The only run mode we keep developing. The older "one-call" mode is still in the code (under Advanced) but is being retired. |
| **Dev** | The coding agent that writes and runs robot programs. Model choices: Codex (gpt-6.x), or GLM through PARCC. |
| **Try** | A practice execution of Dev's program in the simulator, on one scene Dev picks (`--scene K`). Tries count against the 6-hour wall. |
| **Attempt** (also "submission" or "version") | Dev hands in a program as its answer. It runs on **all 3 scenes**, and each scene gets an Eval. The task is solved only if it passes on **3/3** scenes. Attempt executions do not count against the wall. |
| **Eval** | An AI self-evaluator that is always on. It judges each Attempt from cameras and logs. The simulator's own success check ("native success") is the final judge; Eval must agree with it. |
| **Help / help request** | Dev asks a human. The answer comes from a real person on the run page or from the **Advisor**. |
| **Advisor** (AdvisorProxy) | An AI that stands in for a human helper. It sees a coarse overview of the scene (directions only, **never coordinates**). |
| **Human attention** | The time and effort humans put in: help answers, pauses, stops. It is recorded per run. |
| **Memory** | A separate service (port 8878) that keeps notes learned from runs so later runs can reuse them. Notes have scopes run ⊂ scene ⊂ task ⊂ family. A note can come from a human (`provider='human'`). |
| **Task / family** | 14 RoboCasa365 tasks in 4 families, for example `open_cabinet` and `turn_on_microwave`. "R5" fixture tasks are interaction tasks such as pressing a button or closing a door. |
| **Seed / scene** | A seed picks a RoboCasa kitchen layout and object placement. Since cross-seed v3, each run freezes **3 scenes** at creation, drawn from a screened seed pool (`cross-seed-pool-20261122b.json`). Seed 102 is the long-time reference seed. |
| **Seed screening** | An offline check of whether a seed is physically doable (reachable, base can move there). Seeds are rated feasible or pending. Rules: `standards/seed-screening.md`. |
| **Perception** | Dev finds objects through `yolo.segment_camera_3d` / `to_world`, the same interface as the real robot. The simulated backend is an "oracle": it returns only objects with at least 40 visible pixels. Dev gets object **names**, never coordinates. |
| **Planner** | cuRobo motion planner. It runs from hash-locked deployments, and its locks pin host libraries (NVIDIA driver, glibc). |
| **Dev tier / formal tier** | Dev tier is for everyday development and records host differences. Formal tier is strict and frozen, for experiments in the paper. |
| **8769** | The owner's local operator UI and harness, on the machine `truares`. |
| **Remote** | The shared public site where other people start and watch runs. It runs on the machine `qifei` behind a Cloudflare tunnel, and `abctl` deploys it. |
| **PARCC** | Penn's model cluster (GLM, Qwen, gpt-oss-120b), used for Dev, Eval and Advisor roles. |
| **Hub** (中控台) | The owner's coordinating Claude session. It schedules the other sessions, patrols quota, disk and overlapping runs, merges, and keeps the dashboard. |
