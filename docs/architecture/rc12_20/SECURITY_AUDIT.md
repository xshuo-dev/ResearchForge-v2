# RC12–RC20 Security Audit

| 面 | 结论 | 说明 |
| --- | --- | --- |
| SQL 注入 | PASS | 全部参数化；动态表名有白名单 |
| 跨项目隔离 | PASS | 查询均带 `project_id`；未知项目拒绝 |
| 伪造验证结果 | PASS | 验证状态由服务层约束；模型不能直接写 verified |
| 伪造证据/页码 | PASS | Evidence 必须来自真实 PDF 提取与 Locator |
| 质量门禁绕过 | PASS | 规则读数据库事实；未过门禁不交付 |
| 失败伪装成功 | PASS | blocked/failed 显式持久化 |
| 桌面端任意 HTTP | PASS | 仅 `/v1/` + 白名单方法 + sidecar token |
| 密钥泄露 | PASS | 未新增密钥读取；无日志输出凭据 |
| 不可逆操作 | PASS | 无生产部署、无 reset/clean、无 commit |

## 待加强

- 项目级 RBAC（RC9 已设计，未在本阶段扩展）。
- 外部 API 响应签名/缓存策略。

