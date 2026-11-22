# 报告：Remote 仿真令牌从 1 个改成 N 个（分支 sim-tokens）

2026-11-23。分支 `sim-tokens`（从 HAIL-Bench main 拉出，已合入最新 main c0f8c1b）。**没有合进 main，没有推 main，没有动线上。**
依据：`docs/REPORT-qifei-sim-capacity-20261122.md` 第 3 节（所有"同一时间只有一个仿真"的地方）和第 7、8 节（实测）。
遵守的标准：git-workflow v1.2、codex-usage v1（后端由 Codex 写，我审）、page-performance v1、ui-style v1（页面文案我自己改）。

## 1. 改了什么

### 1.1 令牌：`benchmarks/attention_harness/sim_timeshare.py`

- 每个执行拿到令牌时持有两把锁：`sim.lock` 的**共享锁**，加上 `sim.lock.0 … sim.lock.<N-1>` 里空闲一个的**独占锁**。
- 外部工具（测量脚本等）对 `sim.lock` 加独占锁时，所有名额都拿不到；反过来，只要有一个名额被占，外部独占锁也拿不到。
- 排队还是同一个 SQLite 文件（`sim.lock.queue.sqlite3`、`tickets` 表），新增两列 `mode`、`slot`（迁移在 `BEGIN IMMEDIATE` 里先查 `PRAGMA table_info` 再加，多进程同时启动也安全）。
- 先来先发（按执行）。一个 run 用完再要，排到队尾，和原来一样。
- `ahead` 的新含义：排在你前面、还能拿名额的人数，减去空闲名额（最小 0）。旧含义把持有者也算 1 个。
- 等待原因写进状态：`slots_full`（满了）、`line`（前面有人）、`run_cap`（本 run 已占满上限）、`gpu_memory`（显存不够）、`host_lock`（外部工具或旧代码独占着）。
- `Grant.keep()` 语义不变：执行超时、仿真器可能还在跑时，两把锁都留到进程退出；票据也保留，所以这个名额在队列里一直算"占用"，直到进程退出。

### 1.2 显存检查

- 只在"已经有名额被占"时检查：`空闲显存 − 2.8 GB × 最近 90 秒内发出的名额数 ≥ 3 GB` 才发。
- 减去最近发出的名额，是因为仿真器拿到令牌后约 40 秒才占满约 2.8 GB，否则连着发的几个会看到同一个空闲值。
- **主机上一个名额都没占时，不查显存，直接发**（我的提议，依据容量报告第 4 节"第 1 个永远发"）：保证不会比现在的"一次一个"差；后台作业吃显存时也不会让所有人永远排着。
- 读 `nvidia-smi --query-gpu=memory.free`，多块卡取最小值，缓存 2 秒；读不到（没有 nvidia-smi 等）就不查，不挡执行。

### 1.3 名额数和每个 run 的上限

- `--sim-slots`（默认 **4**）、`--sim-per-run`（默认 **2**），加在 `ui_server.py`、`daily_dev_v2.py`（worker 参数）、`remote_gateway/deploy/run_host_harness.py`；两个 unit 模板 `ab-harness-campus.service.in`、`ab-harness-test.service.in` 都显式写 `--sim-slots 4`，并加了测试保证两边一样。
- 没有 `--sim-lock` 时传这两个参数会报错。
- **每个 run 最多同时占 2 个**，理由：
  - cross-seed v3 一次提交跑 3 个场景。场景 1 先跑完（broker 里那次执行），场景 2、3 现在**在 Remote 上并行跑**，正好 2 个；
  - 上限 2、名额 4，至少能同时容纳 2 个 run 在执行，一次提交占不满全部名额；
  - 被上限挡住的票据不挡后面别的 run（跳过它，后面的人能用空闲名额）。
- 为了场景 2、3 并行，`dev_agent_ledger` 的 `side_begin/side_end`、`sim_wait_begin/sim_wait_end` 改成可重入（内存里计数，最外层才写数据库），两段重叠的时间只算一次。

### 1.4 页面和网关

- harness 的 `/api/runs` 多一个 `sim`：`slots`、`per_run`、`in_use`。`in_use` 是整台主机正在跑的仿真数（两个 harness、cross-seed 场景、旧代码的独占票据都算），用只读 SQLite 连接读队列，不建文件、不写、不读 GPU。
- `remote_gateway/policy.py`：`board()` 的 `robot` 多了 `executing`（所有正在执行的 run）、`sim_slots`、`sim_per_run`、`sim_in_use`；`running` 保留（第一个正在执行的），给旧页面用；`robot_state()` 带上等待原因。
- 页面文案（英文，复用现有样式，只改字和数字）：
  - 侧栏标题 `One robot · 3 of 5 runs open` → `2 of 4 simulators in use · 3 of 5 runs open`；
  - 状态牌 `On the robot` → `Executing`；`Waiting for robot · 1 ahead` → `Waiting for a simulator · 1 ahead`；显存不够时 `Waiting for GPU memory`；本 run 占满上限时 `Waiting · its other scenes are executing`；
  - 排队说明 `… take turns on the robot` → `Up to 5 runs are open at once; up to 4 of them execute at the same time.`；
  - 启动行、平铺列表的 `One robot` 行同样改；
  - 旧网关没有 `sim_slots` 时，页面保持原来的 `One robot` 写法；本机 8769 / demo 大厅的写法不变。
- `dev_agent_broker.py`：去掉 "the host's one robot"；`sim-token.json` 等待时写 `reason`、`slots`，执行时写 `slot`、`slots`。run 页的阶段文字：`waiting for a simulator` / `waiting for GPU memory`。

### 1.5 模拟测试工具

- `remote_gateway/simtest/fake_harness.py`：N 个令牌（`--sim-slots`）、每 run 上限（`--sim-per-run`）；违规改成"同时执行数超过 N"或"一个 run 超过上限"。
- `run_sim.py`：断言改为"同时执行不超过 N"，并要求真的看到并发（峰值 > 1）。
- `monitor.py`、`timeshare_probe.py`：能列出 `sim.lock.<i>` 的持有者，仍然只读不加锁。

### 1.6 本机 8769

不用 `--sim-lock`，不会构造 SimToken；场景 2、3 仍按顺序跑；页面走非共享大厅。行为不变（有测试）。

## 2. 新旧代码共用一把锁怎么处理

线上 8870 跑旧代码（一个 `sim.lock` 独占锁），staging 8860 跑新代码，**两者用的是同一个 `/home/qifei/ab-remote-data/sim.lock` 和同一个队列文件**（qifei 上已装的 unit 确认过）。新设计本来就兼容，所以**没有给 staging 单独的锁路径**：

| 情况 | 结果 |
|---|---|
| 旧代码在执行（持 `sim.lock` 独占） | 新代码拿不到共享锁，等待，原因 `host_lock` |
| 新代码有任何名额在用（持共享锁） | 旧代码拿不到独占锁，等待 |
| 旧代码的票据排在新票据前面 | 旧票据没有 `mode`（NULL），新代码把它当"独占屏障"，排在它后面的新票据都等，旧的不会被饿死 |
| 新票据排在旧票据前面 | 旧代码本来就等"所有比它早的票据走完"，新加的列它不读 |

（这次在 qifei 上的实测没有用 staging，而是在私有环境里用了单独的锁，见第 4 节；所以下面这张表在 qifei 上还没实测，只有测试覆盖。）

所以新旧混用时，两边的执行**不会重叠**：线上的执行和 staging 的执行在显存上不会叠加；staging 内部最多 N 个并行，并且有显存检查。代价：staging 实测期间，线上 run 的执行要等 staging 的执行做完（只延后，不出错）。有专门的测试（`test_legacy_ticket_is_exclusive_and_served_before_newer_shared_tickets`，用旧算法的副本和新代码一起跑）。

队列表加的两列留在共享文件里，旧代码只按列名读写，不受影响。

## 3. 测试

只跑覆盖改动的测试，和 main 比较**失败测试的名字**。

| 测试 | main（基线） | sim-tokens（合入最新 main 后） |
|---|---|---|
| pytest：sim_timeshare ×2、remote_gateway simtest/policy/abctl/gateway/campus、prespawn、cross_seed*、ledger*、dev_agent_view*、ui_projection*、daily_dev_v2* | 4 个失败 | 596 通过，4 个失败，**名字和 main 完全相同** |
| node UI 测试（全部 `tests/*.cjs`） | 399 通过 / 43 失败 | 400 通过 / 43 失败，**失败名字和 main 完全相同**（多的 1 个是新测试） |
| qifei `abctl test sim-tokens` | — | 网关测试 444 通过；UI 测试没有新的失败 |

main 上原有的 4 个失败（不是这次造成的）：`test_the_probe_owner_has_no_six_hour_limit_on_remote_and_keeps_it_locally`、`test_the_agent_loop_passes_the_switch_from_prespawn_allowed`、`test_memory_cross_seed.py` 里 2 个。

新加的测试：N 个并发、第 N+1 个等待且 ahead 正确；显存不够不发（但主机空闲时第 1 个照发）、预热预留；外部独占锁挡住全部名额、名额在用时外部独占锁拿不到；每 run 上限（被挡的不挡别人）；新旧代码混用；keep() 两把锁都保留；10 个进程同时要令牌不超过容量、都轮到；场景 2、3 在 Remote 并行、在本机不并行、结果按场景顺序处理；账本时间可重入；主机占用数只读统计；大厅列出 3 个正在执行的 run；页面文案（多名额、等待原因、旧网关兼容）。

### 页面性能（page-performance v1）

qifei 上 `abctl` 还是旧版，`abctl test` 没跑性能闸门，我用新版 abctl 的同一条命令手动跑了 `perf_check.py`（最大的 3 个已结束 run，临时缓存目录，用完删掉）：

| run | main c0f8c1b 冷 / 热 | sim-tokens 冷 / 热 |
|---|---|---|
| devexp-58d9ee52… | 0.49 / 0.24 s | 0.45 / 0.25 s |
| devexp-238af89a… | 0.48 / 0.30 s | 0.47 / 0.30 s |
| devexp-1e6b2134… | 0.52 / 0.29 s | 0.52 / 0.28 s |

`/api/runs` 约 0.04 s。都在预算内，和 main 没有差别。两边都报同样的"违规"：这 3 个 run 的 cell view 返回 HTTP 409，**main 上一样**，不是这次造成的（列在第 6 节）。

## 4. qifei 实测（私有测试环境，不是 staging）

staging（8860/8862）当时被 yishao 占着（分支 yifei，11-22 02:27 起），按要求没有抢。中控台改让我在 8880/8882 起一套私有测试环境：

- 代码：`abctl test` 建的 release `debfe74b7652`（= sim-tokens 合入最新 main 后，比推上去的最新提交只少报告文档）。
- harness 8880（`run_host_harness.py … --sim-slots 4 --sim-per-run 2`）、网关 8882；数据、邀请码、账号都在单独的 `~/simtok-test`；模型 key 按线上方式从 stdin 读。
- **仿真锁用单独的 `~/simtok-test/sim.lock`**，不和线上、staging 互相卡。代价是测试中的执行可能和线上执行同时占显存，所以：开测前确认线上 0 个执行、没有部署进程；测试全程每 5 秒看线上队列，有真实执行就停（全程没有发生）。
- 没改 systemd 单元、没改 gateway.json，没有 `abctl deploy`。

做法：两个测试账号开 3 个 run（任务 pick_place_counter_to_sink，seed 102，Dev/Eval/Advisor 都是 parcc/GLM，cross-seed v3），qifei 上每 5 秒记录：我的队列里正在执行的票据数和名额号、等待数、线上队列执行数、显存。

| 项 | 结果 |
|---|---|
| 时间 | qifei 12:35:53–12:58:07（约 22 分钟，267 次采样） |
| 同时执行数分布 | 0 个 103 次、1 个 60 次、**2 个 67 次、3 个 37 次**；峰值 3，三个不同的 run 同时在名额 0、1、2 上 |
| 线上队列执行数 | 全程 0 |
| 显存（有执行时最高） | 16.5 GB / 32.6 GB。开测时筛查作业占约 20 GB，它看到 3 个 run 后自己从 9 个进程缩到 1 个 |
| 执行结果 | 共 20 次执行，**没有一次是环境或并发问题**（`infrastructure_failure` 全空，无 env_error/timeout）：completed 9、completed_with_rejections 2、failed 9。9 个 failed 都是 GLM 写的代码自己报错（`AttributeError: 'DetectionValue' object has no attribute 'get'` 这类） |
| harness 日志 | 没有 Traceback 或错误 |
| 大厅数据 | `/api/lobby` 返回 `2 of 4 simulators in use · 3 of 5 runs open`，两个 run 显示 Executing、一个 Writing code；`sim-token.json` 写了 `slot`、`slots: 4` |
| 收尾 | 3 个 run 通过网关正常停止（cancelled）；harness、网关、监控进程都关了，8880/8882 已释放；`~/simtok-test`（1.0 GB）已删；本机隧道和浏览器标签已关。`releases/debfe74b7652` 是 abctl 管的，没动 |

**没在 qifei 上测到的：**
- **场景 2、3 并行和每 run 上限 2**：约 20 分钟里 3 个 run 都没交出正式版本（GLM 一直在试），所以没触发 cross-seed。这部分只有单元测试和多进程测试覆盖。
- **显存检查真的挡住发令牌**：测试中显存一直够，没触发 `gpu_memory` 等待。同上，只有测试覆盖。
- **新旧代码共用同一把锁**：因为用的是单独的锁，qifei 上没实测，只有测试覆盖（第 2 节）。staging 空出来以后可以用 `abctl stage sim-tokens` 补测。
- **页面截图（ui-style）**：现在默认的侧栏是按任务分组的平铺列表，不显示大厅顶部那块（`One robot …` / `N of 4 simulators in use …` 所在的位置），所以这次改的文字在默认页面上看不到，只在 Queue 视图和旧版分组侧栏里出现。我核对了 `Lobby.pinnedHtml()` 的输出，但没有截到浅色、深色对比图。

另外，qifei 磁盘测试前 128 GB，测试后 120 GB。我的测试目录只有 1.0 GB，而且已经删了，下降的部分是同时在跑的其他作业占的。

（第 4 节里"没在 qifei 上测到的"前三项，大部分在第 4b 节的正式 staging 上补测了。）

## 4b. 正式 staging 实测（8860 + 8862，和线上共用一把锁）

用户同意后（经中控台转达，11-23：yishao 的 staging 约 11 小时没动、没有 run），把最新 main 5363cba 合进 sim-tokens（d9dc2b7），用 `abctl stage sim-tokens` 换上 staging。staging harness 的锁是 `/home/qifei/ab-stage-data/sim.lock`，线上 8870 的锁是 `/home/qifei/ab-remote-data/sim.lock`，后者是指向前者的链接，**是同一个文件、同一个队列**，所以这次正好测了新旧代码共用一把锁：线上跑旧代码（5363cba，单个独占锁），staging 跑新代码。

做法：两个测试账号开 4 个 run（同一任务、seed 102）：1 个 Dev 用 Lab Codex gpt-6.1-sol，3 个 Dev 用 parcc/GLM；Eval/Advisor 都是 GLM；都是 cross-seed v3。qifei 上每 5 秒只读记录共享队列：staging 的名额票据（mode=shared）、线上旧代码的票据（mode 为空，分"已拿到"和"在等"两种）、各 run `sim-token.json` 里的等待原因、显存。规则：只要线上旧代码出现票据（拿到或在等），立刻停测。

| 项 | 结果 |
|---|---|
| 时间 | qifei 13:38:17–14:14:13（36 分钟，432 次采样） |
| 同时执行数分布 | 0 个 135 次、1 个 168 次、**2 个 103 次、3 个 26 次**；峰值 3（名额 0、1、2），**没到 4**：4 个 run 的思考时间差别大，没碰上同时 4 个 |
| 每 run 上限 | 同一个 run 最多同时占 **2** 个名额（14:03:01–14:03:26，run c85d06 占名额 0 和 1） |
| 场景 2、3 并行 | run c85d06（GLM）交了正式版本 v0001：两个加跑场景（seed 108、101）**14:03:00.29 和 14:03:00.30 同时开始**，14:03:20 结束。两个场景的结果分别是 `policy_error` 和 `fatal_sdk_error`（都是策略代码的问题，`infrastructure_failure: False`） |
| 线上旧代码 | 线上票据全程 0（没拿到过、也没在等），线上 8870 没有用户 run 执行，没触发停测 |
| 显存 | 有执行时最高 15.8 GB / 32.6 GB；**没触发 `gpu_memory` 等待**（开测时筛查作业占约 20 GB，看到 4 个 run 后自己缩了） |
| 执行结果 | 41 次执行（含 2 次加跑场景），**环境/基础设施问题 0**：completed 13，其余都是 Dev 代码报错（execution_failed 26、policy_error 1、fatal_sdk_error 1） |
| 日志 | staging harness 日志和 `ab-harness-test` 的 journal 里没有 Traceback |
| Codex run | 9c337e（gpt-6.1-sol）执行了多次，36 分钟里没交正式版本 |
| 页面 | 启动画面：`simulators · 3 of 4 in use · 4 of 5 runs open`（和原有启动行同样式）；分组侧栏顶部：`2 OF 4 SIMULATORS IN USE · 4 OF 5 RUNS OPEN`，两个 run 显示 `Executing`，浅色、深色都正常。但这一行在侧栏里**折成了两行**（原来的 `One robot · 3 of 5 runs open` 是一行），所以改短为 `2/4 simulators · 4/5 runs open`（提交 0c5f808），在页面里实测是一行（高度 26 px → 13 px）。这次改短没有重新上 staging |

收尾：
- 4 个 run 通过网关停止（cancelled），worker 全部退出，共享队列清空。
- **`abctl stage yifei` 换回了 yishao 的分支**。注意：yishao 原来跑的是 `7a32a88`，yifei 分支后来多了他自己的两个提交（02:36 数据目录改名、03:05 服务改名），所以现在 staging 跑的是 yifei 最新的 **`6f38b3b`**；`abctl stage` 显示 "by qifei"（共用账号），不再是 "by yishao"。
- 删了我的监控目录 `~/simtok-mon`；本机隧道、浏览器标签、本地 cookie 和邀请码都已删。
- **没删**：staging 数据目录里这 4 个测试 run 的数据（`~/ab-stage-data/runs/devexp-*`，共 1.5 GB：42da977c… 520M、703c3649… 580M、71487f15… 78M、ac540598… 299M）。开测前那里是空的。删不删由用户定。
- 磁盘：这一轮开始时剩 122 GB，结束时 111 GB；我的 run 只占 1.5 GB，其余是别的东西在涨，没查。

仍然没测到：同时 4 个执行（只测到 3 个）、显存不够时排队（没触发）。这两项只有自动测试覆盖。

### 4c. 3 个场景（cross-seed v3）在 Remote 上跑通

run `devexp-42da977c0d13587772c85d06`（Simtok-A 的第 2 个 run，Dev 是 parcc/GLM）在 staging 上交了两个正式版本 v0001、v0002。依据是这个 run 的账本 `ledger.sqlite3` 表 `v2_versions`、`ws/versions/<v>/scenes.json`、`private/cross-seed/<v>.json`，以及每个加跑场景自己的执行目录。

**v0001：完整走通 3 个场景**

| 场景 | 种子 | 执行 | 仿真器判定 | Eval |
|---|---|---|---|---|
| 1（自己的场景） | 102 | `executions/e000011` | failed | failed："The run did not demonstrate successful pick-and-place…" |
| 2 | 108 | `cross-seed/v0001/108`，46.5 s，`policy_error`（策略代码 `AttributeError`） | failed | failed（rule none）："Execution failed before any skill work…" |
| 3 | 101 | `cross-seed/v0001/101`，69.1 s，`fatal_sdk_error` | failed | failed（rule container）："The printed execution evidence is empty…" |

- 账本记录：`scenes_passed 0 / scenes_total 3`，`scenes_verdict failed`；cross_seed `required 3, extra 2, passed 0, failed 2, state failed`。也就是 **k/3 = 0/3**（Dev 写的代码在 3 个场景都没完成任务，这是模型的问题，不是环境问题：两个加跑场景都是 `infrastructure_failure: False`，`errors: []`）。
- **场景 2、3 是并行跑的**：两个执行目录在 qifei 14:03:00.286 和 14:03:00.298 同时建立，分别在 14:03:46 和 14:04:07 结束；监控里 14:03:01–14:03:26 这个 run 同时占着名额 0 和 1。加跑部分总共 123.6 s（含两个场景的 Eval），两个场景顺序跑的话光执行就要 115.6 s。

**v0002：执行完了，但两个加跑场景没有 Eval，原因是我停 run**

- 场景 1 有 Eval（failed）；场景 2（108）、3（101）都执行完了（49.3 s、55.8 s，14:13:58 同时开始），但发布时报 `Scene publication failed: TimeoutError: recording_export_timeout`，所以 Eval 是 `unavailable`。账本记录 0/3。
- 原因：我在 qifei **14:14:27** 通过网关停了这个 run（网关 audit 日志里的 cancel），而这两个场景 14:14:47–14:14:52 才跑完。发布录像的循环每一帧都会检查 run 是否在关闭（`dev_agent_broker.py` 第 502 行 `self.closing.is_set()`），发现在关闭就报这个错。所以是停 run 打断的，和并行无关；v0001 没被打断，Eval 都在。

Codex（gpt-6.1-sol）那个 run 在 36 分钟里没有交出正式版本，所以 3 个场景都由 GLM 的 run 验证。

## 5. 还没做的事

- **筛查作业的显存预留**（`~/task-screen-pp-20261122/tools/driver.py`，在 qifei 上、不在仓库里，按要求没改）：现在按 run 数预留（`abctl status` 的 "executing N worker(s)" 数的是开着的 run）。应改成按"正在执行的仿真数 + probe 常驻仿真数"各约 3 GB 预留。正在执行的仿真数可以直接读 `sim.lock.queue.sqlite3` 里 `granted_at` 非空的票据（只读，同 `sim_timeshare.in_use()`），probe 常驻数按开着的 run 数算。`standards/qifei-background-jobs.md` 里"每个 run 预留约 6 GB"也要跟着改（标准要用户点头）。
- **qifei 的 systemd 单元**：仓库里的模板加了 `--sim-slots 4`，但 qifei 上装着的单元没改（用户说可以之前不改）。不改也能用：`run_host_harness.py` 默认就是 4。
- **合进 main 之后**：线上 8870 也换成新代码，两边都是 4 个名额。届时最坏显存账（5 个 run 都有常驻 probe + 4 个执行）约 28.6 GB / 32.6 GB；筛查作业在跑时靠显存检查兜底。
- cross-seed 场景 2、3 执行时，run 自己的 `sim-token.json` 不写"executing"（和原来一样），所以这个 run 在大厅里显示 "Writing code"；但侧栏的 "N of 4 simulators in use" 用主机队列统计，数字是对的。

## 6. 顺带发现（不在本次范围）

- `perf_check.py` 在 qifei 上对最大的 3 个已结束 run 的 cell view 都得到 HTTP 409，main 上一样。可能和容量报告第 6 节的"已结束 run 的 config 指向已清理的 release"有关，没查。这会让部署性能闸门一直拒绝部署。
- qifei 自动部署 11-22 11:45 部署 83a7dec 失败并回滚（"PARCC key in campus harness"）。
