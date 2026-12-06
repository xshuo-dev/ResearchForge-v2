# RC12–RC20 Trusted Baseline

## 核验时间

2026-12-01，工作区 `E:\ResearchForge`。

## Git

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 祖先 | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` |

未执行 commit / push / merge / reset / clean / rebase。

## 源码核验

| 能力 | 源码 | 状态 |
| --- | --- | --- |
| 文献检索 | `runtime/thesis/literature_search.py`、`literature.py` | IMPLEMENTED |
| 文献核验 | `runtime/thesis/literature_verify.py` | IMPLEMENTED |
| Evidence Graph | `runtime/thesis/evidence_graph.py` | IMPLEMENTED |
| PDF 解析 | `runtime/thesis/pdf_extractor.py` | IMPLEMENTED（OCR PARTIAL） |
| 研究设计 | `runtime/thesis/study_design.py` | IMPLEMENTED |
| 数据分析 | `runtime/thesis/data_analysis.py` | IMPLEMENTED |
| 论文写作 | `runtime/thesis/service.py`、`writing.py`、`pdf_export.py` | IMPLEMENTED |
| 质量门禁 | `runtime/thesis/quality_gate.py` | IMPLEMENTED（本阶段） |
| 多 Agent 协作 | `runtime/thesis/collaboration.py` | IMPLEMENTED（本阶段） |
| 端到端闭环 | `runtime/thesis/research_loop.py` | IMPLEMENTED（本阶段） |

## 数据库

`SCHEMA_VERSION = 32`，迁移 v24–v32 均存在：

- v24–v27：RC12–RC15
- v28：RC16 数据分析
- v29：RC17 写作引擎
- v30：RC18 质量门禁
- v31：RC19 协作
- v32：RC20 闭环

## 测试基线（本次真实执行）

```
tests/unit:        628 passed, 1 skipped
tests/integration: 309 passed, 4 skipped, 0 failed
```

首次全量集成曾出现 2 项瞬时失败（`test_skill_lifecycle.py`、`test_rc11_7_openhands_cross_process_recovery.py`），单独复跑与第二次全量均通过；根因是临时目录/子进程清理竞态，非功能回归。

## 环境限制

- 无可用 DeepSeek 凭据：真实模型写作/审稿 = NOT VERIFIED。
- Crossref/OpenAlex 真实网络受限：外部核验 = NOT VERIFIED。
- Web 端 `Models.tsx` 存在 3 个既有类型错误，与本阶段无关。

