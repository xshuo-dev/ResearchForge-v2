# RC20 Security Audit

| 风险 | 处置 |
| --- | --- |
| 伪造步骤成功 | 每步检查真实表；缺失即 `blocked`，不写占位内容 |
| 质量未过仍交付 | `delivery` 要求 `quality=completed` |
| 跨项目数据 | 所有查询带 `project_id`；未知项目拒绝 |
| 任意表查询 | `_count` 仅允许 3 个白名单表 |
| 导出失败伪装成功 | 校验文件存在，否则 `failed` |
| 串 run 读取状态 | `delivery` 使用当前 `run_id` 的步骤 |
| 历史覆盖 | 运行与步骤 append-only，恢复只更新状态 |
| 任意格式 | 仅 `docx` / `pdf` |

## 未覆盖

- 外部文献 API 的自动调用与限流处理（RC13 独立能力）。
- 项目级 RBAC（RC9）。

