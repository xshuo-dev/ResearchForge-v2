# RC11.1 — 最终验收报告

> **类型**：主线增量合并最终验收
> **主线**：`E:\ResearchForge`（分支 `fix/thesis-workspace-delivery-rc1`，HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`）
> **侧线**：`E:\ResearchForge-V2-SideLine`
> **执行日期**：2026-11-30
> **输入**：`RC11_1_MERGE_IMPLEMENTATION.md`、`RC11_1_REGRESSION_RESULTS.md`、`RC11_1_MIGRATION_EVIDENCE.md`、`RC11_1_RELEASESERVICE_PRESERVATION.md`
> **最终结论**：**CONDITIONAL GO —— 源码层面 Durable 能力已收敛，可进入正式合并评估；生产演练与 F-06 真实验证为剩余前置条件，须人工批准。**

## 0. 验收项目总表

| 验收项目 | 结果 |
| --- | --- |
| RC11.1-A RC10 测试断言修复 | **PASS** |
| RC11.1-B 历史脏数据 Preflight | **PASS** |
| RC11.1-C 生产备份副本迁移演练 | **BLOCKED**（补充演练 12/12 + 23/23 通过） |
| RC11.1-D 逐文件增量移植 | **PASS**（源码无需移植，主线已收敛） |
| RC11.1-E 主线完整回归 | **PARTIAL**（Unit 稳定；Integration 既有抖动） |
| RC11.1-F F-06 Runtime 恢复 | **PARTIAL / NOT VERIFIED（真实 Runtime）** |
| RC11.1-G 报告交付 | **PASS** |
| ReleaseService / RC10 保留 | **PASS** |
| 主线保护（不合并/不Commit/不改生产库） | **PASS** |

## 1. 最终决策回答

### 1.1 RC11.1 各阶段是否完成

- **A 测试断言**：完成。5 处 `schema_version == 22` 硬编码全部改为动态 `SCHEMA_VERSION`，保留真实兼容性语义，未删除断言。RC10 ReleaseService 测试 22 passed。
- **B 脏数据 Preflight**：完成。新增只读 `runtime/ops/preflight.py`（12 项检查，Schema 感知），17 项测试通过且变异采样证明承重。
- **C 生产演练**：**BLOCKED**。无用户授权的生产备份副本。磁盘候选扫描确认全部为本地开发/测试态。补充演练（本地开发副本 12/12、合成规模 23/23）通过。**不得以合成库冒充生产演练。**
- **D 逐文件移植**：**完成，结论为无需移植源码**。主线已收敛 Durable Task Engine（`durable.py` 逐字节一致、`SCHEMA_VERSION=23` 含完整 P3.1 加固、8 个 RC10 方法完整保留）。侧线 V2-P2 适配器为不兼容契约，不移植。
- **E 主线回归**：**PARTIAL**。Unit 459 passed/1 skipped 稳定；Integration 非确定性（既有 watchdog 访问违规抖动，非 RC11.1 引入）。
- **F F-06**：**PARTIAL**。契约/Mock 层通过，真实 Runtime 恢复 NOT VERIFIED，已建隔离方案。
- **G 报告**：5 份报告已交付。

### 1.2 F-06 真实 Runtime 恢复还缺什么

| 能力 | 契约(A) | Mock/契约(B) | 真实(C) | 跨进程(D) |
| --- | --- | --- | --- | --- |
| OpenHands Session Resume | PASS | PASS（`test_rc11_5`） | **NOT VERIFIED** | **NOT VERIFIED** |
| OpenHands 跨进程恢复 | PASS | PASS | **NOT VERIFIED** | **NOT VERIFIED** |
| DSH 真实 ACP Session | PASS | PASS（`test_rc11_dsh_acp_adapter`） | **NOT VERIFIED** | **NOT VERIFIED** |
| DSH ACP Session Resume | PASS | PASS（`resumeSession` 契约） | **NOT VERIFIED** | **NOT VERIFIED** |
| 真实跨进程崩溃恢复 | — | 部分（故障注入） | **NOT VERIFIED** | **NOT VERIFIED** |

**缺失**：真实的 OpenHands 进程、真实的 DSH ACP 服务与可用模型凭据。当前 `test_rc11_5` 使用 `FakeAdapter`，明确标注真实模型执行 NOT VERIFIED；DSH 用例使用 fake ACP agent。

**隔离方案（已落实）**：

1. 未验证的恢复能力**不会被生产默认启用**——主线默认 Runtime 为 OpenHands，恢复经 Durable 引擎，不自动重放 unknown 副作用。
2. 真实验证入口已保留（`test_rc11_5`、`test_rc11_dsh_acp_adapter` 的契约层），待真实环境可用时直接升级为真实验证。
3. F-06 未验证**不阻塞**已验证 Durable 能力（F-01~F-05）的增量移植——这些在主线已收敛并通过 147 项定向测试。

### 1.3 主线 v22 是否具备升级 v23 的条件

**具备（在隔离副本验证范围内）。** v23 迁移纯增量、幂等、可回滚，12/12 与 23/23 演练零对象丢失，`backup_runs` 与 ReleaseService 结构完整保留。**但最终生产升级以真实生产备份演练通过为前置。**

### 1.4 P3.1 开发是否可信

**可信（在已验证范围内）。** F-01~F-05（事件不可变、跨 Attempt 副作用保护、租约/Fencing、Checkpoint 一致性、Attempt 单调性）在主线源码中完整存在，147 项 durable/release/preflight 定向测试通过。真实 Runtime 恢复（F-06）与生产演练为独立待补项。

### 1.5 是否具备进入主线增量合并评估的条件

**是，CONDITIONAL GO。** 源码层面无需额外移植；剩余前置为：

1. 用户授权的真实生产备份，完成 RC11.1-C 生产演练。
2. 真实 OpenHands / DSH ACP + 凭据，完成 F-06 真实恢复验证。
3. Integration 既有交互式抖动的独立治理排期（非本阶段范围）。

## 2. NOT VERIFIED 清单

| 项目 | 原因 | 影响 |
| --- | --- | --- |
| RC11.1-C 真实生产备份迁移演练 | 无用户授权的生产备份 | 生产升级的最终前置 |
| F-06 OpenHands 真实 Session Resume / 跨进程 | 无真实 OpenHands 进程 + 凭据 | 真实恢复能力未证 |
| F-06 DSH 真实 ACP Session / Resume | 无真实 DSH ACP 服务 + 凭据 | DSH 真实恢复未证 |
| F-06 真实跨进程崩溃恢复 | 外部 Runtime 不可用 | 崩溃恢复端到端未证 |
| 真实网络（realnetwork）用例 | 外部注册表可达性 | 单独统计，未计入主回归 |

## 3. 剩余风险

1. **生产演练 BLOCKED**：v23 在生产规模数据库上的行为仅有合成/副本佐证，真实生产数据分布可能引入未预见问题。
2. **F-06 真实恢复未证**：契约层保证逻辑正确，但真实进程/会话恢复未经验证，不得宣称生产级恢复能力。
3. **Integration 既有抖动**：watchdog 访问违规在 Windows 上非确定性，影响全量集成测试稳定性，需独立治理。
4. **侧线 V2-P2 契约不兼容**：若未来采纳侧线适配器，须先做契约适配，当前明确不采用。

## 4. 保护边界确认

- 未修改生产数据库（所有演练在 `.work/rc11/` 隔离副本）。
- 未合并主线、未创建 Commit、未推送 GitHub、未部署。
- 未切换默认 Runtime（OpenHands 保持默认）。
- 未整文件覆盖 `store.py`、未整树合并侧线。
- 未删除任何 RC10 方法，ReleaseService 完整保留。
- 未启动 P4、RC12。

## 5. 最终结论

**CONDITIONAL GO。**

ResearchForge 主线已实质收敛 Durable Task Engine（F-01~F-05），RC11.1 源码层面无需从侧线移植。本阶段完成了测试断言修复、脏数据预检、回归验证与 ReleaseService 保留核验。**剩余前置为真实生产备份演练（BLOCKED）与 F-06 真实 Runtime 恢复验证（NOT VERIFIED）。**

在上述两项前置补齐前，**不进行正式合并与生产发布**。所有未验证项已明确标注，未伪造任何结果，未通过跳过测试获得 PASS。

**下一步**：等待人工批准——(1) 授权真实生产备份以补做 RC11.1-C；(2) 提供真实 OpenHands / DSH ACP + 凭据以补做 F-06；(3) 决定是否据此启动正式合并。
