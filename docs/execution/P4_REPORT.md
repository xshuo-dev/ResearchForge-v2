# P4 stage report — deep research pipeline, metric verification and the human review gate

P4 的目标是「深度科研」：一条可复现的阶段流水线（LangGraph 拥有阶段图，OpenHands 拥有单阶段内的工具循环），一次人工审核，以及**报告里的每个数字都必须能回到真实执行结果**。本报告只写实际跑出来的东西。

## 1. Commits

| 内容 | commit |
| --- | --- |
| 阶段起点（P3 收尾） | `1c84833` |
| ADR 0007 + ARC 审计 + research 运行时 + e2e | 本提交（P4 core） |
| 前端（深度科研面板 + 8 个 Tauri 命令）+ 门禁 | 同一次提交，见 `git log -1 --stat` |

## 2. Completed tasks

| ID | 交付 | 状态 | 证据 |
| --- | --- | --- | --- |
| P4-01 | LangGraph / OpenHands 边界 ADR | PASS | `docs/adr/0007-workflow-executor-boundary.md` |
| P4-02 | 本科 / 硕士阶段工作流 | PASS | `runtime/research/workflow.py`；门禁阶段记录 6/7 阶段 |
| P4-03 | 文献与绘图工具选型、许可锁定 | PASS | `docs/execution/P4-03-tooling-and-licence.md`（版本与许可取自 `importlib.metadata`） |
| P4-04 | AutoResearchClaw 上游审计 | PASS（审计完成；**结论：上游不可用，集成 BLOCKED**） | `evidence/p4_arc_audit.json`（sha16 `a6d3aa59ba22f16a`）：`autoresearchclaw`/`auto-research-claw`/`cr-cli` PyPI 404；`researchclaw 0.1.4` 依赖未发布的 `cr-cli>=0.2.0`；GitHub 上游 404 |
| P4-05 | 子进程适配 + stdout 事件（**通用监督适配；ARC 专用 CLI 适配未实现，因上游不存在**） | PASS（范围替代，已在证据中标注） | `ResearchRunner.run_command` + `/v1/research/commands`；`stdoutTail` 落库；ARC 专用适配因上游缺失不做 |
| P4-06 | 长任务 PID / timeout / 取消 | PASS | e2e 第 3 项：`python slow.py` 子进程 `sleep(600)` → cancel → `survivors == []` |
| P4-07 | checkpoint 恢复与并发隔离 | PASS | 每次运行独立 `checkpoints.db`（`_saver_factory`），`interrupt()` 暂停 + `Command(resume=...)` 恢复 |
| P4-08 | ExperimentManifest | PASS | `runtime/research/manifest.py` + 4 项单测（字节/哈希/篡改/往返） |
| P4-09 | pandas/scipy/sklearn CPU 模板 | PASS | `runtime/research/skills.py`；真实 CSV → 统计 + PNG |
| P4-10 | GPU 检测与降级 | PASS | `runtime/research/gpu.py`；实测 `usable False`、`torch is not installed`、探测 2.3s（WMI 探测线程化 + join(8s)） |
| P4-11 | MetricVerifier | PASS | `runtime/research/verifier.py`；门禁 `verified 6 · mismatch 0 · unverified 0` |
| P4-12 | 并发配额 / 预算 | PASS | `runtime/research/budget.py`（`max_tasks=2`、`max_minutes=30`、`max_tokens=200000`）+ 3 项单测 |
| P4-13 | 人工审核点 UI | PASS | `packages/workbench-ui/src/components/ResearchPanel.tsx`；截图 `p4-02-review.png`、`p4-03-completed.png` |
| P4-14 | 端到端深度科研（无伪造） | PASS | `tests/integration/test_research_e2e.py` 3 passed + `apps/desktop/scripts/p4_gate.py` 11/11 检查 |
| P4-15 | P4 Gate 报告与复现手册 | PASS | 本文件 + `evidence/p4_gate.json` |

## 3. What was built

**运行时（Python）**
- `runtime/research/workflow.py`：`UNDERGRADUATE_STAGES=("plan","retrieve","experiment","verify","review","write")`、`POSTGRADUATE_EXTRA=("replicate",)`；`start()/resume()/status()`；`_review` 用 `interrupt()` 暂停；`_draft()` 生成报告草稿；`_verification_payload()` 把 verifier 输出压平成 `{ok, counts, claims, needsReview, citations}`。
- `runtime/research/runner.py`：`ResearchRunner.run_command()`（`LocalExecutor` + 取消事件 + `on_spawn`）、`cancel_command()`（`kill_tree` + 10s 复核 survivors）、`start_workflow/resume_workflow/status/cancel_workflow/runs`；`commands()` 返回**真实结果**（`exitCode`/`timedOut`/`cancelled`/`survivors`/`stdoutTail`，结束后时钟停止）。
- `runtime/research/{manifest,verifier,budget,gpu,skills}.py`：见上表。
- `runtime/sidecar/research_routes.py`：`/v1/research/{runs,commands}(/<id>[/resume|/cancel])`；数据集路径必须经 `projectfs.resolve_project_path(..., must_exist=True)`，越界返回 **400**（`parent traversal is refused`）。

**桌面端**
- `packages/contracts/ts/types.ts`：`ResearchRun`/`ResearchStage`/`ResearchCommand`/`ResearchClaim`/`ResearchReviewRequest`。
- `packages/contracts/ts/client.ts` + `apps/desktop/src/client.ts`：8 个方法（list/start/load/resume/cancel runs；list/run/cancel commands）+ 规范化。
- `apps/desktop/src-tauri/src/lib.rs`：`research_call()` 审计包装 + 8 个 `#[tauri::command]`，全部经 sidecar，前端不直连。
- `packages/workbench-ui/src/components/ResearchPanel.tsx`：新建运行（标题/学位/数据集）、阶段时间线（含真实 `at` 与阶段备注）、人工审核点（批准/拒绝/取消）、指标表、报告数字核验（逐条 label/claimed/actual/status）、产物与报告路径、监督命令（**引号感知的 `splitArgv`**，不做 shell 解析）与终止。

## 4. Commands and exit codes

| 命令 | 结果 |
| --- | --- |
| `pytest -q` | **298 passed, 5 skipped** in 78.64s（skip：2 个真实模型 agent 测试 + 截止测试 + junction 逃逸 + 1 个 pdf worker 相关） |
| `pytest tests/unit/test_research_stage.py tests/integration/test_research_e2e.py -q` | **23 passed** in 8.08s |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | exit 0 |
| `node apps/desktop/scripts/build.mjs` | `build ok: dist/app.js 7422910 bytes, dist/app.css 100083 bytes` |
| `cargo build --release` | `Finished release profile [optimized] in 55.66s` |
| `python apps/desktop/scripts/p4_gate.py` | exit 0，`evidence/p4_gate.json` `ok: true` |

## 5. Bugs found and fixed in this stage

| # | 现象 | 根因 | 修法 |
| --- | --- | --- | --- |
| 1 | e2e 三个用例全 `RuntimeError: sidecar did not start: ''` | `tests/support/sidecar.py` 未创建 `state_dir`/`workspaces`/`projects_root`，sidecar 启动即退出且 stderr 被吞 | 帮助类自建目录并回读 stderr 尾部 |
| 2 | 越界数据集返回 500 | `ProjectPathError` 落到通用 `except` | 显式映射 HTTP 400 |
| 3 | 门禁找不到运行目录 | 误以为 summary 在 `<project>/research/rr_*`，实际在 `state/sidecar/research/rr_*` | 门禁改读 sidecar state 根，并按 mtime 取最新 |
| 4 | 监督命令 `exit 1` | UI 用空白切分命令，`python -c "print(6 * 7)"` 被切成 5 个参数 | 新增引号感知 `splitArgv()`（不执行 shell） |
| 5 | 命令列表永远显示「退出码 -」 | `commands()` 只返回 `running/seconds`，结束后仍在计时 | 结束时间冻结 + 返回 `exitCode/timedOut/cancelled/survivors/stdoutTail` |
| 6 | UI 显示 `verified 0 · 0 · 0` | 摘要里是 `{numbers, citations}` 嵌套，TS 契约读顶层 `counts/claims` | `_verification_payload()` 压平 + 单测固定形状 |
| 7 | 阶段行状态为空 | workflow steps 只有 `{stage, at, detail}`，UI 读 `status` | UI 缺省 `done` + 用 `detail.notes[0]`/`stages` 生成备注 |
| 8 | `budget` 测试挂死 10 分钟 | 非重入锁内调 `snapshot()` 自锁 | `_snapshot_locked()` |
| 9 | `gpu.probe_gpu()` 卡 5 分钟 | `hostinfo` 的 PowerShell/WMI 探测会挂起 | 线程 + `join(8s)` 限时 |
| 10 | 报告数字 3 处 mismatch | 子串匹配让 `n = 30` 命中 `mean_treatment`；草稿写 `sd_*` 而指标名是 `std_*` | token 相等集合匹配 + 草稿改用 `std_<group>` |
| 11 | `ResearchPanel` 的 `store_audit` 编译失败 | 传 `&detail` 而签名要 `Value` | 传值 |

## 6. Evidence

| 证据 | 内容 | 校验 |
| --- | --- | --- |
| `evidence/p4_arc_audit.json` | ARC 上游审计（PyPI/GitHub 探测 + verdict） | sha16 `a6d3aa59ba22f16a` |
| `evidence/p4_gate.json` | 真实桌面窗口跑完整流程：11/11 检查为 true | 运行 `rr_1c7cfbce73dd4dc1` |
| `evidence/screenshots/p4-01-start.png` | 面板初始态 | 真实 CDP 截图 |
| `evidence/screenshots/p4-02-review.png` | 停在人工审核点（问题 + 当前指标 + 4 个已完成阶段） | 同上 |
| `evidence/screenshots/p4-03-completed.png` | 批准后完成：6 阶段 done、`verified 6 · mismatch 0 · unverified 0`、3 个产物 + 报告路径 | 同上 |
| `evidence/screenshots/p4-04-command.png` | 监督命令 `python -c "print(6 * 7)"` → `exit 0` | 同上 |

门禁实测数值（`evidence/p4_gate.json` → `summary.metrics`）：
`mean_control = 0.006205`、`mean_treatment = 1.439876`、`std_control = 2.640965`、`std_treatment = 2.623841`、`n_control = n_treatment = 60`。
产物：`metrics-rr_1c7cfbce73dd4dc1.json`（290 B）、`result-rr_1c7cfbce73dd4dc1.png`（真实 PNG，>1000 B）、`report-rr_1c7cfbce73dd4dc1.md`（247 B，`sha16` 记录在证据文件中）。

## 7. What is *not* proven

1. **AutoResearchClaw 集成不存在**：P4-04 的审计结论是「上游不可用」，因此 **ARC 集成本身是 BLOCKED**，P4-05 的适配器是通用子进程监督（`ResearchRunner.run_command`），不是 ARC 协议适配。任何声称"已接入 ARC"的说法都不可信；重新评估需先拿到真实上游 commit。
2. **GPU 路径未验证**：本机 `torch` 未安装、无 CUDA 设备，P4-10 只证明"检测不可用 → 给出原因 → 拒绝在 GPU 上跑"，没有验证 CUDA 内核正确性。
3. **文献检索未在门禁启用**：门禁设置 `RF_RESEARCH_LITERATURE=off`，`retrieve` 阶段如实记录"未配置文献源"，没有编造引文；真实 Crossref 链路只在 P3 门禁与单测中验证过。
4. **统计结论的适用范围**：`welch_test()` 用正态近似且样本量小，notes 里已标注；它不是论文级统计推断。
5. **审核点是单点**：只有 `review` 一个 `interrupt()`；多审核点、超时自动升级、审核人身份绑定都未实现。
6. **预算限制是进程内**：`ResourceBudget` 只在单个 sidecar 进程内生效，重启即清零；它不是计费系统。
7. **`checkpoint` 库与 sidecar 共用 SQLite 但未做事务耦合**：崩溃时两者可能不同步（P5 处理）。
8. **目录限制 ≠ OS 沙箱**：命令仍以当前用户身份运行。

## 8. Token usage (harness, `acp_cache`)

会话累计（P4 结束时）：**2075 请求 / 440.55M 输入 / 438.16M 缓存（99.5%）/ 1.30M 输出**。
P3 结束时为 1933 请求 / 401.03M 输入 / 1.20M 输出 → **P4 增量 ≈ 142 请求 / 39.52M 输入 / 0.10M 输出**，仍在 35–65M/阶段预算内。
模型侧 API 成本：P4 未调用付费模型（本地 pipeline + LangGraph 无 LLM 节点），第三方调用仅 Crossref（未启用）与 PyPI 元数据。

## 9. Remaining risks

- R1：`langgraph` 1.x 仍在演进，`interrupt()`/`Command(resume=...)` 语义变化会破坏审核点（已在 e2e 与单测双重固定）。
- R2：报告草稿格式与 verifier 的 `CLAIM_PATTERN` 强耦合，改草稿排版可能导致 claims 提取为 0（有单测 `test_run_payload_flattens_the_verifier_output` 与 e2e 的逐字断言）。
- R3：`splitArgv()` 不处理 Windows 反斜杠转义，含空格路径需引号（UI 已提示）。
- R4：门禁脚本依赖固定选择器，UI 结构调整会让门禁误报（本次已踩到两次）。

## 10. Next stage

P5：Web 端与云服务能力（账号、设备、会话同步的边界设计；不部署生产、不购买云资源）。P4 遗留的 ARC 集成在拿到真实上游 commit 后再评估，不在 P5 阻塞项中。

## 11. Gate

**P4 Gate = PASS**：11 项检查全 true（面板打开、审核点阻断、审核问题存在、审核展示真实指标、批准后完成、≥5 阶段、产物落盘、报告有内容、PNG 真实、summary 决策 approved、监督命令 exit 0），`pytest` 298 passed / 5 skipped，`tsc` exit 0，`cargo build --release` exit 0。

例外与降级：P4-04 的**审计**完成（PASS），但其结论是上游不可用，故 **ARC 集成 = BLOCKED**；P4-05 因此以通用监督适配实现，范围替代已在任务板证据字符串与本报告第 7 节标明。这两点不阻塞 P4 其他任务，但必须原样保留。

## 12. External actions requiring authorisation

无。本阶段未购买云资源、未部署服务、未使用真实支付、未申请新密钥；Crossref 未启用（门禁关闭），如需启用需确认对外请求与速率限制符合组织政策。

---

## Addendum 2026-11-11（任务 F 复核更正）

本节修正上文关于 P4-04 的结论。原文记录「无可验证的 AutoResearchClaw 上游 → ARC 专项集成
BLOCKED」，该判定**查错了目标**：`evidence/p4_arc_audit.json` 只查询了 PyPI 包名
（`autoresearchclaw`、`auto-research-claw`、`cr-cli`、`arc-cli`、`researchclaw`）以及一个旧仓库，
而设计文档指定的是 GitHub 仓库 `aiming-lab/AutoResearchClaw`。

一手核对结果（`scripts/p7_arc_verify.py` → `evidence/p7_arc_verification.json`）：

- 上游存在：`aiming-lab/AutoResearchClaw`，MIT，Python，`pyproject.toml` version `0.5.0`，`requires-python>=3.11`；
- `researchclaw/pipeline/stages.py` 内定义 **23 个阶段**，阶段名与设计文档逐项一致；
- 提供 CLI 入口 `researchclaw = "researchclaw.cli:main"`；
- 本产品代码（`runtime/`、`apps/`、`packages/`）对 ARC 的引用数为 **0**。

因此正确的表述是：**ARC 未被接入，且这是范围缺口，不是外部依赖阻塞。** P4 实际交付的是自研
六阶段 LangGraph 流水线（`runtime/research/workflow.py`），与 ARC 的 23 阶段引擎不是同一实现；
两者在对外材料中必须分开表述。完整对比与后续接入步骤见 `docs/execution/P7-F-product-integrity.md`。
