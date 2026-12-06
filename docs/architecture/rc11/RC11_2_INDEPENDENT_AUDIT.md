# RC11.2 Stage F — 独立安全审计

> **类型**：独立只读审计
> **执行日期**：2026-11-30
> **审计依据**：RC11.1、RC11.2 各阶段报告 + 直接对真实 v24 库的核验（`.work\rc11\rc11_2\audit_verify.py`）
> **结论**：**GO（离线验收标准内）** —— 离线安全能力完整有效；真实 Runtime/生产演练为独立待补项

## 1. 审计范围与保护

- 只读审计 + 隔离库核验；未修改产品代码（仅测试夹具/断言修复，见 Stage C）。
- 未 commit/merge/push，未切换默认 Runtime，未动生产数据库。
- 直接对真实 v24 SQLite 库核验安全属性，非仅依据迁移脚本名称。

## 2. 逐项核验

### 2.1 RC10 ReleaseService 8 个方法完整保留 — PASS

`runtime/sidecar/store.py`（sha256 `ad130b11...`）中 8 个方法全部存在，`runtime/ops/release.py` 调用链完整。RC10 ReleaseService 测试 **22 passed**。

### 2.2 Durable v23 与 P3.1 安全能力完整 — PASS

直接核验（`audit_verify.py`，schema=24）：

```
durable_tables_present: [event_heads, external_effects, task_checkpoints, task_idempotency, tool_invocations]
backup_runs_present: true
immutability_triggers: [events_no_delete, events_no_update, external_effects_no_delete,
  external_effects_no_reclassify, tool_invocations_no_delete, tool_invocations_no_reclassify]
```

- 6 个不可变触发器全部存在（events、tool_invocations、external_effects 的防删/防改判）。
- v24 为纯增量（`ALTER TABLE ADD COLUMN` + `CREATE TABLE IF NOT EXISTS`），未移除任何 v23 durable 结构。
- Durable 回归 **101 passed**。

### 2.3 不可变事件与唯一索引仍然有效 — PASS

```
idx_events_task_seq_unique: true
event_update_blocked: true   # 直接 UPDATE events 被数据库触发器拒绝
```

- `idx_events_task_seq` 为 UNIQUE（`CREATE UNIQUE INDEX ... ON events(task_id, seq)`）。
- 直接对 `events` 行执行 UPDATE 被 `events_no_update` 触发器阻断（`IntegrityError`）。

### 2.4 Lease/Fencing 仍然有效 — PASS

- 多 Worker 并发认领测试（`test_rc11_7_durable_stability.py`）通过：6 Worker 竞争仅 1 个持有租约。
- Fencing Token 测试（`test_durable_fencing.py`）通过：过期 Worker 旧 Token 写入被拒。
- 审计脚本验证恢复后 `lease_acquired_after_resume: true`（恢复流程正确重新获取租约）。

### 2.5 未知外部副作用不会盲目重放 — PASS

```
effect_status_after_recover: unknown
unknown_effect_blocked_on_retry: true
retry_blocked_reason: RECONCILIATION_REQUIRED
```

- 崩溃前 `pending` 的副作用被恢复为 `unknown`。
- 新 Attempt 重试同一副作用被阻断（`RECONCILIATION_REQUIRED`），不自动重放。
- 跨进程真实验证（Stage A）：崩溃后 `tool_invocations` 仅 1 行，无重复执行。

### 2.6 OpenHands 恢复结果有真实证据 — PARTIAL

- **真实跨进程恢复链路**：双进程、真实 SQLite、真实 `OpenHandsAgentRuntime.resume()`，Checkpoint 跨进程存活且校验、副作用对账、状态机推进——**真实证据充分（PASS）**。
- **真实模型续跑**：配置密钥无效，**NOT VERIFIED**。

### 2.7 DSH ACP 状态没有夸大 — PASS

- 契约层（真实 ACP 协议 + fake agent）15 passed，能力如实描述。
- 真实层明确标记 **NOT VERIFIED**（已装 `dsh` 非 ACP 服务端，第一手探测 `Connection closed`/WinError 2），**未以模拟响应冒充真实**。

### 2.8 Integration 测试未通过降低标准制造 PASS — PASS

- Stage C 修复仅涉及：夹具 teardown 顺序（真实缺陷）+ 版本字面量动态化（保留全部语义断言）。
- **未提高超时、未跳过、未 xfail、未删除、未降低断言**。
- 修复后 5 次连续全量 Integration 零崩溃，3 次连续零失败。

### 2.9 数据库迁移不会破坏旧数据 — PASS

- 合成库演练 13/13：v22→v24 迁移后行数前后一致、`integrity_check` ok、`backup_runs` 保留、业务写读正常、回滚可靠。
- v22→v23 保留场景（`test_rc11_4`）验证遗留 tasks/events 数据完整。

### 2.10 没有意外修改默认 Runtime — PASS

- `RuntimeRegistry(default="openhands")`（`server.py:148`）未变。
- 仅注册 `openhands`，DSH 未注册、非默认。
- 本次审计未修改任何 Runtime 配置。

## 3. 审计结论汇总

| 审计项 | 结论 |
| --- | --- |
| RC10 ReleaseService 8 方法保留 | PASS |
| Durable v23 / P3.1 安全能力 | PASS |
| 不可变事件 + 唯一索引 | PASS |
| Lease / Fencing | PASS |
| 未知副作用不重放 | PASS |
| OpenHands 恢复真实证据 | PARTIAL（模型层 NOT VERIFIED） |
| DSH ACP 无夸大 | PASS |
| 测试未降标准制造 PASS | PASS |
| 迁移不破坏旧数据 | PASS |
| 默认 Runtime 未变 | PASS |

## 4. NOT VERIFIED 清单

| 项 | 原因 |
| --- | --- |
| 真实模型调用 | 配置 DeepSeek 密钥无效（Authentication Fails） |
| 真实 DSH ACP 会话/恢复 | 已装 `dsh` 非 ACP 服务端 |
| 真实生产备份迁移演练 | 无授权生产备份（BLOCKED） |

## 5. 最终建议

**GO（在离线验收标准内）。** RC11.2 的离线安全能力（Durable、不可变、租约、副作用保护、迁移、回归）完整有效且有真实证据。真实 Runtime 模型层与生产演练为环境性待补项，不构成离线合并的阻塞，但**生产发布前必须补齐**。
