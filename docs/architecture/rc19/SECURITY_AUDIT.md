# RC19 Security Audit

| 风险 | 处置 |
| --- | --- |
| 任意 reviewer 冒充 | 角色白名单 `REVIEWER_ROLES`，未知角色直接拒绝 |
| 跨项目数据访问 | 所有查询带 `project_id`；未知项目在写入前拒绝 |
| 失败被伪装成成功 | 失败任务 `state=failed`，运行 `state=partial`，并生成 critical finding |
| 重复运行覆盖历史 | UUID run_id + append-only 运行记录 |
| 并发写坏数据库 | Store 使用线程本地连接；任务更新在主线程完成 |
| 伪造 token/成本 | 确定性执行固定为 0，不做估算填充 |
| 桌面端任意 HTTP | `sidecar_request` 仅允许 `/v1/` 与 GET/POST/PUT/DELETE，且仍受 sidecar token 约束 |

## 未覆盖

- 项目级 RBAC（RC9 范围）。
- 模型型 reviewer 的真实 token 计量（当前无模型调用）。

