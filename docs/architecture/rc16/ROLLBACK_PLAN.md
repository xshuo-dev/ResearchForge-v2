# RC16 回滚方案（ROLLBACK_PLAN）

## 数据库
`migrate(to=27)` 执行 MIGRATIONS[28]["down"]：逆序 drop 4 索引 → drop analysis_artifacts/analysis_runs/analysis_datasets。回滚后 schema=27。

## 代码
- store.py：SCHEMA_VERSION 28→27，移除 MIGRATIONS[28] 与 RC16 CRUD。
- 删除 runtime/thesis/data_analysis.py、runtime/thesis/analysis_runner.py。
- 移除 server.py 的 RC16 路由、helper、构造器注入。
- 删除 RC16 测试与 docs/architecture/rc16/。

严禁 reset --hard / clean。
