# SECURITY ARCHITECTURE — 安全架构设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`MODEL_GATEWAY_DESIGN.md`、`DATA_OWNERSHIP.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标与底线

建立覆盖接入、执行、数据、外部服务全链路的安全体系，**且安全不降级**。

**核心原则**：**引入 DSH 不得降低现有安全策略**；**任何集成不得绕过既有权限、沙箱与密钥边界**。

## 2. 现状安全基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| Sidecar 鉴权 | loopback HTTP，`X-RF-Token` 头 + `hmac.compare_digest` 常量时间比较 | `runtime/sidecar/server.py:1325-1326` |
| 密钥脱敏 | `ProviderConfig.describe()` 仅返回脱敏视图，不落明文 | `runtime/llm_provider.py` |
| 密钥来源 | env 优先（`DEEPSEEK_API_KEY`），凭据文件兜底，不写盘不进日志 | `runtime/llm_provider.py` |
| 工作区隔离 | `workspace_policy.py`：`agent_root`/`shared_root`/`deliverables_root`、`safe_child` 防路径逃逸、`verify_deliverable` | `runtime/harness/workspace_policy.py` |
| 命令策略 | `policy.py` `check_command`/`quote_command`/`resolve_inside` 命令与路径校验 | `runtime/harness/policy.py` |
| MCP 传输 | **stdio + http 双传输**，均固定协议 `2025-06-18`，其他传输拒绝；HTTP 需 SSRF 网关 + OAuth + loopback 显式 opt-in | `docs/adr/0005-mcp-transport-and-grants.md`、`docs/adr/0006-mcp-http-oauth.md` |
| MCP 授权 | 授权绑定工具 schema 的 SHA-256，`McpManager.call` 每次调用重读 spec，schema 漂移即失效；HTTP 走同一授权路径 | `docs/adr/0005-mcp-transport-and-grants.md`、`docs/adr/0006-mcp-http-oauth.md` |
| MCP 密钥托管 | 密钥只存名（`oauth.secretName`），值存 DPAPI `SecretStore`，不落明文 | `docs/adr/0006-mcp-http-oauth.md` |
| 扩展登记 | `extensions` 表记录 kind/version/hash/state/licence，插件有状态与哈希校验 | `runtime/sidecar/store.py` |

## 3. 安全域划分

| 域 | 范围 | 防护要点 |
| --- | --- | --- |
| **接入域** | 桌面/Web → sidecar | Token 鉴权、loopback、传输最小化 |
| **执行域** | Runtime（OpenHands/DSH）执行 | 进程隔离、沙箱、工作区范围、命令策略 |
| **数据域** | RF 生产库、知识库、产物 | 归属边界、权限隔离、敏感信息红线 |
| **模型域** | 模型网关 → 供应商 | 密钥保护、限额、降级、调用追踪 |
| **外部域** | MCP、文献 API、浏览器 | 传输约束、授权、漂移检测、超时 |

## 4. 关键安全要求落点

| 要求 | 设计 | 复用/新增 |
| --- | --- | --- |
| API Key 加密存储 | 密钥仅存 env/受管凭据，DPAPI（Windows）存名不存值，日志脱敏 | 复用 `llm_provider.py` + 新增加密托管 |
| Sidecar 鉴权 | 保持 `X-RF-Token` + `hmac.compare_digest`，DSH 接入同标准 | 复用 |
| 进程隔离 | Runtime 进程独立，任务级隔离，禁止跨项目执行 | 复用调度隔离 |
| 文件系统范围 | `safe_child`/`resolve_inside` 限定在项目工作区内，防路径逃逸 | 复用 `workspace_policy.py` |
| MCP 权限 | stdio/http 双传输 + schema hash 授权 + 每次调用重校验 + HTTP SSRF 网关 + 密钥 DPAPI 托管 | 复用 ADR0005/0006 |
| 沙箱 | 命令执行经 `policy.check_command`，DSH 沙箱策略不低于现有 | 复用 + 对齐 |
| 超时 | 任务/调用统一超时，防止悬挂 | 复用 timeout + 新增统一策略 |
| 重试风暴 | 并发闸门 + 退避，防击穿配额 | 新增（对齐网关） |
| 并发限制 | 默认 2–3 上限，保护模型与系统资源 | 新增（对齐编排器） |
| 资源限制 | CPU/内存/磁盘配额，防资源耗尽 | 新增 |
| 崩溃恢复 | 非终态任务识别、checkpoint 续跑、无假成功 | 复用任务引擎 |
| 备份 | 生产库定期备份，可回滚 | 新增运维项 |

## 5. 集成安全（引入 DSH 的约束）

1. **不降低 DSH 安全**：RF 接入 DSH 时，沿用/强化 DSH 原有权限、沙箱、密钥策略，**不得为便利放宽**。
2. **不绕过授权**：领域工具经 `TaskSpec.tool_grants` 白名单暴露，**不默认全开**。
3. **密钥不下沉**：模型密钥仍由 RF 侧托管，经网关使用，**不写入 DSH 配置或日志**。
4. **传输最小**：RF↔DSH 走 loopback 受信通道，鉴权与现有 sidecar 同标准。
5. **第三方插件审计**：**未经审计的第三方插件不安装**（`extensions` 登记 + 哈希校验 + 许可证核查）。

## 6. 敏感信息与合规

- **红线**：API Key、用户隐私、论文正文/文献原文**不入日志、不入事件、不入审计**。
- 日志仅存元数据与引用 ID，内容按需回查，**不复制**。
- 文献使用遵守来源版权与许可，引用**可追溯**（见 `DATA_OWNERSHIP.md`）。

## 7. 威胁与应对

| 威胁 | 场景 | 应对 |
| --- | --- | --- |
| 越权访问 | 跨项目读写 | 项目级隔离 + 权限校验 |
| 路径逃逸 | 工具写越工作区 | `safe_child`/`resolve_inside` |
| 命令注入 | 恶意命令执行 | `policy.check_command` + 沙箱 |
| MCP 工具漂移 | 服务器偷偷加参数 | schema hash 授权 + 每次重校验 |
| MCP HTTP 攻击 | SSRF/令牌泄露 | HTTP 传输需 SSRF 网关（禁私网/元数据地址）+ 密钥 DPAPI 托管 + loopback opt-in |
| 密钥泄露 | 日志/落库带 key | 脱敏 + 红线校验 |
| 重试风暴 | 并发击穿配额 | 并发闸门 + 退避 |
| 崩溃悬挂 | 进程死亡任务假成功 | 状态机 + 恢复巡检 |

## 8. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 鉴权测试 | 无/错 token 被拒 | 未授权访问全部拒绝 |
| 隔离测试 | 跨项目访问被拒 | 无越权 |
| 路径逃逸测试 | 越界路径被拦截 | 无逃逸 |
| 命令策略测试 | 危险命令被拒 | 无注入执行 |
| MCP 授权测试 | schema 漂移失效 | 漂移即拒 |
| 密钥红线测试 | 日志/落库无 key | 零泄露 |
| 资源/并发测试 | 上限生效 | 不击穿配额 |
| 恢复测试 | 崩溃后无假成功 | 状态收敛正确 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 9. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 集成 DSH 时安全降级 | 攻击面扩大 | 安全不降级原则 + 集成约束 |
| 第三方插件引入风险 | 供应链/执行风险 | 审计 + 哈希 + 许可核查，不装未审计插件 |
| 密钥/隐私泄露 | 合规事故 | 红线 + 脱敏 + 测试 |
| 沙箱被绕过 | 执行域失守 | 策略收敛 + 边界测试 |
