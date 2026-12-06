# RC12 回滚方案（ROLLBACK_PLAN）

RC12 为纯增量开发，回滚分**代码回滚**与**数据库回滚**两条路径，均可安全执行，不破坏 RC1–RC11 数据。

## 1. 代码回滚

RC12 未创建 commit，代码改动全部在工作区。回滚方式：

1. 对 RC12 涉及的**修改文件**（`store.py`、`server.py`、`types.ts`、`client.ts`、`lib.rs`、`Projects.tsx`、`ConversationWorkspace.tsx`、`styles.css`、`__init__.py`、`index.ts`、`apps/desktop/src/client.ts`）按 RC11.7 状态恢复（**逐文件确认，不使用 `git checkout --` 批量回滚**，避免波及 RC1–RC11 的未提交改动）。
2. 删除 RC12 **新增文件**（`project_manager.py`、`dag_scheduler.py`、`orchestrator.py`、`conversation.py`、`live-client.ts`、RC12 测试文件）。

> 注意：`runtime/harness/dag_scheduler.py`、`orchestrator.py`、`conversation.py` 为 RC12 新增，删除前需确认 RC11.7 是否有同名文件（当前工作区显示为 untracked 新增，RC11.7 无此文件）。

## 2. 数据库回滚

- 迁移 `MIGRATIONS[24]["down"]` 已实现，`store.migrate(to=23)` 可完整回退：
  - 删除索引 `idx_project_memories_project`、`idx_project_risks_project`；
  - 删除表 `project_risks`、`project_memories`；
  - 删除 `dag_runs.paused` 及 `dag_nodes` 的 6 个控制列；
  - 删除 `projects` 的 7 个研究列。
- 回滚后恢复 v23 结构，RC1–RC11 数据与表完整保留。

### 回滚影响

| 对象 | 回滚后状态 |
| --- | --- |
| `projects` 研究字段 | 列被删除，RC12 期间写入的研究字段数据丢失 |
| `project_memories` / `project_risks` | 表被删除，项目记忆/风险数据丢失 |
| `dag_nodes` / `dag_runs` 控制列 | 列被删除，RC12 期间写入的控制字段丢失 |
| RC1–RC11 数据 | 完整保留，无影响 |

> 数据库回滚会丢失 RC12 期间产生的项目记忆/风险与研究字段数据。如需保留，回滚前先做数据库备份（`Store` 提供备份能力）。

## 3. 回滚验证

1. 回滚后 `SCHEMA_VERSION` 恢复 23，`migrate()` 无报错。
2. 回滚后 RC1–RC11 测试可正常运行（无 RC12 依赖）。
3. 回滚后 RC12 测试应失败/跳过（实体已移除），属预期。

## 4. 回滚触发条件

- RC12 验收不通过且无法在授权范围内修复。
- 发现影响数据安全或密钥安全的缺陷。
- 用户明确要求回滚。

## 5. 结论

RC12 代码与数据库均可安全回滚，回滚路径明确，RC1–RC11 数据无影响。**PASS**
