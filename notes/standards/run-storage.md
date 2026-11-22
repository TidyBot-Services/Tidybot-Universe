# 标准：run 目录的存储（删什么、压什么、留什么、什么时候要先问）

当前版本：v1.1（2026-11-23，预览底线 130G → 20G）
适用于：本机 8769 和 qifei Remote 上所有 Dev / Agent run 的目录，以及以后任何“清理 / 压缩 run 数据”的工作。

背景和实测数字只看这些文档，这里不复制：
- 帧清理：[../docs/REPORT-frame-cleanup-20261113.md](../docs/REPORT-frame-cleanup-20261113.md)
- 日志去重 + 压缩：[../docs/PLAN-run-storage-compress-20261120.md](../docs/PLAN-run-storage-compress-20261120.md)、[../docs/REPORT-run-storage-compress-20261120.md](../docs/REPORT-run-storage-compress-20261120.md)，“哪些程序读这些文件”的读者清单：[../development/Tidybot-Universe-attention-native/docs/run-storage-readers-20261120.md](../development/Tidybot-Universe-attention-native/docs/run-storage-readers-20261120.md)（在主仓库里）
- 更早的三级瘦身：[../docs/PLAN-run-storage-diet-20261103.md](../docs/PLAN-run-storage-diet-20261103.md)

## 1. run 结束时自动做的（不用每次问）

| 步骤 | 规则 | 定于 |
|---|---|---|
| 删逐帧图片 | run 结束就删逐帧图片，**只留 mp4 和第一帧**。暂停中的 run 不删 | 11-13 |
| 日志去重 | `state_log.json` 只有在能从同一次执行的 `native-physics.jsonl` 推导出**逐字节相同**的内容、并且原文件 ≤ 64 MiB 时，才改成推导存根；否则只压缩 | 11-20 |
| 日志压缩 | 允许名单里、大于 1 MiB 的 json/jsonl 用 zstd 压缩，压缩后读回校验哈希和长度，一致才删原文件。名单外的文件一律不动 | 11-20（“日志要压缩”这条 10-22 已定） |
| 先后顺序 | 帧清理之后，**等这个 run 的 Memory 自动导入完成**后才压缩 | 11-21 |
| 开关 | 主机上设置 `ATTENTIONBENCH_RUN_COMPACT=1` 才会压缩。**有 Memory 的主机必须同时设置 `ATTENTIONBENCH_MEMORY_STORES`**，否则会压掉 Memory 登记过的文件 | 11-20 |

当前状态（2026-11-22 核实）：8769 和 qifei 的正式 harness 都已开启 `ATTENTIONBENCH_RUN_COMPACT=1`。

## 2. 永远保留的

- 每个视角的 mp4、`frames.jsonl`、第一帧。
- 所有带哈希封印的文件，必须能原样读回：压缩文件要通过统一读取函数还原成原始字节，封印照常校验。
- 帮助、Eval、顾问文件里点名引用的帧。
- 正式（formal）run，以及用户说过“保留”的 run。

## 3. 必须先问用户的

| 情况 | 做法 |
|---|---|
| 给旧 run 补做清理或压缩 | 先出试运行（dry-run）清单，列出 run、文件类别和字节数，用户确认后才动 |
| 删除任何文件或整个 run | 先移到回收目录；**清空回收目录要用户点头**。删整个 run 时，Remote 网关里对应的记录一起去掉（用网关的 `forget_run`），并先备份网关数据库 |
| 改存储格式、扩大压缩名单、改推导规则 | 先按读者清单查清所有读取方，改读取方，再改写入方；并请用户确认 |

## 4. 磁盘线

| 主机 | 线 | 做什么 |
|---|---|---|
| 本机 | 目标占用 50–60% | 超过 60% 主动报告最大的几个目录，并附清理建议（试运行清单） |
| 本机 / qifei | 剩余 < 60G | 不放新实跑 |
| 本机 / qifei | 剩余 < 20G | 预览数据的底线（用户 11-23 从 130G 改为 20G）：测量副本、临时预览数据不能把剩余空间压到这条线以下。一次只拷一个 run 的副本，测完立刻删 |
| qifei | 报警定时器 | 代码已有（`remote_gateway/deploy/disk_watch.py`，低于 130G 写 `disk-low.json`，低于 60G touch `stop-new-runs`），**还没安装**；装之前要按 11-23 的新底线（20G）重新定报警线；装之前中控台巡检靠 SSH 读剩余空间 |

## 5. 跑着的 run

- 不改它所在 worktree 的代码，也不在这个 worktree 上合并或提交。不然 run 会因为代码中途变了（resource source drift）被打断。11-21 cross-seed v20-a 就是这样断的。
- 不清理暂停中的 run，也不清理正在跑的 run。

## 修改记录

- 2026-11-23 v1.1：用户把预览数据底线从 130G 改为 20G（"现在变成20gb"），起因：qifei 剩 128G，页面速度检查拷 13MB 小副本都被 130G 底线拒绝，部署上不去。不放新实跑的 60G 线不变。代码：`scripts/attentionbench/perf_check.py`、`replay_trim.py` 默认值（分支 preview-floor）。

- 2026-11-22 v1：把 10-22（三级瘦身，3 天宽限）、10-30（自动做、mp4 覆盖的帧可删、大日志压缩）、11-13（run 结束删帧）、11-20（日志去重 + 压缩，实测 qifei 降到 38.4%）、11-21（压缩等 Memory 导入）的规则整理到一处。磁盘线来自 10-30 的 50–60% 目标和中控台巡检规则。用户 11-22 同意写入。
