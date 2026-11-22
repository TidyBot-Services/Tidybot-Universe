# RoboCasa365 任务筛选：最终结果（2026-10-30）

**结论：选出 14 个任务，分成 4 个 family（3 + 3 + 4 + 4），每个 family 留 1 个作 held-out。** 进入第 2 步的 29 个任务里，14 个在 10 个候选种子中至少有 3 个通过（H6），另外 15 个淘汰，每个都写明了原因。

这只说明**规划器层面做得到**。器具交互（开门、按键、拧钮）真实能不能做成，要看第 2 阶段试点的真实运行，目前正在跑。

## 选出的任务

| Family | 任务 | 划分 | horizon | 可行种子 | 主要动作 |
|---|---|---|---|---|---|
| **A 开合器具** | OpenCabinet | atomic_seen | 1050 | 101 102 103 | 拉两扇柜门的把手 |
| | CloseBlenderLid | atomic_seen | 900 | 101 102 103 | 抓搅拌机盖把手，盖上 |
| | **OpenDrawer** ★ | atomic_seen | 750 | 101 102 103 | 拉抽屉把手 |
| **B 按钮和旋钮** | TurnOnMicrowave | atomic_seen | 450 | 101 102 103 | 按启动键 |
| | TurnOffStove | atomic_seen | 750 | 101 102 103 | 拧灶台旋钮 |
| | **OpenStandMixerHead** ★ | atomic_seen | 450 | 101 102 103 | 按厨师机锁头按钮 |
| **C 放到器具上再启动** | CoffeeSetupMug | atomic_seen | 600 | 101 103 104 | 杯子放到咖啡机出口下 |
| | PrepareCoffee | composite_seen | 1800 | 102 103 104 | 柜里取杯 → 放到咖啡机 → 按键 |
| | KettleBoiling | composite_seen | 1500 | 101 102 103 | 水壶放到灶头 → 拧旋钮 |
| | **HeatKebabSandwich** ★ | composite_unseen | 2700 | 103 105 106 | 两样食物放进烤箱 → 关门 → 拧定时 |
| **D 柜子里拿放** | PickPlaceCounterToCabinet | atomic_seen | 750 | 101 102 107 | 台面物体放进柜子 |
| | CategorizeCondiments | composite_unseen | 1650 | 102 103 105 | 两样调料放到柜里同类旁边 |
| | WeighIngredients | composite_unseen | 3000 | 101 102 103 | 柜里取食品 → 放到秤上 → 关两扇柜门 |
| | **ArrangeTea** ★ | composite_unseen | 2250 | 104 105 106 | 水壶放托盘 → 柜里取杯放托盘 → 关两扇柜门 |

★ = held-out。

**为什么这样分**
- **S1 family 结构**：同一个 family 里共用一种技能，加上同类器具。例如 A 都是"抓住器具上的把手，沿着它能动的方向拉"，D 都是"在柜子里拿进拿出"。held-out 选的是和同组共享核心技能、但器具或步骤不同的那一个，这样测的是"别的任务学到的经验能不能用过来"。C、D 两组的 held-out 是 composite_unseen 里步骤最多的。
- **S2 覆盖**：
  - atomic 8 个，composite 6 个（seen 2 个、unseen 4 个），seen/unseen 的划分保留了；
  - 技能有拉、按、拧、抓放、推门，器具有柜子、抽屉、搅拌机、厨师机、微波炉、灶台、咖啡机、烤箱、秤。
- **S4 成本**：没有 horizon > 3000 的任务（WeighIngredients 正好 3000）。HeatKebabSandwich 和 ArrangeTea 各有 6 步，成本最高，但它们是 held-out，保留。
- **S3 难度梯度**：还没做。要在 agent 试跑后剔除"太容易"和"做不了"的任务（额度重置后，或并入第一轮正式实验）。

**一个要注意的地方**：技能会跨 family 重叠。比如 C 组的 KettleBoiling 也要拧旋钮，这正是 B 组的技能。所以 B 组积累的经验也可能帮到 C 组。分析 held-out 结果时要考虑这一点。

## 淘汰的 15 个

| 任务 | 原因 | 证据 |
|---|---|---|
| TurnOnSinkFaucet、RinseSinkBasin、PreSoakPan、WashFruitColander、WashLettuce | 水龙头够不到 | 水龙头把手在底座前方约 0.93 m，手臂只够到约 0.7 m，底座往前会撞台面。CPU 预检在所有站位都够不到。WashLettuce 的生菜也太宽（102 mm，没有 ≤ 70 mm 的截面）。 |
| SlideDishwasherRack、LoadDishwasher | 洗碗机太低 | 洗碗机在机械臂安装点下方，所有站位都够不到。D1 也不豁免架子。 |
| WaffleReheat | 华夫饼太宽 | 105 mm。8 个种子里 5 个预检就失败（没有 ≤ 70 mm 的截面），1 个抓取规划失败，2 个卡在"放进微波炉"。horizon 4050 > 3000。 |
| PickPlaceDrawerToCounter | 物体平躺在抽屉底 | 3 个种子都抓不起来。物体高 1.8–7 cm，平放在抽屉底，要抓就得碰到抽屉底，而抽屉底不在豁免范围内。种子 105 的物体还在台面下 10 cm。 |
| CuttingToolSelection | 同上 | 6 个种子都抓不起来。削皮器、刀平放在抽屉里，削皮器宽 68–85 mm。 |
| PickPlaceToasterToCounter | 吐司插在烤面包机槽里 | 4 个种子的抓取规划全部失败。推测是手指会碰到机身，而机身不豁免（没有单独验证）。 |
| StackBowlsCabinet | 大碗太远 | 试过的 2 个种子都抓不起大碗：直径 22–23 cm，距离 0.53–0.58 m，每个种子 26–32 次 IK 全失败。剩下 2 个种子已经凑不够 3 个。 |
| SearingMeat | 抓不起锅 | 4 个种子里 3 个抓锅失败，1 个连灶头的放置点都够不到（预检）。horizon 4350 > 3000。 |
| PanTransfer | 种子不够 | 只有 3 个候选种子，103 抓菜盒失败后就凑不够了。 |
| TurnOnElectricKettle | 只有 1 个种子可行 | 只有 101 可行。其余 7 个种子都够不到电水壶开关，IK 失败。 |

**出错要报告**：WashFruitColander 的种子 104、106 在建步骤清单时报错 `KeyError: 'fruit1'`，是我的清单脚本没处理好这两个种子的物体命名。这不影响结论，因为这个任务在所有种子上都卡在水龙头，而水龙头够不到。

## 判定方法和事后修正

规则在全量运行前冻结（版本 `stage2-v3-20261030`，见 `RULES.md`）。全量结果出来后，发现三处是判定方法本身的错，改正后只重跑受影响的任务，其余任务的结果不变。这三处都写进了 `RULES.md` 的"补充 2"，标明是事后修改，旧代码也存了档：

| 版本 | 改了什么 | 影响的任务 | 改正前 → 改正后 |
|---|---|---|---|
| v3.1（已作废） | 开着的门：夹爪沿门的法线方向贴把手 | WeighIngredients、ArrangeTea | 还是失败：那个高度上夹爪转不到横向 |
| v3.2 | 放到柜里的同类旁边：和"放进柜子"用同一条规则（水平伸进去），不再从上往下放 | CategorizeCondiments | 0/6 → 3/5 |
| v3.3 | 开着的门：退后 0.3–0.5 m，夹爪朝前，用侧面把把手推上（人关这种门也是这样） | WeighIngredients、ArrangeTea | 0/7、0/6 → 3/3、3/4 |

论文里要如实写：第 2 步的细则是看过部分结果后定的，三处修正是在全量结果之后做的。理由是这几处都是"方法比物理更严"的错误，而不是为了让某个任务通过而放宽物理规则。

## 局限

- **只检查规划器层面**：能不能规划出不撞东西的路线。不检查：
  - 门和旋钮的动力学、按压力度、抓得稳不稳；
  - 搬运中的物体会不会撞；
  - 底座开过去的路径；
  - 开门、关门的整段弧线（只检查接触的起点）。
- **推门关门的风险**：把手只凸出门板 1–3 cm，推的时候手指可能顺带碰到门板，而门板一碰运行就终止。
- **每个任务只确认了 3 个种子**：筛选凑够 3 个可行种子就停。已经试过的种子里：
  - 8 个任务是 3/3；
  - 4 个是 3/4；
  - 2 个是 3/5（HeatKebabSandwich、CategorizeCondiments）。

  正式实验要是需要更多种子，得把剩下的种子补跑。

## 下一步

1. **第 2 阶段试点（进行中）**：TurnOnMicrowave、TurnOffStove、OpenDrawer、OpenCabinet 用固定脚本各真跑一次，检查成功判定、接触、视频和存储。
2. **第 3 阶段**：剩下 10 个选中任务按新规则（`r5-fixture-20261031`）注册，生成场景契约。代码由 Codex 写。
3. **agent 试跑**：额度重置后做，按 S3 剔除太容易或做不了的任务。
4. （可选）第 1 步里因 MuJoCo 求解器崩溃淘汰的 6 个任务，用 CPU 再查一次，也许还能补进来。

## 文件

- `RULES.md`：规则；补充 1 是第 2 步规则，补充 2 是三处事后修正。
- `SCREENING-LOGIC.md`：完整的筛选逻辑（通俗版加技术附录）。
- `work/stage2-final.json`：每个任务的最终数据：可行种子、每个失败种子卡在哪一步、规划器的失败原因计数。用 `work/aggregate_final.py` 生成。
- `work/stage2v3/`、`stage2v32/`、`stage2v33/`：各版本的原始结果。`stage2v31-stopped/` 已作废。
- `work/frozen-v3/`、`frozen-v31/`、`frozen-v32/`：旧版代码；`work/stage2v3*-code-sha256.txt`：各版本的代码哈希。
