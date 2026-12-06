# RC12–RC20 API Matrix

| 阶段 | 方法 | 路径 | 说明 |
| --- | --- | --- | --- |
| RC13 | POST | `/v1/thesis/{id}/search` | 文献检索 |
| RC13 | POST | `/v1/thesis/{id}/verify` | 文献核验 |
| RC14 | 内部服务 | EvidenceGraphService | Claim/Evidence/Source/Locator |
| RC15 | 内部服务 | StudyDesignService | 研究设计 |
| RC16 | POST | `/v1/analysis/...` | 数据集、执行、图表 |
| RC17 | POST | `/v1/thesis/{id}/outline` | 大纲 |
| RC17 | POST | `/v1/thesis/{id}/write` | 章节写作 |
| RC17 | GET | `/v1/thesis/{id}/chapters/{cid}/versions` | 版本历史 |
| RC17 | POST | `/v1/thesis/{id}/export` | DOCX/PDF |
| RC18 | POST | `/v1/thesis/{id}/quality-gate` | 质量门禁 |
| RC18 | GET | `/v1/thesis/{id}/quality-gate/runs` | 门禁历史 |
| RC19 | POST | `/v1/thesis/{id}/collaboration/review` | 多 Agent 审稿 |
| RC19 | GET | `/v1/thesis/{id}/collaboration/runs` | 协作历史 |
| RC20 | POST | `/v1/thesis/{id}/research-loop` | 启动闭环 |
| RC20 | POST | `/v1/thesis/{id}/research-loop/runs/{rid}/resume` | 断点恢复 |
| RC20 | GET | `/v1/thesis/{id}/research-loop/runs` | 闭环历史 |

完整请求/响应见各阶段 `docs/architecture/rcXX/API_CONTRACT.md`。

