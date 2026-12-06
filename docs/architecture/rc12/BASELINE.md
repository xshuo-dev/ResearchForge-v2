# RC12 工作区基线审计（BASELINE）

本文档记录 RC12 开发开始前与完成后的**真实工作区状态**，作为验收与回滚依据。所有结论均有命令输出支撑，未使用估算或推测。

## 1. Git 基线核验

| 项目 | 值 | 说明 |
| --- | --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` | 未切换分支 |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | RC12 开发期间未变 |
| RC1 基线 | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` | `git merge-base --is-ancestor` 返回 0，仍为祖先 |

核验命令：

```
git branch --show-current
git rev-parse HEAD
git merge-base --is-ancestor 02cb69cf72c7ed69d59df72f1d5edf448c1c3457 HEAD
```

- 未执行 `git reset` / `git clean` / `git rebase` / `git checkout --`。
- 未创建、未推送任何 commit。
- 既有未提交改动全部保留（RC1–RC11.7 的未提交工作未被覆盖）。

## 2. 工作区状态

- `git status --short` 共 189 项（tracked 修改 + untracked 新增），包含 RC1–RC11 的历史未提交工作与 RC12 新增内容。
- RC12 涉及的新增/修改文件均在既有工作区之上**增量**叠加，未删除、未覆盖任何既有文件。

## 3. 数据库 Schema 基线

| 阶段 | SCHEMA_VERSION | 内容 |
| --- | --- | --- |
| RC11.4（基线） | 23 | Durable Task Engine（checkpoints、idempotency、tool invocations、事件哈希链） |
| RC12（本阶段） | **24** | Research Project Management（研究字段、项目记忆、项目风险、DAG 控制面） |

- 迁移声明位置：`runtime/sidecar/store.py` 第 73 行 `SCHEMA_VERSION = 24`。
- v24 迁移块位置：`runtime/sidecar/store.py` 第 1113–1183 行。
- 迁移方式：纯增量（`CREATE TABLE IF NOT EXISTS` + `ALTER TABLE ... ADD COLUMN`），v23 数据与表结构完整保留。

## 4. 运行时基线

- 默认 Runtime：OpenHands（RC11 冻结要求，RC12 未切换）。
- 侧线 `E:\ResearchForge-V2-SideLine` 未被合并，仅作实验成果参考。
- 测试运行环境：`.\.venv\Scripts\python.exe`（pytest），系统 Python 缺依赖，统一使用 venv。

## 5. 既有未解决项（不在 RC12 范围）

- `packages/workbench-ui/src/components/pages/Models.tsx` 存在 3 个**既有** TypeScript 错误，RC12 之前已存在，未修改、未纳入本次范围。
- `tests/integration/test_rc5_dag_reliability_e2e.py` 的真实 DeepSeek provider 测试需凭据，缺失时 skip，不在 RC12 范围。
- 真实外部 API 测试（文献核验）存在网络偶发失败，单独标注，不混入普通测试通过率。

## 6. 结论

- 工作区基线与预期一致，RC12 可安全增量开发。**PASS**
