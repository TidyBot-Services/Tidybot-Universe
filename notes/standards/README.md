# AttentionBench 标准（standards）

**存放位置（用户 11-23 定）**：以本机这份（`~/桌面/AttentionBench-Workspace/standards/`）为准，先在这里改；中控台每次往 main 合分支时同步到仓库 `notes/standards/`，当天没有合并就晚上开 `notes-sync` 兜底（git-workflow.md 第 4 节），给合作者和他们的 agent 读。合作者要改规则，在 notes 仓库（TruAres/HAIL-Bench-notes）的日志里写"needs owner"，由中控台问用户后改这份。


这里放**用户定下、长期有效**的规则。做任何子任务前，先在下表里找有没有对应的标准；有就照着做，不要重新问用户，也不要另起一套。

规矩：
- 每份标准只有一份现行版本。改动写在文件末尾的"修改记录"里：日期、改了什么、谁定的。
- 用户在对话里定了新的标准，或者改了已有的标准，当场写进这里，并更新下表。
- 方案和报告只**链接**标准，不复制标准的内容。
- 和标准冲突时，以用户最新的话为准，并把标准改过来。

| 标准 | 管什么 | 版本 | 最后修改 |
|---|---|---|---|
| [seed-screening.md](seed-screening.md) | 筛 seed 池：判断一个 seed 在物理上能不能用；三档判定、池子标档位；回归集；底座位置和路径、步骤怎么查 | v1.6 | 2026-11-22 |
| [regression-seeds.json](regression-seeds.json) | 回归集：任何 seed 筛查都必须判为可行的 (任务, seed) | — | 2026-11-22 |
| [advisor-hints.md](advisor-hints.md) | AI Advisor：能看到场景概览（目标大致方位）、能说"多看看/往哪找"、不给坐标；任务说明提示目标可能在视野外 | v1 | 2026-11-22 |
| [codex-usage.md](codex-usage.md) | 子对话启动 Codex：后台必须 `</dev/null`、加 timeout、30 分钟无改动算卡住、写完立刻审核 | v1 | 2026-11-22 |
| [cross-seed-confirm.md](cross-seed-confirm.md) | 多场景确认：Dev 一开始就知道 3 个场景、练习自选场景、每次提交跑 3 个场景且 3/3 才算成功、提交执行不计时、先抽可行 seed | v3 | 2026-11-22 |
| [page-performance.md](page-performance.md) | 页面加载速度：冷/热预算、请求路径不许为元数据读整文件、已结束 run 缓存跨重启、合并前性能检查、部署性能闸门 | v1 | 2026-11-22 |
| [qifei-background-jobs.md](qifei-background-jobs.md) | 在 qifei 上跑后台作业：和 run 同时跑、何时让路、自动伸缩、暂停开关 | v1 | 2026-11-22 |
| [remote-manager.md](remote-manager.md) | Remote 管理者：独立管理员码登录（不填邮箱），可暂停/恢复/停止任何人的 run、不能替别人回答求助、操作留记录 | v2 | 2026-11-22 |
| [ui-style.md](ui-style.md) | 新界面要和整个 UI 风格一致：违和就重新设计、复用现有样式、截图要带旁边原有元素、浅色深色都要 | v1 | 2026-11-22 |
| [git-workflow.md](git-workflow.md) | 分支、测试、staging 验证和上线：三套环境（线上 / staging / 本机 8769）；功能分支（简单词、不带日期）→ 合最新 main → 只跑相关测试 → staging 验证 → 合进 main 即自动上线；谁同意什么；日志和状态在独立 notes 仓库、标准跟合并同步；只改文档不重新上线；修 bug 也先开分支；分支先推 GitHub、--no-ff 合并 | v1.7 | 2026-11-23 |
| [data-paths.md](data-paths.md) | 改目录、端口、网址时已有 run 的记录不能丢：读 run 文件按 run id 重新定位，不依赖绝对路径；改之前后抽样检查老 run 页面和回放视频；部署闸门自动查；网址变化写日志 | v1 | 2026-11-23 |
| [run-storage.md](run-storage.md) | run 目录存储：run 结束删帧和压缩日志、永远保留的文件、哪些要先问、磁盘线、跑着的 run 不能动 | v1.1 | 2026-11-23 |
| [eval-vs-native-success.md](eval-vs-native-success.md) | 成功怎么判：仿真器是唯一标准；Eval 判成功时要和仿真器一致；成功条件说明给 Eval 看 | v1 | 2026-11-22 |

参考资料（不是标准，是标准引用的原始材料）：[reference/](reference/)
