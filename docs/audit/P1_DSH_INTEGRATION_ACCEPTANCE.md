# P1 — DSH Runtime Integration Probe: Acceptance Report

> 阶段：V2 架构专项 **P1（DSH Runtime Integration Probe）**
> 日期：2026-11-26（Asia/Shanghai）
> 性质：**独立探针 + 只读验证**。所有实验在隔离目录 `%TEMP%\ResearchForge-P1-Probe` 进行，**未修改 ResearchForge 业务代码、SQLite 迁移、生产配置或 Runtime 配置**。
> 基线核验：`git rev-parse HEAD` = `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`，分支 `fix/thesis-workspace-delivery-rc1`（**未变**，未创建提交、未切换分支）。

## 1. 结论（最终决策）

## **PASS — 可以进入 P2。**

DSH（DeepSeek Harness）**具备作为候选 Agent Runtime 的可行性**：可独立启动、可与 Python 跨语言通信、可完成真实模型调用、可传递任务/事件、可处理超时/异常/取消、可与 ResearchForge 双 Runtime 隔离运行，且 **AgentRuntime 七方法接口全部验证通过（9/9）**。

> **重要限制**：**PASS 不代表允许直接替换生产 Runtime。** 按门禁要求，P2 应先完善 `AgentRuntime` 抽象与 OpenHands Adapter，**DSH Adapter 在 P2 中保留为实验性实现**，待 P1 结论在真实 Adapter 中复现后再评估生产切换。

## 2. 任务目标逐项验证

| # | 验证目标 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | DSH 能否独立启动与稳定运行 | **PASS** | `dsh --version` = `0.2.3-alpha.2`；headless 启动并产出事件流；异常可干净退出、可重启 |
| 2 | RF Python ↔ DSH Node 通信 | **PASS** | JSONL 事件流；Python 启动→接收→取结果 全链路打通 |
| 3 | 能否完成真实模型调用 | **PASS** | 真实模型返回 `text:"ACK"`，非模拟 |
| 4 | 能否传递任务、工具调用与执行事件 | **PASS（事件）** / **PARTIAL（工具）** | 7 事件生命周期完整；事件携带真实 token 用量；DSH 工具回环未验证（见 §5） |
| 5 | 超时/异常/取消/进程退出 | **PASS** | 超时 ~5s 终止；运行中取消杀进程；错误结构化传播 |
| 6 | 双 Runtime 隔离、不影响现有 RF | **PASS** | DSH 独立进程/DSH_HOME/端口/日志；RF 数据库未受影响 |

## 3. 版本锁定（P1.1）

| 项 | 值 |
| --- | --- |
| 官方仓库 | `https://github.com/DeepSeek-ai/deepseek-harness` |
| 锁定版本 | **`0.2.3-alpha.2`**（tag `dsh-v0.2.3-alpha.2`） |
| 锁定 Commit | **`4b399c39a6d1479cd84ca591b4d7c88e24d38a96`**（= master HEAD） |
| Node 要求 | `^24.22.3 \|\| >=26.13.1`；探针使用隔离安装的 **v24.22.3** |
| 包管理器 | `pnpm@11.28.5`（`packageManager` 锁定，corepack 激活） |
| 依赖锁 | `pnpm-lock.yaml`，`--frozen-lockfile` 安装（无浮动版本） |
| License | **MIT**（Copyright (c) 2026 DeepSeek） |

**关键环境发现**：本机系统 Node 为 `v24.15.0`，**不满足** DSH `engines` 要求。探针在**隔离目录内**安装了 `v24.22.3` 使用，**系统 Node 与 ResearchForge 运行时均未改动**。完整记录见 `DSH_VERSION_LOCK.md`。

## 4. 探针方法（真实执行，非 Mock）

- **启动**：`node --import tsx/esm apps/cli/src/bin.ts --profile headless --patch <gateway.patch.yml> "<task>" --json`。
- **协议**：`headless --json` 输出 newline-delimited JSON（`session/status/text/final`），Python 侧适配为 `AgentRuntime` 七方法。
- **真实模型**：经**本地 loopback 网关 shim**（`127.0.0.1:8791`，仅探针内）转发至**已授权**的 OpenAI 兼容模型网关（`deepseek-v4.1-flash-1017`），**真实上游、真实用量**，未使用模拟 token。
- **配置方式**：仅用**调用层 patch**（`llm-pi-ai` 路由 + `agent-default-model`）接线，**未安装任何第三方 DSH 插件**。

## 5. 测试结果汇总

| 测试 | 结果 |
| --- | --- |
| 版本锁定（P1.1） | **PASS** |
| 独立启动（P1.2） | **PASS**（含非致命 `typert-loader` 警告，不影响执行） |
| 跨语言通信（P1.3） | **PASS** |
| 真实模型调用（P1.4） | **PASS**（真实返回 + 真实 token `inputTokens:17250 / outputTokens:2`） |
| Streaming | **PASS** |
| 超时 / 取消 / 恢复 | **PASS**（超时 ~5s 终止；取消杀进程；断线收敛） |
| 重复请求（幂等） | **PASS**（`create_task` 幂等） |
| 双 Runtime 并行隔离（P1.5） | **PASS** |
| AgentRuntime 七方法（P1.6） | **PASS（9/9）** |
| **Tool Calling（DSH 回环）** | **PARTIAL — NOT VERIFIED**（网关已验证可产出 `tool_calls`，DSH 经自定义路由的工具回环未验证） |
| **Structured Output（DSH 路由）** | **PARTIAL — NOT VERIFIED** |
| **强制重试（DSH）** | **NOT VERIFIED**（`llm-retry` 已挂载但未强制触发） |

> 单元测试、Python/Node 集成测试、Streaming、超时、取消、异常恢复、重复请求、双 Runtime 并行测试均**真实运行**，结果见探针 `TEST_RESULTS.md`。

## 6. 隔离与安全

- 探针全程位于 `%TEMP%\ResearchForge-P1-Probe`；**未触碰 RF 业务代码、v18 及之后的迁移、生产配置**。
- DSH 以**子进程**运行，`DSH_HOME`、端口、日志全部隔离；RF 生产库无写入。
- 密钥仅经子进程 env 注入，**任何源码/报告/日志均不含密钥明文**；缺密钥时 DSH 以 `MISSING_CREDENTIAL` 干净失败，不产出伪造结果。
- **未将 DSH 设为默认 Runtime**；未安装未经审核的第三方插件。
- 详情见探针 `SECURITY_REVIEW.md`。

## 7. 性能基线（摘要）

- 单任务真实模型调用端到端 **~51.9s**；事件流即时；真实 token 用量可追踪。
- 大输入 token（~17k）源于 DSH 基础 bundle 的系统/Agent 上下文注入——**P6 成本规划的关键因素**。
- 并发/长流程性能留待 P7/P8。详见探针 `PERFORMANCE_BASELINE.md`。

## 8. 进入 P2 的条件与约束

**P2 应执行**：
1. 实现统一 `AgentRuntime` 抽象（**保持既定接口契约不变**）。
2. 实现 **OpenHands Runtime Adapter**（先于生产级 DSH Adapter）。
3. **仅在 P1 结论于真实 Adapter 中复现后**，才将 DSH Adapter 从"实验性"升级评估。
4. 建立统一事件协议（将 DSH `status.phase` 归一化为 `RuntimeEvent.kind`——P1 已验证为**必需的转换层**）。

**仍需补充验证（P2 覆盖）**：DSH 经自定义路由的 **Tool Calling 回环**、**Structured Output**、**强制重试**，以及**持久化多任务传输**（headless 为一次性，长驻传输为 P2 设计项）。

## 9. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| DSH developer-preview，存在不兼容变更 | 锁可能漂移 | 已锁定 tag+commit；升级需重新验证 |
| 系统 Node 版本不满足 engines | 无法直接运行 | 隔离安装匹配 Node；P2 需纳入部署要求 |
| 自定义路由缺 DSH 目录元数据 | 工具/结构化输出未验证 | P2 用目录内/first-party 路由补齐 |
| 大上下文 token 成本 | 成本偏高 | P6 模型网关统一计量与预算 |

## 10. 最终判定

**VERDICT：PASS。** DSH 满足 P1 全部核心验收项，**推荐进入 P2 Runtime Adapter 开发**。
**DSH Adapter 保持实验性，生产 Runtime 切换需经项目负责人在 P2 之后另行批准。**

> **探针交付物**（位于 `%TEMP%\ResearchForge-P1-Probe`）：`DSH_VERSION_LOCK.md`、`P1_INTEGRATION_REPORT.md`、`PYTHON_NODE_PROTOCOL.md`、`TEST_RESULTS.md`、`SECURITY_REVIEW.md`、`PERFORMANCE_BASELINE.md`。本项目内仅新增本汇总报告。
