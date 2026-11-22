# 报告：qifei 能不能同时跑 2–3 个仿真执行（只测量，不改动）

2026-11-22（qifei 本地时间 11-21 23:14–23:38）。线上 release `3a38f26edd6d`。用户 11-22：“可以 你去测一下”。

## 结论

- **可以开到 2 个，3 个也测通了，但余量很小。** 3 个执行同时跑时，每个执行的结果和单独跑完全一致，耗时只多 3–6%，吞吐量约 2.8 倍。代价是显存峰值到了 30.5 / 32.6 GB，只剩约 2 GB。
- **建议：先开 2 个令牌。** 如果要开 3 个，要先补两样东西：发令牌前检查空闲显存，以及在显存账里算上 probe 常驻的仿真器（见第 4 节）。
- 显存紧的主要原因不是仿真器本身，而是后台筛查作业（task-screen-pp 的 IK 阶段，9 个 cuRobo 进程，约 20 GB，GPU 利用率 96–99%）。qifei 自己的常驻服务只占约 3.9 GB。任务说明里“约 24 GB 已被其他服务占用”，其中大约 20 GB 是这个筛查作业。

## 1. 一次真实执行用多少资源

方法：用线上 release 的代码路径 `Executor.execute`，也就是 `make_run_one` 和 broker 每次执行调用的同一个入口。场景是 `pick_place_counter_to_sink` 102。config 用线上代码的 `dev_experiment.create` 在临时 store 里生成，selection 取自线上 run `devexp-238af89a…` 的 selection.json。策略取该 run 的 e000059（真实 Dev 策略，原本 29 次 SDK 调用、成功）。因为 `sensors.find_objects` 已从 SDK 移除，把它换成了该次执行打印的物体坐标常量。所以这次 native 结果是失败，但它照样走了完整的仿真、规划、沙箱链路，确定性比较不受影响。每秒采样一次：nvidia-smi（compute 和图形两类进程）、`nvidia-smi pmon`、/proc 里每个进程的 CPU 和 RSS。测量全程持有主机的 `sim.lock`（SimToken），每次开始时队列为空、`abctl status` 显示 executing 0。

一次执行有 4 类进程，全部按执行独立启动，执行结束就退出：

| 进程 | 显存 峰值 / 平均 | CPU 核 平均 / 峰值 | 内存 RSS 峰值 | 在场时间 |
|---|---|---|---|---|
| cuRobo 规划器（curobo-env，`curobo_v2/native_worker.py`）| 1496 / 约 1095 MB | 1.0 / 7.3–9.0（warmup 编译时爆发）| 3.35 GB | 约 170 s |
| 仿真 worker（`openarm365_dev_v2.worker`，MuJoCo EGL 渲染，图形进程）| 1274 / 约 1130 MB | 0.22 / 约 2 | 2.3 GB | 约 195 s |
| 策略沙箱（bwrap + /usr/bin/python3）| 0 | 约 0 | 0.04 GB | 约 130 s |
| executor 本身（envs/ui）| 0 | 约 0 | 0.15 GB | 全程 |
| **合计** | **峰值 2.77 GB，平均约 2.05 GB** | **平均约 1.3 核，峰值约 10 核** | **约 5.7 GB** | — |

- 单次耗时：202 s 和 216 s（两次单独跑，平均 209 s）；14 次 SDK 调用，464 个控制步。
- 时间主要花在规划器：200 s 里有 146 s 在规划器 HTTP 调用上，其中 warmup 6 次共 88 s，plan 27 s，fk 18 s，ik_path 9 s。
- 这些进程的 GPU SM 占用平均 20–28%，峰值 63–98%；同一时间其他进程（筛查作业和常驻服务）合计约 87–89%。
- 规划器不是共享的长驻服务。每次执行由仿真 worker 启动一个规划器服务进程，执行期间它还会起约 10 个短命子进程。端口是 `127.0.0.1:0` 临时绑定，fd 传给子进程，每次执行有自己的 nonce 和 token。
- prespawn 在 Remote 上总是关闭（`dev_agent_prespawn.prespawn_allowed`：有 sim_lock 就返回 False），所以不占额外显存。

## 2. 2 个、3 个同时跑

做法：临时目录 `~/sim-capacity-20261122`，每个执行有自己的目录；不碰线上服务；全程持有主机 `sim.lock`，保证不和真实 run 的执行重叠。代码直接从线上 release 目录只读加载，没有拷贝副本，原因见第 5 节。

| 情况 | 每个执行耗时 | 比单独跑慢 | 吞吐 | 主机显存峰值 | 主机 load1 峰值 | 可用内存最低 |
|---|---|---|---|---|---|---|
| 单独 ×2 次 | 202 s、216 s | — | 1 个 / 209 s | 26.7 GB | 18.4 | 97.7 GB |
| 2 个同时 | 233 s、233 s | +8%（对 216 s）/ +12%（对平均 209 s）| 2 个 / 235 s（1.8 倍）| 28.0 GB | 11.6 | 94.7 GB |
| 3 个同时 | 221 s、222 s、216 s | +2–6% | 3 个 / 223 s（2.8 倍）| **30.5 / 32.6 GB** | 14.1 | 89.4 GB |

- 每个执行的显存在 2 个、3 个时和单独跑一样（峰值都是 2770 MB）。互相之间没有显存或 CPU 上的干扰，慢的那几秒基本是筛查作业负载的波动。
- 主机 GPU 利用率全程 96–100%，是筛查作业占的。我们的数字都是在这个负载下测的，真实 run 现在也是这个处境。

**结果正确性：7 次执行完全一致**（单独 2 次，2 并发 2 次，3 并发 3 次）。比较时去掉了时间、request_id、路径这类每次都不同的字段：

| 比较项 | 7 次结果 |
|---|---|
| native-physics（11600 个状态：qpos、qvel、接触、tcp）| 都是 `00d56d913f06…` |
| SDK trace（14 个事件）| 都是 `a84b3381f3fe` |
| 策略 stdout | 都是 `5765c7ba70be` |
| 最终公开观测 | 都是 `885429135cc4` |
| native_result | 都是 `340c55b2bab3`（native_success False）|

**干扰检查：**
- 端口：规划器每次临时绑定端口，没有冲突。
- GPU 显存不足：没有。我们的执行全部 completed；筛查作业日志里也没有 OOM 或 CUDA 错误。
- 固定路径：只有一个，`MUJOCO_LOG.TXT`（见第 3 节）。
- 锁：只有 `sim.lock`，以及 dev-local 规划器快照目录的 flock（见第 3 节）。
- 筛查作业的反应：它把我们的规划器算成“其他 IK 作业”，自动从 9 个 worker 缩到 6–7 个，退出码 rc=3 表示在下一个 seed 前按停止标志退出，属于正常让路。测试期间它有几个 seed 记为 `pending:timeout`（step_timeout），这类结果会在它的 p2to 阶段复查；这些超时可能部分是被我们挤慢的。

## 3. 哪些地方假设“同一时间只有一个仿真”

| 位置 | 现在的假设 | 多令牌时要做什么 |
|---|---|---|
| `benchmarks/attention_harness/sim_timeshare.py` `SimToken` | 一个 flock（`/home/qifei/ab-remote-data/sim.lock`）加一个 FIFO 队列（`sim.lock.queue.sqlite3`）；`ahead` 把持有者也算作 1；其他工具锁住 `sim.lock` 就等于“机器人被占”| 改成 N 个名额：每个执行锁 `sim.lock.<i>` 里空闲的一个，同时对 `sim.lock` 加共享锁；外部工具仍对 `sim.lock` 加独占锁，就能挡住所有名额。`ahead` 改为“排在前面的人数减去空闲名额数”。`Grant.keep()` 的语义不变 |
| 两个 harness 共用一把锁 | `ab-harness-test`（8860，`--run-slots 3`）和 `ab-harness-campus`（8870，`--run-slots 5`）都用 `--sim-lock /home/qifei/ab-remote-data/sim.lock` | 名额数 N 必须两边一致：`ui_server.py`、`daily_dev_v2.py` 加 `--sim-slots`，同时改 `remote_gateway/deploy/run_host_harness.py` 和 `deploy/host/ab-harness-*.service.in` |
| `dev_agent_broker.py`（约 86、364–382 行）| 注释和状态写的是“the host's one robot”；`sim-token.json` 只有 waiting/executing 和 ahead | 逻辑不用改，文字和 `ahead` 的含义要跟着改 |
| `remote_gateway/policy.py` `board()` / `robot_state()` | `live = next(... 'executing')`：大厅只显示一个“在机器人上”的 run | 改成列出所有正在执行的 run，加上名额数；页面文案也要改（ui-style 标准）|
| `dev_agent_cross_seed.py:226` | 3 个场景按顺序跑，每个场景各取一次令牌 | 名额多了以后可以并行跑，但一次提交可能占满所有名额，需要一个“每个 run 最多占几个名额”的上限，保证公平 |
| `dev_agent_adapters.Prober`（probe 用的仿真器）| “只读 probe 不拿令牌”：每个 run 的 probe 自己有一个常驻的仿真 worker 加规划器，**现在就和执行同时在跑** | 显存账里要把它们算进去（未实测，按同样的进程推算，每个约 2.8 GB）。5 个 run 名额最坏可能有 5 个 |
| 测试：`tests/test_sim_timeshare*.py`、`remote_gateway/simtest/fake_harness.py` 和 `run_sim.py` 的 timeshare 检查 | 断言“同一时间只有一个 Try”，否则记为 violations | 改成断言“同时执行数不超过 N” |
| `standards/qifei-background-jobs.md` 和筛查作业 driver | 每个 run 预留约 6 GB；用 `abctl status` 的 “executing N worker(s)” 判断 run 数（它数的是 `daily_dev_v2 --worker` 进程，也就是开着的 run，不是正在执行的仿真）| 改成按正在执行的仿真数加 probe 常驻数预留，每个约 3 GB |
| `MUJOCO_LOG.TXT` | 仿真 worker 的工作目录是 release 根目录，MuJoCo 把警告追加写进 `<release>/MUJOCO_LOG.TXT`（每次建 EGL 上下文都会写一条 “OpenGL error 0x501 in or before mjr_makeContext”，单独跑也会写）| 多个仿真同时追加写，不影响运行；但会在线上 release 目录里留下一个不受版本管理的文件。可以考虑让 worker 换个工作目录 |
| dev-local 规划器快照目录 `deployments/openarm-dev-integration/dev-local/<key>` | 所有 run 共用，按内容寻址，用 `.lock-<key>` flock 保护 | 并发安全，不用改 |
| 临时目录和缓存 | 沙箱 `/tmp` 是 bwrap tmpfs；`XDG_CACHE_HOME`、`CUDA_CACHE_PATH`、`NUMBA_CACHE_DIR` 都在每次执行自己的 evidence 目录里 | 并发安全，不用改（代价是每次执行都要重新 warmup）|
| `abctl` 部署 | 等“没有 run 在执行”再切换 | 不用改 |

## 4. 建议

**令牌数：现在开 2 个。** 实测数字：每个执行最多慢 8–12%，吞吐 1.8 倍，显存最坏约 28 GB / 32.6 GB。

开 3 个的前提：
1. 发令牌前检查空闲显存，比如 `nvidia-smi` 空闲 ≥ 4 GB 才发第 2、3 个；第 1 个永远发，保证不会比现在差。
2. 筛查作业（以及 `qifei-background-jobs.md`）按每个执行和每个 probe 常驻仿真约 3 GB 预留，不再按 run 计。
3. 实测一次 probe 常驻仿真占多少显存；本次没测。

满足这些条件后，3 个的实测数字是：吞吐 2.8 倍，每个执行慢 2–6%，显存峰值 30.5 GB（当时筛查作业已经自己缩小）。

**要改的代码（hub 决定是否做）**：`sim_timeshare.py`（N 个名额加共享/独占锁）；`ui_server.py` / `daily_dev_v2.py` / `run_host_harness.py` / `ab-harness-*.service.in` 加 `--sim-slots`；`remote_gateway/policy.py` 的大厅显示；cross-seed 并行跑场景和每个 run 的名额上限（可选）；上面列出的测试；`standards/qifei-background-jobs.md` 改预留规则（标准要用户点头）。

**风险：**
- **显存不足（OOM）**：现在没有任何发令牌前的显存检查。筛查作业扩容、probe 常驻仿真、N 个执行加在一起会超过 32.6 GB；执行中途 OOM 大概率记为 env_error。这是最大的风险，所以第 1 条前提不能省。
- **GPU 算力**：GPU 现在被筛查作业占满。我们的执行只用 20–28% 的 SM，所以并发后变慢不多；但如果以后执行变成算力瓶颈，N 个之间会互相拖慢。
- **公平**：cross-seed v3 一次提交跑 3 个场景，如果允许并行，一次提交就能占满所有名额。
- **页面**：大厅和 run 页面现在都写“一台机器人”，不改会显示错。
- **没测到的**：成功路径（本次 native 失败，但链路完整）；replay_trim 和 Eval/Advisor（LLM 调用，不占 GPU）；筛查作业不在时的情况（按规则没有去暂停它；没有它时显存余量会大很多：服务 3.9 GB + N × 2.8 GB）。

## 5. 测量对线上的影响（如实说明）

- 测量期间持有主机 `sim.lock` 8 段，共约 17 分钟（23:14:54–23:37:51 之间）。每段开始时队列为空、executing 0。测量期间没有记录有没有真实 run 排在我后面。
- **没有拷贝 release 副本**，直接从线上 release 目录只读加载代码。原因是给副本生成 config 时，会在共享的 dev-local 快照目录里多建一个 272 MB 的快照，反而改动了共享目录。线上 release 的 git status 测完是干净的。
- **测试在线上 release 里新建了 `MUJOCO_LOG.TXT`**（8 条 OpenGL 0x501 警告，对应 8 次执行），已删除。
- **测试新建了 dev-local 规划器快照 `deployments/openarm-dev-integration/dev-local/18bff03846cf93c405a3`（272 MB，23:16:42）**：生成 config 时按线上 release 3a38 建的。这个 release 上第一个创建的真实 run 会建出完全相同的目录（同一个 key），现在没有 run 引用它。**我没有删它**（删的时候如果正好有 run 在创建，会出错）。要不要删由 hub 决定。
- 临时目录 `~/sim-capacity-20261122` 已删除；队列为空；磁盘剩余 136 GB。

## 6. 顺带发现（不在本次范围）

- 已结束的 run 的 config 把 `planner_source.source_root` 固定在创建时的 release 上，比如 `devexp-238af89…` → `releases/34cd94b8b080`。这些 release 已经被清理掉，所以这些 run 如果再执行，会报 `planner_source source_root must be an absolute directory`。最近 7 个 run 全是这样。如果“暂停后恢复”的 run 所在的 release 被清理，也会出同样的问题，建议检查 release 清理是否跳过了被暂停 run 引用的 release。

## 证据

`docs/evidence/qifei-sim-capacity-20261122/`：测量脚本（`coord.py`：持有令牌、并发启动、每秒采样；`exec_one.py`：按 Executor 跑一次；`mkrun.py`：用 `dev_experiment.create` 生成 config；`analyze.py`；`cmpphys.py`），每种情况的 `analysis-*.txt`，以及 7 次执行的 `compare.txt`。

## 7. 筛查暂停后重测（2026-11-22 01:38–01:54 EST，qifei 本地时间）

条件：筛查作业 01:32 用 `PAUSE` 暂停，pp_ik 全部退出，开始时显存 4.0 / 32.6 GB（只剩常驻服务：foundation-stereo、graspgen、light-grasp-net 等）。线上 release 已换成 `bc524cbb1fae`。方法同第 1–2 节：同一入口 `Executor.execute`、同一场景（pick_place_counter_to_sink 102）、同一策略（e000059，`sensors.find_objects()` 换成该次打印的 4 个物体坐标常量，所以 native 仍是失败，链路完整）。这次整串测量只拿一次 `sim.lock`（01:38:56 拿到，约 01:54:15 放掉），每级开始前和每 15 s 检查 `abctl status` 是否 executing 0、队列里有没有别人等待超过 60 s；全程 executing 0，没有人排队。

| 并发 N | 每个执行耗时 | 总耗时 | 吞吐（个/小时）| 对单独 | 主机显存峰值 | 每个执行显存峰值 | load1 峰值 | 可用内存最低 |
|---|---|---|---|---|---|---|---|---|
| 1（第 1 次）| 92 s | 93 s | 38.7 | 1.0× | 6.8 GB | 2770 MB | 1.1 | 111.5 GB |
| 1（第 2 次）| 92 s | 93 s | 38.7 | 1.0× | 6.9 GB | 2770 MB | 1.7 | 111.8 GB |
| 2 | 108、106 s | 109 s | 66.1 | 1.71× | 9.7 GB | 2770 MB | 2.0 | 107.3 GB |
| 3 | 119、118、108 s | 120 s | 90.0 | 2.33× | 11.7 GB | 2770 MB | 3.9 | 103.2 GB |
| 4 | 114、135、124、135 s | 136 s | 106.2 | 2.74× | 14.1 GB | 2770 MB | 24.3（warmup 爆发）| 98.9 GB |
| 5 | 150、150、135、137、136 s | 152 s | 118.5 | 3.06× | 17.2 GB | 2770 MB | 11.0 | 95.0 GB |
| 6 | 没测完（见下）| — | — | — | — | — | — | — |

- 没有筛查作业时，单个执行从 209 s 降到 92 s（快 2.3 倍）：之前慢主要是 GPU 被筛查作业占满。
- 每多一个并发执行，主机显存实际多约 2.6 GB（N=5：17.2 − 4.0 = 13.2 GB，平均每个 2.64 GB），内存多约 3.3 GB。
- 吞吐一直在涨，但边际收益在变小：+27、+24、+16、+12 个/小时。慢下来的是每个执行的耗时（92 → 152 s），主要是规划器 warmup 和 CPU 爆发互相挤（N=4 时 load1 瞬间到 24 / 32 核）。显存和内存都还远没到限制。

**确定性：16 次执行全部一致**（单独 2 次 + 2 + 3 + 4 + 5；全部 completed、无错误）。去掉时间/request_id/路径字段后：native-physics（11600 个状态）都是 `7d8967e0db59…`；SDK trace 都是 `a84b3381f3fe`；策略 stdout 都是 `43ad00330b4c`；最终公开观测都是 `885429135cc4`；native_result 都是 `340c55b2bab3`（native_success False）。trace、最终观测、native_result 和第 2 节旧 release 3a38 的哈希相同；physics 和 stdout 的哈希与旧 release 不同，是 release 换了（bc524）以后的变化，同一 release 内全部相同。

**上限（按停止条件）：到 N=5 都没有触发任何停止条件**（没有失败/OOM、哈希全同、显存空闲最低 15.4 GB、内存最低 95 GB、吞吐仍在涨）。N=6 刚启动就被我停掉（这个子任务要求立即交回结果），没有数据。按实测斜率外推：显存是最先用完的资源——4.0 + 2.64 × N ≤ 31.6 GB（留 1 GB）→ N ≤ 10；内存按 3.3 GB/个到 N≈28 才低于 16 GB；吞吐按目前边际递减大约在 N=7–9 附近停止上涨（推算，未实测）。

### probe 常驻仿真器实测

按 harness 的方式（`dev_agent_adapters.Prober(config, sim_python=SIM_PYTHON, private_dir=…, run_seconds=None)`，Remote 的写法）启动一个，依次做 observe、ik_check、plan_dry_run、segment_camera_3d，再空闲 60 s，然后 close：

- 第一次 observe 冷启动 40 s；之后进程一直常驻，**空闲时不释放显存**。
- 常驻占用：仿真 worker 1274 MB + 规划器 1564 MB = **显存 2838 MB**（主机显存 4023 → 6877 MB，+2854 MB）；内存 RSS 约 5.6 GB（规划器 3.33 GB + 仿真 2.21 GB）；空闲时 CPU 约 0。
- 也就是说，一个开着并做过 probe 的 run，和一个正在执行的仿真占同样多的显存。

### 最坏情况显存账（Remote run_slots=5）

最坏：5 个 run 都开着且都有常驻 probe，其中 N 个同时在执行（执行的 run 的 probe 也不关）。

- 用每个执行的峰值 2.77 GB：4.0 + 5 × 2.84 + 2.77 × N = 18.2 + 2.77N。N=4 → 29.3 GB（剩 3.3 GB）；N=5 → 32.1 GB（只剩 0.5 GB，不行）。
- 用实测同时增量 2.64 GB：N=5 → 31.4 GB（剩 1.2 GB），太紧。
- 筛查作业在跑时：它会按空闲显存自己缩，但默认按 run 预留 4 GB（日志里 `reserve 4.0`），不知道 probe 常驻，所以最坏账里没有它的位置。

### 建议令牌数

- **筛查作业不在跑：4 个。** 实测吞吐 2.74 倍、结果全同；最坏情况（5 个 probe 常驻 + 4 个执行）显存约 29.3 GB，仍剩 3 GB 以上。5 个在实测中也没问题（3.06 倍），但遇上 5 个 probe 都常驻时显存只剩约 0.5–1.2 GB，不建议。
- **筛查作业在跑：2 个**（和第 4 节一样），而且前提是第 4 节说的“发令牌前检查空闲显存 ≥ 3 GB”，以及筛查 driver 按“执行中的仿真数 + 常驻 probe 数 × 3 GB”预留，不按 run 数。
- 不管哪种，都建议在发令牌时检查空闲显存，这样筛查作业扩容或 probe 增多时也不会 OOM。

### 本次测量对线上的影响

- 持有 `sim.lock` 一段，01:38:56–约 01:54:15，约 15 分钟；期间没有 run 开着，也没有人排队。
- 生成 config 时 `dev_experiment.create` 为新 release bc524 建了 dev-local 规划器快照 `deployments/openarm-dev-integration/dev-local/2e86125dd4a7d501f6c5`（约 272 MB，01:38:18，只读、完整）。bc524 上第一个真实 run 会建出同一个 key 的目录，**我没有删**（同第 5 节的理由）。
- 测量在线上 release 根目录写出 `MUJOCO_LOG.TXT`（17 条，01:39–01:52，全是本次测量的），已删除；release 的 git status 测完是干净的。
- 临时目录 `~/sim-capacity-20261122` 已删除；`~/task-screen-pp-20261122/PAUSE` 01:54 已删除，筛查 driver 01:54:33 从 0 扩回 9 个 worker（`ctl.sh status`）。磁盘剩余 134 GB。

## 8. 上限实测（N≥6）（2026-11-22 02:14–02:34 EST，qifei 本地时间）

条件：02:14:24 用 `PAUSE` 再次暂停筛查，pp_ik 在 02:17 前全部退出，显存 4.0 GB。线上 release 已换成 `176de2dee482`，config 按这个 release 生成（复用已有的 dev-local 快照 `2e86125d…`，没有新建）。方法、场景、策略和第 7 节相同。`sim.lock` 一次持有 02:18:25–02:34:00；每 15 s 检查一次，全程 executing 0，没有人排队。

| 并发 N | 每个执行耗时 | 总耗时 | 吞吐（个/小时）| 对单独 | 主机显存峰值 | 每个执行显存峰值 | load1 峰值 | 可用内存最低 | GPU 利用率平均 |
|---|---|---|---|---|---|---|---|---|---|
| 1（本次基线）| 92 s | 93 s | 38.7 | 1.0× | 6.9 GB | 2770 MB | 1.3 | 111.3 GB | 13% |
| 5（第 7 节）| 135–150 s | 152 s | 118.5 | 3.06× | 17.2 GB | 2770 MB | 11.0 | 95.0 GB | — |
| 6 | 139–164 s | 165 s | 131.3 | 3.39× | 18.9 GB | 2770 MB | 7.6 | 89.9 GB | 54% |
| 7 | 157–189 s | 190 s | 132.7 | 3.43× | 21.3 GB | 2770 MB | 10.9 | 87.5 GB | 60% |
| 8 | 170–202 s | 202 s | 142.5 | 3.68× | 24.1 GB | 2770 MB | 12.8 | 82.8 GB | 62% |
| 9 | 182–216 s | 217 s | 149.4 | 3.86× | 26.7 / 32.6 GB | 2770 MB | 36.7（warmup 瞬间）| 78.6 GB | 66% |
| 10 | 没跑 | — | — | — | 预计 >31.6 GB | — | — | — | — |

- **确定性：31 次执行（1 + 6 + 7 + 8 + 9）全部 completed，5 类哈希全部相同**，而且和第 7 节（release bc524）完全一样：physics `7d8967e0db59…`、trace `a84b3381f3fe`、stdout `43ad00330b4c`、最终观测 `885429135cc4`、native_result `340c55b2bab3`。
- **到 N=9 为止，没有触发任何停止条件**：没有失败、没有 OOM、哈希都相同、显存最少还空 5.9 GB、内存最少还有 78.6 GB、吞吐每级都在涨。但涨幅在明显变小：6→7 只多了 +1.4 个/小时，7→8 +9.8，8→9 +6.9。
- **为什么停在 9**：没有跑 N=10。脚本在开跑前预测显存峰值，用的是最大的单个增量（N=1 时的 2.79 GB），算出 4.0 + 10 × 2.79 = 31.9 GB，空闲会低于 1 GB，所以按规则停了。按 N=9 实测的平均增量（2.5 GB/个）算，N=10 约 29.1 GB，可能放得下，但没有实测。另外这时 qifei 磁盘已经降到 130 GB（下降的约 14 GB 不是本测量占的：临时目录只有 2.6 MB），也到了磁盘红线。
- **最先用完的资源：GPU 显存。** CPU 只在 warmup 时瞬间冲高（load1 36.7 / 32 核），平时 load1 在 13 以下；内存远远够用。N≥6 以后吞吐几乎不涨，主要原因是每个执行变慢了（92 → 217 s），即规划器 warmup、规划时间和 GPU 计算互相挤，而不是显存不够。
- **结论：实测上限是 N=9**（吞吐 3.86 倍，显存 26.7 GB），下一级 N=8（3.68 倍，24.1 GB）。N=7 是收益拐点：从 6 到 7 吞吐几乎不变。

### 更新后的令牌建议

- 最坏显存账（5 个 run 都开着常驻 probe，每个 2.84 GB）：4.0 + 14.2 + 2.6 × N。N=4 约 28.6 GB（剩 4 GB），N=5 约 31.2 GB（剩 1.4 GB）。
- **筛查不在跑：4 个**（同第 7 节）。如果先加上“发令牌前检查空闲显存 ≥ 3 GB”，可以放到 6 个：probe 常驻少的时候吞吐约 3.4 倍；超过 6 个以后吞吐几乎不再增加，不值得。
- **筛查在跑：2 个**，前提同第 4、7 节。
- 每个执行的耗时会随 N 变长（N=6 约 1.6 倍，N=9 约 2.2 倍）。所以如果 Dev 的墙钟预算是按单次执行设的，令牌数多了会更快用完。

### 收尾

`~/sim-capacity-20261122` 已删除。本次在 release `176de2dee482` 根目录写出的 `MUJOCO_LOG.TXT`（31 条，02:19–02:31，测前不存在）已删除，release 的 git status 是干净的。`PAUSE` 02:34 已删除，筛查 driver 02:34:25 从 0 扩回 9 个 worker。磁盘剩余 130 GB。
