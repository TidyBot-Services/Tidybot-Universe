# Remote 部署指南（abctl）／ Deploying Remote with abctl

AttentionBench 的公开网页（Remote）整套跑在 **qifei** 上：两个 harness（8860 测试、8870 校园）、网关（8871）和 Cloudflare 隧道，都由 qifei 的 systemd 守护，断了会自动重启。改代码、上线、回滚都用一个命令：`abctl`。

The public AttentionBench site (Remote) runs entirely on **qifei**: two harnesses (8860 test, 8870 campus), the gateway (8871) and a Cloudflare tunnel, all kept alive by qifei's systemd. Changing code, going live and rolling back all use one command: `abctl`. English summary at the end.

---

## 0. 登录

```bash
ssh <run-host>                         # 运行主机的地址、端口和账号向管理员要；所有操作都用服务账号
abctl status                           # 先看一眼现在的状态
```

`abctl` 在 `~/ab-remote-20261107/tools/bin/abctl`，默认不在 PATH 上。登录后先运行一次 `export PATH=~/ab-remote-20261107/tools/bin:$PATH`（只对当前终端生效），或者每次都写完整路径。下面的例子都假设已经运行过这句 export。

## 1. 看状态、拿网址和邀请码

| 命令 | 作用 |
|---|---|
| `abctl status` | 线上是哪个 commit、4 个服务是否在跑、公开网址、正在执行的 run、磁盘剩余、最近 5 次部署 |
| `abctl url` | 当前公开网址：固定的 https://hail-bench.com（11-22 起，Cloudflare 命名隧道）；没有隧道凭据时退回临时隧道，网址重启会变 |
| `abctl invite --days 7` | 生成一个邀请码（输出是 `编号 邀请码`），发给要试用的人 |
| `abctl logs gateway` | 看日志：`test` / `campus` / `gateway` / `tunnel` |
| `abctl pause` / `abctl resume` | 暂停或恢复接新 run（已经在跑的 run 不受影响） |
| `abctl doctor` | 体检：环境、密钥权限、服务是否开机自启、磁盘 |

## 2. 改代码并上线（最常用）

```bash
abctl workspace alice            # 第一次：建自己的工作目录 ~/ab-dev/alice（分支 alice，从 main 开）
cd ~/ab-dev/alice
# …改代码…
git add -A
git -c user.name="Alice" -c user.email=alice@upenn.edu commit -m "说清楚改了什么"
abctl test alice                 # 跑和部署一样的检查（含页面性能门禁：超预算就拒绝），但不上线
git push origin alice            # 推到 GitHub，提 PR 合进 main；合并后自动上线
```

**只有 main 能上线**（11-22）。`ab-autodeploy` 定时器每 5 分钟运行一次 `abctl autodeploy run`：

- 从 GitHub（remote `origin`，`shaoyifei96/HAIL-Bench`）拉 main，只做 fast-forward。中心仓库和 GitHub 的 main 分叉时不部署，`abctl status` 里显示 blocked，需要手动合并。
- main 和线上一样就什么都不做；与线上相比仅改了 `notes/` 下文件或仓库根目录的 `*.md` 时记为 `docs-only`，不测试、不切换、不重启，线上保留上一个代码版本，等下一次代码改动一起部署；其他变化就测试（同一个提交只测一次），有 run 在执行就**不等**，下一轮再看；空闲了就按下面的步骤切换。
- 测试失败或切换后不健康被回滚的提交，记下来不再重试，等 main 上的下一个提交。
- `abctl autodeploy` 看状态，`abctl autodeploy off --reason ...` / `on` 暂停和恢复。`abctl rollback` 会自动关掉它，免得下一轮又把刚回滚掉的版本部署回去。
- 想马上上线可以手动 `abctl deploy main`；部署其他分支会被拒绝，紧急情况用 `--allow-branch`（要在终端输入 yes）。

`abctl deploy`（手动或自动）会依次做这些事，**任何一步失败都不会动线上**：

1. **加锁**：同一时间只能有一个人部署；别人在部署时你会看到是谁、从什么时候开始。
2. **防覆盖检查**：要部署的提交必须在 main 上，并且包含线上的 commit，否则会冲掉已经上线的改动，所以直接拒绝。
3. **测试**：网关测试（pytest）必须全部通过；UI 测试（node）不能有"线上版本能过、你的版本过不了"的新失败。
4. **等空闲**：有 run 正在执行就等，每 2 分钟查一次，最多等 6 小时。`--now` 可以不等，但必须在终端输入 `yes`，因为会打断别人的 run。
5. **切换**：暂停接新 run → 备份网关数据库（`~/ab-live-data/gateway-backups/`，保留最近 10 份）→ 把线上指向新版本 → 重启两个 harness 和网关。**隧道不重启，所以网址不变。**
6. **健康检查**：3 个端口都在监听、校园 harness 带着 PARCC key、`/ui/` 和 `/api/lobby` 都返回 200。120 秒内不通过就**自动退回上一版**并报错。
7. **放开**：恢复接新 run（如果部署前就是暂停状态，就保持暂停），写入部署日志。
8. **记录**：打 tag `deploy/<时间>`（回滚是 `rollback/<时间>`），把 `live` 分支移到线上的提交，再把 main、`live` 和 tag 推到 GitHub。推送失败只报错，不影响线上。`live` 只由 abctl 移动，不要往上提交。

## 2b. 手动测试：staging

**staging** 是测分支用的第二套网站：8860 harness 加上它自己的网关 8862，代码来自另一个链接 `~/ab-remote-20261107/repos/attentionbench-stage`。**除了代码和数据，其他都和线上一样**：网关设置（限额、Lab Codex、磁盘下限等）每次启动时从线上的 `gateway.json` 生成，harness 用同一把模型 key（`secrets/parcc.key`）和同样的 run 名额。数据、账号、邀请码和登录是自己的一份（`~/ab-stage-data`）。平时关着，开机也不启动。

```bash
abctl stage alice             # 启动 staging，跑 alice 分支（约半分钟，不跑测试）；已经开着就切过去
abctl stage invite --days 7   # staging 的邀请码（线上的码在 staging 不能用，反过来也一样）
abctl stage                   # 关着，还是谁、哪个分支、从什么时候开始
abctl stage down              # 测完关掉
```

**怎么访问**：staging 没有公开网址。在你自己的电脑上开一个终端：

```bash
ssh -L 8862:127.0.0.1:8862 <run-host>    # 这个终端开着，转发就在；需要 Penn VPN
```

然后用浏览器打开 **http://127.0.0.1:8862/**，用 `abctl stage invite` 给的码登录。

几条规矩：

- **同一时间只有一个人用。** 开之前先 `abctl stage` 看一眼，用完 `abctl stage down`。
- **staging 上有 run 在跑时不能切换或关掉**，因为会中断它；确实要的话加 `--now`，并在终端输入 yes。
- **和线上共用的**：仿真锁（同一时间只能跑一个仿真，staging 的 run 会和线上排队）、Codex 登录和额度、机器的 CPU/GPU/磁盘。测试时开小一点、短一点的 run。
- **线上部署从不碰 staging**，staging 上的 run 也不会拖住线上部署。
- staging 只换了 harness、网关和 UI 的代码；仿真配置这类按 `paths.json` 找的文件仍然来自线上版本。改了那些东西，要合进 main 才测得准。

## 3. 回滚

```bash
abctl releases          # 列出保留的版本，* 是线上的
abctl rollback          # 回到上一次部署前的版本
abctl rollback 1a2b3c4d5e6f   # 回到指定版本
```

回滚也会等空闲、做健康检查。线上版本和它之前的那个版本（回滚目标）永远不会被清理；其余版本最多一共保留 3 个，`abctl test` 产生的版本最先被清理；`original-*` 是第一次接入 abctl 之前的原始代码，作为最后的退路，不会被自动删除。

## 4. 代码怎么流动

```
你的工作目录 ~/ab-dev/<名字> ── commit ──►  qifei 中心仓库 ~/ab-remote-20261107/git/attentionbench.git
别的机器 ── git push ────────────────────►      │  ▲
                                                push │  │ 每 5 分钟拉 main（fast-forward）
                                                     ▼  │
                                      GitHub shaoyifei96/HAIL-Bench（private）：PR 合进 main
                                                     │
                          main 变了 → abctl autodeploy run ──►  releases/<commit>/  ◄── repos/attentionbench（线上）
                                                          └──►  tag deploy/<时间>，live 分支，推回 GitHub
```

- GitHub 上的 HAIL-Bench 是备份，也是合并的地方：分支推上去，PR 合进 main。直接 commit 到中心仓库的 main 也行，下次部署后会推到 GitHub。
- 中心仓库是浅克隆（最早的提交之前的 Tidybot Universe 历史不在本机），不影响推送和拉取；完整历史在 GitHub 上。
- `live` 分支和 `deploy/*` tag 回答“线上是哪个版本、以前上线过哪些版本”。

## 5. 规矩

- **不要直接改** `~/ab-remote-20261107/repos/attentionbench`：它是线上版本的链接，改了会在下次部署时丢掉，也不会经过测试。
- **不要手动** `kill` 或 `systemctl restart` 服务，用 `abctl`：它会等空闲、做备份和检查。
- **数据目录**：线上 `~/ab-live-data`，staging `~/ab-stage-data`（11-22 前叫 `ab-campus-data` / `ab-remote-data`，旧名字留成了符号链接，因为旧 run 里记着旧路径）。
- **网关设置在 git 里**：`remote_gateway/deploy/host/gateway.json.in`（限额、Lab Codex、磁盘下限、保留天数等）。改它、合进 main，部署时会写到 `~/ab-live-data/gateway.json` 再重启网关；内容没变就不写。旧文件备份到 `~/ab-live-data/gateway-backups/config/`，部署不健康回滚时连配置一起放回去。**不要直接改** `~/ab-live-data/gateway.json`，下次部署会被覆盖。staging 的配置每次启动时从线上配置生成。
- **harness 的环境设置也在模板里**（`deploy/host/ab-harness-*.service.in`），比如 `ATTENTIONBENCH_RUN_COMPACT`、`ATTENTIONBENCH_FREE_VIEW_MIN_FREE_GB`。不要再往 `~/.config/systemd/user/*.service.d/` 里加手动设置，改模板后 `abctl install`。
- **密钥**在 `~/ab-live-data/secrets/` 和 `~/ab-live-data/gateway-state/`，权限是 600/700，不要复制、打印，也不要放进仓库。agent 看不到这两个目录。
- **run 数据**在 `~/ab-live-data/harness/runs/`，按 7 天保留；删除前要先列清单并确认。磁盘剩余低于 100G 时，网关会自动拒绝新 run。
- 每次部署都会记录谁、什么时候、哪个 commit、结果（`~/ab-remote-20261107/abctl/deploy.log`）。请用 `--by 你的名字` 或设置 `export ABCTL_USER=你的名字`。

## 6. 新机器或修复（很少用到）

```bash
abctl install --dry-run   # 看看会写哪些 systemd 单元和脚本，和现在的有什么不同
abctl install             # 写入并启用；如果没有 key 文件，会提示输入 PARCC key（不回显）
abctl restart-all         # 重启全部服务，包括隧道（命名隧道网址不变；临时隧道网址会变）
```

模板在仓库的 `remote_gateway/deploy/host/*.in`，路径来自 `~/.config/abctl.json`（没有这个文件就用 qifei 的默认路径）。cloudflared 要放在 `~/ab-remote-20261107/tools/bin/cloudflared`，用固定版本，下载后核对 sha256。

### 固定域名（命名隧道，11-22）

公开网址是 https://hail-bench.com：Cloudflare 命名隧道 `hail-live`，凭据 `~/ab-live-data/secrets/cloudflare-tunnel.json`（chmod 600，不进 git、不发给别人）。`tunnel-run.sh` 看到这个文件就跑命名隧道，网址不会变；没有它就跑临时隧道（trycloudflare.com，每次重启都变）。域名和隧道名在 abctl 配置的 `public_host` / `tunnel_name`。

新机器或重建隧道（要域名所在 Cloudflare 账号的人在浏览器里点一次授权）：

```bash
CF=~/ab-remote-20261107/tools/bin/cloudflared
$CF tunnel login                       # 打印一个链接，浏览器打开、选 hail-bench.com；写 ~/.cloudflared/cert.pem（保密）
$CF tunnel create --credentials-file ~/ab-live-data/secrets/cloudflare-tunnel.json hail-live
chmod 600 ~/ab-live-data/secrets/cloudflare-tunnel.json
$CF tunnel route dns hail-live hail-bench.com
systemctl --user restart ab-tunnel-live && abctl url
```

换域名或隧道时按 standards/data-paths.md：先抽查老 run，换完再查，在 notes 日志里写新网址。

## 7. 出问题时

| 现象 | 先做什么 |
|---|---|
| 网页打不开 | `abctl status`；`abctl url` 看网址是不是变了；`abctl logs tunnel` |
| 部署卡在 "waiting" | 有 run 在执行，正常现象；等它结束，或者确认后用 `--now` |
| 部署失败并自动回滚 | 看输出里的原因，也可以 `abctl logs gateway` / `abctl logs campus` |
| "another deploy is running" | 有人正在部署，等他完成；输出里能看到是谁 |
| GLM 选项不可用 | `abctl status` 里 "PARCC key in campus harness" 应该是 yes；不是的话 `abctl doctor` |

---

## English summary

- Log in as `qifei` (Penn VPN), `export PATH=~/ab-remote-20261107/tools/bin:$PATH`, run `abctl status`.
- Change code: `abctl workspace <you>` → edit in `~/ab-dev/<you>` → commit → `abctl test <you>` → `git push origin <you>` → pull request into main on GitHub (shaoyifei96/HAIL-Bench).
- Only main goes live. The `ab-autodeploy` timer runs `abctl autodeploy run` a minute after its last run ended (11-25, user; was 5 min): it fast-forwards main from GitHub, skips changes limited to `notes/` and root `*.md` files, tests a new main once, deploys it when no run is executing (never waits; next tick), and does not retry a commit that failed or was rolled back. `abctl autodeploy [status|off|on]`; `abctl rollback` turns it off. `abctl deploy main` deploys by hand; other refs are refused unless `--allow-branch` (type yes).
- Every switch is tagged `deploy/<time>` or `rollback/<time>`, the branch `live` points at what runs, and main, live and the tag are pushed to GitHub (a failed push is reported, never undoes the switch).
- A deploy locks (one at a time), refuses a commit not on main or one that would drop live changes, runs gateway pytest (all must pass) and the UI node tests (no new failures versus the live release), then the page performance gate (`scripts/attentionbench/perf_check.py` on the candidate release: largest finished runs, fresh processes, budgets of standards/page-performance.md; over budget or a crashed check refuses; `abctl test` and autodeploy run the same gate), waits until no run is executing (`--now` asks for `yes`), pauses new runs, backs up the gateway DB, switches the live symlink, restarts the harnesses and the gateway (not the tunnel, so the URL stays), health-checks for 120 s and rolls back automatically on failure.
- `abctl rollback [release]` goes back; `abctl releases` lists them; 3 are kept plus the `original-*` checkout.
- Staging, for hand testing a branch: `abctl stage <branch>` starts the test harness (8860) and its own gateway (8862) on that branch, with the public site's gateway settings and model key but its own data, accounts and invites; `abctl stage invite`, `abctl stage`, `abctl stage down`. It is off otherwise, also at boot, and deploys never touch it. Reach it with `ssh -L 8862:127.0.0.1:8862 <run-host>` and http://127.0.0.1:8862/. One person at a time; it shares the simulator lock, the Codex quota and the machine with the public site.
- The public gateway's settings are `remote_gateway/deploy/host/gateway.json.in` in git: a deploy writes them to `~/ab-live-data/gateway.json` when the content changes (old file backed up to `gateway-backups/config/`, put back on a rollback). Do not edit the file by hand. Harness environment settings are in `deploy/host/ab-harness-*.service.in`, not in hand-made drop-ins.
- Never edit `repos/attentionbench` directly, never kill or restart services by hand, never copy the secrets. Every deploy is logged with `--by` / `ABCTL_USER`.
