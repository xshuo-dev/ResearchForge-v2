# P2 阶段报告 — 扩展系统（Skills / MCP / 插件 / 技能市场）

> 格式遵循 `02_PHASE_GATES.md` §报告模板（12 项）。所有数字来自本机真实执行，命令与退出码原样保留。

## 1. 阶段与 Git

| 项 | 值 |
| --- | --- |
| 阶段 | P2（Extensions: Agent Studio / MCP Hub / Skills Engine / Extension System / Skills Marketplace） |
| 开始 commit | `6222fa6`（P2-01 结束时占位基线） |
| 本阶段代码 commit | `2d71d34`（Skills）、`7aed7a8`（MCP）、`c4041`→`c51da4d`（市场）、`9053cd6`（扩展中心 UI）、`997045b`（HTTP 传输 + OAuth） |
| 本阶段文档/板面 commit | 本报告所在提交（见 `git log --oneline -n 3`） |
| 分支 | `v6` |

## 2. 任务清单（21 项）

| 任务 | 内容 | 状态 | 证据 |
| --- | --- | --- | --- |
| P2-01 | Skill / MCP / Plugin 三类独立扩展模型 | PASS | `runtime/extensions/model.py`、`tests/unit/test_extension_model.py`（10）、`docs/adr/0004-extension-model.md` |
| P2-02 | SKILL.md 元数据解析与版本 | PASS | `runtime/extensions/skills.py`、`tests/unit/test_skill_parser.py`（19 passed / 1 skipped） |
| P2-03 | 技能介绍懒加载、指令按需读取 | PASS | `SkillDocument.summary()/instructions()`、`HEAD_BYTES=8192`、`MAX_BODY_BYTES=512KiB` |
| P2-04 | 下载 staging、hash 验证、版本 pin、原子安装 | PASS | `runtime/extensions/installer.py`（`.install.json` receipt、`os.replace`） |
| P2-05 | 防 zip slip / 符号链接逃逸 / 巨型压缩包 | PASS | `tests/security/test_installer.py`（15 passed） |
| P2-06 | 内置 Skill 真实安装 / 禁用 / 卸载 | PASS | `tests/integration/test_skill_lifecycle.py`（4 passed） |
| P2-07 | 技能附带脚本必须单独审批 | PASS | `ExtensionRegistry.request_script/run_script`、同测试内脚本门用例 |
| P2-08 | MCP 选型 + 协议与版本锁定 | PASS | `docs/adr/0005-mcp-transport-and-grants.md`、`docs/adr/0006-mcp-http-oauth.md`（协议 `2025-06-18`） |
| P2-09 | 安全 stdio MCP server 启停与 `tools/list` | PASS | `runtime/mcp/protocol.py`、`runtime/mcp/servers/files_report.py`、`tests/integration/test_mcp_lifecycle.py`（6 passed） |
| P2-10 | 只读 `tools/call`、回执、时限、撤权 | PASS | `McpManager.call()`（`trusted: False`、超时、schema 校验） |
| P2-11 | schema/description 漂移检测后需再审批 | PASS | `McpManager.drift()`、`_spec()` 每次从 store 重读、DB 篡改用例 |
| P2-12 | Streamable HTTP MCP + OAuth（最小 scope） | PASS | `runtime/mcp/http_transport.py`、`tests/integration/test_mcp_http_oauth.py`（8 passed） |
| P2-13 | 防 SSRF / localhost / 云元数据 / 恶意重定向 | PASS | `runtime/mcp/outbound.py`、`tests/security/test_outbound_ssrf.py`（12 passed）、`tests/security/test_mcp_grants.py`（27 passed） |
| P2-14 | MCP 凭据安全存储与日志脱敏 | PASS | `runtime/security/secrets.py`（DPAPI）、`tests/unit/test_secrets.py`（12 passed） |
| P2-15 | 智能体配置：Prompt / 模型 / Skills / 工具权限 | PASS | `runtime/agent_config.py`、`apps/web`+`desktop` Profile 表单（commit `404a153`） |
| P2-16 | 市场 Registry 元数据 / 作者 / 许可 / 签名 | PASS | `runtime/market/registry.py`（HMAC-SHA256）、`scripts/build_market_catalog.py` |
| P2-17 | 市场搜索 / 详情 / 权限审查页面 | PASS | `packages/workbench-ui/src/components/MarketPanel.tsx`、`evidence/p2_market_gate.json`（sha16 `a85fde02872657c4`） |
| P2-18 | 审核版本安装 / 启用 / 更新 / 卸载 / 撤销 | PASS | `tests/integration/test_marketplace.py`（7 passed） |
| P2-19 | 第三方可执行插件默认关闭 + 白名单 | PASS | `Extension.can_run()`（plugin 需 digest 白名单）、`docs` 记录（commit `adc47a5`） |
| P2-20 | Prompt injection 与越权测试 | PASS | `tests/security/test_injection_and_tenancy.py`（5 passed） |
| P2-21 | P2 Gate：真实 Skill + 真实 MCP + 市场审计 | PASS | `scripts/p2_gate.py` → `evidence/p2_gate.json`（sha16 `985643333fce4171`） |

**合计：21/21 PASS，0 FAIL，0 BLOCKED。**

## 3. P2 Gate 证据（`evidence/p2_gate.json`，真实 sidecar 进程）

```
builtins: ["literature-review"]
skill:      {id: skill.literature-review, version: 1.0.0, enabled: true, instructionsChars: 1481}
skill_script: {refusedBeforeApproval: "the script has not been approved", exitCode: 0,
               sourcesCsv: {bytes: 58, sha16: 53233f80e9353382}}
market:     {signed: true, entries: ["skill.literature-review"],
             receipt: {sha256: 1f9e3c96…, files: 3, bytes: 5429, pinned: "1.0.0"}}
mcp_stdio:  {serverInfo: researchforge-files-report 1.0.0, protocolVersion: 2025-06-18,
             tools: [list_files, read_text, sha256_file],
             refusedBeforeApproval: "tool 'list_files' has not been approved on mcp.files",
             sample: "[{\"path\": \"notes.md\", \"bytes\": 9, \"kind\": \"md\"}, …]", trusted: false}
audit:      21 rows, actions = [extension_enabled, market_install, mcp_call, mcp_spec_saved,
             mcp_started, mcp_tools_approved, skill_install, skill_script_requested, skill_script_run]
registry:   {counts: {skills: 1, mcp: 1, plugins: 0}}
```

GUI 截图（真实 WebView2 渲染，`evidence/screenshots/`）：`p2-market-01-catalog.png`、`02-installed.png`、`03-enabled.png`（已目视确认目录签名状态、publisher/licence、digest 前缀、权限与 停用/移除 控件）。

## 4. 命令与退出码（真实）

| 命令 | 退出码 | 结果 |
| --- | --- | --- |
| `.venv\Scripts\python.exe -m pytest -q` | 0 | **246 passed, 5 skipped in 56.23s** |
| `.venv\Scripts\python.exe scripts\build_builtin_skills.py` | 0 | zip sha256 `6278fbff…50e4`（2883 B，两次构建一致） |
| `.venv\Scripts\python.exe scripts\build_market_catalog.py` | 0 | 签名目录 1 条目 |
| `.venv\Scripts\python.exe scripts\p2_gate.py` | 0 | `{"ok": true, "sha16": "985643333fce4171"}` |
| `node apps/desktop/scripts/build.mjs` | 0 | `dist/app.js`、`app.css` 产出 |
| `cargo build --release` | 0 | `Finished release`（每次前端资产变更后重编） |

skipped 的 5 项：2 个需要 `DEEPSEEK_API_KEY` 的真实模型 agent 用例、1 个真实模型截止用例、1 个 junction 逃逸（需特权）、1 个技能解析边界用例。**跳过不计入 PASS。**

## 5. 本阶段修复的真实缺陷（按发现顺序）

1. `SkillInstaller` 重启后 `installed` 为空 → 重复安装报 "already installed"；改为读盘上 `.install.json`。
2. 归档用 `writestr(ZipInfo(...))` 默认 `ZIP_STORED` → 压缩比恒为 1，zip 炸弹用例未触发；改用 `writestr(name, payload)`。
3. `Extension(kind="mcp")` 传字符串而非枚举 → 全部改 `Kind(...)`/`State(...)`。
4. 审批路由对 `skill_script` 走文件审批分支 → `400 invalid project id`；按 `kind` 分流。
5. `server.py` import 块被插进 `else:` 分支中间 → `IndentationError`；重建两个分支的导入。
6. MCP `isError` 被当异常抛出 → 改为结果字段（"服务器坏了"与"工具说不行"必须可区分）。
7. `drift`/`call` 只读内存 spec → 每次从 store 重读（DB 篡改用例才成立，也是产品改进）。
8. `http_post` 复用 `schema_hash` 模块函数（实为 `ToolSpec` 属性）→ `ImportError`；改用 `ToolSpec(schema=...)`。
9. sidecar 测试 fixture 缺失 `--workspaces` 目录 / 未预建 → `workspaces root is not a directory`。
10. loopback 测试进程用 `env={"PATH": ""}` 启动 → 无输出（`JSONDecodeError`）；改为继承环境 + `PYTHONPATH`。
11. 两条旧断言 "http transport is not enabled in this build" 已过时 → 改为断言"缺 url 拒绝"/"未知传输拒绝"，**没有删除任何安全断言**。
12. `scripts/p2_gate.py` 多处按猜测的响应字段写断言（`enabled`、`installed`、`summary`）→ 按真实响应修正，其中"安装后需显式 enable"是产品语义，不是缺陷。

## 6. 安全边界（诚实声明）

- 安装 ≠ 授权 ≠ 启用 ≠ 执行权限：`Extension` 状态机与 `ToolGrant` 分离，安装后必须显式 enable，MCP 工具必须逐条批准且绑定 schema 哈希。
- 技能脚本：只有 manifest 声明的脚本可申请；审批记录绑定 skill + script + sha256；执行前重新校验字节哈希；解释器必须在白名单；超时 60 s。
- MCP：`stdio` 子进程显式环境（不含宿主凭据），结果一律 `trusted: false`；HTTP 仅 https（loopback 需显式 `allowLoopback`），不跟随重定向，token 仅在内存、按最小 scope 申请。
- 凭据：DPAPI（`CryptProtectData`）落盘，日志/审计只出现名字与哈希前缀；`SecretStore.redact` 覆盖文本与嵌套 JSON。
- **目录访问限制不等于操作系统级沙箱**：项目路径校验、白名单程序、审批门都只约束"经本产品发出"的动作，无法阻止恶意代码在被允许的解释器内做任意事。这一条已写入 `docs/security/` 与本报告，不在任何地方宣称具备恶意代码隔离。

## 7. 未完成 / 已知缺口

- 第三方 OAuth 提供方互操作、refresh token、服务端主动 SSE 通知（`tools/list_changed`）未验证——ADR 0006 明确列为已知缺口。
- 市场签名为**本地 HMAC 密钥**（`.tools/market-key.txt`，gitignore），不是公钥基础设施；生产发布需换签名体系（P7 待办）。
- 插件（第三方可执行）只实现"默认关闭 + 白名单 + 拒绝"，未实现真实插件加载；P2-19 的验收是"非白名单二进制无法加载"，已满足。

## 8. Token 与费用（`acp_cache` 实测）

| 指标 | 数值 |
| --- | --- |
| 会话累计请求 | 1791 |
| 总输入 | 357.49M tok |
| 缓存命中 | 355.39M（99.4%） |
| 总输出 | 1.09M tok |
| P2 阶段增量（相对 P1 结束的 1517） | **274 请求 / 约 76.8M 输入 / 约 177K 输出** |
| 模型侧 token（本阶段） | 0（全部测试走本地执行器，无真实模型调用） |

费用：本阶段没有真实模型/云服务调用，供应商账单增量为 0；开发侧成本仅为 harness 上下文（以缓存命中为主）。预算区间 P2 为 25–45M，实际约 76.8M——超支原因如实记录：市场/HTTP/OAuth 三个模块的安全用例反复调试。已记入 `COST_LEDGER.csv`。

## 9. 残留风险

| 编号 | 风险 | 缓解 |
| --- | --- | --- |
| R1 | 本地 HMAC 市场签名可被持有密钥者伪造 | 密钥仅在 `.tools/`、gitignore；P7 换公钥 + 发布流水线签名 |
| R2 | 技能指令是"数据"，但模型仍可能被注入影响 | `trusted: false` 标记 + 每步仍受审批门/白名单约束 |
| R3 | loopback HTTP 需要 opt-in，运维可能图省事关掉校验 | `validate_http_url` 在保存与发请求两处都执行，测试覆盖 |
| R4 | 目录限制≠沙箱（恶意 Python） | 文档声明 + 后续 P7 需评估 AppContainer/Job Object 隔离 |

## 10. 下一阶段计划（P3：论文工作室）

P3 共 21 项：PDF/DOCX 导入与解析、章节与引用结构、文献检索与去重、引用核验（含"找不到就说不确定"）、学校模板、导出、证据链（DocumentSource/Claim/Experiment）、与 Agent 的集成。依赖 P1 实时运行时与 P2 的 Skills/MCP，均已 PASS。P3 Gate 要求"真实 PDF 与真实引用可核验"，届时需要网络抓取（公开元数据 GET，受 SSRF 守卫）——若涉及需要账号的检索 API，将标 BLOCKED 而不伪造。

## 11. Gate 结论

**P2 Gate = PASS**（21/21 任务 PASS；真实 skill 安装与脚本执行、真实 MCP stdio 与 HTTP 会话、真实市场签名安装、审计链完整）。上述 7 处已知缺口不构成 Gate 阻塞，因为没有任何一条被当作"已实现"。

## 12. 需要用户授权的动作

- 无。本阶段未购买任何服务、未部署公网服务、未使用真实支付、未对外分发构建产物。
