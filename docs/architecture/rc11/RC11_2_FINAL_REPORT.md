# RC11.2 — 最终验收报告

> **类型**：Runtime Recovery & Integration Stability Closure 最终验收
> **主线**：`E:\ResearchForge`（分支 `fix/thesis-workspace-delivery-rc1`，HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`）
> **执行日期**：2026-11-30
> **输入**：RC11.2 各阶段报告（Baseline / OpenHands / DSH / Stability / Drill / Test / Audit / Rollback）
> **最终结论**：**CONDITIONAL GO** —— 离线恢复链路与稳定性已闭环；真实模型层与生产演练为环境性待补项

## 0. 验收总表

| 验收项 | 结果 |
| --- | --- |
| 基线一致性 | **PASS**（命名冲突厘清；SCHEMA_VERSION v23→v24 并发前移已记录并适配） |
| OpenHands 真实恢复 | **PARTIAL**（跨进程恢复链路真实通过；模型续跑 NOT VERIFIED） |
| DSH ACP 真实恢复 | **NOT VERIFIED**（客户端契约 PASS；真实 ACP 服务不可用） |
| Integration 稳定性 | **PASS**（5 次连续零崩溃，3 次连续零失败） |
| 数据库演练准备度 | **PARTIAL**（合成库 13/13 就绪；生产演练 BLOCKED） |
| RC10 ReleaseService 完整性 | **PASS**（8 方法 + 调用链完整，22 测试通过） |
| Durable v23 完整性 | **PASS**（6 触发器、唯一索引、P3 表完整，101 测试通过） |
| 全量回归 | **PASS**（Unit 480 passed；Integration 稳定） |
| 独立审计 | **GO（离线标准内）** |
| P4 启动条件 | **具备（可启动，见第 7 节）** |

## 1. 各阶段执行结果

### 阶段 0：基线核验 — PASS

- 分支/HEAD 未变；22 个 tracked 修改、大量 untracked。
- **命名冲突**：既有 `RC11_2_PRODUCTION_RUNTIME_INTEGRATION.md` 为不同主题（AgentRuntime 集成），本任务不覆盖，使用新文件名。
- **代码漂移**：`store.py` 期间并发前移 v23→v24（纯增量），durable 结构完整保留。

### 阶段 A：OpenHands 跨进程真实恢复 — PARTIAL

- **真实双进程**验证：进程 1 硬崩溃（`os._exit(3)`），进程 2 恢复。
- Checkpoint 跨进程存活且校验通过，副作用 `pending→unknown`，resume 携带**真实** checkpoint_id，状态机推进 RUNNING。
- 工具调用连续性：无重复执行（1 行），新 attempt 重试被 `RECONCILIATION_REQUIRED` 阻断。
- **模型续跑 NOT VERIFIED**：配置 DeepSeek 密钥无效（Authentication Fails）。

### 阶段 B：DSH ACP 真实恢复 — NOT VERIFIED

- 客户端契约层 PASS（15 测试，含 `resumeSession`）。
- 第一手探测确认已装 `dsh`（0.1.5-rc.1）为 profile 启动器，**非 ACP 服务端**（WinError 2 / Connection closed）。
- 真实会话/恢复 **NOT VERIFIED**，未以模拟响应冒充。

### 阶段 C：Integration 稳定性 — PASS

- 根因：夹具 teardown 顺序错误（`store.close()` 先于 `runner.shutdown()`），后台 watchdog 线程写已关闭 SQLite 句柄 → 访问违规。
- 修复：夹具 teardown 先 `runner.shutdown()`；v24 漂移的版本断言动态化。
- **未提高超时、未跳过、未降断言**。
- 5 次连续全量 Integration 零崩溃，3 次连续零失败。

### 阶段 D：数据库演练准备度 — PARTIAL

- 工具链就绪（`drill_tool.py` + `drill_driver.py`）。
- 合成库演练 **13/13 PASS**（校验/预检/快照/迁移/重复迁移/回滚/恢复/业务读写/报告）。
- **生产备份演练 BLOCKED**（无授权备份）。

### 阶段 E：全量回归 — PASS

- Unit **480 passed, 1 skipped**。
- 定向组全部通过：RC10 22、Durable 101、Preflight 17、OpenHands 29、DSH 15、DAG/Sidecar 24。
- Integration 稳定全通过。

### 阶段 F：独立审计 — GO（离线标准内）

- 10 项安全/完整性核验全部通过或如实标注（详见 `RC11_2_INDEPENDENT_AUDIT.md`）。

## 2. 保护边界遵守

- 未 commit / merge / push / reset / clean / rebase。
- 未部署、未操作生产数据库。
- 未切换默认 Runtime（OpenHands 保持默认）。
- 未覆盖用户既有修改（RC11.2 仅改 2 个测试文件的最小修复）。
- 未删除历史交付物。

## 3. NOT VERIFIED / BLOCKED 清单

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 真实模型调用（OpenHands/DeepSeek） | NOT VERIFIED | 配置密钥无效 |
| 真实 DSH ACP 会话/恢复 | NOT VERIFIED | 无独立 ACP 服务端 |
| 真实生产备份迁移演练 | BLOCKED | 无授权生产备份 |
| 真实网络（realnetwork） | 单独统计 | 外部注册表可达性 |

## 4. 关键证据文件

- 探针：`.work\rc11\rc11_2\{oh_recovery_probe.py, dsh_acp_real_probe.py, audit_verify.py, drill_tool.py, drill_driver.py}`
- 演练报告：`.work\rc11\rc11_2\drill\drill_report.json`
- OpenHands 证据：`.work\rc11\rc11_2\oh_recovery\{phase1,phase2}.evidence.json`
- 稳定性：`.work\rc11\rc11_2\flaky_ids.txt`

## 5. 关键文件 SHA256（RC11.2 时点）

| 文件 | SHA256 |
| --- | --- |
| `runtime/sidecar/store.py` | `ad130b112319b7432a6b615f55dc7d8f5b15377e2c9a94c199a56282bc013ae3` |
| `runtime/harness/durable.py` | `9af67bcf1087f477aabbdcbffc6abe2ec76c9ad314df9e47a4fc5dab6a6066fb` |
| `runtime/adapters/dsh/acp_adapter.py` | `42f9b049a0ce4abe481ee4d570e24b52104e9b2d0d95d42e04323cf0518be694` |
| `runtime/ops/preflight.py` | `4c69b99e8d6c5a890c8d39c4ee4889fd0cc5908dce5f182eb9fa40b19af95a3c` |
| `tests/integration/test_rc11_5_runtime_recovery.py` | `5451a8194fb9df856ac039165b82b248f381e7ef1853907c3411b665a2e9ea74` |
| `tests/integration/test_rc11_4_durable_integration.py` | `c8c3fd5f8e19fef494c75f7a04f19a49153a3159c5e768da82ee09d2ae38a72b` |

## 6. 剩余风险

1. **真实模型层未验证**：跨进程恢复链路真实通过，但模型续跑未经验证。生产使用前需有效凭据。
2. **DSH ACP 服务端缺失**：客户端契约完整，但无真实 ACP 服务端可接。
3. **生产演练 BLOCKED**：v24 在生产规模库上的行为仅有合成/副本佐证。
4. **并发代码漂移**：`store.py` 期间被并发修改，后续合并需重新核对基线。

## 7. P4 是否具备启动条件

**具备，可启动。**

依据：
- P4（Research Domain 工具接入）依赖 **P2 + P3**。P2（Runtime Adapter）与 P3（Durable Task Engine）均已完成。
- P4 核心是领域工具接线（文献、证据、核验、写作、导出 + 知识库），属**确定性工具边界**，不依赖真实 Runtime 模型层或生产迁移演练。
- Durable 引擎（P3）的离线安全能力已验证完整有效，可作为 P4 领域工具的执行底座。
- NOT VERIFIED 项（真实模型、DSH ACP、生产演练）为**运行时/环境性**待补，不阻塞 P4 的领域工具接入开发。

**建议**：P4 可启动；启动前建议先获取有效模型凭据（补做真实模型验证）与授权生产备份（补做生产演练），以降低 P4 端到端联调时的返工风险。

## 8. 最终结论

**CONDITIONAL GO。**

RC11.2 完成了 Runtime Recovery 与 Integration Stability 的离线闭环：OpenHands 真实跨进程恢复链路验证通过，watchdog 抖动根因修复、稳定性达标，数据库迁移演练工具链就绪，全量回归与独立审计通过。**真实模型层与真实 DSH ACP 服务、生产备份演练因环境不可用标记 NOT VERIFIED / BLOCKED，不构成离线验收阻塞，但为生产发布前必须补齐的前置条件。**

**P4 具备启动条件。** 等待人工批准是否进入 P4，以及何时补做真实模型验证与生产备份演练。
