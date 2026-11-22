# Remote 部署（简版）

详细说明见 `README-abctl-full.md`。

## 登录

```bash
ssh <run-host>                              # 地址、端口和账号向管理员要；需要 Penn VPN
export PATH=~/ab-remote-20261107/tools/bin:$PATH
```

## 改代码并上线

```bash
abctl workspace 你的名字                    # 只第一次
cd ~/ab-dev/你的名字
# 改代码
git add -A
git -c user.name="你的名字" -c user.email=你的邮箱 commit -m "改了什么"
abctl test 你的名字                         # 测试，不上线
git push origin 你的名字                     # 推到 GitHub（shaoyifei96/HAIL-Bench），提 PR 合进 main
```

**main 合并后会自动上线**（11-22）：`ab-autodeploy` 定时器每 5 分钟从 GitHub 拉一次 main，main 变了就测试并部署，有 run 在跑就等下一轮。只有 main 能上线；每次上线会打 tag `deploy/<时间>`，`live` 分支指向线上版本，并推回 GitHub。

```bash
abctl autodeploy          # 看自动部署状态：最近一次部署、正在等待、失败原因
abctl autodeploy off --reason "为什么"   # 暂停自动部署；abctl autodeploy on 恢复
abctl deploy main         # 不想等定时器时，手动部署 main（其他分支会被拒绝）
```

## 手动测试（staging）

staging 是测分支用的第二套网站：8860 harness 加它自己的网关 8862。设置和模型 key 和线上一样，数据、账号、邀请码是自己的一份（`~/ab-remote-data`），不影响线上。平时关着，测的时候才开。

```bash
abctl stage 你的分支        # 启动 staging，跑你的分支（约半分钟，不跑测试）
abctl stage invite        # 第一次：拿一个 staging 邀请码（和线上的码不通用）
abctl stage               # 看 staging 关着，还是谁的哪个分支在跑
abctl stage down          # 测完关掉
```

在**你自己的电脑**上开一个终端把 8862 转发过来（终端开着转发就在），然后打开 http://127.0.0.1:8862/ ：

```bash
ssh -L 8862:127.0.0.1:8862 <run-host>
```

同一时间只有一个人能用，开之前先 `abctl stage` 看一眼。仿真和 Codex 额度和线上共用，测试时开小一点的 run。

## 常用

```bash
abctl status              # 看状态
abctl url                 # 网址
abctl invite --days 7     # 邀请码
abctl emails              # 用户登录时填的邮箱
abctl manager add --name "HAIL admin"  # 第一次：直接建共用管理员账号（不需要邀请码），打印一次管理员码
abctl manager add EMAIL   # 或者标记已有的普通账号（也可用 user id 或公开名字；共用邮箱有歧义时必须用 id）
abctl manager code "HAIL admin"  # 轮换管理员码，旧码和已有的管理员会话立即失效
abctl manager remove EMAIL
abctl manager list
abctl manager log --run devexp-... -n 20  # 管理操作记录，含当次登录邮箱；省略 --run 看全部
abctl rollback            # 退回上一版
```

11-22 (user): 管理员码形如 `HAIL-word-word-word-NN`，只在 `manager add` / `manager code` 时显示一次；输入不分大小写，空格等同于连字符。它独立于邀请码：在登录页点 Administrator sign-in，只填这个码，才有管理权限；操作记录只记到共用账号和会话标记（session_tag），分不出是哪个人。

## 注意

- 合进 main 就等于上线，main 上只合测试过的改动。
- 有 run 在跑时，deploy 会等它结束；自动部署不等，下一轮再试。
- 测试失败或回滚过的提交不会被自动重试，要等 main 上的下一个提交。`abctl rollback` 会关掉自动部署，修好后 `abctl autodeploy on`。
- 不要直接改 `~/ab-remote-20261107/repos/attentionbench`，也不要手动重启服务。
- **改网关设置（限额、Lab Codex、磁盘下限等）要改仓库里的 `remote_gateway/deploy/host/gateway.json.in`**，合进 main 后随部署生效。直接改 `~/ab-campus-data/gateway.json` 会在下次部署时被覆盖（旧文件会备份到 `gateway-backups/config/`）。
