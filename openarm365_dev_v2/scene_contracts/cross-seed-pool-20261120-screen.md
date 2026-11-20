# IK 筛查

底盘 5 cm 有界格点；抓取高度到 +0.06 m，j7 余量 ≥0.10 rad。释放 TCP 在盆沿上方 0.08 m；feasible 仅表示端点 IK 可行，不含 TCP 水平平移路径、连续持物轨迹或原生成功。

| Seed | 目标 | 宽度可抓 | 起点余量 mm | 抓取 IK | 搬运 IK | 判定 |
| ---: | --- | :---: | ---: | :---: | :---: | --- |
| 101 | mug | 否 | 51.29 | — | — | infeasible:width_over_opening |
| 102 | banana | 是 | 24.30 | 是 | 是 | feasible |
| 103 | wooden_spoon | 是 | 2.53 | — | — | infeasible:start_clearance_below_3mm |
| 104 | can | 是 | 22.51 | 是 | 是 | feasible |
| 105 | bottled_drink | 是 | 41.53 | 是 | 是 | feasible |
| 106 | garlic | 是 | 55.31 | 否 | 否 | unknown:grasp_ik_not_found |
| 107 | fish | 是 | 55.17 | 否 | 否 | unknown:grasp_ik_not_found |
| 108 | mushroom | 是 | 22.30 | 否 | 否 | unknown:grasp_ik_not_found |
| 109 | teapot | 否 | 4.70 | — | — | infeasible:width_over_opening |
| 110 | beer | 是 | 37.55 | 否 | 否 | unknown:grasp_ik_not_found |
| 111 | pear | 是 | 31.76 | 否 | 否 | unknown:grasp_ik_not_found |
| 112 | jug | 否 | 19.19 | — | — | infeasible:width_over_opening |
| 113 | banana | 是 | 2.73 | — | — | infeasible:start_clearance_below_3mm |
| 114 | yogurt | 是 | 52.73 | 是 | 是 | feasible |
| 115 | potato | 是 | 56.98 | 否 | 否 | unknown:grasp_ik_not_found |
| 116 | straw | 是 | 38.50 | 否 | 否 | unknown:grasp_ik_not_found |
| 117 | jar | 否 | 15.64 | — | — | infeasible:width_over_opening |
| 118 | sweet_potato | 是 | 32.12 | 否 | 否 | unknown:grasp_ik_not_found |
| 119 | jug | 否 | 21.63 | — | — | infeasible:width_over_opening |
| 120 | tangerine | 是 | 17.80 | 否 | 否 | unknown:grasp_ik_not_found |
| 121 | sweet_potato | 是 | 23.26 | 否 | 否 | unknown:grasp_ik_not_found |
| 122 | broccoli | 是 | 27.83 | 是 | 是 | feasible |
| 123 | sponge | 是 | 28.26 | 是 | 是 | feasible |
| 124 | soap_dispenser | 否 | 22.62 | — | — | infeasible:width_over_opening |
| 125 | juice | 是 | 15.24 | 否 | 否 | unknown:grasp_ik_not_found |
