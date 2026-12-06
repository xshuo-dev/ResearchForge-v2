# RC20 Architecture — 端到端科研闭环

## 流程

```
POST /research-loop
  literature  → 检查文献记录/检索历史
  evidence    → 检查 Claim/Evidence/Source
  design      → 检查 study_designs
  analysis    → 检查 analysis_datasets + analysis_runs
  writing     → 检查非空章节
  quality     → 真正执行 RC18 质量门禁
  collaboration → 真正执行 RC19 多 Agent 审稿
  delivery    → 仅当 quality=completed 时导出 DOCX/PDF
```

## 状态机

```
pending → running → completed
                  ├→ blocked   (输入缺失，原因写入 error)
                  └→ failed    (执行异常)
```

运行级状态：

- `completed`：全部步骤 completed
- `partial`：存在 blocked，但无 failed
- `failed`：存在 failed

## 断点恢复

`POST /runs/{runId}/resume` 读取已有步骤：

- `completed` 步骤跳过；
- `blocked` / `failed` / `pending` 重新执行；
- 重新汇总运行状态。

## 诚实边界

- 不自动发起外部文献检索（网络/限流不可控）；没有记录就 `blocked`。
- 不自动生成研究设计、数据或正文；没有真实数据就 `blocked`。
- `quality` 未 PASS 时 `delivery` 拒绝导出。

