# RC12–RC20 Final Architecture

```
Frontend (Workbench / Web / Desktop)
        │  HTTP + X-RF-Token / Tauri sidecar_request
        ▼
Sidecar HTTP (runtime/sidecar/server.py)
        │
        ├── ThesisService           写作、章节、版本、导出
        ├── LiteratureSearch/Verify 检索、去重、DOI 核验
        ├── EvidenceGraphService    Claim/Evidence/Source/Locator/Verification
        ├── StudyDesignService      研究问题、假设、变量、实验
        ├── DataAnalysisService     隔离 Python、统计、图表、复现
        ├── QualityGateService      规则门禁 + 可选 RC6.6 评分
        ├── CollaborationService    4 审稿角色并发 + 冲突 + 恢复
        └── ResearchLoopService     8 步端到端编排
        │
        ▼
SQLite schema v32（增量迁移 v24–v32）
```

## 数据流

1. 项目与论文工作区建立。
2. 文献检索/导入 → `work` 记录与检索历史。
3. PDF 解析 → Evidence + Locator。
4. 研究设计 → `study_designs` / `hypotheses` / `experiment_designs`。
5. 数据分析 → `analysis_datasets` / `analysis_runs` / `analysis_artifacts`。
6. 写作 → 章节 + 版本 + 写作运行。
7. 质量门禁 → `quality_gate_runs`。
8. 多 Agent 审稿 → `collab_runs` / `collab_tasks` + `review_*`。
9. 闭环 → `research_loop_runs` / `research_loop_steps`，最终 DOCX/PDF。

## 边界

- 所有科研数据由 ResearchForge 自己持有，不交给外部 Runtime。
- 外部模型/文献 API 只作为工具，不作为事实来源。
- 任何缺失输入必须显式 `blocked`，不得生成占位内容。

