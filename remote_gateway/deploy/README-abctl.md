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
abctl --by 你的名字 deploy 你的名字          # 上线
```

## 常用

```bash
abctl status              # 看状态
abctl url                 # 网址
abctl invite --days 7     # 邀请码
abctl emails              # 用户登录时填的邮箱
abctl manager add EMAIL   # 标记已登录的普通账号（也可用 user id；共用邮箱有歧义时必须用 id）
abctl manager code EMAIL  # 轮换管理员码，并退出该账号已有的管理员会话
abctl manager remove EMAIL
abctl manager list
abctl manager log --run devexp-... -n 20  # 管理操作记录，含当次登录邮箱；省略 --run 看全部
abctl rollback            # 退回上一版
```

11-22 (user): `manager add` 和 `manager code` 的 administrator code 只显示一次。它独立于邀请码；用网页的 Administrator sign-in 和本人邮箱登录才有管理权限。需要轮换时运行 `abctl manager code EMAIL`。

## 注意

- 上线前先 `git merge main`。
- 有 run 在跑时，deploy 会等它结束。
- 不要直接改 `~/ab-remote-20261107/repos/attentionbench`，也不要手动重启服务。
