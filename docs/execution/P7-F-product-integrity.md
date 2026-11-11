# 任务 F：产品完整性复核（真实核对，不是任务板复述）

> 结论先行：**AutoResearchClaw（ARC）从未接入本产品。** P4-04 曾判定「上游不可验证」并记为
> BLOCKED，那个判定**查错了目标**——按设计文档给出的仓库地址实测，上游是存在的。因此正确的
> 表述是：ARC 属于**未完成的范围缺口**，不是「外部依赖不存在」的阻塞项。

生成物：

| 文件 | 内容 |
| --- | --- |
| `evidence/p7_arc_verification.json` | ARC 上游一手核对（仓库元数据、代码内 23 阶段、本地引用扫描） |
| `evidence/p7_feature_matrix.json` | 27 项能力矩阵，每项由文件/符号/证据探测得出 |
| `docs/execution/P7-F-product-matrix.md` | 由矩阵 JSON 生成的表格 |
| `scripts/p7_arc_verify.py` / `scripts/p7_feature_matrix.py` | 可复跑的核对脚本 |

---

## 1. 两个引擎必须分开谈

| 维度 | LangGraph 科研流水线（本产品自研） | AutoResearchClaw（第三方引擎） |
| --- | --- | --- |
| 代码位置 | `runtime/research/workflow.py` | 上游 `researchclaw/pipeline/stages.py`，**本地无副本** |
| 阶段数 | **6**（`plan, retrieve, experiment, verify, review, write`） | **23**（见下） |
| 图/状态机 | LangGraph `StateGraph` + `SqliteSaver` checkpoint | 上游自有 stage 状态机（含 rollback、gate） |
| 人工审核 | 单个 `interrupt()`（review 阶段） | 闸门阶段 5 / 9 / 20，另有 6 种 HITL 模式 |
| 工具循环 | 阶段内由 OpenHands 单轮驱动 | 上游自带 agents（benchmark/figure/code 等） |
| 依赖 | `langgraph 1.2.20` 等（已锁版本） | `pyyaml/rich/arxiv/numpy` + 可选 ACP 后端 |
| 许可 | 自研 | MIT（`aiming-lab/AutoResearchClaw`） |
| 本产品是否接入 | 是（P4 交付） | **否** |

上游 23 阶段（实测取自 `researchclaw/pipeline/stages.py`，与设计文档一致）：

```
1 TOPIC_INIT          2 PROBLEM_DECOMPOSE    3 SEARCH_STRATEGY      4 LITERATURE_COLLECT
5 LITERATURE_SCREEN   6 KNOWLEDGE_EXTRACT    7 SYNTHESIS            8 HYPOTHESIS_GEN
9 EXPERIMENT_DESIGN  10 CODE_GENERATION     11 RESOURCE_PLANNING   12 EXPERIMENT_RUN
13 ITERATIVE_REFINE  14 RESULT_ANALYSIS     15 RESEARCH_DECISION   16 PAPER_OUTLINE
17 PAPER_DRAFT       18 PEER_REVIEW         19 PAPER_REVISION      20 QUALITY_GATE
21 KNOWLEDGE_ARCHIVE 22 EXPORT_PUBLISH      23 CITATION_VERIFY
```

本产品 6 阶段与上表的映射关系（只到概念层，**不是**实现替换）：

| 本产品阶段 | 近似对应的 ARC 阶段 | 差异 |
| --- | --- | --- |
| `plan` | 1–3 | 只产出 6 阶段计划，不做多源检索策略 |
| `retrieve` | 4–7 | 单一 Crossref 适配，无筛选/聚类/缺口分析 |
| `experiment` | 8–13 | 一个固定模板（pandas/scipy/sklearn CPU），无代码生成与迭代精修 |
| `verify` | 14–15 | 只做数字与指标核验，不做 PROCEED/REFINE/PIVOT 决策 |
| `review` | 5 / 9 / 20（闸门） | 单点人工审批，不是三闸门 |
| `write` | 16–19, 21–23 | 单一报告模板，无同行评审、修订与引用核验循环 |

## 2. P4 到底做了什么、没做什么

做过（有证据）：

- `evidence/p4_gate.json`：真实 6 阶段运行、审核点、指标核验、真实 PNG/CSV/报告；
- `tests/integration/test_research_e2e.py`：3 项端到端（含路径逃逸拒绝与取消后 `survivors []`）；
- `docs/adr/0007-workflow-executor-boundary.md`：LangGraph 拥有阶段图，OpenHands 拥有单阶段工具循环。

没做：

- 没有拉取 ARC 源码，没有安装、没有配置 ACP 后端、没有跑过它的任何一个阶段；
- 产品代码（`runtime/`、`apps/`、`packages/`）中 **0 处**引用 ARC（正则扫描结果见证据）。

## 3. 为什么当初会误判

`evidence/p4_arc_audit.json` 的查询对象是 PyPI：`autoresearchclaw`(404)、`auto-research-claw`(404)、
`arc-cli`(无关的 CLI 构建库)、`researchclaw`(另一作者的废弃壳，依赖未发布的 `cr-cli`)、`cr-cli`(404)。
结论「无可验证上游」在**该查询范围内**成立，但设计文档指的是 GitHub 仓库
`aiming-lab/AutoResearchClaw`，那次审计从未请求它。

这次用一手来源核对（`scripts/p7_arc_verify.py`，可复跑）：

| 核对项 | 结果 |
| --- | --- |
| 仓库存在 | ✅ `aiming-lab/AutoResearchClaw` |
| 许可 | ✅ MIT（`license.spdx_id`） |
| 语言 / 版本 | ✅ Python，`pyproject.toml` version `0.5.0`，`requires-python>=3.11` |
| 代码内阶段数 | ✅ 23（阶段名与设计文档逐项相同） |
| CLI 入口 | ✅ `researchclaw = "researchclaw.cli:main"` |
| 本地产品代码引用 | ✅ 0 处 → 未接入 |
| 本地流水线阶段数 | ✅ 6 → 与 ARC 不是同一个东西 |

## 4. 能力成熟度矩阵（摘要）

完整矩阵见 `docs/execution/P7-F-product-matrix.md`（27 行，由脚本生成）。统计：**已实现 20 / 部分实现 6 / 未接入 1**。

「部分实现」的 6 项正是发布前最需要补齐的（不是因为代码没写，而是因为**验证条件不具备**）：

| 行 | 能力 | 为何只是部分实现 |
| --- | --- | --- |
| F-12 | GPU 检测与降级 | 本机未装 torch，只能证明检测与降级路径 |
| F-14 | 设备配对 / 出站 WSS | 试点两台设备是同一台机器上的逻辑设备 |
| F-20 | 运营后台 | 只有 API 与 CLI 视角，没有独立运营前端 |
| F-22 | 安装器 | 无 Authenticode 证书；真实跨机未验证 |
| F-25 | 2C2G 部署套件 | 只在本机隔离环境验证，未上真实云主机 |
| F-27 | 无障碍 | 只验证结构属性与布局，未做屏幕阅读器实测 |

## 5. 如何读任务板的 161/161

- 任务板 PASS 的含义是「计划内的任务做过，且有可复现证据」，**不等于**商业成熟；
- 上表的「部分实现」与「未接入」是任务板**不会**告诉你的部分，必须单独看；
- 任何对外材料不得声称已接入 ARC 的 23 阶段引擎，也不得把 6 阶段自研流水线叫作 AutoResearchClaw。

## 6. 如果要接入 ARC，需要什么（未执行，作为后续范围）

1. 固定上游版本（如 `v0.5.0` 的 commit SHA），拉取源码并记录 SBOM；
2. 以子进程方式运行 `researchclaw` CLI，纳入现有 supervisor（PID/日志/取消/预算）；
3. 把 ARC 的闸门阶段 5/9/20 映射到本产品审批门（`WAITING_APPROVAL` + `task.approval_*` 事件）；
4. 选择一个 LLM 后端（ARC 支持 ACP 代理或直接 API），明确成本核算方式；
5. 用真实课题跑一次完整 23 阶段，产出真实论文与成本记录（预计单次数十分钟至数小时、按 token 计费）；
6. 失败时回滚到 6 阶段自研流水线，两者在 UI 上必须明确区分。

**风险提示**：ARC 是第三方 MIT 项目（14.8k stars，最近一次 push 2026-08-19），接口可能变化；
接入后必须锁定 commit 并做升级回归，不能跟随 main。

## 7. 本次复核的未证明项

- 未安装、未运行 ARC，因此**无法**证明它在 Windows 上可用、也无法给出真实成本；
- 未核实 ARC 在本机 Python 3.12.14 下的完整依赖闭包（其 `requires-python>=3.11` 满足，但可选依赖未验证）；
- 特性矩阵的 20 项「已实现」仅代表本机探测通过，不含性能、并发规模与长期稳定性验证。
