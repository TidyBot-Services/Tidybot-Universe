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

- 上线前先 `git merge main`。
- 有 run 在跑时，deploy 会等它结束。
- 不要直接改 `~/ab-remote-20261107/repos/attentionbench`，也不要手动重启服务。
