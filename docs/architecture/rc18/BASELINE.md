# RC18 Baseline — 论文质量验证

## 工作区基线

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 祖先 | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未改写） |
| 迁移前 Schema | v29（RC17 写作引擎） |
| 迁移后 Schema | v30（RC18 质量门禁） |

## 起点能力

RC18 开始前，系统已经具备：

- RC6.6 `runtime/thesis/quality_evaluator.py`：确定性维度评分（文献、引用、证据覆盖、claim 支持）。
- RC17 论文写作引擎：章节、版本链、写作运行记录、DOCX/PDF 导出。
- Thesis 文档存储：`work` / `claim` / `comment` / `outline` / `record`。
- Citation Verification（RC6.2）写入 `work.verification` 的 `verified` / `mismatch` 状态。

## RC18 缺口

1. 没有把“引用核验 + claim 证据 + 章节完整性”汇总成一个可执行的门禁裁决。
2. 门禁结果不可持久化，无法审计历史判定。
3. 没有可复用的返工清单（rework）输出。

## 保护约束

- 只做增量迁移，v11–v29 的表和数据不动。
- 不修改 RC17 已验收的写作与版本逻辑。
- 不修改 Provider Gateway / DeepSeek 配置。
- 不创建 commit。

