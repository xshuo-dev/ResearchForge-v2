# RC8 — Intelligent Paper Revision 验收报告

- **阶段**：RC8（根据审稿结果自动修订论文）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification、RC6.5 Multi-Agent Review、RC6.6 Quality Evaluation、RC7 Workflow
- **设计**：`docs/architecture/RC8_INTELLIGENT_REVISION_DESIGN.md`

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC7 既有工作 | 未修改、未覆盖、未删除 |
| Schema v11–v17 | 保留，本阶段新增 **v18**（纯增量） |
| 动作 | 无 `git reset` / `git clean` / 强制回滚 / 删除文件 |

RC8 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/paper_reviser.py` — 证据驱动的确定性修订引擎（审稿意见→修订动作、版本链、diff、重验证）。
- `tests/unit/test_paper_reviser.py` — 单元测试（12 项，离线确定性 + 真实库）。
- `tests/integration/test_revision_integration.py` — 集成测试（9 项，真实 PDF + 真实审稿 + 真实库）。
- `.work/_rc8_db_evidence.py` — 真实数据库证据脚本。
- `docs/acceptance/RC8_INTELLIGENT_REVISION_REPORT.md` — 本报告。

### 修改
- `runtime/sidecar/store.py` — 新增 **v18 迁移**（`revision_runs` / `revision_actions` / `revision_versions` 三表，纯增量）；`SCHEMA_VERSION = 18`。

### 设计调整（v18 内部）
v18 在实现阶段补充了两个纯增量列，均为支持 RC8 需求（保留原文、可对比前后内容）所必需，未触碰任何 v11–v17 表：
- `revision_versions.content` — 保存版本完整正文，使「保留原文、对比修改前后」可真实验证（哈希不足以对比内容）。
- `revision_versions.version_index` — 版本链内确定性顺序，避免同秒写入导致的排序不稳定。

## 2. 修订引擎设计

输入：论文初稿正文、项目 ID、审稿 run ID。流程：

```
审稿意见(review_findings) → 修订动作规划 → 应用到真实草稿文本
   → 持久化版本链(原稿 v0 → 修订稿 v1) + 动作(before/after) + 真实 diff
   → 重跑 RC6.4 Claim Verification（append-only）
   → 重跑 RC6.6 Quality Evaluation（追加 'revised' run）
```

**动作类型（按审稿类别映射，确定性、无模型）：**
- `assertion_not_established` → `CLARIFY`：在论点处追加限定语，弱化过度断言。
- `evidence_missing` / `numeric_inconsistency` / `source_unverified` / `locator_missing` → `FLAG`：仅标注「需人工复核」，**绝不改写数据、数字或证据**。
- 未知类别 → 默认 `FLAG`。

**关键约束实现：**
- **只修订有问题的内容**：动作锚定到真实存在于草稿中的论点文本；无锚点的意见仅记录、不应用。
- **保留原文**：原稿作为 `version_index=0` 不可变版本，修订稿为 `version_index=1`（`parent_version_id` 指向原稿），版本链只增不改。
- **真实 diff**：`difflib.unified_diff` 基于真实前后正文计算。
- **不得伪造引用/证据**：引擎不存在任何重写数据、数字、DOI、页码的路径；`FLAG` 只标注。
- **修订后重验证**：`re_verify=True` 时，对含证据的论点重跑 RC6.4 验证并追加记录，重跑 RC6.6 质量评价。
- **无意见不动稿**：无审稿意见时返回 `no_changes`，不落任何版本。

## 3. 真实数据库证据

来源：`.work/_rc8_db_evidence.py`（真实 PDF + 真实 SQLite；日志 `.work/_rc8_db_evidence.log`）。

```
SCHEMA_VERSION = 18
store.schema_version = 18
project_id = proj_f9c7fe39

review runId=rvw_e9957c878cb8 findings=1

revision state=completed runId=rev_8d27d19217a4
actions=1 reVerified=0 reEvaluated=True
  - flag      claim=clm_2c4fe29d0082 before='All systems always scale linearly withou'

diff:
--- original
+++ revised
@@ -1,2 +1,2 @@
 The catalyst increases the reaction rate by 25 percent.
-All systems always scale linearly without exception in this setup.
+All systems always scale linearly without exception in this setup. Flagged for review: claim has no evidence support: 'All systems always scale linearly without exception in this setup.'.

versionCount=2 stored actions=1
  - rvv_cf37d67caeea index=0 parent= sha=61b9c73fe36c
  - rvv_81eb0cbd30fe index=1 parent=rvv_cf37d67caeea sha=3edf390b26f3

original version text == DRAFT: True
revised version text != DRAFT: True

claim_verifications before=1 after=1
quality_runs before=0 after=1
quality_runs paper_refs: ['revised']
```

**解读**：审稿对无证据的过度断言给出 1 条意见，修订引擎以 `FLAG` 标注（不改写数字/证据）；原稿版本哈希 `61b9c73fe36c` 逐字保留，修订稿哈希 `3edf390b26f3` 真实不同；修订后真实追加了一条 `paper_ref='revised'` 的质量评价运行。`reVerified=0` 是诚实结果——该意见针对无证据论点，无可重验证的关联证据，故未虚增验证记录。

## 4. 测试命令与原始结果

命令：`.venv\Scripts\python.exe -m pytest <paths> -q -p no:cacheprovider -p no:tmpdir`

**RC8 单元 + 集成**（日志 `.work/_rc8_tests.log`）：
```
21 passed in 3.52s
```

**回归（RC6.1–RC7 核心套件）**（日志 `.work/_rc8_regression.log`）：
```
118 passed in 19.79s
```

### 单元测试覆盖（`tests/unit/test_paper_reviser.py`，12 项）
- 需项目 ID / 拒绝空草稿；
- 无意见 → `no_changes`，不落版本；
- 断言类意见 → `CLARIFY`，修订文本注入真实草稿；
- 数值/证据类意见 → 仅 `FLAG`，不改写原数字与证据文本；
- 未知类别 → 默认 `FLAG`；
- 无锚点意见 → 记录但不应用，修订文本不变、diff 为空；
- 版本链：v0 无父、v1 父=v0，diff 为真实 `---/+++`；
- 原文版本逐字保留、哈希与修订版不同、未知版本报错；
- `get_revision` / `list_revisions`、未知 run 报错；
- 重验证真实追加 claim verification 记录；`re_verify=False` 时不验证。

### 集成测试覆盖（`tests/integration/test_revision_integration.py`，9 项）
- Schema 18 迁移成功（`SCHEMA_VERSION == 18`、`store.schema_version == 18`）；
- 真实审稿产出真实意见，修订绑定真实 review run；
- 原稿 + 修订稿双版本真实持久化、父链正确、原文逐字保留、修订版不同；
- diff 为真实前后对比；
- 修订动作绑定真实 finding；
- 重验证真实追加 claim verification 历史；
- 重跑质量评价并追加 `revised` run（10 维度真实计算）；
- 无意见不动稿。

所有测试均使用真实 SQLite 数据库操作，无静态 JSON 冒充。

## 5. 失败场景测试

- 空草稿 → `RevisionError`；
- 缺项目 ID → `RevisionError`；
- 无意见 → `no_changes`，无版本、无动作（不假装修订）；
- 无锚点意见 → 记录不应用，正文不变；
- 悬空 claim ID 的意见 → 重验证时安全跳过，不中断整轮修订；
- 未知修订 run / 未知版本 → `RevisionError`。

## 6. 真实模型 / 真实外部 API 说明

- **真实模型：BLOCKED**（与 RC6.4–RC7 一致，环境凭据/端点不匹配）。RC8 修订动作为**确定性、无模型**实现，不依赖模型，故不受该阻塞影响。
- **离线确定性修订：PASS**，全部真实数据库操作。
- **真实 PDF：PASS**，集成测试使用真实 reportlab 生成 PDF 并真实解析入图。

## 7. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| 审稿问题映射到论文具体位置 | PASS | 动作锚定真实论点文本，`target_section`/`claim_id` 落库 |
| 生成修改计划 | PASS | 审稿类别→动作映射确定性规划 |
| 修改对应段落（仅有问题处） | PASS | 无锚点不应用；数值/证据只 FLAG 不改写 |
| 保留原文版本 | PASS | v0 逐字保留，append-only 版本链 |
| 对比修改前后内容 | PASS | `content` 列 + 真实 unified diff |
| 检查引用和证据是否成立 | PASS | 重跑 RC6.4 Claim Verification（append-only 历史） |
| 不擅自修改无问题内容 | PASS | 无意见 → `no_changes`，不落版本 |
| 保留修改历史 | PASS | `revision_runs` / `revision_actions` / `revision_versions` 三表 |
| 修改后重新验证 | PASS | 重验证 + 重评价真实追加记录 |
| 不得编造引用或证据 | PASS | 引擎无重写数据/数字/DOI/页码路径 |
| 单元测试 | PASS | 12 passed |
| 集成测试（真实 PDF + 真实库） | PASS | 9 passed |
| 回归测试 | PASS | 118 passed |
| 未修改 RC1–RC7 既有工作 | PASS | v11–v17 保留，HEAD 不变 |

**总体结论：RC8 智能论文修订 PASS（确定性、证据驱动修订引擎 + 真实版本链/重验证；真实模型润色路径环境 BLOCKED，本阶段不依赖模型，不影响验收）。**

## 8. 范围边界

- 未改动 Provider Gateway / DeepSeek 配置；未开发完整多模型润色修订（模型路径 BLOCKED，未伪造）。
- 未开发 RC9 及后续；未修复 RC5.1 既有 13 项测试失败。
- 未创建任何 Git commit；RC1–RC7 既有工作全部保留。

**本阶段完成，进入 RC9。**
