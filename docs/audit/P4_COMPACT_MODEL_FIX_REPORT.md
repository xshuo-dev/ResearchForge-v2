# P4 — compact_model 不存在导致 404 的修复报告

- 实施时间：2026-11-25 21:36（Asia/Shanghai）
- 执行者：`/root`（Codex 审计 Agent）
- 前置：P1 并发治理已完成（见 `P1_CONCURRENCY_GOVERNANCE_REPORT.md`）
- 约束遵守：**仅使用 Magpie 模型目录中真实存在的模型，未猜测模型名；`spark-x2.6` 主模型保持不变。**

## 1. 问题与根因

**现象**：Codex 进行上下文压缩（compaction）时请求 404。

**根因（已证实）**：
- 修复前 `magpie codex compact_model` 返回 **"Codex compaction model default"**。
- 该默认值解析为 **`gpt-6-luna`**，而此模型 **不在 Magpie 模型目录**（`C:\Users\<user>\.codex\magpie-models.json`）中。
- 实测：向网关请求 `gpt-6-luna` → **HTTP 404**，响应体明确：
  `magpie knows no model "gpt-6-luna"; did you mean maas/spark-x2.6? Name a model as provider/model...`
- 目录中真实模型仅 7 个：`maas/spark-x2.6`、`cloudbase/hy4-flash`、`cloudbase/hy4`、`cloudbase/hy4-preview`、`cloudbase/hy3`、`cloudbase/deepseek-v4.1-flash`、`cloudbase/deepseek-v4.1-flash-1017`。

**结论**：404 由 **compact_model 指向了目录中不存在的模型** 引起，非网络/鉴权/协议问题。

## 2. 修复内容

**操作**：将 Codex 的压缩模型从默认（`gpt-6-luna`，不存在）改为目录中真实存在的 `maas/spark-x2.6`。

```powershell
magpie codex compact_model maas/spark-x2.6
```

**为何选 `maas/spark-x2.6`**：
- 真实存在于 Magpie 目录（`maas/spark-x2.6`）。
- 已验证稳定（P6/P1 中实测成功率约 99%+，无 429 洪峰）。
- 与主模型一致，压缩任务语义匹配，且无需引入新的模型依赖。
- **未猜测任何模型名**，完全取自目录。

## 3. 配置差异（修改前 → 修改后）

存储位置：`C:\Users\<user>\.config\magpie\applied.json`（Magpie 持久化 Codex 字段）。

| 字段 | 修改前 | 修改后 |
|------|--------|--------|
| `codex.compact_model` | **空（默认 → gpt-6-luna）** | **`maas/spark-x2.6`** |
| `codex.model`（主模型） | `maas/spark-x2.6` | `maas/spark-x2.6`（**未变**） |
| `codex.subagent_model` | `cloudbase/deepseek-v4.1-flash-1017` | `cloudbase/deepseek-v4.1-flash-1017`（**未变**） |

`applied.json` 中 `codex` 记录（修改后）：
```json
"codex": {
  "at": "2026-11-25T21:36:40.9163253+08:00",
  "fields": {
    "compact_model": "maas/spark-x2.6",
    "model": "maas/spark-x2.6",
    "subagent_model": "cloudbase/deepseek-v4.1-flash-1017"
  }
}
```

**回滚方式**：`magpie codex compact_model default`（恢复默认），或从备份 `E:\ResearchForge\.rf-p4-backup-20261125_2125\` 还原 `config.toml` / `magpie-models.json`。

## 4. 独立测试（P4 验证）

向 Magpie 网关 `POST /v1/chat/completions` 分别请求两个模型，对比验证：

| 请求模型 | HTTP 状态 | 响应 | 解读 |
|----------|-----------|------|------|
| `maas/spark-x2.6`（**修复后压缩模型**） | **200** | 正常返回 | **压缩路径可达，404 已消除** |
| `gpt-6-luna`（**修复前默认值**） | **404** | `magpie knows no model "gpt-6-luna"; did you mean maas/spark-x2.6?` | **复现原始 404 根因** |

**验证结论**：
- 修复后 `compact_model = maas/spark-x2.6` 经网关 **返回 200**，**不再 404**。
- 对照实验复现了原始 404（`gpt-6-luna` 不存在），**根因与修复均已证实**。
- `magpie codex compact_model` 现返回 `Codex compaction model maas/spark-x2.6`，`magpie codex` 显示 `compaction model maas/spark-x2.6`。

## 5. 主模型不变的确认

- 修复前后 `codex.model` 均为 **`maas/spark-x2.6`**，**未被改动**。
- `codex.subagent_model` 仍为 `cloudbase/deepseek-v4.1-flash-1017`，**未被改动**。
- 仅 `compact_model` 一个字段发生变更，改动最小、聚焦。

## 6. 结论

**P4 已修复并验证 PASS**：Codex 上下文压缩的 404 由 `compact_model` 指向不存在的模型 `gpt-6-luna` 导致；已将其改为目录中真实存在、已验证可用的 `maas/spark-x2.6`，压缩请求不再 404，且主模型 `spark-x2.6` 保持不变。

---
*P4 修复已完成，根因经对照实验确认，压缩路径实测 200。*
