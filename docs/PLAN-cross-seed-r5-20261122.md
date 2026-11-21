# R5 固定装置任务开启多场景确认（cross-seed）——审计和方案

日期：2026-11-22　标准：[cross-seed-confirm.md v2.4](../../../standards/cross-seed-confirm.md)、[seed-screening.md](../../../standards/seed-screening.md)
基线：attentionbench/baseline-20261015 @ fa2d1df　分支：attentionbench/cross-seed-r5-20261122

用户 11-22 同意："可以的 开始做"——R5 任务也默认开多场景确认。

## 1. 审计结论（改代码之前）

加跑场景的配置由 `dev_agent_cross_seed.build_block()` 生成：复制自己 seed 的配置，改 `seed`、`global_random_seed`、`scene_reset_seed`（有就改）、`scene_contract`（有就换成池子契约）。

### (a) R5 场景在别的 seed 上能不能正确搭起来

- R5 配置（`openarm365_dev_v2/dev_config.py:249-252`）带 `scene_reset_seed=seed`、`fixture_scene_contract=contract_ref(task)`、`fixture_success_condition=success_ref(task)`、`execution_settings`（profile r5-fixture-20261031，fixture_telemetry_hz=20）。
- `build_block` 会把 `scene_reset_seed` 改成新 seed（`dev_agent_cross_seed.py:343-344`）。R5 配置里**没有** `scene_contract`，所以第 345 行的分支不走，`fixture_scene_contract` 原样保留。这是对的：它按任务选文件，和 seed 无关（`fixture_contract.py:27-28`）。
- 执行器 reset 时的 `validate_reset`（`fixture_contract.py:51-72`）只要求 seed 在 101–125，再按任务查装置类和开局状态，和 seed 无关。
- `execution_settings`（R5 profile + telemetry）原样复制，正确。
- **没有缺口**，但 (c) 的校验器会拒一部分 seed。

### (b) 每个加跑 seed 有没有原生成功条件

- `native-criteria-v1.json` 是按新池子生成的（其 `pool_sha256` = fd2d182b… = 现行 `cross-seed-pool-20261122.json` 的 sha256），规则是 `attentionbench-fixture-success-v2`，即 R5 的判定。
- 13 个 R5 任务池子里的每一个 seed 都有条目，缺 0 个。提取出错的只有 close_blender_lid 106/107/111/117（rank-deficient Hessian），这 4 个本来就不在池子里。
- `for_manifest()`（`dev_native_criteria.py:136-144`）本来就会给每个候选 seed 冻结条件，只是 R5 run 没有 `cross_seed` 块，所以没用上。
- **没有缺口**（打开开关后自动生效）。

### (c) 池子里的 seed 对 R5 是否有效

`dev_fixture_tasks.validate()`（`dev_fixture_tasks.py:24-29`）只接受 `PILOT_SEEDS[task]` 里、且不在 `fixture-product-seeds.json` 排除表里的 seed。所有 R5 任务的 PILOT_SEEDS 都是 101–125；排除表里有 5 对（原因都是 `start_state_collision`，10-31 phase2d 证据）。其中 5 对都在新池子的"待定"档里：

| 任务 | 池子里有、R5 校验器拒绝的 seed |
|---|---|
| open_cabinet | 101、103 |
| coffee_setup_mug | 104 |
| kettle_boiling | 103 |
| weigh_ingredients | 103 |

- `draw()`（`dev_agent_cross_seed.py:117-133`）不知道 R5 校验器，会把这些 seed 抽进候选。抽到后，执行时 `dev_planner_memory.memory_scope()/context()` 调 `validate_contract()` → `validate()` 会报错（`dev_planner_memory.py:43-45, 99-101`），变成环境错误、浪费一次重抽。
- **缺口 G2**：R5 run 抽签前要按 `dev_fixture_tasks.validate()` 去掉这些 seed（不改校验器，不改池子文件）。去掉后每个任务剩余 seed 都远多于 2 个（最少的 open_cabinet 剩 23 个），没有任务因此掉到"池子不足 2 个"。
- 非 R5 卡片（open_cabinet、pick_place_counter_to_cabinet 的普通卡、pick_place_counter_to_sink）不走这个过滤，抽签结果和现在逐字节相同。

### (d) "完全可见" + 每个加跑场景跑 Eval

- 开关：`dev_experiment.py:384` 的 `not fixture` 使 R5 run 不生成 `cross_seed` 块。**缺口 G1**。
- 加跑场景的公开成功条件：R5 run 的 `success_conditions` 只给自己的 seed 冻结（`dev_experiment.py:403` 对 fixture 返回 `{}`，`405-407` 只用 `for_configs(configs)`）。加跑场景的 Eval 在 `dev_agent_loop.py:669` 按 `task:seed` 找条件，R5 会找不到 → Eval 不带固定装置成功规则（`eval_rule='none'`）。**缺口 G3**：R5 也要把加跑 seed 的配置一起交给 `for_configs`（`dev_fixture_success.load` 按任务出规则，只填 seed）。
- 执行记录、诊断、画面的发布（`dev_agent_loop.py:194-201`）、`task.json` 的 `scenes` 字段（`scenes_for`）、页面（`ui/live.js`、`ui/lite_model.js`）都只看 `cross_seed` 块，不区分 R5，**没有缺口**。
- 小问题（不改）：`dev_agent_loop.py:677` 给加跑场景 Eval 的标签写 `'container'`，R5 场景实际是固定装置规则。只影响私有记录里的标签文字，不影响判定，不在这次范围内。

### 其他

- SDK 封签 `dev_sdk_seal`（`dev_tasks.py:167-176`）不含 seed，复制配置后封签仍成立（非 R5 的加跑一直如此；真实检查里再确认一次 R5）。
- 和另一个会话（oracle 感知、目标物体名字怎么给 Dev，task.json/observation 一带）的重叠：本次只改 `dev_experiment.py` 的开关和条件冻结两处、`dev_agent_cross_seed.py` 的抽签过滤，不碰 task.json 内容和 observation。

## 2. 改法

1. G1：`dev_experiment.py:384` 去掉 `not fixture`。
2. G2：`build_block` 对 R5 配置（`curobo_v2.fixture_interaction.config_enabled(primary)`）在抽签前去掉 `dev_fixture_tasks.validate(task, seed)` 拒绝的 seed；被去掉的 seed 记进块里（`r5_rejected`），方便核对。非 R5 不变。
3. G3：R5 run 冻结 `success_conditions` 时加上加跑 seed 的配置。
4. 标准 cross-seed-confirm.md 的"默认"一行在代码合入后由 hub 更新（"代码还没改"→已改）。

不放宽任何物理或有效性检查：校验器、排除表、池子文件、reset 校验都不动。

## 3. 测试和真实检查

定向测试（Codex 写，Claude 复跑）：`test_cross_seed.py`、`test_native_criteria.py`、`test_fixture_set_aside.py` 68 passed。附带跑了 `test_dev_agent_configuration.py`、`test_task_presets.py`、`test_dev_fork.py`：62 passed、1 failed。失败的是 `test_agent_memory_admission_refused`（`KeyError 'artifact_dir'`），在没改过的 fa2d1df 上一样失败，原来就有。

真实检查（11-22，直接调用，不经过 8769 和 qifei）：
- 用分支代码调 `dev_experiment.create` 建 turn_on_microwave 101 的 R5 Agent v2 run：候选 105/103/104/102（全是"可行"档），`r5_rejected=[]`，池子 fd2d182b；101–105 都有 native_criteria 和 success_conditions。
- 用 `make_run_one` 走真实执行器，在 seed 105 上跑只观察的初始 policy（`vision_observe.py`）。reset 收据显示 seed 105、布局 11/风格 34、`fixture_scene_condition.matched=True`（fixture_reset_rules，fixture-pilots-v1 契约）、R5 profile；12 次 SDK 调用；native 判定 `evaluated=true`、规则 `attentionbench-fixture-success-v2`、`native_success=false`（只观察，本来就该失败）；outcome=`fail`（算代码失败，不算环境错误），耗时 66 秒。
- 第一次运行用错了 harness 解释器（maniskill 的 Python 3.11），沙箱拒绝启动，报 `agent sandbox: /usr/bin/python3 is Python 3.10 without NumPy, and the harness NumPy is built for Python 3.11`，最后成了 `completion_evidence_unavailable` 环境错误。换成 8769 用的 `~/.cache/tidybot-attention/venv`（3.10）后正常。这是启动方式的问题，和这次改动无关。
