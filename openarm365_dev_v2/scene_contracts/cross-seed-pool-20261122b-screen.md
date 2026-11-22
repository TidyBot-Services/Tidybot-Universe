# Cross-seed 池子筛查报告（2026-11-22）

依据 `standards/seed-screening.md` v1.3（“可行”= 端点 IK 通过且底座直线路径通畅；路径被挡的仍是待定，不是不可行）。筛查设置哈希 `b97383c8cc2874fbf538eada2cef448167ac8da3627bbb520a5c60571ceeed7f`。仅 dev seed 101–125。硬回归 15 对全部在池子里、没有一对确定不可行（端点 IK 通过 15 对；其余 0 对没有 IK 结果：[]。按 v1.3 都是待定，因为没查底座路径）。确定性复查 26 个 seed，26 个一致。池子 = 可行 + 待定；只排除确定不可行。

| 任务 | 池子大小 | 可行 | 待定 | 其中端点 IK 通过 | 确定不可行 | 池子 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| arrange_tea | 25 | 0 | 25 | 13 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| categorize_condiments | 25 | 1 | 24 | 21 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| close_blender_lid | 21 | 4 | 17 | 21 | 4 | [101, 102, 103, 104, 105, 108, 109, 110, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125] |
| coffee_setup_mug | 25 | 15 | 10 | 22 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| heat_kebab_sandwich | 25 | 0 | 25 | 22 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| kettle_boiling | 25 | 0 | 25 | 24 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| open_cabinet | 25 | 13 | 12 | 25 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| open_drawer | 25 | 5 | 20 | 25 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| pick_place_counter_to_cabinet | 25 | 3 | 22 | 20 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| pick_place_counter_to_sink | 24 | 6 | 18 | 22 | 1 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125] |
| prepare_coffee | 25 | 0 | 25 | 21 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| turn_off_stove | 25 | 12 | 13 | 25 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| turn_on_microwave | 25 | 20 | 5 | 25 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| weigh_ingredients | 23 | 0 | 23 | 8 | 2 | [102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |

## arrange_tea

可行 0（端点 IK 通过且底座直线路径通畅）、待定 25（也进池子；其中端点 IK 通过 13 个：[101, 103, 104, 105, 110, 112, 113, 114, 116, 117, 119, 123, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 107 | 待定 | pending:step0_grasp_no_ik | io-Lambda-Vector | step0 grasp: no_ik_solution |
| 108 | 待定 | pending:step0_grasp_no_ik | io-Lambda-Vector | step0 grasp: no_ik_solution |
| 109 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 可行 | feasible | io-Lambda-Vector |  |
| 115 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 116 | 可行 | feasible | io-Lambda-Vector |  |
| 117 | 可行 | feasible | io-Lambda-Vector |  |
| 118 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 119 | 可行 | feasible | io-Lambda-Vector |  |
| 120 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 121 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 122 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 待定 | pending:step2_grasp_no_ik | io-Lambda-Vector | step2 grasp: no_ik_solution |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## categorize_condiments

可行 1（端点 IK 通过且底座直线路径通畅）、待定 24（也进池子；其中端点 IK 通过 21 个：[101, 102, 103, 104, 105, 106, 107, 109, 110, 111, 112, 113, 115, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 可行 | feasible | io-Lambda-Vector |  |
| 108 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 可行 | feasible | io-Lambda-Vector |  |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 115 | 可行 | feasible | io-Lambda-Vector |  |
| 116 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 117 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 118 | 可行 | feasible | io-Lambda-Vector |  |
| 119 | 可行 | feasible | io-Lambda-Vector |  |
| 120 | 可行 | feasible | io-Lambda-Vector |  |
| 121 | 可行 | feasible | io-Lambda-Vector |  |
| 122 | 可行 | feasible | io-Lambda-Vector |  |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 可行 | feasible | io-Lambda-Vector |  |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## close_blender_lid

可行 4（端点 IK 通过且底座直线路径通畅）、待定 17（也进池子；其中端点 IK 通过 21 个：[101, 102, 103, 104, 105, 108, 109, 110, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 4。池子 [101, 102, 103, 104, 105, 108, 109, 110, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，21 个 seed）：固定装置位置与多数 seed 一致的比例，平均 79%，最低 77%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 不可行 | infeasible:reset_error | io-Lambda-Vector | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 107 | 不可行 | infeasible:reset_error | io-Lambda-Vector | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 108 | 可行 | feasible | io-Lambda-Vector |  |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 不可行 | infeasible:reset_error | io-Lambda-Vector | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 可行 | feasible | io-Lambda-Vector |  |
| 115 | 可行 | feasible | io-Lambda-Vector |  |
| 116 | 可行 | feasible | io-Lambda-Vector |  |
| 117 | 不可行 | infeasible:reset_error | io-Lambda-Vector | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 118 | 可行 | feasible | io-Lambda-Vector |  |
| 119 | 可行 | feasible | io-Lambda-Vector |  |
| 120 | 可行 | feasible | io-Lambda-Vector |  |
| 121 | 可行 | feasible | io-Lambda-Vector |  |
| 122 | 可行 | feasible | io-Lambda-Vector |  |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 可行 | feasible | io-Lambda-Vector |  |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## coffee_setup_mug

可行 15（端点 IK 通过且底座直线路径通畅）、待定 10（也进池子；其中端点 IK 通过 22 个：[101, 103, 104, 105, 106, 107, 108, 109, 111, 112, 113, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 可行 | feasible | io-Lambda-Vector |  |
| 108 | 可行 | feasible | io-Lambda-Vector |  |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 111 | 可行 | feasible | io-Lambda-Vector |  |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 115 | 可行 | feasible | io-Lambda-Vector |  |
| 116 | 可行 | feasible | io-Lambda-Vector |  |
| 117 | 可行 | feasible | io-Lambda-Vector |  |
| 118 | 可行 | feasible | io-Lambda-Vector |  |
| 119 | 可行 | feasible | io-Lambda-Vector |  |
| 120 | 可行 | feasible | io-Lambda-Vector |  |
| 121 | 可行 | feasible | io-Lambda-Vector |  |
| 122 | 可行 | feasible | io-Lambda-Vector |  |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 可行 | feasible | io-Lambda-Vector |  |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## heat_kebab_sandwich

可行 0（端点 IK 通过且底座直线路径通畅）、待定 25（也进池子；其中端点 IK 通过 22 个：[102, 103, 105, 106, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 78%，最低 76%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 待定 | pending:step1_place_no_ik | io-Lambda-Vector | step1 place: no_ik_solution |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 待定 | pending:step0_grasp_no_ik | io-Lambda-Vector | step0 grasp: no_ik_solution |
| 108 | 可行 | feasible | io-Lambda-Vector |  |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 可行 | feasible | io-Lambda-Vector |  |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 可行 | feasible | io-Lambda-Vector |  |
| 115 | 可行 | feasible | io-Lambda-Vector |  |
| 116 | 可行 | feasible | io-Lambda-Vector |  |
| 117 | 可行 | feasible | io-Lambda-Vector |  |
| 118 | 可行 | feasible | io-Lambda-Vector |  |
| 119 | 可行 | feasible | io-Lambda-Vector |  |
| 120 | 可行 | feasible | io-Lambda-Vector |  |
| 121 | 可行 | feasible | io-Lambda-Vector |  |
| 122 | 可行 | feasible | io-Lambda-Vector |  |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 可行 | feasible | io-Lambda-Vector |  |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## kettle_boiling

可行 0（端点 IK 通过且底座直线路径通畅）、待定 25（也进池子；其中端点 IK 通过 24 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 可行 | feasible | io-Lambda-Vector |  |
| 108 | 可行 | feasible | io-Lambda-Vector |  |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 可行 | feasible | io-Lambda-Vector |  |
| 112 | 可行 | feasible | io-Lambda-Vector |  |
| 113 | 可行 | feasible | io-Lambda-Vector |  |
| 114 | 可行 | feasible | io-Lambda-Vector |  |
| 115 | 可行 | feasible | io-Lambda-Vector |  |
| 116 | 可行 | feasible | io-Lambda-Vector |  |
| 117 | 可行 | feasible | io-Lambda-Vector |  |
| 118 | 可行 | feasible | io-Lambda-Vector |  |
| 119 | 待定 | pending:step0_grasp_no_ik | io-Lambda-Vector | step0 grasp: no_ik_solution |
| 120 | 可行 | feasible | io-Lambda-Vector |  |
| 121 | 可行 | feasible | io-Lambda-Vector |  |
| 122 | 可行 | feasible | io-Lambda-Vector |  |
| 123 | 可行 | feasible | io-Lambda-Vector |  |
| 124 | 可行 | feasible | io-Lambda-Vector |  |
| 125 | 可行 | feasible | io-Lambda-Vector |  |

## open_cabinet

可行 13（端点 IK 通过且底座直线路径通畅）、待定 12（也进池子；其中端点 IK 通过 25 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 可行 | feasible | truares |  |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 可行 | feasible | truares |  |

## open_drawer

可行 5（端点 IK 通过且底座直线路径通畅）、待定 20（也进池子；其中端点 IK 通过 25 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 可行 | feasible | truares |  |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 可行 | feasible | truares |  |

## pick_place_counter_to_cabinet

可行 3（端点 IK 通过且底座直线路径通畅）、待定 22（也进池子；其中端点 IK 通过 20 个：[101, 102, 104, 105, 106, 107, 108, 109, 110, 112, 113, 114, 115, 116, 118, 120, 121, 122, 123, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 118 | 可行 | feasible | truares |  |
| 119 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 125 | 可行 | feasible | truares |  |

## pick_place_counter_to_sink

可行 6（端点 IK 通过且底座直线路径通畅）、待定 18（也进池子；其中端点 IK 通过 22 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 1。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 116 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 117 | 不可行 | infeasible:too_wide_to_grasp | truares | step0 grasp: too wide to grasp: obj (jar) bbox 102 mm, no central slice <= 80 mm |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 可行 | feasible | truares |  |

## prepare_coffee

可行 0（端点 IK 通过且底座直线路径通畅）、待定 25（也进池子；其中端点 IK 通过 21 个：[102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 114, 115, 116, 117, 118, 119, 120, 121, 123, 124]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 可行 | feasible | truares |  |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |

## turn_off_stove

可行 12（端点 IK 通过且底座直线路径通畅）、待定 13（也进池子；其中端点 IK 通过 25 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 可行 | feasible | truares |  |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 可行 | feasible | truares |  |

## turn_on_microwave

可行 20（端点 IK 通过且底座直线路径通畅）、待定 5（也进池子；其中端点 IK 通过 25 个：[101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 可行 | feasible | truares |  |
| 109 | 可行 | feasible | truares |  |
| 110 | 可行 | feasible | truares |  |
| 111 | 可行 | feasible | truares |  |
| 112 | 可行 | feasible | truares |  |
| 113 | 可行 | feasible | truares |  |
| 114 | 可行 | feasible | truares |  |
| 115 | 可行 | feasible | truares |  |
| 116 | 可行 | feasible | truares |  |
| 117 | 可行 | feasible | truares |  |
| 118 | 可行 | feasible | truares |  |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 可行 | feasible | truares |  |
| 123 | 可行 | feasible | truares |  |
| 124 | 可行 | feasible | truares |  |
| 125 | 可行 | feasible | truares |  |

## weigh_ingredients

可行 0（端点 IK 通过且底座直线路径通畅）、待定 23（也进池子；其中端点 IK 通过 8 个：[102, 103, 106, 107, 113, 119, 120, 121]）、确定不可行 2。池子 [102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 不可行 | infeasible:too_wide_to_grasp | truares | step0 grasp: too wide to grasp: obj (honey_bottle) bbox 105 mm, no central slice <= 70 mm |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 105 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 106 | 可行 | feasible | truares |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 109 | 不可行 | infeasible:too_wide_to_grasp | truares | step0 grasp: too wide to grasp: obj (honey_bottle) bbox 105 mm, no central slice <= 80 mm |
| 110 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 111 | 待定 | pending:step2_part_no_ik | truares | step2 part: no_ik_solution |
| 112 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 113 | 可行 | feasible | truares |  |
| 114 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 115 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 116 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 117 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 118 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 119 | 可行 | feasible | truares |  |
| 120 | 可行 | feasible | truares |  |
| 121 | 可行 | feasible | truares |  |
| 122 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 123 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 124 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
| 125 | 待定 | pending:step0_grasp_no_ik | truares | step0 grasp: no_ik_solution |
