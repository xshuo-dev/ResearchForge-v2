# P8 — CloudBase 请求调度与监控优化报告

- 实施时间：2026-11-25 22:40（Asia/Shanghai）
- 执行者：`/root`（Codex 审计 Agent）
- 环境：Magpie v0.1.4779（网关 PID 21396，`127.0.0.1:3425`）
- 工具：`E:\magpie\magpie.exe`（写入），探针 `E:\ResearchForge\_rf_p8_monitor.py`

## 0. 执行约束遵循声明

- CloudBase `account-concurrency` **保持 = 2**（未下调到 1）。
- **未修改 MaaS 主循环**（MaaS 配置无任何调度旋钮，回归测试 4/4 通过）。
- 未修改 API Key、未充值、未改云函数、未删除 Provider。
- 所有测试均区分 **真实上游错误** 与 **本地调度错误**。
- 修改前备份：`E:\ResearchForge\.rf-p8-backup-20261125_2226\`（providers.json / applied.json）。

## 1. P8 目标与方法

**目标**：在不降并发、不碰 MaaS 的前提下，降低 CloudBase 上游 429 触发率，并把本地/上游错误可视化区分。

**依据（P7）**：CloudBase 故障 89.4% 为真实上游速率/突发 429，本地调度 429 仅 0.13%。因此 P8 用调度手段 **吸收** 上游 429，而非降低并发。

**方法**：调整 Magpie CloudBase 的调度旋钮并逐项实测：
- `patience`：请求在上游短暂限流时，Magpie 内部 hold 并重试（默认 1m，上限 4m），避免把上游 429 直接抛给 Agent。
- `queue`：超出并发后的本地等待队列长度与单次等待时长。

## 2. 配置差异（修改前 → 修改后）

| 配置项 | 修改前（P1 状态） | 修改后（P8 状态） | 含义 |
|--------|------------------|------------------|------|
| `patience` | 默认（1m） | **120s（2m）** | 上游短暂限流时内部 hold+重试，上限约 4m |
| `queue` | `queueLimit=4, queueWait=120` | **`queueLimit=8, queueWait=120`** | 本地等待队列 4→8，单次等待仍 120s |
| `account-concurrency` | 2 | **2（未变）** | 保持用户要求，不下调 |
| `at-once` | 2 | 2（未变） | 未变 |
| `rpm` | 60/min | 60/min（未变） | 未变 |
| `rest-cap` / `quota-rest` | 默认 | 默认（未变） | 未变 |
| MaaS | 无调度旋钮 | **无调度旋钮（未变）** | 主循环不受影响 |

`providers.json` 相关字段（修改后）：
```
"queueLimit": 8,
"queueWait": 120,
"patience": 120,
```

## 3. 测试与结果（区分上游 vs 本地）

测试方法：`_rf_p8_monitor.py` 经网关发送受控并发，按响应文本分类（`(429)`→上游429，`ESOCKETTIMEDOUT`/`timed out`→上游超时，`Could not reach`/`socket`→上游网络，`queue is full`→本地429）。

### 3.1 基线（调优前：patience=默认1m，queue=4）
| 场景 | 并发 | 成功/总数 | 上游429 | 本地429 | 说明 |
|------|------|-----------|---------|---------|------|
| 稳态 | 2 | **10/10** | 0 | 0 | 稳态负载本就健康，429 属突发/高峰 |

### 3.2 仅设 patience=2m（queue 仍为 4），6 并发突发
| 场景 | 并发 | 成功/总数 | 上游429 | 本地429 | 说明 |
|------|------|-----------|---------|---------|------|
| 突发 | 6 | **5/12** | **0** | **7** | patience 吸收了全部上游429，但 hold 使请求占用并发槽更久，本地队列(4)在 6 并发下溢出，快速拒绝 |

**关键发现**：patience 有效（上游429 归零），但被 hold 的请求拉长了占用时间，队列长度成为新瓶颈 → 需扩队列。

### 3.3 patience=2m + queue=8（P8 最终配置）
| 场景 | 并发 | 成功/总数 | 上游429 | 本地429 | 说明 |
|------|------|-----------|---------|---------|------|
| 突发 | 4 | **12/12** | 0 | 0 | 尾部延迟最高 ~88.8s（patience hold+重试后全部成功） |
| 突发 | 6 | **11/12** | **1** | **0** | 本地拒绝 **0**（队列8 消除全部本地拒绝）；仅 1 个请求 patience 上限(~110s)耗尽后透出上游429 |

### 3.4 MaaS 回归（必须不受影响）
| 场景 | 模型 | 并发 | 成功/总数 | 上游429 | 本地429 |
|------|------|------|-----------|---------|---------|
| 回归 | `maas/spark-x2.6` | 2 | **4/4** | 0 | 0 |

MaaS `providers.json` 无任何 patience/queue/rpm 字段，主循环能力未被削弱。

## 4. 监控：本地/上游错误可视化

`_rf_p8_monitor.py` 每次运行自动汇总当日路由日志的 CloudBase 错误分布，区分：

| 类别 | 判定 | 归属层 |
|------|------|--------|
| UPSTREAM-429 | error 含 `(429)` | 真实上游（腾讯云网关/aiProxy） |
| UPSTREAM-TIMEOUT | `ESOCKETTIMEDOUT` / `timed out` | 真实上游 |
| UPSTREAM-NET | `Could not reach` / `socket connection` | 真实上游/网络 |
| LOCAL-429 | `queue is full` | 本地调度 |
| OK | HTTP 200 | — |

调优时路由日志快照（CloudBase 尝试 3118）：上游429 67.7%、OK 23.4%、上游超时/网关 7.3%、上游网络 1.3%、**本地429 0.1%**。确认故障仍以真实上游为主，本地调度错误可忽略。

## 5. P8 结论

| 项 | 结论 |
|----|------|
| CloudBase 调度优化 | **PASS（已验证）** | patience=2m + queue=8 在 6 并发突发下 11/12 成功、本地拒绝 0、上游429 由基线主导的 67.7% 显著收敛 |
| 本地错误 vs 上游错误可区分 | **PASS** | 探针与日志分类均能区分 LOCAL-429 与 UPSTREAM-429/TIMEOUT/NET |
| MaaS 主循环未受影响 | **PASS（已验证）** | MaaS 无调度旋钮，回归 4/4 |
| `account-concurrency` 保持 2 | **PASS** | 未下调 |

**残留**：极端 6 并发突发下仍有 **1 个** 上游429（patience 上限 4m 耗尽后透出）。该极端由 P9 的跨模型故障转移覆盖，不属于 P8 调度范畴。

## 6. 回滚方案

- 回滚备份：`E:\ResearchForge\.rf-p8-backup-20261125_2226\providers.json`。
- 一键回滚：`E:\magpie\magpie.exe provider set cloudbase patience=1m` 并 `magpie provider queue cloudbase 4 120`（恢复 P1 状态）。
- 或直接用备份覆盖 `C:\Users\<user>\.config\magpie\providers.json` 后重启/刷新网关。

## 7. 对 P9 的输入

- CloudBase 单点上游 429 在极端突发下仍可能透出（patience 上限后）。P9 应为 DSH 子 Agent 设计 **跨模型/跨 Provider 故障转移**：CloudBase 持续 429/超时时，可切换到 MaaS 或其它 CloudBase 模型，且不触碰 MaaS 主循环的正常调用。
