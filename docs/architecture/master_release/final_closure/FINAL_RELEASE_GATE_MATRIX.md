# v1.0.0 — 最终发布门禁矩阵（RC21-F）

日期：2026-12-01
基线：`E:\ResearchForge`，HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`

---

## 1. 15 项发布门禁

| # | 门禁 | 结论 | 本轮证据 |
|---|---|---|---|
| 1 | 主线源码完整 | **PASS** | 分支/HEAD 未变；RC1 祖先成立；0 删除；既有未提交修改全部保留 |
| 2 | Web 构建通过 | **PASS** | `tsc` exit 0；`build ok: app.js 7,929,111 / app.css 150,852` |
| 3 | Desktop 构建通过 | **PASS** | `cargo check` 59.10s；`cargo test` 9 passed；release 3m18s；exe 5,105,664 bytes |
| 4 | 数据库迁移连续 | **PASS** | Schema 33；v5→v33 零丢行；迁移 4 项（幂等/回滚/失败事务） |
| 5 | 备份和恢复通过 | **PASS** | 25.98 GB 备份；恢复演练 18/18 |
| 6 | RBAC 通过 | **PASS** | 10 项（拒绝、越权、审计、列表过滤） |
| 7 | Python 执行安全边界明确 | **PASS（边界已明确）** | `PYTHON_EXECUTION_BOUNDARY.md`；API 返回 `isolation=process`/`sandboxed=false`；6 项实测 |
| 8 | 模型供应商能力有真实证据 | **NOT VERIFIED / BLOCKED** | 无授权凭据；未发起调用；网关单测通过 |
| 9 | 文献服务能力有真实证据 | **PARTIAL** | OpenAlex HTTP 200；Crossref SSL 不可达（3 skipped） |
| 10 | 科研闭环通过 | **PASS（确定性编排）** | 8/8 步 completed；反例 `partial` 不编造 |
| 11 | DOCX/PDF 交付通过 | **PASS** | E2E DOCX 37,075 bytes + sha256；PDF 导出真实字节断言 |
| 12 | 依赖和许可证检查通过 | **BLOCKED** | 审计完成（232/4/409），但项目 LICENSE 未定 + `lmnr-claude-code-proxy` 专有 |
| 13 | 安装升级通过 | **PARTIAL** | DB 升级/回滚 PASS；NSIS 生成 PASS；静默安装 exit 2（环境） |
| 14 | 回滚方案通过 | **PASS** | 迁移 down + 备份树 + 演练记录 |
| 15 | 独立验收 GO | **CONDITIONAL GO** | 3 项强制门禁未达（8、12、13） |

统计：**PASS 10 · PARTIAL 2 · BLOCKED 2 · NOT VERIFIED 1 · CONDITIONAL GO**

## 2. RC21-F 子任务状态

| 子任务 | 结论 | 关键证据 |
|---|---|---|
| F1 Rust/Tauri | **PASS（构建+运行）**；MSI BLOCKED；安装 FAIL（环境） | `RUST_TAURI_BUILD_REPORT.md`、`DESKTOP_INSTALLATION_REPORT.md` |
| F2 Python 边界 | **PASS（方案 A 明确）** | `PYTHON_EXECUTION_BOUNDARY.md`；6 passed |
| F3 许可证/声明 | **PARTIAL / BLOCKED** | `THIRD_PARTY_LICENSE_AUDIT.md`、`LICENSE_REVIEW.md`、`THIRD_PARTY_NOTICES` |
| F4 临时文件 | **PASS** | 37 项分类：2 保留 / 35 归档 / 0 删除；哈希 MATCH 35/35 |
| F5 真实模型 | **NOT VERIFIED / BLOCKED** | `MODEL_CALL_VERIFICATION.md` |
| F6 全量回归 | **PASS（本地）**；Crossref BLOCKED | `FINAL_REGRESSION_REPORT.md` |

## 3. 强制门禁差距

| 门禁 | 差距 | 关闭方式 | 需要谁 |
|---|---|---|---|
| 8 真实模型 | 无授权付费凭据 | 一次有界调用并记录 token/成本/哈希 | 用户授权 |
| 12 许可证 | 项目 LICENSE 未定；专有依赖未排除 | 负责人选定许可证；打包排除 `lmnr*` 或取得授权 | 用户/法务 |
| 13 安装 | NSIS 静默安装 exit 2 | 在普通交互桌面复验；或提供 MSI（需 WiX） | 环境/用户 |

## 4. 不得变更的结论

- 不把 CONDITIONAL GO 改为 GO；
- 不把“代码已实现”当作“真实模型已验证”；
- 不把 OpenAlex 成功当作 Crossref/Semantic Scholar 全部通过；
- 不把便携启动当作安装包安装成功。
