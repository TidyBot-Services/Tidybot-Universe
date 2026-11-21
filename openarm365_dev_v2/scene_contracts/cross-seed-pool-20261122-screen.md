# Cross-seed 池子筛查报告（2026-11-22）

依据 `standards/seed-screening.md` v1.3（没查底座路径，所以没有“可行”档，端点 IK 通过的单列）。筛查设置哈希 `b181b97fc790bc8ac24650d90cd7bafa16fb6f649b1b10a272ff034732b54cc8`。仅 dev seed 101–125。硬回归 15 对全部在池子里、没有一对确定不可行（端点 IK 通过 11 对；其余 4 对没有 IK 结果：[{'task': 'coffee_setup_mug', 'seed': 101, 'verdict': 'pending:prepare_error'}, {'task': 'open_cabinet', 'seed': 102, 'verdict': 'pending:not_screened_by_ik'}, {'task': 'prepare_coffee', 'seed': 102, 'verdict': 'pending:prepare_error'}, {'task': 'prepare_coffee', 'seed': 104, 'verdict': 'pending:not_screened_by_ik'}]。按 v1.3 都是待定，因为没查底座路径）。确定性复查 26 个 seed，26 个一致。池子 = 可行 + 待定；只排除确定不可行。

| 任务 | 池子大小 | 可行 | 待定 | 其中端点 IK 通过 | 确定不可行 | 池子 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| arrange_tea | 25 | 0 | 25 | 1 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| categorize_condiments | 25 | 0 | 25 | 5 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| close_blender_lid | 21 | 0 | 21 | 7 | 4 | [101, 102, 103, 104, 105, 108, 109, 110, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125] |
| coffee_setup_mug | 25 | 0 | 25 | 1 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| heat_kebab_sandwich | 25 | 0 | 25 | 4 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| kettle_boiling | 25 | 0 | 25 | 2 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| open_cabinet | 25 | 0 | 25 | 0 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| open_drawer | 25 | 0 | 25 | 1 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| pick_place_counter_to_cabinet | 25 | 0 | 25 | 3 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| pick_place_counter_to_sink | 25 | 0 | 25 | 6 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| prepare_coffee | 25 | 0 | 25 | 0 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| turn_off_stove | 25 | 0 | 25 | 5 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| turn_on_microwave | 25 | 0 | 25 | 6 | 0 | [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |
| weigh_ingredients | 23 | 0 | 23 | 1 | 2 | [102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125] |

## arrange_tea

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 1 个：[104]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:not_screened_by_ik | local |  |
| 102 | 待定 | pending:not_screened_by_ik | local |  |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 可行 | feasible | io-Lambda-Vector |  |
| 105 | 待定 | pending:prepare_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB. GPU |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## categorize_condiments

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 5 个：[101, 102, 103, 105, 106]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | io-Lambda-Vector |  |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 待定 | pending:prepare_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB. GPU |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## close_blender_lid

可行 0（未查底座路径，v1.3 下暂无可行）、待定 21（也进池子；其中端点 IK 通过 7 个：[101, 102, 103, 104, 105, 109, 110]）、确定不可行 4。池子 [101, 102, 103, 104, 105, 108, 109, 110, 112, 113, 114, 115, 116, 118, 119, 120, 121, 122, 123, 124, 125]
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
| 108 | 待定 | pending:prepare_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 MiB. GPU  |
| 109 | 可行 | feasible | io-Lambda-Vector |  |
| 110 | 可行 | feasible | io-Lambda-Vector |  |
| 111 | 不可行 | infeasible:reset_error | io-Lambda-Vector | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 不可行 | infeasible:reset_error | local | FatalError: FactorizeHessian: rank-deficient sparse Hessian |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## coffee_setup_mug

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 1 个：[103]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:prepare_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 MiB. GPU  |
| 102 | 待定 | pending:not_screened_by_ik | local |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 待定 | pending:ik_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 26.00 MiB. GPU |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## heat_kebab_sandwich

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 4 个：[102, 103, 105, 106]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 78%，最低 76%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:ik_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 12.00 MiB. GPU |
| 102 | 可行 | feasible | io-Lambda-Vector |  |
| 103 | 可行 | feasible | io-Lambda-Vector |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 可行 | feasible | io-Lambda-Vector |  |
| 106 | 可行 | feasible | io-Lambda-Vector |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## kettle_boiling

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 2 个：[101, 102]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## open_cabinet

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 0 个：[]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:timeout | truares | step1 part: step_timeout |
| 102 | 待定 | pending:not_screened_by_ik | local |  |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## open_drawer

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 1 个：[101]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 待定 | pending:timeout | truares | step0 part: step_timeout |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## pick_place_counter_to_cabinet

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 3 个：[101, 102, 107]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 待定 | pending:ik_error | truares | OutOfMemoryError: CUDA out of memory. Tried to allocate 26.00 MiB. GPU |
| 104 | 待定 | pending:ik_error | truares | OutOfMemoryError: CUDA out of memory. Tried to allocate 26.00 MiB. GPU |
| 105 | 待定 | pending:arm_start_collision | truares | OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB. GPU |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 可行 | feasible | truares |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## pick_place_counter_to_sink

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 6 个：[102, 104, 105, 114, 122, 123]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，0 个 seed）：固定装置位置与多数 seed 一致的比例，平均 0%，最低 0%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 102 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 103 | 待定 | pending:start_clearance_under_3mm | local |  |
| 104 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 105 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 106 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 107 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 108 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 109 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 110 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 111 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 112 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 113 | 待定 | pending:start_clearance_under_3mm | local |  |
| 114 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 115 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 116 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 117 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 118 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 119 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 120 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 121 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |
| 122 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 123 | 待定 | pending:endpoint_ik_ok_no_path_check | local |  |
| 124 | 待定 | pending:wider_than_opening_rim_grasp_not_evaluated | local |  |
| 125 | 待定 | pending:endpoint_ik_not_found_11-20 | local |  |

## prepare_coffee

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 0 个：[]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 待定 | pending:timeout | truares | step0 grasp: step_timeout |
| 102 | 待定 | pending:prepare_error | io-Lambda-Vector | OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB. GPU |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## turn_off_stove

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 5 个：[101, 102, 103, 104, 105]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 81%，最低 80%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## turn_on_microwave

可行 0（未查底座路径，v1.3 下暂无可行）、待定 25（也进池子；其中端点 IK 通过 6 个：[101, 102, 103, 104, 105, 106]）、确定不可行 0。池子 [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 82%，最低 79%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 可行 | feasible | truares |  |
| 102 | 可行 | feasible | truares |  |
| 103 | 可行 | feasible | truares |  |
| 104 | 可行 | feasible | truares |  |
| 105 | 可行 | feasible | truares |  |
| 106 | 可行 | feasible | truares |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 待定 | pending:not_screened_by_ik | local |  |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |

## weigh_ingredients

可行 0（未查底座路径，v1.3 下暂无可行）、待定 23（也进池子；其中端点 IK 通过 1 个：[102]）、确定不可行 2。池子 [102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125]
同一厨房检查（世界坐标，25 个 seed）：固定装置位置与多数 seed 一致的比例，平均 80%，最低 78%。

| Seed | 档 | 结论 | 主机 | 卡在哪一步 / 原因 |
| ---: | --- | --- | --- | --- |
| 101 | 不可行 | infeasible:too_wide_to_grasp | truares | step0 grasp: too wide to grasp: obj (honey_bottle) bbox 105 mm, no central slice <= 70 mm |
| 102 | 可行 | feasible | truares |  |
| 103 | 待定 | pending:not_screened_by_ik | local |  |
| 104 | 待定 | pending:not_screened_by_ik | local |  |
| 105 | 待定 | pending:not_screened_by_ik | local |  |
| 106 | 待定 | pending:not_screened_by_ik | local |  |
| 107 | 待定 | pending:not_screened_by_ik | local |  |
| 108 | 待定 | pending:not_screened_by_ik | local |  |
| 109 | 不可行 | infeasible:too_wide_to_grasp | local | too wide to grasp: obj (honey_bottle) bbox 105 mm, no central slice <= |
| 110 | 待定 | pending:not_screened_by_ik | local |  |
| 111 | 待定 | pending:not_screened_by_ik | local |  |
| 112 | 待定 | pending:not_screened_by_ik | local |  |
| 113 | 待定 | pending:not_screened_by_ik | local |  |
| 114 | 待定 | pending:not_screened_by_ik | local |  |
| 115 | 待定 | pending:not_screened_by_ik | local |  |
| 116 | 待定 | pending:not_screened_by_ik | local |  |
| 117 | 待定 | pending:not_screened_by_ik | local |  |
| 118 | 待定 | pending:not_screened_by_ik | local |  |
| 119 | 待定 | pending:not_screened_by_ik | local |  |
| 120 | 待定 | pending:not_screened_by_ik | local |  |
| 121 | 待定 | pending:not_screened_by_ik | local |  |
| 122 | 待定 | pending:not_screened_by_ik | local |  |
| 123 | 待定 | pending:not_screened_by_ik | local |  |
| 124 | 待定 | pending:not_screened_by_ik | local |  |
| 125 | 待定 | pending:not_screened_by_ik | local |  |
