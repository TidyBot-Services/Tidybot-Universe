# 标准：分支、测试、staging 验证和上线

当前版本：v1.7（2026-11-23，用户定）
适用于：所有改 HAIL-Bench 代码（harness、UI、网关、abctl）和仓库笔记的工作。人和 agent（中控台、子对话、Codex、合作者的 agent）都按这个走。

## 1. 三套环境

| 环境 | 跑什么 | 怎么更新 | 谁用 |
|---|---|---|---|
| **线上版 release**（qifei：harness 8870 + 网关 8871 + 公开隧道） | 只跑中央 `main` | 推中央 main 后由 `ab-autodeploy` 自动上线 | 所有用户 |
| **测试版 staging**（qifei：harness 8860 + 网关 8862，没有公开网址） | 任意功能分支 | 在 qifei 上 `abctl stage <分支>`；用完 `abctl stage down` | 开发者手动验证，同一时间一人 |
| **本机 8769**（truares） | 用户本机 main checkout | main 动了以后中控台快进并重启（没有 run 在执行时） | 用户自己 |

staging 跑的是**合并前的分支**，线上跑的是**合并后的 main**，两者不重复。

## 2. 流程（每个功能一遍）

```
功能分支 → 合最新中央 main 进分支 → 测试 →（改动用户能看到时）staging 验证 → 合进 main 推 GitHub → 自动上线 → 中控台更新本机 8769
```

| 步 | 规则 |
|---|---|
| 开分支 | 一件事一个分支（很小又相关的改动、代码和它的文档、笔记可以放同一个）。**修 bug、修线上故障、一行的小修复也一样先开分支**，测完再合进 main，不在 main 上直接改（用户 11-23）。**不在 main 上直接提交，更不在 qifei 的中央仓库 main 上提交**（11-22 这样做导致 GitHub 和 qifei 的 main 分叉、自动部署停住） |
| 分支命名 | 几个简单英文词说明功能，连字符连接，例如 `page-perf`、`sim-tokens`；**不带日期或时间**，不加 `attentionbench/` 前缀（用户 11-23）。worktree 目录用 `wt-<名字>` |
| 合最新 main | 测试前先把最新中央 main（GitHub shaoyifei96/HAIL-Bench）merge 进分支，冲突在分支上解决。remote 名字各处不同：qifei 工作区叫 `origin`，truares 叫 `hail`，用 `git remote -v` 查 |
| 测试 | 只跑覆盖这次改动的测试（改了哪些文件，就跑测这些文件的测试，以及改动里新增/修改的测试），**不跑全量回归**，除非用户要求。和 main 对比**失败测试的名字**，不比数量；不许有新增失败。UI 改动跑对应 `.cjs` 并截图（和旁边原有元素一起，浅色深色，见 ui-style.md）。改到页面加载的部分要过性能检查（page-performance.md） |
| staging 验证 | 用户能看到或会影响 run 的改动，合并前在 staging 上用真实小 run 手动验证：本机写的分支先 `git push <remote> <分支>`，再在 qifei 上 `git -C ~/ab-remote-20261107/git/attentionbench.git fetch origin <分支>:<分支>`，然后 `abctl stage <分支>`；先 `abctl stage` 看有没有人在用，不抢。访问：自己电脑上 `ssh -L 8862:127.0.0.1:8862 <qifei>`，开 http://127.0.0.1:8862/，用 `abctl stage invite` 的码登录。验证完 `abctl stage down` |
| 合进 main | 1) 先把功能分支推到 GitHub（`git push <remote> <分支>`），大家能看到分支和改动；2) 再用**保留分支记录**的合并（`git merge --no-ff <分支>`）合进 main，合并提交写明分支名和改了什么，然后推 main；不 force push、不碰 master。多个分支**一个一个合**：前一个进了 main，下一个合并前再拉一次最新 main 重测（用户 11-23）。是否走 GitHub PR 由用户定，默认不走 |
| 上线 | 不手动 `abctl deploy`：`ab-autodeploy` 每 5 分钟拉中央 main（只快进），每个新提交跑一次测试，没有 run 在执行时切换。测试不过不上线、不重试；两边 main 分叉会停住并在 `abctl autodeploy` 写原因 |
| 回滚 | qifei 上 `abctl rollback`（会关掉自动部署），修好后 `abctl autodeploy on` |
| 本机 8769 | main 动了以后由中控台快进本机 main checkout 并 `systemctl --user restart attentionbench-8769`，只在 8769 没有 run 在执行时；其他 agent 不碰 8769 |
| 看状态 | 只看 git：`live` 分支 = 线上版本，`deploy/<时间>` = 每次上线，`rollback/<时间>` = 回滚；qifei 上 `abctl status` / `abctl autodeploy` / `abctl stage` |

## 3. 谁同意什么

| 动作 | 规则 |
|---|---|
| 推中央 main（= 上线） | 用户自己的 agent（中控台、子对话）要用户同意；"上去试试"= 预览或 staging，不是 main。合作者推自己测试过的改动不用等用户（11-09 用户授权，测试和等空闲兜底） |
| staging 验证、推功能分支到 GitHub | 不用单独同意 |
| 规则（standards）改动 | 先改用户本机这份，再同步到仓库 `notes/standards/`（见第 4 节） |
| 文档同步进 main（笔记、标准） | 只是文档、不影响运行，**不用单独问用户**；中控台在仓库日志里记一条（用户 11-23 同意） |
| 合并后 | 中控台在 notes 仓库写一条日志、必要时更新 `status.md`（格式见 notes 仓库 README） |

## 4. 笔记和标准怎么进 main（用户 11-23 同意）

| 内容 | 怎么进 main |
|---|---|
| 日志和状态 | **放在独立的 notes 仓库**（https://github.com/TruAres/HAIL-Bench-notes，本机 `~/桌面/AttentionBench-Workspace/notes`，qifei `~/ab-notes`），不进代码仓库。日志按人按天一个文件 `log/YYYY-MM-DD-<人>.md`，用美东时间；直接推，不开分支、不用审批，不会触发部署。合作者的 agent 也一样（用户 11-23） |
| 讲代码的笔记（`notes/01`–`04`、`06`、`CLAUDE.md`） | 跟着功能分支一起改、一起进 main，因为它们要跟代码版本一致 |
| 标准（`notes/standards/`，正本在用户本机 `standards/`） | **跟着中控台的下一次合并**：中控台每次往 main 合任何分支前，先对比本机标准和仓库那份，有差别就同步进那个分支一起合；没差别不动 |
| 兜底 | 当天改过规则、但没有任何合并时，中控台在当天最后一次巡检开 `notes-sync` 分支，只放同步的标准，单独合进 main（每天至多一次） |
| 只改文档的提交 | 自动部署看到线上版本到新提交之间只改了文档（`*.md`、`notes/`、`docs/`、`CLAUDE.md`）时跳过：不跑测试、不重启，线上停在上一个代码版本，下一次改代码的提交一起上线（分支 `docs-no-deploy`） |

## 修改记录

- 2026-11-23 v1.7：用户同意：日志和状态搬到独立的 notes 仓库（按人按天一个文件），不再跟功能分支进 main；标准暂时不动，仍跟中控台合并同步；只改文档的提交不重新上线。起因：合作者指出每次写笔记都改 main、触发自动部署，切到别的分支新笔记就看不到。

- 2026-11-23 v1.6：用户同意：功能分支先推 GitHub；合进 main 用 `--no-ff` 保留分支记录，合并提交写分支名和改动。起因：快进合并让 main 看起来像直接改的。

- 2026-11-23 v1.5：用户强调功能修复、线上故障修复也必须先开分支再合并，不直接在 main 上改。

- 2026-11-23 v1.4：用户同意笔记和标准的同步方式：日志和状态跟功能分支走；标准跟中控台下一次合并走，每天兜底一次 `notes-sync`；文档同步不用单独问用户。

- 2026-11-23 v1.3：用户要求把测试和提交逻辑写全（"现在的测试以及提交逻辑是否已经写到 standard 或者 notes 里"）。补：三套环境（线上 / staging / 本机 8769）、staging 验证步骤（11-23 用户："肯定是要在测试的端口上先进行验证"）、测试规则、多分支一个一个合、回滚、本机 8769 由中控台更新、不在 main 上直接提交（11-22 分叉教训）。
- 2026-11-23 v1.2：用户定分支命名：简单词说明功能，不带时间节点。已把三个待合并分支改名为 newrun-help-default、page-perf、shared-notes。
- 2026-11-22 v1.1：补 remote 名字各处不同、谁推 main 要同意（按 11-09 用户的合作者部署授权）。
- 2026-11-22 v1：用户定。起因：合作者 yishao 的 bc524cb（只有 main 能上线、自动部署定时器），01:13 EST 已由 yishao 部署并装好定时器。
