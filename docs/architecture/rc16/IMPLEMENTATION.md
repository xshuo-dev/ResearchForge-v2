# RC16 实现说明（IMPLEMENTATION）

## 修改/新增文件
| 文件 | 内容 |
| --- | --- |
| runtime/sidecar/store.py | SCHEMA_VERSION 27→28；MIGRATIONS[28]（3 表 + 4 索引）；Store CRUD（datasets/runs/artifacts） |
| runtime/thesis/data_analysis.py | 新增 DataAnalysisService |
| runtime/thesis/analysis_runner.py | 新增隔离执行脚本 |
| runtime/sidecar/server.py | 新增 RC16 路由 + `_rc16_data_analysis` helper + 构造器注入 |
| tests/unit/test_rc16_data_analysis.py | 17 项 |
| tests/integration/test_rc16_data_analysis_integration.py | 6 项 |
| docs/architecture/rc16/ | 9 份文档 |

## 关键决策
- 子进程隔离：`-I` + cwd 沙箱 + 超时 + 凭据剥离。
- 真实计算：所有统计/图表均由子进程在真实数据上计算，服务层不返回硬编码数字。
- 拒绝伪造：不可解析数据、空数据、空代码、缺失文件均抛错。
- 纯增量迁移：仅 CREATE TABLE IF NOT EXISTS + 索引。
