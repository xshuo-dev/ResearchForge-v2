# RC12–RC20 Rollback Plan

## 原则

- 禁止 `git reset --hard` / `git clean`。
- 按阶段、按文件补丁回退。
- 回退前备份 `researchforge.db`。

## 顺序（从新到旧）

1. RC20：删除 `research_loop.py`、4 条路由、v32 表。
2. RC19：删除 `collaboration.py`、5 个 Agent、3 条路由、v31 表。
3. RC18：删除 `quality_gate.py`、3 条路由、v30 表。
4. RC17：删除版本/写作运行与 PDF 导出，v29 表。
5. RC16：删除数据分析服务与 v28 表。
6. RC15/RC14/RC13/RC12：按各自迁移 `down` 与模块删除。

## 数据

每阶段 `MIGRATIONS[n]["down"]` 提供 DROP 语句；执行前确认无跨阶段外键依赖（当前均为逻辑关联）。

